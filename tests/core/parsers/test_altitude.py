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

import json
import time
import unittest

from unittest.mock import Mock, patch
from b3.config import XmlConfigParser
from b3.fake import FakeConsole
from b3.parsers.altitude import AltitudeParser


class Test_OnAltitudeCommandVote(unittest.TestCase):

    def test_vote_command(self):
        # GIVEN
        console = Mock()
        joe = Mock()
        console.clients.getByGUID = Mock(return_value=joe)
        altitude_event = {"port": 27276, "time": 3250286, "arguments": ["kick", "Courgette"],
                          "source": "c0aaf37d-e56d-4431-aa1e-69d5e18be5e6", "command": "vote",
                          "group": "Anonymous", "type": "consoleCommandExecute"}
        # WHEN
        AltitudeParser.OnAltitudeCommandVote(console, altitude_event)
        # THEN
        console.clients.getByGUID.assert_called_once_with("c0aaf37d-e56d-4431-aa1e-69d5e18be5e6")
        console.getEvent.assert_called_once_with("EVT_CLIENT_CALL_VOTE", data=altitude_event, client=joe)


class Test_players(unittest.TestCase):

    def setUp(self):
        bases = AltitudeParser.__bases__
        AltitudeParser.__bases__ = (FakeConsole,)
        self.addCleanup(setattr, AltitudeParser, '__bases__', bases)
        conf = XmlConfigParser()
        conf.loadFromString('<configuration></configuration>')
        self.parser = AltitudeParser(conf)
        self.parser._port = 27276
        with patch.object(self.parser, '_initialize_rcon'):
            self.parser.startup()
        self.join(2, 'Courgette', 'a8654321-123a-414e-c71a-123123123131')

    def line(self, **event):
        event.update(port=27276, time=1)
        self.parser.parseLine(json.dumps(event))

    def join(self, player, name, vapor_id):
        self.line(type='clientAdd', player=player, nickname=name, vaporId=vapor_id, ip='192.168.10.1:27272', level=9,
                  aceRank=0)

    def names(self):
        return sorted(c.name for c in self.parser.clients.getList())

    def test_found_by_slot(self):
        self.assertEqual(['Courgette'], [c.name for c in self.parser.clients.getByMagic('2')])

    def test_world(self):
        self.assertEqual('WORLD', self.parser.clients.getByCID('-1').name)
        with patch.object(self.parser, 'queueEvent') as queue:
            self.line(type='kill', player=-1, victim=2, source='plane', xp=10)
        self.assertEqual(('WORLD', 'Courgette'), (queue.call_args[0][0].client.name, queue.call_args[0][0].target.name))

    def test_pings(self):
        self.line(type='pingSummary', pingByPlayer={'2': 138})
        self.assertEqual({'2': 138}, self.parser.getPlayerPings())

    def test_sync(self):
        self.parser.clients.sync()
        self.assertEqual(['Courgette'], self.names())  # no ping report yet
        self.join(3, 'Gone', 'b8654321-123a-414e-c71a-123123123131')
        time.sleep(.01)
        self.line(type='pingSummary', pingByPlayer={'2': 138})
        time.sleep(.01)
        self.join(4, 'New', 'c8654321-123a-414e-c71a-123123123131')
        self.parser.clients.sync()
        self.assertEqual(['Courgette', 'New'], self.names())
