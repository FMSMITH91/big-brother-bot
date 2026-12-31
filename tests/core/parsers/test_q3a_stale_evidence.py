# -*- coding: utf-8 -*-
"""
SECURITY: what the server said before somebody joined, left or spoke proves nothing about him, a chat line which was
ambiguous when it arrived stays with nobody, and what a player writes in his own userinfo cannot pass for what the
engine writes there.
"""
import importlib
import unittest
from unittest.mock import Mock, patch

import b3
from b3.parsers.q3a.rcon import Rcon
from tests.core.parsers.q3_engine_helpers import dumpuser_reply
from tests.core.parsers.test_q3a_chat_identity import NAME_CHAT, Q3FamilyTestCase
from tests.core.parsers.test_q3a_identity_limits import ClockTestCase
from tests.core.parsers.test_q3a_slot_identity import BOSS, EVIL, Server

STATUS_PARSERS = ('q3', 'oa081', 'et', 'smg11', 'sof2', 'wop')


class StaleTestCase(ClockTestCase):

    def boss(self, name):
        self.server = Server()
        self.server.ioq3 = name in ('oa081', 'smg11')
        parser = self.make(name, lambda cmd, *a, **k: self.answer(cmd))
        self.answer = self.server
        self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
        self.join(parser, '0', 'Boss', BOSS).port = '27960'
        return parser

    def tick(self, parser):
        self.now += 11
        parser.parseLine('0:20 Item: 9 x')


class Test_ambiguous_lines(StaleTestCase):

    def test_status_without_the_impostor(self):
        for name in STATUS_PARSERS:
            for case in ('cut row', 'missing row', 'cached', 'no header'):
                parser = self.boss(name)
                old = self.server('status')
                self.server.add('5', 'Boss', EVIL, '192.0.2.66:27960')

                def answer(cmd):
                    data = self.server(cmd)
                    if cmd != 'status':
                        return data
                    return {'cut row': data[:-40], 'missing row': data[:data.index('  5 ')], 'cached': old,
                            'no header': data[:data.index('  5 ')].replace('num score', 'xxx')}[case]
                self.answer = answer
                self.connect(parser, '5')
                for _ in range(3):
                    self.assertEqual([], self.said(parser, '0:10 say: Boss: !kick Joe'), (name, case))

    def test_a_cut_status_drops_nobody(self):
        for name in STATUS_PARSERS:
            for cut in ('cut row', 'no header'):
                parser = self.boss(name)
                parser._slotNames['5'] = ('Boss', None)
                self.server.add('5', 'Boss', EVIL, '192.0.2.66:27960')
                self.answer = lambda cmd: (self.server(cmd)[:-40] if cut == 'cut row' else
                                           self.server(cmd).replace('num score', 'xxx').replace('  5 ', '  6 '))
                self.said(parser, '0:10 say: Boss: hi')
                for _ in range(5):
                    self.tick(parser)
                self.assertEqual([], self.said(parser, '0:11 say: Boss: !kick Joe'), (name, cut))

    def test_ghost_needs_two_answers_after_his_last_line(self):
        for name in STATUS_PARSERS:
            parser = self.boss(name)
            parser._slotNames['5'] = ('Boss', None)
            for _ in range(3):  # his name is said again before the second answer
                self.assertEqual([], self.said(parser, '0:10 say: Boss: hi'), name)
                self.tick(parser)
            self.assertIn('5', parser._slotNames, name)
            self.tick(parser)
            self.assertNotIn('5', parser._slotNames, name)
            self.assertEqual([('0', '!help')], self.said(parser, '0:12 say: Boss: !help'), name)


class Test_slot_reuse(StaleTestCase):

    def test_status_from_before_the_last_connect(self):
        for name in ('q3', 'et'):
            for left in (True, False):
                parser = self.boss(name)
                parser.slotRows('0')
                if left:
                    parser.parseLine('0:20 ClientDisconnect: 0')
                self.server.players.clear()
                self.server.add('0', 'Evil', EVIL, '192.0.2.66:1')
                self.server.add('3', 'Boss', BOSS, '192.0.2.1:27960')
                self.connect(parser, '0')
                self.tick(parser)
                client = parser.clients.getByCID('0')
                self.assertIn(EVIL, client.guid, (name, left))
                self.assertEqual(0, client.maxLevel, (name, left))


