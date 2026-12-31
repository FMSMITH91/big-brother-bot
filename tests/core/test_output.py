# -*- coding: utf-8 -*-
"""
b3.log cannot be written (disk full): B3 must keep running. Logging reports such errors on sys.stderr, which B3 redirects
to this very log.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SCRIPT = """
import logging, resource, signal, sys
import b3.output
b3.output.getInstance(sys.argv[1], 8, 10 ** 7)
log = logging.getLogger('output')
sys.stderr = b3.output.STDErrLogger(log)
if sys.argv[2] == 'plain handler':
    log.handlers = [logging.StreamHandler(open('/dev/full', 'w'))]
limit = resource.getrlimit(resource.RLIMIT_FSIZE)
resource.setrlimit(resource.RLIMIT_FSIZE, (2000, limit[1]))  # as a full disk: writes fail with OSError
for i in range(200):
    log.bot('line %s of the game log', i)
resource.setrlimit(resource.RLIMIT_FSIZE, limit)
log.bot('there is room again')
print('STILL RUNNING')
"""


@unittest.skipUnless(os.path.exists('/dev/full'), 'needs /dev/full')
class Test_full_disk(unittest.TestCase):

    def run_script(self, handler):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        self.log = os.path.join(folder, 'b3.log')
        return subprocess.run([sys.executable, '-W', 'ignore', '-c', SCRIPT, self.log, handler], cwd=ROOT,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)

    def test_b3_log(self):
        result = self.run_script('b3.log')
        self.assertIn('STILL RUNNING', result.stdout, result.stderr[-500:])
        self.assertEqual(1, result.stderr.count('B3 cannot write to its log file'), result.stderr[-500:])
        with open(self.log) as f:
            self.assertIn('there is room again', f.read())

    def test_another_handler(self):
        self.assertIn('STILL RUNNING', self.run_script('plain handler').stdout)


if __name__ == '__main__':
    unittest.main()
