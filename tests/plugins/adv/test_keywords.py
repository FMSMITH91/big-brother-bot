# -*- coding: utf-8 -*-

# ################################################################### #
#                                                                     #
#  BigBrotherBot(B3) (www.bigbrotherbot.net)                          #
#  Copyright (C) 2005 Michael "ThorN" Thornton                        #
#                                                                     #
#  This program is free software; you can redistribute it and/or      #
#  modify it under the terms of the GNU General Public License        #
#  as published by the Free Software Foundation; either version 2     #
#  of the License, or (at your option) any later version.             #
#                                                                     #
#  This program is distributed in the hope that it will be useful,    #
#  but WITHOUT ANY WARRANTY; without even the implied warranty of     #
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the       #
#  GNU General Public License for more details.                       #
#                                                                     #
#  You should have received a copy of the GNU General Public License  #
#  along with this program; if not, write to the Free Software        #
#  Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA      #
#  02110-1301, USA.                                                   #
#                                                                     #
# ################################################################### #

import http.server
import io
import threading

import b3.plugins.adv as adv_module

from b3.fake import FakeClient
from unittest.mock import patch, call, Mock
from mockito import when, any as ANY
from tests.plugins.adv import AdvTestCase, RSS_FEED_CONTENT

class Test_keywords(AdvTestCase):

    def setUp(self):
        AdvTestCase.setUp(self)
        self.init_plugin()

    def test_admins(self):
        # GIVEN
        when(self.p._msg).getnext().thenReturn("@admins")
        joe = FakeClient(self.console, name="Joe", guid="joeguid", groupBits=128)
        when(self.p._adminPlugin).getAdmins().thenReturn([joe])
        with patch.object(self.console, "say") as say_mock:
            # WHEN
            self.p.adv()
        # THEN
        say_mock.assert_has_calls([call('^7Admins online: Joe^7^7 [^3100^7]')])

    def test_regulars(self):
        # GIVEN
        when(self.p._msg).getnext().thenReturn("@regulars")
        joe = FakeClient(self.console, name="Joe", guid="joeguid", groupBits=2)
        when(self.p._adminPlugin).getRegulars().thenReturn([joe])
        with patch.object(self.console, "say") as say_mock:
            # WHEN
            self.p.adv()
        # THEN
        say_mock.assert_has_calls([call('^7Regular players online: Joe^7')])

    def test_topstats(self):
        when(self.p._msg).getnext().thenReturn("@topstats")
        self.p._xlrstatsPlugin = Mock()
        with patch.object(self.p._xlrstatsPlugin, "cmd_xlrtopstats") as xlrtopstats_mock:
            self.p.adv()
            xlrtopstats_mock.assert_has_calls([call(ext=True, cmd=None, data='3', client=None)])

    def test_time(self):
        when(self.p._msg).getnext().thenReturn("@time")
        when(self.console).formatTime(ANY()).thenReturn("f00")
        with patch.object(self.console, "say") as say_mock:
            self.p.adv()
            say_mock.assert_has_calls([call('^2Time: ^3f00')])

    def test_nextmap(self):
        when(self.p._msg).getnext().thenReturn("@nextmap")
        when(self.console).getNextMap().thenReturn("f00")
        with patch.object(self.console, "say") as say_mock:
            self.p.adv()
            say_mock.assert_has_calls([call('^2Next map: ^3f00')])

    def test_feed(self):
        # GIVEN
        self.p._feed = "http://some.feed/rss"

        when(self.p._msg).getnext().thenReturn("@feed")
        with patch.object(self.p, '_download_feed', return_value=(RSS_FEED_CONTENT.encode('utf-8'), 'application/rss+xml')):
            with patch.object(self.console, "say") as say_mock:
                self.p.adv()
                say_mock.assert_has_calls([call('News: f00 bar item title')])
    def test_feed_item_number(self):
        # GIVEN
        self.p._feed = "http://some.feed/rss"
        items = "".join("<item><title>item %s</title><link>http://some.feed/%s</link></item>" % (n, n)
                        for n in range(3))
        content = RSS_FEED_CONTENT.replace(RSS_FEED_CONTENT[RSS_FEED_CONTENT.index('<item>'):
                                                            RSS_FEED_CONTENT.index('</item>') + 7], items)
        when(self.p._msg).getnext().thenReturn("@feed 2")
        with patch.object(self.p, '_download_feed', return_value=(content.encode('utf-8'), 'application/rss+xml')):
            with patch.object(self.console, "say") as say_mock:
                # WHEN
                self.p.adv()
                # THEN
                say_mock.assert_has_calls([call('News: item 2')])
        self.assertEqual(3, self.p._feeditemnr)

    def test_feed_invalid_item_number(self):
        self.p._feed = "http://some.feed/rss"
        with patch.object(self.p, '_parse_feed', return_value={'bozo': 0, 'entries': []}) as parse_mock:
            self.assertIsNone(self.p.get_feed("@feed foo"))
        self.assertFalse(parse_mock.called)

    def test_feed_disabled(self):
        # GIVEN the feed has been disabled by an error
        self.p._feed = None
        self.p._msg.items = ["@feed", "@feed 1", "hello"]
        with patch.object(self.console, "say") as say_mock:
            # WHEN
            self.p.adv()
        # THEN the next ad is displayed, not the keyword
        say_mock.assert_called_once_with('hello')

    def test_only_feed_ads_and_feed_disabled(self):
        self.p._feed = None
        self.p._msg.items = ["@feed"]
        with patch.object(self.console, "say") as say_mock:
            self.p.adv()
            self.p.adv()
        self.assertFalse(say_mock.called)

    def test_feed_title_is_sanitized(self):
        self.p._feed = "http://some.feed/rss"
        content = RSS_FEED_CONTENT.replace('f00 bar item title', 'f00\nbar\u0090\u2028x' + 'y' * 1000)
        with patch.object(self.p, '_download_feed', return_value=(content.encode('utf-8'), 'application/rss+xml')):
            item = self.p.get_feed("@feed 0")
        self.assertRegex(item, r'^News: f00 bar xy+$')
        self.assertNotRegex(item, r'[\x00-\x1f\x7f-\x9f\u2028]')
        self.assertEqual(len('News: ') + 200, len(item))


