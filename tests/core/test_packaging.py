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

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


set_version = load('scripts/set_version.py', 'set_version')
check_dist = load('scripts/check_dist.py', 'check_dist')
build_installer = load('installer/windows/build_installer.py', 'build_installer')


class Test_set_version(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        os.mkdir(os.path.join(self.root, 'b3'))
        shutil.copy(os.path.join(ROOT, 'setup.py'), self.root)
        shutil.copy(os.path.join(ROOT, 'b3', '__init__.py'), os.path.join(self.root, 'b3'))

    def read(self, name):
        with open(os.path.join(self.root, name)) as f:
            return f.read()

    def test_sets_both_files_from_a_tag(self):
        self.assertEqual('2.0.0b1', set_version.set_version('v2.0.0b1', self.root))
        self.assertIn("\nb3_version = '2.0.0b1'\n", self.read('setup.py'))
        self.assertIn("\n__version__ = '2.0.0b1'\n", self.read(os.path.join('b3', '__init__.py')))
        # the setup script's own version is left alone
        self.assertIn("\n__version__ = '4.0'\n", self.read('setup.py'))

    def test_versions_the_update_check_understands(self):
        from b3.update import B3version
        for version in ('2.0.0', '2.0', '2.0.0a1', '2.0.0b2', '1.12dev7'):
            self.assertEqual(version, set_version.set_version(version, self.root))
            B3version(version)  # raises ValueError if the update check could not parse it

    def test_rejects_other_version_numbers(self):
        for version in ('2.0.0rc1', '2', 'latest', '2.0.0-beta', "2.0'; rm"):
            self.assertRaises(ValueError, set_version.set_version, version, self.root)


class Test_check_dist(unittest.TestCase):

    def test_reports_missing_and_compiled_files(self):
        path = os.path.join(tempfile.mkdtemp(), 'b3.whl')
        self.addCleanup(shutil.rmtree, os.path.dirname(path))
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('b3/__init__.py', '')
            z.writestr('b3/__pycache__/x.cpython-314.pyc', '')
        tracked = ['b3/__init__.py', 'b3/plugins/geolocation/lib/geoip/db/GeoIP.dat', 'b3/docs/user_documentation/x.rst']
        self.assertEqual(['b3/plugins/geolocation/lib/geoip/db/GeoIP.dat'], check_dist.missing_files(path, tracked))
        self.assertEqual(['b3/__pycache__/x.cpython-314.pyc'], check_dist.compiled_files(path))


class Test_windows_installer(unittest.TestCase):

    def test_embedded_python_loads_site_packages(self):
        # the ._pth file shipped with the embeddable Python (3.14) leaves "import site" commented out
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        with open(os.path.join(folder, 'python314._pth'), 'w', newline='\r\n') as f:
            f.write('python314.zip\n.\n\n# Uncomment to run site.main() automatically\n#import site\n')
        build_installer.enable_site_packages(folder)
        with open(os.path.join(folder, 'python314._pth')) as f:
            lines = f.read().splitlines()
        self.assertEqual(['python314.zip', '.', 'Lib\\site-packages', '', '# Uncomment to run site.main() automatically',
                          'import site'], lines)

    def test_embed_version_matches_the_ci_python(self):
        with open(os.path.join(ROOT, '.github', 'workflows', 'release.yml')) as f:
            workflow = f.read()
        minor = '.'.join(build_installer.EMBED_VERSION.split('.')[:2])
        self.assertIn('python-version: "%s"' % minor, workflow.split('windows-installer:')[1])

    def test_bundled_libraries_are_pinned(self):
        def names(text):
            return {re.split(r'[^a-z0-9-]', line.strip().lower())[0] for line in text.splitlines()
                    if re.match(r'[a-z0-9]', line.strip().lower())}

        with open(os.path.join(ROOT, 'installer', 'windows', 'requirements.in')) as f:
            wanted = names(f.read())
        with open(os.path.join(ROOT, 'requirements.txt')) as f:
            self.assertEqual(set(), names(f.read()) - wanted)
        self.assertLessEqual({'psycopg2-binary', 'paramiko'}, wanted)
        with open(build_installer.REQUIREMENTS) as f:
            pinned = re.findall(r'^([a-z0-9-]+)==\S+ \\\n    --hash=sha256:', f.read(), re.MULTILINE)
        self.assertEqual(set(), wanted - set(pinned))

    def test_actions_are_pinned(self):
        folder = os.path.join(ROOT, '.github', 'workflows')
        for name in os.listdir(folder):
            with open(os.path.join(folder, name)) as f:
                for action in re.findall(r'uses: *(.*)', f.read()):
                    self.assertRegex(action, r'^[\w./-]+@[0-9a-f]{40}  # v\d+\.\d+\.\d+$', name)

    def write_wheel(self, folder, name, init):
        with zipfile.ZipFile(os.path.join(folder, name), 'w') as z:
            z.writestr('b3/__init__.py', init)

    def test_wheel_and_version_found_in_dist(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        open(os.path.join(folder, 'b3-2.0.0b1.tar.gz'), 'w').close()
        self.write_wheel(folder, 'b3-2.0.0b1-py3-none-any.whl', "import os\n__version__ = '2.0.0b1'\n")
        self.assertEqual((os.path.join(folder, 'b3-2.0.0b1-py3-none-any.whl'), '2.0.0b1'),
                         build_installer.find_wheel(folder))

    def test_refuses_missing_or_ambiguous_wheel_and_odd_versions(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        self.assertRaises(SystemExit, build_installer.find_wheel, folder)
        self.write_wheel(folder, 'b3-2.0.0-py3-none-any.whl', "__version__ = '2.0.0 /DFOO=1'\n")
        self.assertRaises(SystemExit, build_installer.find_wheel, folder)
        self.write_wheel(folder, 'b3-2.0.1-py3-none-any.whl', "__version__ = '2.0.1'\n")
        self.assertRaises(SystemExit, build_installer.find_wheel, folder)

    def test_inno_setup_script_uses_the_staged_files(self):
        with open(os.path.join(ROOT, 'installer', 'innosetup', 'b3.iss')) as f:
            iss = f.read()
        self.assertIn('OutputBaseFilename=b3-{#B3_VERSION}-win64-setup', iss)
        for name in ('python\\*', 'b3.cmd', 'run-b3.cmd', 'readme.txt', 'license.txt', 'conf\\*', 'extplugins\\*'):
            self.assertIn('{#B3_STAGE_DIR}\\' + name, iss)
        # shortcuts keep the window open when B3 stops (it used to vanish on a configuration error)
        self.assertNotIn('Filename: "{app}\\b3.cmd"', iss)
        self.assertIn('Filename: "{app}\\run-b3.cmd"', iss)

    def test_console_launcher_waits(self):
        self.assertIn('call "%~dp0b3.cmd" %*', build_installer.CONSOLE_LAUNCHER)
        self.assertIn('pause', build_installer.CONSOLE_LAUNCHER)
        self.assertNotIn('pause', build_installer.LAUNCHER)


@unittest.skipUnless(sys.platform.startswith('linux') and all(shutil.which(c) for c in ('bash', 'ps', 'pgrep')),
                     'needs bash, ps and pgrep')
class Test_b3_sh(unittest.TestCase):

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        for folder in ('b3/conf', 'scripts', 'bin', '.b3'):
            os.makedirs(os.path.join(self.root, folder))
        shutil.copy(os.path.join(ROOT, 'scripts', 'b3.sh'), os.path.join(self.root, 'scripts'))
        self.write('b3/conf/b3_tdm.ini', '[b3]\n')
        # like the real one: with --restart, a parent process runs the bot in a child process and forwards SIGTERM to it.
        # SIGHUP does not end it, SIGTERM does after a while
        self.write('b3_run.py', """
import os, signal, subprocess, sys, time
signal.signal(signal.SIGHUP, lambda *args: None)
if "--restart" in sys.argv:
    child = subprocess.Popen([sys.executable, __file__] + [a for a in sys.argv[1:] if a != "--restart"])
    signal.signal(signal.SIGTERM, lambda *args: child.terminate())
    sys.exit(child.wait())
def term(*args):
    if not os.environ.get("HANG"):
        time.sleep(1.5)
        open(os.environ["HOME"] + "/clean", "a").write("x")
        os._exit(0)
signal.signal(signal.SIGTERM, term)
open(os.environ["HOME"] + "/pids", "a").write("%d " % os.getpid())
end = time.time() + 40
while time.time() < end:
    time.sleep(1)
""")
        # screen -DmS <name> <command> runs the command in a child process, screen -S <pid>.<name> -X quit hangs up
        self.write('bin/screen', '#!/bin/bash\n'
                                 'if [ "$1" = -DmS ]; then\n'
                                 '    shift 2; "$@" & child=$!\n'
                                 "    trap 'kill -HUP $child; exit' TERM; wait\n"
                                 'else kill "${2%%.*}"; fi\n')
        self.write('bin/sleep', '#!/bin/bash\nexec "%s" 1\n' % shutil.which('sleep'))
        self.write('bin/bc', '#!/bin/bash\ncat\n')

    def write(self, name, content):
        path = os.path.join(self.root, name)
        with open(path, 'w') as f:
            f.write(content)
        os.chmod(path, 0o700)

    def b3_sh(self, command, prefix=(), answer='', **variables):
        env = dict(os.environ, HOME=self.root, B3_PYTHON=sys.executable, B3_DEV='1' if os.getuid() == 0 else '0',
                   PATH=os.path.join(self.root, 'bin') + os.pathsep + os.environ['PATH'])
        env.update(variables)
        # not a pipe: the started B3 keeps it open (and may still write to it, hence a new file every time)
        with tempfile.TemporaryFile('w+', dir=self.root) as output:
            subprocess.run(list(prefix) + ['bash', os.path.join(self.root, 'scripts', 'b3.sh'), command, 'tdm'],
                            env=env, input=answer, text=True, stdout=output, stderr=output, timeout=30)
            output.seek(0)
            return re.sub('\033\\[[0-9]+m', '', output.read())

    def test_start_status_stop(self):
        for restart in ('1', '0'):
            self.addCleanup(self.b3_sh, 'stop', B3_AUTORESTART=restart)
            self.assertIn('B3[tdm] started', self.b3_sh('start', B3_AUTORESTART=restart))
            self.assertIn('B3[tdm] ALIVE', self.b3_sh('status', B3_AUTORESTART=restart))
            self.assertIn('already running', self.b3_sh('start', B3_AUTORESTART=restart))
            self.assertIn('B3[tdm] stopped', self.b3_sh('stop', B3_AUTORESTART=restart))
            self.assertIn('B3[tdm] OFFLINE', self.b3_sh('status', B3_AUTORESTART=restart))

    def running(self):
        with open(os.path.join(self.root, 'pids')) as f:
            pids = f.read().split()
        self.assertTrue(pids)
        alive = [pid for pid in pids if os.path.exists('/proc/%s' % pid)]
        for pid in alive:
            self.addCleanup(subprocess.call, ['kill', '-KILL', pid], stderr=subprocess.DEVNULL)
        return alive

    def test_stop_ends_b3_properly(self):
        for n, restart in enumerate(('1', '0'), 1):
            self.b3_sh('start', B3_AUTORESTART=restart)
            self.assertEqual(1, len(self.running()))
            self.assertIn('B3[tdm] stopped', self.b3_sh('stop', B3_AUTORESTART=restart))
            self.assertEqual([], self.running())
            with open(os.path.join(self.root, 'clean')) as f:
                self.assertEqual('x' * n, f.read())

    def test_clean_restarts_what_was_running(self):
        self.addCleanup(self.b3_sh, 'stop', B3_AUTORESTART='0')
        self.b3_sh('start', B3_AUTORESTART='0')
        before = self.running()
        output = self.b3_sh('clean', answer='y\n', B3_AUTORESTART='0')
        self.assertIn('B3[tdm] stopped', output)
        self.assertIn('B3[tdm] started', output)
        after = self.running()
        self.assertEqual(1, len(after))
        self.assertNotEqual(before, after)

    def test_stop_kills_a_b3_which_hangs(self):
        for restart in ('1', '0'):
            self.b3_sh('start', B3_AUTORESTART=restart, HANG='1')
            self.assertEqual(1, len(self.running()))
            output = self.b3_sh('stop', B3_AUTORESTART=restart, B3_STOP_TIMEOUT='2')
            self.assertIn('did not shut down within 2 seconds', output)
            self.assertIn('B3[tdm] stopped', output)
            self.assertEqual([], self.running())

    def test_old_python_is_refused(self):
        self.write('bin/python2', '#!/bin/bash\n[ "$1" = -V ] && echo Python 2.7.18; exit 1\n')
        self.assertIn("can't run under Python 2.7.18", self.b3_sh('status', B3_PYTHON='python2'))

    def test_root_is_refused(self):
        as_root = [] if os.getuid() == 0 else ['unshare', '-r']
        if as_root and subprocess.call(as_root + ['true'], stderr=subprocess.DEVNULL):
            self.skipTest('no user namespaces')
        self.assertIn('do not execute B3 as super user', self.b3_sh('status', prefix=as_root, B3_DEV='0'))
        self.assertIn('B3[tdm] OFFLINE', self.b3_sh('status', prefix=as_root, B3_DEV='1'))


if __name__ == '__main__':
    unittest.main()
