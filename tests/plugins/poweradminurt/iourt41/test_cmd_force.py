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

from unittest.mock import Mock, call
from b3 import TEAM_BLUE, TEAM_RED, TEAM_SPEC
from b3.config import CfgConfigParser
from b3.plugins.poweradminurt import PoweradminurtPlugin
from tests.plugins.poweradminurt.iourt41 import Iourt41TestCase


class Test_cmd_force(Iourt41TestCase):

    def setUp(self):
        super(Test_cmd_force, self).setUp()
        self.conf = CfgConfigParser()
        self.conf.loadFromString("""
[commands]
paforce-force: 20
        """)
        self.p = PoweradminurtPlugin(self.console, self.conf)
        self.init_default_cvar()
        self.p.onLoadConfig()
        self.p.onStartup()
        self.console.say = Mock()
        self.console.write = Mock()
        self.joe.connects("1")
        self.superadmin.connects("2")

    def test_no_team(self):
        self.superadmin.says("!force joe")
        self.assertListEqual(["Missing data, try !help paforce"], self.superadmin.message_history)

    def test_locked_player_is_put_back(self):
        for team, sent, other in (('spec', 's', TEAM_RED), ('red', 'red', TEAM_BLUE), ('blue', 'blue', TEAM_SPEC)):
            self.superadmin.says("!force joe %s lock" % team)
            self.console.write.reset_mock()
            # WHEN
            self.joe.team = other
            # THEN
            self.assertIn(call('forceteam 1 %s' % sent), self.console.write.mock_calls)

    def test_locked_player_may_be_in_his_team(self):
        self.superadmin.says("!force joe spec lock")
        self.console.write.reset_mock()
        self.joe.team = TEAM_SPEC
        self.assertNotIn(call('forceteam 1 s'), self.console.write.mock_calls)


class Test_random_teams(Iourt41TestCase):

    def test_most_players_locked_to_blue(self):
        p = PoweradminurtPlugin(self.console, CfgConfigParser())
        locked = [Mock(team=TEAM_BLUE, isvar=lambda *_: True) for _ in range(5)]
        free = [Mock(team=TEAM_RED, isvar=lambda *_: False) for _ in range(3)]
        blue, red = p._getRandomTeams(locked + free, checkforced=True)
        self.assertEqual((5, 3), (len(blue), len(red)))
