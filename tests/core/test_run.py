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

import argparse
import io
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

import b3
import b3.run


class Test_first_start(unittest.TestCase):
    """
    Windows pre-release test (2026-11-15): with the untouched sample b3.ini B3 stopped at once; the message must
    say which file to edit (and no longer send users to the defunct config.bigbrotherbot.net).
    """

    def test_sample_config_error_says_which_file_to_edit(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        config = os.path.join(folder, 'b3.ini')
        shutil.copy(b3.getAbsolutePath('@b3/conf/b3.distribution.ini'), config)
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            b3.run.run(argparse.Namespace(config=config))
        self.assertEqual(230, ctx.exception.code)  # b3.exitcodes.CONFIG
        self.assertIn('invalid parser specified in b3::parser (changeme)', out.getvalue())
        self.assertIn('Edit %s to fix this' % config, out.getvalue())

    def test_bad_value_stops_with_the_config_status(self):
        # linuxgsm-panel VPS proof: log_level: x exited 223 with a traceback; it is a configuration error (230)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        config = os.path.join(folder, 'b3.ini')
        with open(config, 'w') as f:
            f.write("""[b3]
parser: et
database: sqlite://:memory:
bot_name: b3
bot_prefix: b3:
time_format: %%H:%%M
log_level: x
logfile: b3.log
[server]
rcon_password: secret
port: 27960
game_log: games.log
public_ip: 127.0.0.1
[plugins]
admin: @b3/conf/plugin_admin.ini
""")
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            b3.run.run(argparse.Namespace(config=config))
        self.assertEqual(230, ctx.exception.code)
        self.assertIn("b3::log_level must be a number (found 'x')", out.getvalue())
        self.assertNotIn('Traceback', out.getvalue())

    def test_config_help_points_to_the_sample(self):
        text = b3.config_help()
        self.assertIn(b3.getAbsolutePath('@b3/conf/b3.distribution.ini'), text)
        self.assertIn(os.path.join(b3.HOMEDIR, 'b3.ini'), text)
        self.assertNotIn('bigbrotherbot.net', text)


class Test_setup_option(unittest.TestCase):

    def test_setup_runs_the_wizard(self):
        # --setup used to only print a link to the defunct web config generator
        import sys
        from unittest.mock import patch
        with patch('b3.setup_wizard.run_wizard', return_value='/x/b3.ini') as wizard, \
                patch.object(sys, 'argv', ['b3_run', '--setup', '-c', '/x/b3.ini']), \
                self.assertRaises(SystemExit) as ctx:
            b3.run.main()
        wizard.assert_called_once_with('/x/b3.ini')
        self.assertEqual(0, ctx.exception.code)

    def test_wizard_offered_only_in_a_terminal(self):
        from unittest.mock import patch, Mock
        with patch('sys.stdin', Mock(isatty=Mock(return_value=False))):
            self.assertFalse(b3.run.offer_setup_wizard('no config'))


if __name__ == '__main__':
    unittest.main()


class Test_find_config(unittest.TestCase):

    def test_the_first_place_wins(self):
        from unittest.mock import patch
        folder = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder)
        os.mkdir('conf')
        for name in ('b3.ini', 'b3.xml', os.path.join('conf', 'b3.ini')):
            open(name, 'w').close()
        with patch('b3.run.HOMEDIR', os.path.join(folder, 'home')), patch('b3.run.sleep'), \
                patch('b3.config.load', side_effect=SystemExit(0)) as load, redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit):
            b3.run.run(argparse.Namespace(config=None))
        load.assert_called_once_with('b3.ini')


