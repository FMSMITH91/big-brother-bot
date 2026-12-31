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

import ftplib
import os

from unittest.mock import Mock, call, patch
from b3.config import CfgConfigParser
from tests import B3TestCase
from b3.plugins.ftpytail import FtpytailPlugin


class FtpytailPluginTestCase(B3TestCase):

    def test_load_plugin(self):
        p = FtpytailPlugin(self.console)
        p.onLoadConfig()



class Test_reconnect(B3TestCase):

    def setUp(self):
        B3TestCase.setUp(self)
        import tempfile, shutil
        self.tmpdir = tempfile.mkdtemp(prefix="b3_ftpytail")
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        self.p = FtpytailPlugin(self.console)
        self.p.onLoadConfig()
        self.p.lgame_log = os.path.join(self.tmpdir, 'games_mp.log')
        self.p.url_path = 'logs/games_mp.log'
        self.console.working = True
        self.addCleanup(setattr, self.console, 'working', False)

    def test_failed_reconnect_does_not_stop_b3(self):
        # GIVEN an FTP server that is unreachable for a while
        attempts = []

        def ftpconnect():
            attempts.append(self.console.working)
            if len(attempts) >= 4:
                # stop the test loop: B3 is shutting down
                self.console.working = False
            raise ConnectionRefusedError(111, 'Connection refused')

        self.p.ftpconnect = ftpconnect
        # WHEN
        with patch('b3.plugins.ftpytail.time.sleep') as sleep_mock:
            self.p.update()
        # THEN the plugin kept retrying instead of shutting down B3 after the first failure
        self.assertEqual([True, True, True, True], attempts)
        self.assertEqual(4, self.p._nbConsecutiveConnFailure)
        self.assertIn(call(self.p._short_delay), sleep_mock.call_args_list)

    def test_backoff_uses_long_delay_after_max_consecutive_failures(self):
        self.p._maxConsecutiveConnFailure = 2
        self.p._short_delay = 1
        self.p._long_delay = 15
        attempts = []

        def ftpconnect():
            attempts.append(1)
            if len(attempts) >= 4:
                self.console.working = False
            raise ftplib.error_temp('421 Service not available')

        self.p.ftpconnect = ftpconnect
        with patch('b3.plugins.ftpytail.time.sleep') as sleep_mock:
            self.p.update()
        delays = [c[0][0] for c in sleep_mock.call_args_list if c[0][0] in (1, 15)]
        self.assertEqual([1, 1, 15, 15], delays)

    def test_reconnects_after_transient_failure(self):
        # GIVEN a server which is down for the 2 first connection attempts
        ftp = Mock()
        ftp.size.return_value = 0
        calls = []

        def ftpconnect():
            calls.append(1)
            if len(calls) <= 2:
                raise OSError('timed out')
            self.console.working = False
            return ftp

        self.p.ftpconnect = ftpconnect
        with patch('b3.plugins.ftpytail.time.sleep'):
            self.p.update()
        self.assertEqual(3, len(calls))
        self.assertEqual(0, self.p._nbConsecutiveConnFailure)
        ftp.close.assert_called()


class Test_lines_logged_while_disconnected(Test_reconnect):

    def test_they_are_parsed(self):
        # GIVEN B3 reading the local log of a remote log whose connection gets lost
        open(self.p.lgame_log, 'wb').close()
        self.console.input = open(self.p.lgame_log, 'rb')
        self.addCleanup(self.console.input.close)
        self.console._paused = False
        self.addCleanup(setattr, self.console, '_paused', False)
        remote = {'log': b'old\n'}
        steps = [b'one\n', None, b'during\n', b'after\n']
        parsed = []

        def size(_):
            return len(remote['log'])

        def retrbinary(_, callback, rest=None):
            callback(remote['log'][rest:])

        def main_loop(_):
            # what Parser.run() does between two passes of the tail thread
            if not self.console._paused:
                parsed.extend(self.console.read())
            if not steps:
                self.console.working = False
                return
            step = steps.pop(0)
            if step is None:
                ftp.size.side_effect = EOFError()
            else:
                remote['log'] += step
                ftp.size.side_effect = size

        ftp = Mock()
        ftp.size.side_effect = size
        ftp.retrbinary.side_effect = retrbinary
        self.p.ftpconnect = lambda: ftp
        # WHEN
        with patch('b3.plugins.ftpytail.time.sleep', side_effect=main_loop):
            self.p.update()
        # THEN
        self.assertEqual(['one', 'during', 'after'], [x.strip() for x in parsed if x.strip()][1:])


class Test_windows_cache_fix(Test_reconnect):

    def load(self, plugin_conf, server_conf=''):
        conf = None
        if plugin_conf is not None:
            conf = CfgConfigParser()
            conf.loadFromString('[settings]\n' + plugin_conf)
        self.console.config.loadFromString('[server]\n' + server_conf)
        self.p.config = conf
        self.p.onLoadConfig()
        return self.p._use_windows_cache_fix, self.p._cache_refresh_delay

    def test_plugin_config(self):
        self.assertEqual((True, 3), self.load('use_windows_cache_fix: True\ncache_refresh_delay: 3\n'))

    def test_main_config(self):
        server = 'use_windows_cache_fix: yes\ncache_refresh_delay: 4\n'
        self.assertEqual((True, 4), self.load(None, server))
        self.assertEqual((True, 4), self.load('timeout: 30\n', server))

    def test_plugin_config_wins(self):
        self.assertEqual((False, 4), self.load('use_windows_cache_fix: no\n',
                                               'use_windows_cache_fix: yes\ncache_refresh_delay: 4\n'))

    def test_default(self):
        self.assertEqual((False, 1), self.load(''))
        self.assertEqual((True, 1), self.load('use_windows_cache_fix: yes\ncache_refresh_delay: -1\n'))

    def test_rotation_with_a_server_refusing_the_offset(self):
        # GIVEN a server answering 554 to a restart offset beyond the end of the (rotated) file
        self.p._use_windows_cache_fix = True
        self.p._remoteFileOffset = 100
        remote = b'new\n'

        def retrbinary(_, callback, blocksize=8192, rest=None):
            if rest > len(remote):
                raise ftplib.error_perm('554 Invalid REST parameter')
            callback(remote[rest:])
            self.console.working = False

        ftp = Mock()
        ftp.size.return_value = len(remote)
        ftp.retrbinary.side_effect = retrbinary
        connections = []

        def ftpconnect():
            connections.append(1)
            if len(connections) > 3:
                self.console.working = False
            return ftp

        self.p.ftpconnect = ftpconnect
        with patch('b3.plugins.ftpytail.time.sleep'):
            self.p.update()
        self.assertEqual(1, len(connections))
        with open(self.p.lgame_log, 'rb') as f:
            self.assertTrue(f.read().endswith(remote))
