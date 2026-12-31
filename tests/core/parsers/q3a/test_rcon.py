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

import socket
import threading
import time
import unittest

from textwrap import dedent
from unittest.mock import Mock, patch
from b3.config import CfgConfigParser, MainConfig
from b3.parsers.q3a.rcon import Rcon


class Test_status_cache(unittest.TestCase):

    def setUp(self):
        conf = CfgConfigParser()
        conf.loadFromString(dedent("""
            [caching]
            status_cache_type: memory
            status_cache_expire: 2
        """))
        self.console = Mock()
        self.console.config = MainConfig(conf)
        # do not start the background writer thread
        with patch('b3.parsers.q3a.rcon._thread.start_new_thread'):
            self.rcon = Rcon(self.console, ('127.0.0.1', 27960), 'password')
        self.rcon.sendRcon = Mock(return_value='map: ut4_casa\n')

    def tearDown(self):
        self.rcon.socket.close()

    def test_first_status_is_fetched_from_the_server(self):
        self.assertTrue(self.rcon.status_cache)
        self.assertEqual('map: ut4_casa\n', self.rcon.write('status'))
        self.assertEqual(1, self.rcon.sendRcon.call_count)

    def test_second_status_is_served_from_the_cache(self):
        self.rcon.write('status')
        self.assertEqual('map: ut4_casa\n', self.rcon.write('status'))
        self.assertEqual(1, self.rcon.sendRcon.call_count)


class Server(threading.Thread):
    """
    A Quake 3 server's rcon port: answers "print\\n<text>" (SV_FlushRedirect), also when the text is empty.
    """
    def __init__(self, answers):
        threading.Thread.__init__(self, daemon=True)
        self.answers = answers  # one per received command: text, or None for a lost packet
        self.received = []
        self.sock = socket.socket(type=socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.peer = None

    def run(self):
        while True:
            try:
                data, self.peer = self.sock.recvfrom(4096)
            except OSError:
                return
            self.received.append(data.split(b'" ', 1)[1].strip().decode())
            answer = self.answers.pop(0) if self.answers else None
            if answer is not None:
                self.send(answer)

    def send(self, text):
        self.sock.sendto(Rcon.rconreplystring + text, self.peer)


class Test_answers(unittest.TestCase):

    def start(self, *answers):
        console = Mock()
        console.config.has_option.return_value = False
        console.encoding = 'latin-1'
        self.server = Server(list(answers))
        self.server.start()
        with patch('b3.parsers.q3a.rcon._thread.start_new_thread'):
            rcon = Rcon(console, self.server.sock.getsockname(), 'password')
        rcon.socket_timeout = 0.15
        self.addCleanup(rcon.socket.close)
        self.addCleanup(self.server.sock.close)
        return rcon

    def test_a_lost_answer_to_a_query_is_asked_again(self):
        for query in ('status', 'dumpuser "Joe"', 'dumpuser 3', 'PB_SV_PList'):
            self.assertEqual('map: x\n', self.start(None, b'map: x\n').write(query))
            self.assertEqual([query] * 2, self.server.received)

    def test_a_command_is_sent_once(self):
        for command in ('say hello', 'clientkick 3', 'map q3dm1', 'set a "status"'):
            for answer in (None, b''):
                self.assertEqual('', self.start(answer, b'x').write(command))
                self.assertEqual([command], self.server.received)

    def test_a_dead_server_does_not_block_for_long(self):
        rcon = self.start()
        started = time.time()
        self.assertEqual('', rcon.write('status', maxRetries=4))
        self.assertLess(time.time() - started, 2)
        self.assertEqual(4, len(self.server.received))

    def test_a_late_answer_is_not_the_answer_to_the_next_command(self):
        rcon = self.start(None, b'map: x\n')
        self.assertEqual('', rcon.write('say hello'))
        self.server.send(b'late\n')
        time.sleep(0.05)
        self.assertEqual('map: x\n', rcon.write('status'))