class Test_waiting_slots(StaleTestCase):

    def setUp(self):
        StaleTestCase.setUp(self)

    def write_slowly(self, cmd):
        self.now += 0.8
        return self.server(cmd)

    def test_guest_is_identified_later(self):
        for name in ('et', 'q3'):
            parser = self.boss(name)
            self.server.add('5', 'Evil', EVIL, '192.0.2.66:1')
            self.answer = lambda cmd: ''
            if name == 'et':
                self.connect(parser, '5')
            else:
                parser.clients.newClient('5', name='Evil', ip='192.0.2.66')
                parser._slotNames['5'] = ('Evil', None)
            self.assertFalse(parser.clients.getByCID('5').guid, name)
            self.answer = self.server
            self.tick(parser)
            self.assertIn(EVIL, parser.clients.getByCID('5').guid, name)
            self.assertTrue(parser.clients.getByCID('5').authed, name)

    def test_nobody_keeps_the_others_waiting(self):
        for name in ('q3', 'et'):
            for mode in ('reconnect', 'rename'):
                parser = self.boss(name)
                self.answer = self.write_slowly
                self.now += 60
                waited = None
                for n in range(120):
                    self.now += 1
                    if mode == 'reconnect':
                        parser.parseLine('0:20 ClientDisconnect: 6')
                        self.server.add('6', 'Zed%d' % n, '%032d' % n, '192.0.2.66:%d' % n)
                        self.connect(parser, '6')
                    else:
                        self.server.add('6', 'Boss', '%032d' % n, '192.0.2.66:9')  # cannot be asked for by name
                        parser.parseLine('0:20 ClientUserinfoChanged: 6 n\\Boss%d\\t\\1' % n)
                    if n == 40:
                        self.server.add('5', 'Late', EVIL, '192.0.2.5:5')
                        self.connect(parser, '5')
                        joined = self.now
                    client = parser.clients.getByCID('5')
                    if client and client.guid:
                        waited = self.now - joined
                        break
                self.assertIsNotNone(waited, (name, mode))
                self.assertLess(waited, 25, (name, mode))


class Test_userinfo(StaleTestCase):

    def test_first_value_counts(self):
        for name in NAME_CHAT + ('wop15', 'iourt41', 'iourt42', 'iourt43'):
            # without the constructor: the UrT parsers patch b3.clients
            module = importlib.import_module('b3.parsers.' + name)
            parser = object.__new__(getattr(module, {'sof2pm': 'Sof2Pm'}.get(name, name.title()) + 'Parser'))
            data = parser.splitUserInfo('0 \\ip\\192.0.2.66:1\\name\\Evil\\cl_guid\\%s\\ip\\192.0.2.1\\IP\\192.0.2.1'
                                        '\\Name\\Boss\\n\\Boss\\skill\\1\\cl_guid\\%s' % (EVIL, BOSS))
            self.assertEqual(('192.0.2.66:1', 'Evil', EVIL), (data['ip'], data['name'], data['cl_guid']), name)
            for key in ('skill', 'n', 'IP', 'Name'):
                self.assertNotIn(key, data, name)

    def test_dumpuser(self):
        for name in STATUS_PARSERS + ('wop15',):
            parser = self.boss('q3' if name == 'wop15' else name)
            if name == 'wop15':
                parser = self.make('wop15', lambda cmd, *a, **k: self.answer(cmd))
            reply = dumpuser_reply({'ip': '192.0.2.1:27960', 'name': 'Boss', 'cl_guid': BOSS, 'IP': '192.0.2.9:1',
                                    'skill': '1', 'CL_GUID': EVIL})
            self.answer = lambda cmd: reply if cmd.startswith('dumpuser') else self.server(cmd)
            info = parser.parseUserInfo(parser.queryClientUserInfoByCid('0'))
            self.assertEqual('192.0.2.1', info['ip'].split(':')[0], name)
            self.assertEqual(BOSS, info['cl_guid'].upper(), name)
            self.assertNotIn('skill', info, name)

    def test_only_a_guid_is_a_guid(self):
        for name in NAME_CHAT + ('wop15',):
            for text in ('192.0.2.1', 'BOT0', 'WORLD', 'A' * 31, 'A' * 33, 'G' * 32, 'unknown', BOSS + '\n'):
                parser = self.make(name)
                data = parser.parseUserInfo('3 \\ip\\192.0.2.66:1\\name\\Evil\\cl_guid\\%s\\guid\\x\\pbid\\x\\id\\x' % text)
                for key in ('cl_guid', 'guid', 'pbid'):
                    self.assertFalse(data.get(key), (name, text, key))

    def test_player_identified_by_his_address(self):
        for name in ('etpro', 'sof2'):
            parser = self.make(name, lambda cmd, *a, **k: '')
            line = '0:01 %s: %s\\ip\\%s\\name\\%s'
            args = ('Userinfo', '') if name == 'etpro' else ('ClientUserinfo', '0 ')
            parser.parseLine('0:01 ClientConnect: 0')
            parser.parseLine(line % (args + ('192.0.2.1:27960', 'Boss')))
            boss = parser.clients.getByCID('0')
            self.assertEqual('192.0.2.1', boss.guid, name)
            boss.groupBits = 128
            boss.save()
            parser.parseLine('0:02 ClientDisconnect: 0')
            parser.parseLine('0:03 ClientConnect: 0')
            parser.parseLine(line % (args + ('192.0.2.66:1', 'Evil\\cl_guid\\192.0.2.1')))
            evil = parser.clients.getByCID('0')
            self.assertEqual(('192.0.2.66', 0), (evil.guid, evil.maxLevel), name)

    def test_team(self):
        for name in NAME_CHAT + ('wop15',):
            parser = self.make(name)
            for team in ('abc', '', '-1', '99', '1.5', None, '\xb2'):
                self.assertEqual(b3.TEAM_UNKNOWN, parser.getTeam(team), (name, team))
        for name in ('etpro', 'smg', 'smg11'):
            parser = self.make(name)
            self.assertEqual([b3.TEAM_RED, b3.TEAM_BLUE, b3.TEAM_SPEC, b3.TEAM_RED, b3.TEAM_BLUE],
                             [parser.getTeam(t) for t in (1, '2', '3', 'red', 'blue')], name)


