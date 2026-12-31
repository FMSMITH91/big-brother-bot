# -*- coding: utf-8 -*-
import http.server
import os
import re
import shutil
import tempfile
import threading
import time

from b3.config import CfgConfigParser
from b3.plugins.httpytail import HttpytailPlugin
from tests import B3TestCase

BANNER = b'\r\nB3 has been restarted\r\n\r\n'


class _Handler(http.server.BaseHTTPRequestHandler):
    """
    A web server publishing a game log, with the Range support of common ones (nginx, Apache).
    """

    def do_GET(self):
        server = self.server
        if server.stalled:
            server.release.wait(20)
            return
        wanted = re.match(r'^bytes=(\d+)-(\d+)$', self.headers.get('Range') or '')
        if wanted and server.growth:
            # the game server logs between the 2 requests
            server.content += server.growth.pop(0)
        content = server.content
        if wanted and server.ranges:
            start, end = int(wanted.group(1)), min(int(wanted.group(2)), len(content) - 1)
            start += server.shift
            body = content[start:end + 1]
            self.send_response(206)
            self.send_header('Content-Range', 'bytes %s-%s/%s' % (start, end, len(content)))
        else:
            body = content
            self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass  # the client got what it wanted

    def log_message(self, *args):
        pass


class Test_httpytail(B3TestCase):

    def setUp(self):
        B3TestCase.setUp(self)
        self.console.error = lambda *args, **kwargs: None
        self.tmpdir = tempfile.mkdtemp(prefix='b3_httpytail')
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        self.server.daemon_threads = True
        self.server.content = b'old line\n' * 1000
        self.server.growth = []
        self.server.ranges = True
        self.server.shift = 0
        self.server.stalled = False
        self.server.release = threading.Event()
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.release.set)

        self.console.working = True
        self.addCleanup(setattr, self.console, 'working', False)
        conf = CfgConfigParser()
        conf.loadFromString('[settings]\ntimeout: 1\nmaxGapBytes: 1000\n')
        self.p = HttpytailPlugin(self.console, conf)
        self.p.onLoadConfig()
        self.p._httpdelay = .01
        self.p.lgame_log = os.path.join(self.tmpdir, 'games_mp.log')

    def start(self):
        self.p.initThread('http://127.0.0.1:%s/games_mp.log' % self.server.server_address[1])
        self.addCleanup(self.p.stop_event.set)
        if not self.server.stalled:
            self.wait(lambda: self.p._remoteFileOffset is not None)

    def wait(self, condition):
        end = time.time() + 5
        while not condition() and time.time() < end:
            time.sleep(.01)

    def local_log(self):
        with open(self.p.lgame_log, 'rb') as f:
            return f.read()

    def assert_receives(self, expected):
        self.wait(lambda: len(self.local_log()) >= len(BANNER + expected))
        time.sleep(.1)  # anything more would be wrong
        self.assertEqual(BANNER + expected, self.local_log())

    def test_new_lines(self):
        self.start()
        self.server.content += b'first\n'
        self.assert_receives(b'first\n')
        self.server.content += b'second\n'
        self.assert_receives(b'first\nsecond\n')

    def test_log_growing_between_the_requests(self):
        self.start()
        self.server.growth = [b'second\n']
        self.server.content += b'first\n'
        self.assert_receives(b'first\nsecond\n')

    def test_server_without_range_support(self):
        self.server.ranges = False
        self.start()
        self.server.content += b'first\n'
        self.assert_receives(b'first\n')
        self.server.content += b'second\n'
        self.assert_receives(b'first\nsecond\n')

    def test_max_gap(self):
        for self.server.ranges in (True, False):
            self.p._remoteFileOffset = None
            self.start()
            self.server.content += b'x' * 5000
            self.wait(lambda: self.p._remoteFileOffset == len(self.server.content))
            self.assertEqual(BANNER + b'x' * 1000, self.local_log())
            self.p.onShutdown(None)
            os.remove(self.p.lgame_log)

    def test_rotation(self):
        self.start()
        self.server.content = b'new\n'
        self.assert_receives(b'new\n')

    def test_wrong_range_is_refused(self):
        self.server.shift = 2
        self.start()
        offset = self.p._remoteFileOffset
        self.server.content += b'first\n'
        time.sleep(.2)
        self.assertEqual(BANNER, self.local_log())
        self.assertEqual(offset, self.p._remoteFileOffset)
        self.server.shift = 0
        self.assert_receives(b'first\n')

    def test_stalled_server_does_not_stop_the_tail(self):
        self.server.stalled = True
        self.start()
        time.sleep(.2)
        self.server.stalled = False
        # the first request is still not answered: only the timeout ends it
        self.wait(lambda: self.p._remoteFileOffset is not None)
        self.assertIsNotNone(self.p._remoteFileOffset)

    def test_shutdown_does_not_wait_for_the_server(self):
        self.server.stalled = True
        self.p._connectionTimeout = 15
        self.p._stopTimeout = .2
        self.start()
        time.sleep(.2)
        stopper = threading.Thread(target=self.p.onShutdown, args=(None,), daemon=True)
        stopper.start()
        stopper.join(3)
        self.assertFalse(stopper.is_alive())

    def test_invalid_timeout(self):
        self.p.config.set('settings', 'timeout', '0')
        self.p.onLoadConfig()
        self.assertEqual(1, self.p._connectionTimeout)
