# -*- coding: utf-8 -*-
"""
SECURITY: a game server which restarts or crashes logs no ClientDisconnect, and the next player on a slot was given the
identity (and the level) of the client B3 still had there. Quake 3, ET and ET: Legacy do not log the guid, so B3 asks
the server (dumpuser). A normal map change logs ClientConnect for everybody too and must keep the clients.
"""
from unittest.mock import patch

from tests.core.parsers.q3_engine_helpers import dumpuser_reply, fake_rcon
from tests.core.parsers.test_q3a_chat_identity import Q3FamilyTestCase

BOSS = 'B' * 32
EVIL = 'E' * 32
HEADER = ('map: x\nnum score ping name            lastmsg address               qport rate\n'
          '--- ----- ---- --------------- ------- --------------------- ----- -----\n')


class Server(object):
    """
    The players of a game server, as rcon status and dumpuser show them.
    """
    def __init__(self):
        self.players = {}
        self.down = False
        self.ioq3 = False  # dumpuser takes a slot number too
        self.sent = []

    def __call__(self, cmd, *args, **kwargs):
        if self.down:
            self.sent.append(cmd)
            return ''
        if self.ioq3 and cmd.startswith('dumpuser ') and cmd.split(' ')[1] in self.players:
            return dumpuser_reply(self.players[cmd.split(' ')[1]])
        rows = ''.join('%3s     0   48 %s^7            0 %s       1773 25000\n' % (cid, p['name'], p['ip'])
                       for cid, p in sorted(self.players.items(), key=lambda i: int(i[0])))
        return fake_rcon(HEADER + rows, list(self.players.values()), sent=self.sent)(cmd)

    def add(self, cid, name, guid, ip):
        self.players[cid] = {'ip': ip, 'name': name, 'cl_guid': guid}


