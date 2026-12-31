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

import queue
import socket
import threading
import time
import unittest

from unittest.mock import Mock, patch
from b3.config import XmlConfigParser
from b3.fake import FakeConsole
from b3.parsers import chiv
from b3.parsers.arma3 import Arma3Parser
from b3.parsers.battleye.abstractParser import AbstractParser
from b3.parsers.chiv import ChivParser
from b3.parsers.frontline import FrontlineParser
from b3.parsers.homefront import HomefrontParser
from b3.parsers.ravaged import RavagedParser
from b3.parsers.frontline.protocol import Client as FrontlineClient
from b3.parsers.homefront.protocol import Client as HomefrontClient


def closed_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Test_clients(unittest.TestCase):

    def clients(self, host, port):
        console = Mock(encoding='latin-1')
        yield lambda: FrontlineClient(console, host, port, 'user', 'pw', keepalive=True)
        yield lambda: HomefrontClient(console, host, port, 'pw', keepalive=True)
        yield lambda: chiv.Client(console, host, port, 'pw', Mock())

    def test_attempts_are_spaced_and_never_stop(self):
        clock = [1000.0]

        def sleep(seconds):
            clock[0] += seconds

        for create in self.clients('127.0.0.1', closed_port()):
            with patch('b3.parsers.reconnect.time') as mock_time:
                mock_time.monotonic.side_effect = lambda: clock[0]
                mock_time.sleep.side_effect = sleep
                client = create()
                self.addCleanup(client.close)
                attempts = []
                original = client.create_socket
                client.create_socket = lambda *args: (attempts.append(clock[0]), original(*args))
                started = clock[0]
                deadline = time.time() + 20
                while clock[0] < started + 3600 and time.time() < deadline:
                    client.poll(timeout=.01)
                self.assertGreaterEqual(clock[0], started + 3600)
                gaps = [b - a for a, b in zip(attempts, attempts[1:])]
                self.assertGreater(min(gaps), .9)
                self.assertLess(max(gaps), 31)
                self.assertGreater(attempts[-1], clock[0] - 32)  # still trying after an hour
                self.assertTrue(client.console.health.record_rcon.call_args[1]['error'])
                self.assertLessEqual(max(c[0][0] for c in mock_time.sleep.call_args_list), .5)

    def test_unresolved_host_is_retried(self):
        for create in self.clients('gameserver.invalid', 1):
            with patch('socket.socket.connect_ex', side_effect=socket.gaierror(-2, 'Name or service not known')):
                client = create()
            self.addCleanup(client.close)
            self.assertIsNotNone(client._reconnect_at)

    def test_login_resets_the_delay(self):
        for create in self.clients('127.0.0.1', closed_port()):
            client = create()
            self.addCleanup(client.close)
            client._reconnect_delay = 30
            client.logged_in()
            self.assertEqual(client.RECONNECT_MIN_DELAY, client._reconnect_delay)

    def test_frontline_reconnects_to_a_restarted_server(self):
        port = closed_port()
        client = FrontlineClient(Mock(encoding='latin-1'), '127.0.0.1', port, 'user', 'pw', keepalive=True)
        self.addCleanup(client.close)
        for _ in range(10):
            client.poll(timeout=.01)
        server = socket.socket()
        self.addCleanup(server.close)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(('127.0.0.1', port))
        server.listen(1)

        def serve():
            conn = server.accept()[0]
            conn.sendall(b'WELCOME! Frontlines: Fuel of War (RCON) VER=2 CHALLENGE=38D384D07C\x04')
            conn.recv(100)
            conn.sendall(b'Login SUCCESS! User:user\x04')
            time.sleep(1)

        threading.Thread(target=serve, daemon=True).start()
        deadline = time.time() + 10
        while not client.authed and time.time() < deadline:
            client.poll(timeout=.1)
        self.assertTrue(client.authed)