class _Handler(http.server.BaseHTTPRequestHandler):

    def do_GET(self):
        self.server.authorization = self.headers.get('Authorization')
        if self.server.stalled:
            self.server.release.wait(20)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/rss+xml')
        self.end_headers()
        self.wfile.write(RSS_FEED_CONTENT.encode('utf-8'))

    def log_message(self, *args):
        pass


class Test_feed_download(AdvTestCase):

    def setUp(self):
        AdvTestCase.setUp(self)
        self.init_plugin()
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        self.server.daemon_threads = True
        self.server.stalled = False
        self.server.release = threading.Event()
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.release.set)
        self.p._feed = 'http://127.0.0.1:%s/rss' % self.server.server_address[1]

    def test_download(self):
        self.assertEqual('News: f00 bar item title', self.p.get_feed('@feed 0'))

    def test_credentials(self):
        self.p._feed = self.p._feed.replace('http://', 'http://joe:pass@')
        self.assertEqual('News: f00 bar item title', self.p.get_feed('@feed 0'))
        self.assertEqual('Basic am9lOnBhc3M=', self.server.authorization)

    def test_stalled_server(self):
        # the feed is read by the cron thread: a server which never answers must not stop all the scheduled tasks
        self.server.stalled = True
        result = []
        with patch.object(adv_module, 'FEED_TIMEOUT', .2, create=True):
            thread = threading.Thread(target=lambda: result.append(self.p.get_feed('@feed 0')), daemon=True)
            thread.start()
            thread.join(3)
        self.assertEqual([None], result)

    def test_too_big(self):
        with patch.object(adv_module, 'MAX_FEED_SIZE', 100, create=True):
            self.assertIsNone(self.p.get_feed('@feed 0'))
