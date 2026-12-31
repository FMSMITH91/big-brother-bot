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

import os
import shutil
import tempfile
import threading

from unittest.mock import Mock, patch
from b3.config import CfgConfigParser
from b3.plugins.poweradmincod7 import Poweradmincod7Plugin
from tests import B3TestCase


class Test_paload(B3TestCase):

    def setUp(self):
        B3TestCase.setUp(self)
        folder = tempfile.mkdtemp(prefix='b3_poweradmincod7')
        self.addCleanup(shutil.rmtree, folder, True)
        with open(os.path.join(folder, 'server.cfg'), 'w') as f:
            f.write('// comment\n\nset a "1"\nset b "2"\n')
        self.p = Poweradmincod7Plugin(self.console, CfgConfigParser())
        self.p.console = Mock(working=True)
        patcher = patch('b3.plugins.poweradmincod7.b3.getConfPath', return_value=folder)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_does_not_block_the_event_thread(self):
        released, finished = threading.Event(), threading.Event()
        client = Mock()

        def message(text):
            if 'successfully loaded' in text:
                finished.set()

        client.message.side_effect = message
        with patch('b3.plugins.poweradmincod7.time.sleep', side_effect=lambda s: released.wait(5)):
            self.p.cmd_paload('server.cfg', client)
            self.assertFalse(finished.is_set())
            released.set()
            self.assertTrue(finished.wait(5))
        self.assertEqual(['set a "1"', 'set b "2"'], [c[0][0] for c in self.p.console.write.call_args_list])