class Test_slot_identity(Q3FamilyTestCase):

    def setUp(self):
        self.server = Server()

    def connect(self, parser, name, cid):
        """
        The lines the game logs when a player connects, and again for every player after a map change.
        """
        p = self.server.players[cid]
        line = 'ClientConnect: ' + cid
        if name == 'sof2':
            line = 'ClientConnect: %s - %s [%s]' % (cid, p['ip'], p['cl_guid'])
        elif name == 'wop':
            line = 'ClientConnect: %s %s %s' % (cid, p['cl_guid'], p['ip'])
        parser.parseLine('0:01 ' + line)
        parser.parseLine('0:01 ClientUserinfoChanged: %s n\\%s\\t\\1' % (cid, p['name']) +
                         {'oa081': '\\id\\', 'smg11': '\\guid\\'}[name] + p['cl_guid'] if name in ('oa081', 'smg11') else
                         '0:01 ClientUserinfoChanged: %s n\\%s\\t\\1' % (cid, p['name']))
        if name == 'etpro':
            parser.parseLine('0:01 Userinfo: \\name\\%s\\ip\\%s\\cl_guid\\%s' % (p['name'], p['ip'], p['cl_guid']))

    def boss(self, name):
        self.server = Server()
        self.server.ioq3 = name in ('oa081', 'smg11')
        parser = self.make(name, self.server)
        self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
        self.connect(parser, name, '0')
        boss = parser.clients.getByCID('0')
        self.assertTrue(boss.authed, name)
        boss.groupBits = 128
        boss.save()
        return parser, boss

    def test_new_player_after_a_server_restart(self):
        for name in ('q3', 'oa081', 'et', 'etpro', 'smg11', 'sof2', 'wop'):
            for new_name in ('Evil', 'Boss'):
                parser, boss = self.boss(name)
                self.server.players = {}
                self.server.add('0', new_name, EVIL, '192.0.2.66:27960')
                self.connect(parser, name, '0')
                client = parser.clients.getByCID('0')
                self.assertIsNot(boss, client, name)
                self.assertIn(EVIL, client.guid.upper(), name)
                self.assertEqual(0, client.maxLevel, name)
                self.assertEqual('192.0.2.66', client.ip, name)

    def test_map_change_keeps_the_client(self):
        for name in ('q3', 'oa081', 'et', 'etpro', 'smg11', 'sof2', 'wop'):
            parser, boss = self.boss(name)
            for _ in range(2):
                self.connect(parser, name, '0')
                self.assertIs(boss, parser.clients.getByCID('0'), name)
            self.assertEqual([('0', '!help')], self.said(parser, '0:10 say: Boss: !help'), name)

    def test_same_connection_needs_no_dumpuser(self):
        for name in ('q3', 'et'):
            parser, boss = self.boss(name)
            del self.server.sent[:]
            self.connect(parser, name, '0')
            self.assertEqual(['status'], self.server.sent, name)

    def test_no_answer_from_the_server(self):
        # nobody is dropped, but nobody gets the old client's level either until the server answers
        for name in ('q3', 'et'):
            parser, boss = self.boss(name)
            self.server.players = {}
            self.server.add('0', 'Evil', EVIL, '192.0.2.66:27960')
            self.server.down = True
            self.connect(parser, name, '0')
            self.assertIs(boss, parser.clients.getByCID('0'), name)
            self.assertEqual('Boss', boss.name)
            for speaker in ('Boss', 'Evil'):
                self.assertEqual([], self.said(parser, '0:10 say: %s: !kick Joe' % speaker), name)
            self.server.down = False
            parser._slotChecks['0']['next'] = parser._rconSilentUntil = 0  # some seconds later
            self.assertEqual([('0', '!help')], self.said(parser, '0:10 say: Evil: !help'), name)
            self.assertIn(EVIL, parser.clients.getByCID('0').guid, name)

    def test_returning_player_on_another_slot(self):
        # his own old client must not make his name ambiguous
        for name in ('q3', 'et', 'sof2'):
            parser, boss = self.boss(name)
            self.server.players = {}
            self.server.add('3', 'Boss', BOSS, '192.0.2.1:27960')
            self.connect(parser, name, '3')
            self.assertEqual([], self.said(parser, '0:10 say: Boss: !help'), name)  # it was ambiguous when he said it
            for _ in range(2):  # two status answers without slot 0
                self.assertIsNotNone(parser.clients.getByCID('0'), name)
                parser._nextIdentify = parser._nextGhostCheck = 0
                parser.parseLine('0:20 Item: 3 x')
            self.assertEqual([('3', '!help')], self.said(parser, '0:30 say: Boss: !help'), name)
            self.assertIsNone(parser.clients.getByCID('0'), name)


class Test_players_connected_before_b3(Q3FamilyTestCase):

    def start(self, name):
        self.server = Server()
        self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
        self.server.add('1', 'Boss', EVIL, '192.0.2.66:27960')
        self.server.add('2', 'Big Joe', 'A' * 32, '192.0.2.2:27960')
        parser = self.make(name, self.server)
        parser.PunkBuster = None
        with patch('b3.parsers.punkbuster.PunkBuster', return_value=None):
            parser.startup()
        parser.PunkBuster = None
        parser.joinConnectedPlayers()
        return parser

    def test_startup(self):
        for name in ('q3', 'et', 'etpro', 'sof2'):
            parser = self.start(name)
            self.assertIn('A' * 32, parser.clients.getByCID('2').guid.upper(), name)
            # two players named Boss: the server cannot tell them apart by name, so none of them is identified
            for cid in ('0', '1'):
                self.assertFalse(parser.clients.getByCID(cid).guid, name)
            self.assertEqual([], self.said(parser, '0:10 say: Boss: !help'), name)
            self.assertEqual([('2', '!help')], self.said(parser, '0:10 say: Big Joe: !help'), name)

    def test_userinfo_of_a_player_without_a_connect_line(self):
        for name in ('sof2', 'wop'):
            self.server = Server()
            self.server.add('7', 'Late', EVIL, '192.0.2.7:27960')
            parser = self.make(name, self.server)
            parser.parseLine('0:01 ClientUserinfoChanged: 7 n\\Late\\t\\1')
            self.assertEqual(EVIL, parser.clients.getByCID('7').guid, name)
            parser.parseLine('0:01 ClientUserinfoChanged: 8 n\\Nobody\\t\\1')
            self.assertIsNone(parser.clients.getByCID('8'), name)
