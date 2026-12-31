# -*- coding: utf-8 -*-
"""
SECURITY: a player may add any key to their userinfo ("setu groupBits 128"). B3 used to copy every key onto its Client
object, so a player could give themselves the superadmin group, take over another player's database record, hide from
the player list or replace Client.kick. Only an allow-list of keys may reach the Client.
"""
import importlib
import logging
import unittest
from unittest.mock import Mock

from b3.config import XmlConfigParser
from tests.core.parsers.q3_engine_helpers import fake_rcon

PARSERS = ('q3', 'et', 'etpro', 'oa081', 'smg', 'smg11', 'sof2', 'wop', 'wop15', 'iourt41', 'iourt42', 'iourt43')
GUID = 'E' * 32
HOSTILE = (r'\groupBits\128\_groupBits\128\id\77\authed\1\hide\1\kick\x\ban\x\tempban\x\maskLevel\100\login\x\password\x'
           r'\connections\9\console\x\bot\1\pbid\stolen')


class UserinfoTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from b3.parsers.q3a.abstractParser import AbstractParser
        from b3.fake import FakeConsole
        AbstractParser.__bases__ = (FakeConsole,)
        logging.getLogger('output').setLevel(logging.CRITICAL)

    def setUp(self):
        # the UrT 4.2 and 4.3 parsers patch these for good: put them back, for the next parser and the next tests
        from b3.clients import Clients
        for method in ('newClient', 'getByMagic'):
            self.addCleanup(setattr, Clients, method, getattr(Clients, method))
        self.originals = {m: getattr(Clients, m) for m in ('newClient', 'getByMagic')}

    def make(self, name):
        from b3.clients import Clients
        for method, original in self.originals.items():
            setattr(Clients, method, original)
        conf = XmlConfigParser()
        conf.loadFromString('<configuration><settings name="server"><set name="game_log"/></settings></configuration>')
        parser = getattr(importlib.import_module('b3.parsers.' + name), name.title() + 'Parser')(conf)
        parser.write = Mock(return_value='')
        parser.PunkBuster = None
        self.addCleanup(setattr, parser, 'working', False)
        self.addCleanup(parser.cron.stop)
        return parser

    def assertHarmless(self, client, msg):
        self.assertEqual(0, client.groupBits, msg)
        self.assertEqual(0, client.maxLevel, msg)
        self.assertNotEqual(77, client.id, msg)
        self.assertFalse(client.hide, msg)
        self.assertEqual(0, client.maskLevel, msg)
        self.assertEqual('', client.login, msg)
        self.assertEqual('', client.password, msg)
        self.assertNotEqual('stolen', client.pbid, msg)
        for method in (client.kick, client.ban, client.tempban):
            self.assertTrue(callable(method), msg)


class Test_every_parser(UserinfoTestCase):

    def test_hostile_keys_never_reach_a_connected_client(self):
        from b3.clients import Client
        for name in PARSERS:
            parser = self.make(name)
            client = Client(console=parser, cid='3', name='Joe')
            info = parser.parseUserInfo('3 ' + r'\name\Joe\ip\1.2.3.4:27960\cl_guid' + '\\' + GUID + HOSTILE)
            parser.updateClientFromUserinfo(client, info)
            self.assertHarmless(client, name)
            self.assertFalse(client.authed, name)
            self.assertEqual('1.2.3.4', client.ip, name)
            self.assertIs(parser, client.console, name)

    def test_only_the_allow_list_is_passed_to_a_new_client(self):
        for name in PARSERS:
            parser = self.make(name)
            info = parser.parseUserInfo('3 ' + r'\name\Joe' + HOSTILE)
            self.assertLessEqual(set(parser.userinfoAttributes(info)), {'name', 'team', 'guid', 'pbid'}, name)

    def test_invented_guid_is_ignored(self):
        # smg and smg11: the game writes the guid itself in ClientUserinfoChanged
        for name in PARSERS:
            if not name.startswith('smg'):
                self.assertNotIn('guid', self.make(name).parseUserInfo(r'3 \name\Joe\guid\stolen'), name)


class Test_joins(UserinfoTestCase):

    def test_et_new_player_is_a_guest(self):
        parser = self.make('et')
        parser.write = Mock(side_effect=fake_rcon(
            'map: oasis\nnum score ping name            lastmsg address               qport rate\n'
            '--- ----- ---- --------------- ------- --------------------- ----- -----\n'
            '  3     0   48 Evil^7                0 192.0.2.15:27960       1773 25000\n',
            [{'ip': '192.0.2.15:27960', 'name': 'Evil', 'cl_guid': GUID, 'groupBits': '128', 'hide': '1', 'id': '77'}]))
        parser.parseLine('0:01 ClientConnect: 3')
        parser.parseLine('0:01 Userinfo: \\name\\Evil\\ip\\192.0.2.15:27960\\cl_guid\\' + GUID + HOSTILE)
        parser.parseLine('0:01 ClientUserinfoChanged: 3 n\\Evil\\t\\1')
        client = parser.clients.getByCID('3')
        self.assertTrue(client.authed)
        self.assertHarmless(client, 'et')
        row = parser.storage.query('SELECT group_bits FROM clients WHERE guid = %s', ('et:' + GUID,)).getRow()
        self.assertEqual(0, row['group_bits'])

    def test_urt_player_cannot_take_over_the_superadmin_record(self):
        for name in ('iourt41', 'iourt42', 'iourt43'):
            parser = self.make(name)
            boss = parser.clients.newClient('1', name='Boss', guid='B' * 32, ip='192.0.2.1')
            boss.groupBits = 128
            boss.save()
            boss_id = boss.id
            boss.disconnect()
            line = '0:01 ClientUserinfo: 5 \\ip\\192.0.2.5:27960\\name\\Evil\\cl_guid\\' + GUID
            for extra in ('', '\\guid\\ab', '\\guid\\' + 'F' * 32 + '\\id\\%s\\authed\\1' % boss_id):
                parser.parseLine(line + extra)
            evil = parser.clients.getByCID('5')
            self.assertIsNotNone(evil, name)
            parser.getPlayerList = Mock(return_value={'5': {'ip': '192.0.2.5', 'pbid': None}})
            parser.authorizeClients()
            evil.save()
            self.assertNotEqual(boss_id, evil.id, name)
            self.assertEqual(0, evil.maxLevel, name)
            row = parser.storage.query('SELECT guid, group_bits, name FROM clients WHERE id = %s', (boss_id,)).getRow()
            self.assertEqual(('B' * 32, 128, 'Boss'), (row['guid'], row['group_bits'], row['name']), name)