class Test_exit_codes(unittest.TestCase):
    """
    linuxgsm-panel request: one exit code per failure kind (b3/exitcodes.py), and the auto-restart loop must stop on
    them instead of restarting B3 forever on a bad config or an unreachable database.
    """

    def test_codes_are_distinct(self):
        import b3.exitcodes as ec
        codes = [ec.OK, ec.CRITICAL, ec.RESTART, ec.SHUTDOWN, ec.UNHANDLED, ec.CONFIG, ec.GAME_LOG, ec.RCON, ec.DATABASE]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual((0, 230, 231, 232, 233), (ec.OK, ec.CONFIG, ec.GAME_LOG, ec.RCON, ec.DATABASE))

    def autorestart(self, *codes):
        """
        Run the auto-restart loop with real child processes exiting with each status in turn.
        """
        from unittest.mock import patch
        commands = [[sys.executable, '-S', '-c', 'raise SystemExit(%d)' % code] for code in codes]
        real = subprocess.Popen
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        with patch('subprocess.Popen', side_effect=lambda command: real(commands.pop(0))) as popen, \
                patch('b3.run.sleep'), redirect_stdout(io.StringIO()) as out:
            b3.run.run_autorestart([])
        return popen.call_count, out.getvalue()

    def test_autorestart_stops_on_final_codes(self):
        import b3.exitcodes as ec
        for code in (ec.CONFIG, ec.GAME_LOG, ec.RCON, ec.DATABASE):
            count, output = self.autorestart(code)
            self.assertEqual(1, count, code)
            self.assertIn(ec.DESCRIPTIONS[code], output)

    def test_autorestart_restarts_on_221(self):
        self.assertEqual(2, self.autorestart(221, 0)[0])

    @unittest.skipIf(sys.platform == 'win32', 'POSIX signals')
    def test_autorestart_forwards_sigterm(self):
        # the TERM signal of "kill" or "docker stop" reaches the auto-restart process only: B3 kept running without it
        child = """
import os, signal, time
def stop(*a):
    # not print(): the signal may arrive while the main code is still inside it
    os.write(1, b'CHILD STOPPED\\n')
    os._exit(221)
signal.signal(signal.SIGTERM, stop)
print('READY', flush=True)
time.sleep(15)
"""
        script = """
import sys, b3.run
b3.run.autorestart_command = lambda args=None: [sys.executable, '-S', '-c', sys.argv[1]]
b3.run.run_autorestart()
"""
        process = subprocess.Popen([sys.executable, '-W', 'ignore', '-c', script, child], stdout=subprocess.PIPE,
                                   universal_newlines=True, cwd=os.path.dirname(os.path.dirname(b3.__file__)))
        self.addCleanup(process.stdout.close)
        self.assertEqual('READY', process.stdout.readline().strip())
        process.terminate()
        self.assertEqual('CHILD STOPPED', process.stdout.readline().strip())
        self.assertEqual(0, process.wait(10))  # and B3 is not started again, whatever its status


class Test_version_commit(unittest.TestCase):

    def test_commit_from_environment(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {'B3_COMMIT': '920D736648E2544714EE58A74E556FBBB3881892'}):
            self.assertEqual('920d736648e2544714ee58a74e556fbbb3881892', b3.getB3commit())
            self.assertTrue(b3.getB3versionString().endswith('v%s (commit 920d7366)' % b3.__version__))

    def test_invalid_commit_is_ignored(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {'B3_COMMIT': 'not-a-commit; rm -rf'}):
            self.assertEqual('', b3.getB3commit())
            self.assertTrue(b3.getB3versionString().endswith('(commit unknown)'))

    def test_no_commit_anywhere_says_unknown(self):
        # the panel's image: only b3/ and b3_run.py are copied, no .git and no b3/COMMIT
        from unittest.mock import patch
        env = {k: v for k, v in os.environ.items() if k != 'B3_COMMIT'}
        with patch.dict(os.environ, env, clear=True), patch('b3.getB3Path', return_value=tempfile.mkdtemp()):
            self.assertEqual('', b3.getB3commit())
            self.assertTrue(b3.getB3versionString().endswith('v%s (commit unknown)' % b3.__version__))
