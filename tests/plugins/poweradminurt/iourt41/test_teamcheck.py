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

from unittest.mock import Mock
from b3.config import CfgConfigParser
from b3.plugins.poweradminurt import PoweradminurtPlugin
from tests.plugins.poweradminurt.iourt41 import Iourt41TestCase


class Test_teamcheck(Iourt41TestCase):

    def test_classic_balancer_runs_only_when_the_skill_balancer_moves_nobody(self):
        p = PoweradminurtPlugin(self.console, CfgConfigParser())
        p.teambalance = Mock()
        p._autobalance_gametypes_array = ['tdm', 'ts']
        for mode, interval, expected in ((0, 1, True), (1, 1, True), (2, 1, False), (3, 1, False), (2, 0, True)):
            p._skill_balance_mode, p._skinterval = mode, interval
            # WHEN on a gametype without rounds
            self.console.game.gameType = 'tdm'
            p.teambalance.reset_mock()
            p.teamcheck()
            self.assertEqual(expected, p.teambalance.called, (mode, interval))
            # WHEN on a round based gametype
            self.console.game.gameType = 'ts'
            p._pending_teambalance = False
            p.teamcheck()
            self.assertEqual(expected, p._pending_teambalance, (mode, interval))