class Test_bad_rcon_password(ClockTestCase):

    def test_it_is_no_answer(self):
        for name in STATUS_PARSERS:
            self.server = Server()
            parser = self.make(name, lambda cmd, *a, **k: self.sent.append(cmd) or 'Bad rconpassword.\n')
            self.sent = []
            boss = self.join(parser, '0', 'Boss', BOSS)
            self.server.add('0', 'Evil', EVIL, '192.0.2.66:1')
            parser.parseLine('0:01 ClientConnect: 0')
            for _ in range(20):
                self.assertEqual([], self.said(parser, '0:10 say: Boss: !kick Joe'), name)
            self.assertIs(boss, parser.clients.getByCID('0'), name)
            self.assertEqual(1, len([c for c in self.sent if c.startswith(('status', 'dumpuser'))]), name)
            self.assertIsNone(parser.sync(), name)

    def test_cut_status_when_b3_starts(self):
        parser = self.make('q3', lambda cmd, *a, **k: self.server(cmd)[:self.cut])
        self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
        self.server.add('1', 'Boss', EVIL, '192.0.2.66:1')
        self.cut = -40
        parser.joinConnectedPlayers()
        self.join(parser, '0', 'Boss', BOSS)
        self.cut = None
        for _ in range(3):
            self.assertEqual([], self.said(parser, '0:10 say: Boss: !kick Joe'))
            self.now += 30

    def test_players_before_b3(self):
        parser = self.make('q3', lambda cmd, *a, **k: 'Bad rconpassword.\n')
        parser.joinConnectedPlayers()
        self.join(parser, '0', 'Boss', BOSS)
        self.assertEqual([], self.said(parser, '0:10 say: Boss: !kick Joe'))


class Test_wop15_chat(Q3FamilyTestCase):

    def test_slot_of_a_former_player(self):
        # chat has the slot number, and ClientConnect the guid of the new player
        answers = {}
        parser = self.make('wop15', lambda cmd, *a, **k: answers.get(cmd, ''))
        boss = self.join(parser, '1', 'Boss', BOSS.lower())
        self.assertEqual([('1', '!help')], self.said(parser, '0:10 say: 1 !help'))
        parser.parseLine('0:11 ClientConnect: 1 %s 192.0.2.66' % EVIL.lower())
        for kind in ('say', 'sayteam'):
            self.assertEqual([], self.said(parser, '0:12 %s: 1 !kick Joe' % kind), kind)
        self.assertEqual([], self.said(parser, '0:12 tell: 1 1 !kick Joe', 'EVT_CLIENT_PRIVATE_SAY'))
        self.assertFalse(boss.connected)
        # a ClientConnect line without a guid
        boss = self.join(parser, '2', 'Boss', BOSS.lower())
        parser.parseLine('0:13 ClientConnect: 2')
        self.assertEqual([], self.said(parser, '0:14 say: 2 !kick Joe'))
        parser._slotFailures.clear()
        parser._rconSilentUntil = parser._slotChecks['2']['next'] = 0
        self.server = Server()
        self.server.add('2', 'Evil', EVIL, '192.0.2.66:1')
        answers['status'] = self.server('status')
        answers['dumpuser 2'] = dumpuser_reply({'ip': '192.0.2.66:1', 'name': 'Evil', 'cl_guid': EVIL.lower()})
        self.assertEqual([('2', '!help')], self.said(parser, '0:15 say: 2 !help'))
        self.assertEqual(EVIL.lower(), parser.clients.getByCID('2').guid)


class Test_rcon_status_cache(unittest.TestCase):

    def test_identity_queries_bypass_it(self):
        rcon = Rcon.__new__(Rcon)
        rcon.console, rcon.status_cache, rcon.status_cache_expired = Mock(), True, 0
        rcon.status_cache_expire_time = 5
        with patch.object(rcon, 'sendRcon', side_effect=['one', 'two', 'plist', 'three']) as send:
            self.assertEqual(['one', 'one'], [rcon.write('status'), rcon.write('status')])
            rcon.forgetStatus()
            self.assertEqual(['two', 'two'], [rcon.write('status'), rcon.write('status')])
            # another command's answer is not a status
            self.assertEqual(['plist', 'three'], [rcon.write('PB_SV_PList'), rcon.write('status')])
            self.assertEqual(4, send.call_count)

    def test_parser_asks_for_it(self):
        from b3.parsers.q3a.abstractParser import AbstractParser
        case = Q3FamilyTestCase()
        case.setUpClass()
        self.addCleanup(case.doCleanups)
        parser = case.make('q3', Server())
        parser.output = Mock(spec=Rcon)
        self.assertIsInstance(parser, AbstractParser)
        parser.getStatusRows()
        parser.output.forgetStatus.assert_called_once_with()
