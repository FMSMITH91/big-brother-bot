# -*- coding: utf-8 -*-

import logging
import socket
import threading
import time
import unittest

from unittest.mock import Mock, patch

from b3.config import XmlConfigParser
from b3.parsers.frostbite import connection, protocol
from b3.parsers.frostbite.abstractParser import AbstractParser
from b3.parsers.frostbite.connection import FrostbiteBadPasswordException
from b3.parsers.frostbite.connection import FrostbiteConnection
from b3.parsers.frostbite.connection import FrostbiteNetworkException
from b3.parsers.frostbite.rcon import Rcon

PASSWORD = 'secret'
SALT = bytes.fromhex('A1B2C3D4')
LOGIN_HASH = '4CE7428E6862A6C8307BB1D49044F8B2'  # what the protocol expects for them: MD5 of the salt and the password


class FakeGameServer(object):
    """
    A Frostbite game server on a local socket: salted login, sequence numbers echoed in the responses, commands refused
    until logged in.
    """

    def __init__(self):
        self.silent = threading.Event()  # once set, received commands are never answered
        self.commands = []
        self.connections = []
        self.closed = threading.Event()
        self._listener = socket.create_server(('127.0.0.1', 0))
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                sock = self._listener.accept()[0]
            except OSError:
                return
            self.connections.append(sock)
            threading.Thread(target=self._serve, args=(sock,), daemon=True).start()

    def _serve(self, sock):
        data = b''
        logged_in = False
        while True:
            try:
                packet, data = protocol.receivePacket(sock, data)
            except OSError:
                self.closed.set()
                return
            is_from_server, is_response, sequence, words = protocol.DecodePacket(packet)
            if is_response:
                continue  # our events being acknowledged
            self.commands.append(words)
            if self.silent.is_set():
                continue
            if words == ['login.hashed']:
                response = ['OK', SALT.hex().upper()]
            elif words[0] == 'login.hashed':
                logged_in = words[1] == LOGIN_HASH
                response = ['OK'] if logged_in else ['InvalidPasswordHash']
            elif words[0] == 'quit':
                response = ['OK']
            elif not logged_in:
                response = ['LogInRequired']
            elif words[0] == 'admin.listPlayers':
                response = ['OK', '2', 'name', 'teamId', '0']
            elif words[0] in ('eventsEnabled', 'serverInfo'):
                response = ['OK']
            else:
                response = ['UnknownCommand']
            try:
                sock.sendall(protocol.EncodePacket(False, True, sequence, response))
            except OSError:
                return  # stopped meanwhile

    def send_raw(self, data):
        self.connections[-1].sendall(data)

    def stop(self):
        self._listener.close()
        for sock in self.connections:
            sock.close()


class FrostbiteServerTestCase(unittest.TestCase):

    def setUp(self):
        self.server = FakeGameServer()
        self.addCleanup(self.server.stop)

    def connect(self, password=PASSWORD):
        conn = FrostbiteConnection(Mock(), '127.0.0.1', self.server.port, password)
        self.addCleanup(conn.close)
        return conn


