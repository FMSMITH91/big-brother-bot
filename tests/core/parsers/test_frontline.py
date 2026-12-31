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

from unittest.mock import Mock, patch
from b3.config import XmlConfigParser
from b3.fake import FakeConsole
from b3.parsers.frontline import FrontlineParser

HEADERS = 'ID\tName\tPing\tTeam\tSquad\tScore\tKills\tDeaths\tTK\tCP\tTime\tIdle\tLoadout\tRole\tRoleLvl\tVehicle\tHash\tProfileID'


def player_list(*players):
    lines = ['PlayerList: Map=CQ-Gnaw Time=739 Players=%s/32 Tickets=500,480 Round=2/3' % len(players), HEADERS]
    for cid, name, profile_id in players:
        lines.append('\t'.join([cid, name, '57', '0', '0', '0', '4', '0', '0', '0', '10', '0', 'x', 'y', '1', '', 'hash',
                                profile_id]))
    return '\n'.join(lines)


class FrontlineTestCase(unittest.TestCase):

    def setUp(self):
        bases = FrontlineParser.__bases__
        FrontlineParser.__bases__ = (FakeConsole,)
        self.addCleanup(setattr, FrontlineParser, '__bases__', bases)
        conf = XmlConfigParser()
        conf.loadFromString('<configuration></configuration>')
        self.parser = FrontlineParser(conf)
        self.parser.output = Mock()
        self.events = []
        patcher = patch.object(self.parser, 'queueEvent', side_effect=self.events.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def players(self):
        return [(c.cid, c.name, c.guid, c.authed) for c in self.parser.clients.getList()]


class Test_player_list(FrontlineTestCase):

    def test_game_info(self):
        self.parser.routePacket(player_list(('3', 'Boss', '1561500')))
        game = self.parser.game
        self.assertEqual(('CQ-Gnaw', 32, 2, 3, 739, [500, 480]), (game.mapName, game.sv_maxclients, game.rounds,
                                                                game.g_maxrounds, game.remaining_time, game.tickets))
        self.assertEqual([('3', 'Boss', '1561500', True)], self.players())
        self.assertEqual({'3': 57}, self.parser.getPlayerPings())

    def test_id_reused_by_somebody_else(self):
        self.parser.routePacket(player_list(('3', 'Boss', '1561500')))
        self.parser.routePacket(player_list(('3', 'Joe', '9999999')))
        self.assertEqual([('3', 'Joe', '9999999', True)], self.players())

    def test_id_reused_by_a_player_not_identified_yet(self):
        self.parser.routePacket(player_list(('3', 'Boss', '1561500')))
        self.parser.routePacket(player_list(('3', 'Joe', '0')))
        self.assertEqual([], self.players())

    def test_profile_id_known_later(self):
        self.parser.routePacket(player_list(('4', 'Joe', '0')))
        self.assertEqual([], self.players())
        self.parser.routePacket(player_list(('4', 'Joe', '1234567')))
        self.assertEqual([('4', 'Joe', '1234567', True)], self.players())

    def test_same_player_under_a_new_id(self):
        self.parser.routePacket(player_list(('3', 'Boss', '1561500')))
        self.parser.routePacket(player_list(('5', 'Boss', '1561500')))
        self.assertEqual([('5', 'Boss', '1561500', True)], self.players())

    def test_ping_missing(self):
        self.parser.routePacket(player_list(('3', 'Boss', '1561500')))
        for data in ({'Ping': ''}, {'Ping': None}):
            self.parser.clients.getByCID('3').data = data
            self.assertEqual({}, self.parser.getPlayerPings())


class Test_chat(FrontlineTestCase):

    def speakers(self, name):
        del self.events[:]
        self.parser.routePacket('CHAT: PlayerName="%s" Channel="Say" Message="hi"' % name)
        return [e.client.guid for e in self.events if e.type == self.parser.getEventID('EVT_CLIENT_SAY')]

    def test_exact_name(self):
        self.parser.routePacket(player_list(('3', 'Boss', '1561500'), ('4', 'boss', '9999999')))
        self.assertEqual(['1561500'], self.speakers('Boss'))
        self.assertEqual(['9999999'], self.speakers('boss'))
        self.assertEqual([], self.speakers('BOSS'))

    def test_same_name_twice(self):
        self.parser.routePacket(player_list(('3', 'Boss', '1561500'), ('4', 'Boss', '9999999')))
        self.assertEqual([], self.speakers('Boss'))


class Test_punkbuster(FrontlineTestCase):

    def test_guid_and_ip_are_saved(self):
        self.parser.routePacket(player_list(('3', 'Boss', '1561500')))
        self.parser.routePacket('PunkBuster Server: Player GUID Computed 0123456789abcdef0123456789abcdef(-) (slot #3) '
                                '1.2.3.4:5000 Boss')
        client = self.parser.clients.getByCID('3')
        self.assertEqual(('0123456789abcdef0123456789abcdef', '1.2.3.4'), (client.pbid, client.ip))
