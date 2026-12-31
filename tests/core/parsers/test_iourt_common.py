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

"""
What the three Urban Terror parsers must have in common.
"""

import importlib
import logging
import unittest

from unittest.mock import Mock
from b3 import TEAM_BLUE, TEAM_RED, TEAM_SPEC, TEAM_UNKNOWN
from b3.config import CfgConfigParser, XmlConfigParser

VERSIONS = ('41', '42', '43')
GUID_JOE = 'A' * 32
GUID_JACK = 'B' * 32

HEADER = 'map: ut4_casa\n' \
         'num score ping name            lastmsg address               qport rate\n' \
         '--- ----- ---- --------------- ------- --------------------- ----- -----\n'


class GameServer(object):
    """
    Answers the rcon commands like a server with the given players: {slot: (name, guid, ip, team)}
    """
    def __init__(self, version, players):
        self.version = version
        self.players = players
        self.sent = []

    def write(self, cmd, *_, **__):
        self.sent.append(cmd)
        if cmd == 'status':
            return HEADER + ''.join('%3s     0   48 %s^7        0 %s:27960  41893  8000\n' % (slot, p[0], p[2])
                                    for slot, p in self.players.items())
        if cmd == 'players':
            line = '%s:%s  TEAM:%s KILLS:0 DEATHS:0 ASSISTS:0 PING:48 AUTH:--- IP:%s:27960\n' \
                if self.version == '43' else '%s: %s %s k:0 d:0 ping:48 %s:27960\n'
            return 'Map: ut4_casa\nPlayers: %s\nScores: R:0 B:0\n' % len(self.players) + \
                ''.join(line % (slot, p[0], p[3], p[2]) for slot, p in self.players.items())
        if cmd.startswith('dumpuser '):
            slot = cmd.split()[1]
            if slot not in self.players:
                return 'Player %s is not on the server\n' % slot
            name, guid, ip, _ = self.players[slot]
            return 'userinfo\n--------\n' + ''.join('%-20s%s\n' % kv for kv in (
                ('ip', ip + ':27960'), ('name', name), ('cl_guid', guid)))
        return ''


class IourtTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from b3.parsers.q3a.abstractParser import AbstractParser
        from b3.fake import FakeConsole
        AbstractParser.__bases__ = (FakeConsole,)
        logging.getLogger('output').setLevel(logging.CRITICAL)

    def setUp(self):
        # the UrT 4.2 and 4.3 parsers patch these for good
        from b3.clients import Clients
        self.originals = {m: getattr(Clients, m) for m in ('newClient', 'getByMagic')}
        for method, original in self.originals.items():
            self.addCleanup(setattr, Clients, method, original)

    def make(self, version, players=None):
        from b3.clients import Clients
        for method, original in self.originals.items():
            setattr(Clients, method, original)
        conf = XmlConfigParser()
        conf.loadFromString('<configuration><settings name="server"><set name="game_log"/></settings></configuration>')
        module = importlib.import_module('b3.parsers.iourt' + version)
        parser = getattr(module, 'Iourt%sParser' % version)(conf)
        parser.PunkBuster = None
        parser.server = GameServer(version, players or {})
        parser.write = parser.server.write
        parser.input = Mock()
        self.addCleanup(setattr, parser, 'working', False)
        self.addCleanup(parser.cron.stop)
        return parser

    def each(self, players=None, versions=VERSIONS):
        for version in versions:
            with self.subTest(version=version):
                yield self.make(version, dict(players) if players else None)


class Test_auth_database_error(IourtTestCase):

    def assertNotAuthenticated(self, parser, broken, whois=None):
        parser.queryClientFrozenSandAccount = Mock(return_value={'login': whois} if whois else {})
        original = getattr(parser.storage, broken)
        setattr(parser.storage, broken, Mock(side_effect=Exception('server has gone away')))
        client = parser.clients.newClient('3', name='Joe', guid=GUID_JOE, ip='1.2.3.4')
        setattr(parser.storage, broken, original)
        self.assertFalse(client.authed)
        self.assertFalse(client.authorizing)
        self.assertEqual(GUID_JOE, client.guid)
        return client

    def test_player_is_not_stored_as_a_new_one_and_can_authenticate_later(self):
        for broken in ('getClient', 'getClientsMatching', 'setClient', 'numPenalties'):
            for whois in (None, 'joe_fsa'):
                if broken == 'getClientsMatching' and not whois:
                    continue  # not queried
                for parser in self.each(versions=('42', '43')):
                    known = self.known(parser, whois)
                    client = self.assertNotAuthenticated(parser, broken, whois)
                    self.assertEqual(1, parser.storage.getCounts()['clients'])
                    # WHEN the database is back
                    self.assertTrue(client.auth())
                    # THEN
                    self.assertEqual((known, 128), (client.id, client.groupBits))

    @staticmethod
    def known(parser, pbid):
        from b3.clients import Client
        client = Client(console=parser, name='Joe', guid=GUID_JOE, pbid=pbid or '', groupBits=128)
        client.save()
        return client.id
