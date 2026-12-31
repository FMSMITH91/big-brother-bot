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

import unittest

from unittest.mock import Mock
from b3.cvar import Cvar
from b3.plugins.poweradminurt.iourt43 import Poweradminurt43Plugin


class Test_gear(unittest.TestCase):

    def gear(self, command):
        p = Poweradminurt43Plugin.__new__(Poweradminurt43Plugin)
        p.console = Mock()
        p.console.getCvar.return_value = Cvar('g_gear', value='')
        p.cmd_pagear(command, Mock(), Mock())
        (name, value), _ = p.console.setCvar.call_args
        self.assertEqual('g_gear', name)
        return value

    def test_none_forbids_every_item(self):
        self.assertEqual(''.join(sorted(Poweradminurt43Plugin._weapons.values())), self.gear('none'))

    def test_preset_then_exceptions(self):
        self.assertEqual(set(Poweradminurt43Plugin._weapons.values()) - {'j', 'G'}, set(self.gear('none +ben +de')))