class Test_chiv_partial_packets(unittest.TestCase):

    def test_packet_received_in_pieces(self):
        packets = []
        with patch.object(chiv.Client, 'open_connection', create=True), patch.object(chiv.Client, 'connect'):
            client = chiv.Client(Mock(), '127.0.0.1', 1, 'pw', lambda p: packets.append(p.getString()))
        self.addCleanup(client.close)
        raw = b''
        for name in ('one', 'two'):
            packet = chiv.Packet()
            packet.msgType = chiv.MessageType.MAP_LIST
            packet.addString(name)
            raw += packet.encode()

        def feed():
            for i in range(len(raw)):
                with patch.object(client, 'recv', return_value=raw[i:i + 1]):
                    client.handle_read()

        thread = threading.Thread(target=feed, daemon=True)
        thread.start()
        thread.join(5)
        try:
            self.assertFalse(thread.is_alive(), 'handle_read never returns')
        finally:
            client.readBuffer = b''  # ends the loop of a failed test
        self.assertEqual(['one', 'two'], packets)


class Test_main_loops(unittest.TestCase):
    """
    run() while the game server is down: it must stop as soon as B3 is told to, and feed the health file.
    """

    def run_parser(self, cls):
        bases = cls.__bases__
        cls.__bases__ = (FakeConsole,)
        self.addCleanup(setattr, cls, '__bases__', bases)
        conf = XmlConfigParser()
        conf.loadFromString('<configuration><settings name="server"><set name="rcon_user">u</set></settings>'
                            '<settings name="b3"><set name="logfile">b3.log</set></settings></configuration>')
        parser = cls(conf)
        parser.output = Mock()
        parser.screen = Mock()
        parser._rconIp, parser._rconPort, parser._rconPassword = '127.0.0.1', closed_port(), 'pw'
        parser.exitcode = 0
        parser.exiting = threading.Lock()
        with patch.object(parser, 'runTick') as tick, patch.object(parser, 'stopHealth') as stop, \
                patch.object(parser, 'updateDocumentation'):
            thread = threading.Thread(target=parser.run, daemon=True)
            thread.start()
            time.sleep(1)
            self.assertTrue(thread.is_alive())
            passes = tick.call_count
            parser.working = False
            thread.join(4)
            self.assertFalse(thread.is_alive())
        self.assertTrue(0 < passes < 50, passes)
        tick.assert_called_with(reading=False)
        stop.assert_called_once_with(0)

    def test_frontline(self):
        self.run_parser(FrontlineParser)

    def test_homefront(self):
        self.run_parser(HomefrontParser)

    def test_chiv(self):
        self.run_parser(ChivParser)

    def run_connected_parser(self, cls, base, queue_name):
        """
        run() of the parsers which read the game events from a queue: a quiet server is a healthy one
        """
        bases = base.__bases__
        base.__bases__ = (FakeConsole,)
        self.addCleanup(setattr, base, '__bases__', bases)
        conf = XmlConfigParser()
        conf.loadFromString('<configuration></configuration>')
        parser = cls(conf)
        parser.output = Mock()
        parser.screen = Mock()
        parser.exitcode = 0
        parser.exiting = threading.Lock()
        parser._serverConnection = Mock(connected=True)

        def stop(**kwargs):
            parser.working = False
            raise queue.Empty

        events = Mock()
        events.get.side_effect = stop
        with patch.object(parser, 'runTick') as tick, patch.object(parser, 'stopHealth') as stop_health, \
                patch.object(parser, 'updateDocumentation'), patch.object(parser, queue_name, events), \
                patch('time.sleep'):
            parser.run()
        tick.assert_called_once_with(reading=True)
        stop_health.assert_called_once_with(0)

    def test_battleye(self):
        self.run_connected_parser(Arma3Parser, AbstractParser, 'battleye_event_queue')

    def test_ravaged(self):
        self.run_connected_parser(RavagedParser, RavagedParser, 'game_event_queue')