class Test_FrostbiteConnection(FrostbiteServerTestCase):

    def test_command_to_a_silent_server_does_not_block_forever(self):
        with patch.object(connection, 'SOCKET_TIMEOUT', 0.3, create=True):
            rcon = Rcon(Mock(), ('127.0.0.1', self.server.port), PASSWORD)
            self.assertEqual([], rcon.write(('serverInfo',)))
            # WHEN the server stops answering
            self.server.silent.set()
            results = []
            thread = threading.Thread(target=lambda: results.append(rcon.write(('serverInfo',))), daemon=True)
            thread.start()
            thread.join(5)
            # THEN
            self.assertFalse(thread.is_alive())
            self.assertEqual([None], results)
            # AND the next command works on a new connection
            self.server.silent.clear()
            self.assertEqual([], rcon.write(('serverInfo',)))
            rcon.close()

    def test_refused_login_leaves_no_open_connection(self):
        with self.assertRaises(FrostbiteBadPasswordException):
            self.connect('wrong')
        self.assertTrue(self.server.closed.wait(5))

    def test_readEvent_returns_when_there_is_no_event(self):
        conn = self.connect()
        results = []
        thread = threading.Thread(target=lambda: results.append(conn.readEvent()), daemon=True)
        thread.start()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual([None], results)

    def test_event_received_in_two_parts(self):
        conn = self.connect()
        event = protocol.EncodePacket(True, False, 7, ['player.onChat', 'Jo\xe9', 'hi', 'all'])
        self.server.send_raw(event[:20])
        self.assertIsNone(conn.readEvent(timeout=0.2))
        self.server.send_raw(event[20:])
        self.assertEqual(['player.onChat', 'Jo\xe9', 'hi', 'all'], conn.readEvent(timeout=5))

    def test_quiet_server_is_probed_and_kept(self):
        with patch.object(connection, 'IDLE_PROBE', 0.2, create=True), \
                patch.object(connection, 'IDLE_LIMIT', 5, create=True):
            conn = self.connect()
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                self.assertIsNone(conn.readEvent(timeout=0.1))
        self.assertIn(['eventsEnabled', 'true'], self.server.commands)

    def test_dead_server_is_detected(self):
        with patch.object(connection, 'IDLE_PROBE', 0.2, create=True), \
                patch.object(connection, 'IDLE_LIMIT', 0.5, create=True):
            conn = self.connect()
            self.server.silent.set()
            with self.assertRaises(FrostbiteNetworkException):
                for _ in range(50):
                    conn.readEvent(timeout=0.1)


class ConcretegameParser(AbstractParser):
    gameName = 'thegame'


class Test_run(FrostbiteServerTestCase):

    @classmethod
    def setUpClass(cls):
        from b3.fake import FakeConsole
        AbstractParser.__bases__ = (FakeConsole,)

    def setUp(self):
        FrostbiteServerTestCase.setUp(self)
        logging.getLogger('output').setLevel(logging.CRITICAL)
        conf = XmlConfigParser()
        conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(conf)
        self.parser._rconIp, self.parser._rconPort, self.parser._rconPassword = '127.0.0.1', self.server.port, PASSWORD
        self.parser.output = Rcon(self.parser, ('127.0.0.1', self.server.port), PASSWORD)
        self.parser.screen = Mock()
        self.parser.updateDocumentation = Mock()
        self.parser.health = self.health = Mock()
        self.parser.exitcode = None
        self.thread = threading.Thread(target=self.run_parser, daemon=True)

    def run_parser(self):
        with patch.object(self.parser.config, 'getpath', return_value='b3.log'):
            self.parser.run()

    def wait_for(self, condition):
        deadline = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), deadline, 'timed out')
            time.sleep(0.02)

    def stop_parser(self):
        self.parser.working = False
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_quiet_server_is_healthy_and_the_loop_can_be_stopped(self):
        self.thread.start()
        self.wait_for(lambda: self.health.record_read.called)
        self.health.record_rcon.assert_called_with(reply='OK')
        self.stop_parser()
        self.health.stop.assert_called_once_with(None)

    def test_plugin_configurations_are_reloaded_on_request(self):
        self.parser.reloadPluginConfigs = Mock()
        self.thread.start()
        self.parser.requestReload()
        self.wait_for(lambda: self.parser.reloadPluginConfigs.called)
        self.stop_parser()

    def test_reconnects_when_the_connection_is_lost(self):
        self.thread.start()
        self.wait_for(lambda: self.health.record_read.called)
        for sock in list(self.server.connections):
            sock.shutdown(socket.SHUT_RDWR)
        self.wait_for(lambda: self.server.commands.count(['eventsEnabled', 'true']) == 2)
        self.stop_parser()

    def test_loop_can_be_stopped_while_waiting_to_reconnect(self):
        self.server.stop()
        self.parser._nbConsecutiveConnFailure = 100  # 30 seconds between two attempts
        self.thread.start()
        self.wait_for(lambda: self.health.record_rcon.called)
        self.stop_parser()
        self.assertFalse(self.health.record_read.called)
