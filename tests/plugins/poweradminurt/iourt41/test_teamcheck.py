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
from b3 import TEAM_BLUE, TEAM_RED
from b3.config import CfgConfigParser
from b3.cvar import Cvar
from b3.fake import FakeClient
from b3.plugins.poweradminurt import PoweradminurtPlugin
from tests.plugins.poweradminurt.iourt41 import Iourt41TestCase

TEAMS = {'red': TEAM_RED, 'blue': TEAM_BLUE}


class Test_teamcheck(Iourt41TestCase):

    def setUp(self):
        super(Test_teamcheck, self).setUp()
        self.p = PoweradminurtPlugin(self.console, CfgConfigParser())
        self.p._autobalance_gametypes_array = ['tdm', 'ts']
        self.p._skinterval = 1
        self.console.upTime = Mock(return_value=3600)
        # 8 players against 2, all of the same skill
        self.players = [FakeClient(self.console, name='p%s' % i, guid='guid%05d' % i) for i in range(10)]
        for i, player in enumerate(self.players):
            player.connects(str(i))
        self.console.write = self.write
        self.console.getCvar = self.getCvar

    def write(self, cmd, *_, **__):
        words = cmd.split()
        if words[0] == 'forceteam':
            self.console.clients.getByCID(words[1]).team = TEAMS[words[2]]
        return ''

    def getCvar(self, name):
        team = TEAMS[name[len('g_'):-len('teamlist')]]
        return Cvar(name, value=''.join(chr(ord('A') + int(c.cid)) for c in self.players if c.team == team))

    def make_teams_uneven(self):
        for i, player in enumerate(self.players):
            player.team = TEAM_RED if i < 8 else TEAM_BLUE
        self.assertEqual((8, 2), self.sizes())

    def sizes(self):
        teams = [c.team for c in self.players]
        return teams.count(TEAM_RED), teams.count(TEAM_BLUE)

    def test_uneven_teams_are_balanced_in_every_skill_balancer_mode(self):
        self.console.game.gameType = 'tdm'
        for mode in range(4):
            self.make_teams_uneven()
            self.p._skill_balance_mode = mode
            # WHEN
            self.p.teamcheck()
            # THEN
            red, blue = self.sizes()
            self.assertLessEqual(abs(red - blue), self.p._teamdiff, 'mode %s' % mode)

    def test_round_based_gametype_is_balanced_at_the_end_of_the_round(self):
        self.console.game.gameType = 'ts'
        for mode in range(4):
            self.make_teams_uneven()
            self.p._skill_balance_mode = mode
            # WHEN
            self.p.teamcheck()
            self.assertEqual((8, 2), self.sizes())
            self.p.onGameRoundEnd(None)
            # THEN
            red, blue = self.sizes()
            self.assertLessEqual(abs(red - blue), self.p._teamdiff, 'mode %s' % mode)
