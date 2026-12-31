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

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock

import b3

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# B3 started by b3.start() with a small parser, in its own process: signals, threads and exit status are the real ones
BOT = """
import json, logging, os, socket, sys, threading, time, types
import b3, b3.health, b3.parser
from b3.config import CfgConfigParser, MainConfig
from b3.parsers.q3a.rcon import Rcon
from b3.plugin import Plugin

class DemoPlugin(Plugin):
    def onStop(self, event):
        self.console.write('stopserverdemo all')  # as the urtserversidedemo plugin does

class Bot(b3.parser.Parser):
    gameName = 'bot'

    def __init__(self, config, options):
        b3.functions.own_class_containers(self)
        self.config = config
        self.log = logging.getLogger('output')
        self.screen = sys.stdout
        self.Events = b3.events.eventManager
        self._eventsStats = b3.events.EventsStats(self)
        self.queue = b3.parser.queue.Queue(50)
        self.health = b3.health.Health(self, sys.argv[1])
        self.server = socket.socket(type=socket.SOCK_DGRAM)  # a game server which never answers
        self.server.bind(('127.0.0.1', 0))
        self.output = Rcon(self, self.server.getsockname(), 'secret')
        self._plugins = {'demo': DemoPlugin(self)}
        self._stopTimeout = 6

    def start(self):
        b3.parser._thread.start_new_thread(self.handleEvents, ())
        self.health.running()
        self.run()

MODES = {}

class RconBot(Bot):  # the main thread waits for RCON replies, holding the RCON lock
    def run(self):
        print('READY', flush=True)
        while self.working:
            self.write('status', maxRetries=4)
        with self.exiting:
            self.stopHealth(self.exitcode)
            if self.exitcode:
                sys.exit(self.exitcode)

class BlockedBot(Bot):  # a parser with its own run(), stuck in it, which knows nothing about stopping
    def run(self):
        print('READY', flush=True)
        threading.Event().wait()

class CrashBot(Bot):
    def run(self):
        raise OSError(116, 'Stale file handle')

class RestartBot(Bot):  # restart() called by the thread which reads the game log (see the cod7 parser)
    def run(self):
        self.restart()
        with self.exiting:
            sys.exit(self.exitcode)  # stopHealth() is not called, as in several parsers

config = MainConfig(CfgConfigParser(allow_no_value=True))
config.loadFromString('[b3]\\nparser: x\\n')
config._config_parser.fileName = sys.argv[1]
b3.clearscreen = lambda: None
b3.loadParser = lambda name: globals()[sys.argv[2]]
b3.start(config, types.SimpleNamespace(autorestart=False))
"""


class Test_term_signal_handler(unittest.TestCase):

    def test_handler_only_asks_to_stop(self):
        # the main thread may hold any lock when the signal comes: the handler must do nothing else
        console = Mock()
        b3.term_signal_handler(console)(15, None)
        self.assertEqual(['requestStop'], [c[0] for c in console.method_calls])


@unittest.skipIf(sys.platform == 'win32', 'POSIX signals')
class Test_stop(unittest.TestCase):

    def start(self, mode):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        self.health = os.path.join(folder, 'health.json')
        process = subprocess.Popen([sys.executable, '-W', 'ignore', '-c', BOT, self.health, mode], cwd=ROOT,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True,
                                   env=dict(os.environ, HOME=folder))
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def assertStopped(self, process, status, timeout=20):
        try:
            self.assertEqual(status, process.wait(timeout))
        except subprocess.TimeoutExpired:
            self.fail('B3 is still running %s seconds later' % timeout)
        with open(self.health) as f:
            doc = json.load(f)
        self.assertEqual(('stopped', status, False), (doc['state'], doc['exit_code'], doc['healthy']))

    def terminate(self, process):
        while 'READY' not in process.stdout.readline():
            self.assertIsNone(process.poll())
        time.sleep(0.5)
        process.send_signal(signal.SIGTERM)

    def test_while_waiting_for_rcon(self):
        # status 0: B3 used to exit with 222 on SIGTERM, so systemd marked the service as failed
        process = self.start('RconBot')
        self.terminate(process)
        self.assertStopped(process, 0)

    def test_main_thread_stuck(self):
        process = self.start('BlockedBot')
        self.terminate(process)
        self.assertStopped(process, 0)

    def test_restart_from_the_main_thread(self):
        self.assertStopped(self.start('RestartBot'), 221)

    def test_crash_is_in_the_health_file(self):
        self.assertStopped(self.start('CrashBot'), 223)


if __name__ == '__main__':
    unittest.main()
