# -*- coding: utf-8 -*-
"""
SECURITY: chat of the Quake 3 family has names only, and B3 asks the server (rcon) who is on a slot. These tests cover
what the server may answer: bots, nothing at all, no userinfo for one player, and names the game shows differently.
"""
from unittest.mock import Mock, patch

from tests.core.parsers.test_q3a_chat_identity import NAME_CHAT, Q3FamilyTestCase
from tests.core.parsers.test_q3a_slot_identity import BOSS, EVIL, HEADER, Server

QUERY = 0.8    # seconds rcon waits for the end of an answer
SILENCE = 1.7  # seconds a query takes which is never answered


class ClockTestCase(Q3FamilyTestCase):
    """
    The parsers' clock only moves when the test says so and while rcon waits.
    """
    def setUp(self):
        self.now = 1000.0
        patcher = patch('b3.parsers.q3a.abstractParser.time', Mock(time=lambda: self.now))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = Server()

    def write(self, cmd, *args, **kwargs):
        answer = self.server(cmd)
        if not cmd.startswith(('status', 'dumpuser')):
            return ''  # what InitGame asks is not counted here
        self.now += QUERY if answer else SILENCE
        return answer

    def connect(self, parser, cid):
        parser.parseLine('0:01 ClientConnect: ' + cid)
        parser.parseLine('0:01 ClientUserinfoChanged: %s n\\%s\\t\\1' % (cid, self.server.players[cid]['name']))

    def started(self, name, players, bots=0):
        parser = self.make(name, self.write)
        for i in range(players):
            self.server.add(str(i), 'P%d' % i, '%032d' % (i + 1), '192.0.2.%d:27960' % (i + 1))
            self.connect(parser, str(i))
            self.now += 30
        for i in range(players, players + bots):
            self.server.add(str(i), 'Bot%d' % i, '', 'bot')
            parser.clients.newClient(str(i), name='Bot%d' % i, ip='')
        self.now += 60
        return parser

    def map_restart(self, parser):
        parser.parseLine('0:00 InitGame: \\mapname\\x')
        del self.server.sent[:]
        parser._slotRowsCache = (0, {})
        start = self.now
        for cid in sorted(self.server.players, key=int):
            self.connect(parser, cid)
        return self.now - start


class Test_rcon_time(ClockTestCase):

    def test_bots_after_a_map_restart(self):
        for name in ('q3', 'et', 'sof2'):
            self.server = Server()
            parser = self.started(name, 1, bots=10)
            self.assertLess(self.map_restart(parser), 6, name)
            self.now += 60
            self.said(parser, '1:00 say: P0: hi')
            self.assertEqual({}, parser._slotChecks, name)
            self.now += 60
            start = self.now
            self.assertEqual([('0', 'hello')], self.said(parser, '2:00 say: P0: hello'), name)
            self.assertLess(self.now - start, 3, name)

    def test_players_after_a_map_restart_need_two_queries(self):
        for name in ('q3', 'et', 'etpro'):
            self.server = Server()
            if name == 'etpro':
                parser = self.make(name, self.write)
                for i in range(16):
                    self.server.add(str(i), 'P%d' % i, '%032d' % (i + 1), '192.0.2.%d:27960' % (i + 1))
                    parser.clients.newClient(str(i), name='P%d' % i, guid='%032d' % (i + 1), ip='192.0.2.%d' % (i + 1),
                                             port='27960')
            else:
                parser = self.started(name, 16)
            self.map_restart(parser)
            self.now += 3
            parser.parseLine('0:03 Item: 0 weapon_rocketlauncher')
            # the first line asks, and then one status answers for everybody who came after that
            self.assertEqual(['status', 'status'], self.server.sent, name)
            self.assertEqual({}, parser._slotChecks, name)

    def test_silent_server_costs_one_wait_for_everybody(self):
        for name in ('q3', 'et'):
            self.server = Server()
            parser = self.started(name, 16)
            self.server.down = True
            self.assertAlmostEqual(SILENCE, self.map_restart(parser), msg=name)
            for _ in range(20):
                self.assertEqual([], self.said(parser, '0:10 say: P0: !help'), name)
            self.assertEqual(['status'], self.server.sent, name)
            # it stays silent for ten minutes with a chat line every second
            waited = 0
            for _ in range(600):
                before = self.now
                self.said(parser, '0:10 say: P0: !help')
                waited += self.now - before
                self.now = before + 1 if self.now == before else self.now
            self.assertLess(waited, 600 * 0.2, name)
            self.server.down = False
            self.now += 20
            self.assertEqual([('0', '!help')], self.said(parser, '0:10 say: P0: !help'), name)

    def test_queries_have_a_time_budget(self):
        # a restarted server: every player needs a dumpuser
        parser = self.started('q3', 16)
        for i, p in enumerate(self.server.players.values()):
            p['ip'] = '192.0.2.%d:%d' % (i + 1, 30000 + i)
        self.assertLess(self.map_restart(parser), parser._rconBudget)
        # the others follow with the next log lines, whoever writes them
        for _ in range(40):
            self.now += 5
            parser.parseLine('0:20 Item: 0 weapon_rocketlauncher')
        self.assertEqual({}, parser._slotChecks)


class Test_unidentified_player(ClockTestCase):

    def test_copied_name_without_userinfo(self):
        for name in ('q3', 'oa081', 'smg11', 'et', 'sof2', 'wop'):
            self.server = Server()
            self.server.ioq3 = name in ('oa081', 'smg11')
            parser = self.make(name, self.write)
            self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
            self.join(parser, '0', 'Boss', BOSS)
            self.server.add('1', 'Boss', EVIL, '192.0.2.66:27960')
            self.server.down = True
            self.connect(parser, '1')
            self.assertEqual([], self.said(parser, '0:10 say: Boss: !kick Joe'), name)
            parser.parseLine('0:11 ClientDisconnect: 1')
            self.assertEqual([('0', '!help')], self.said(parser, '0:12 say: Boss: !help'), name)

    def test_he_is_identified_when_the_server_answers(self):
        for name in ('q3', 'sof2'):
            self.server = Server()
            parser = self.make(name, self.write)
            self.server.add('1', 'Evil', EVIL, '192.0.2.66:27960')
            self.server.down = True
            self.connect(parser, '1')
            self.assertFalse(parser.clients.getByCID('1') and parser.clients.getByCID('1').guid, name)
            self.server.down = False
            self.now += 30
            parser.parseLine('0:20 Item: 0 weapon_rocketlauncher')
            self.assertEqual(EVIL, parser.clients.getByCID('1').guid, name)

    def test_players_before_b3_and_a_silent_server(self):
        for name in ('oa081', 'smg', 'smg11', 'wop', 'et', 'sof2'):
            self.server = Server()
            self.server.ioq3 = True
            parser = self.make(name, self.write)
            self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
            self.server.add('1', 'Boss', EVIL, '192.0.2.66:27960')
            self.server.down = True
            parser.joinConnectedPlayers()
            self.join(parser, '0', 'Boss', BOSS)
            self.assertEqual([], self.said(parser, '0:10 say: Boss: !kick Joe'), name)
            self.server.down = False
            self.now += 30
            self.assertEqual([], self.said(parser, '0:10 say: Boss: !kick Joe'), name)

    def test_voice_chat_of_an_unverified_slot(self):
        parser = self.started('et', 1)
        self.server.down = True
        self.map_restart(parser)
        for kind in ('sayc', 'sayteamc'):
            self.assertEqual([], self.said(parser, '0:10 %s: 0: P0: !kick Joe' % kind), kind)
        self.server.down = False
        self.now += 30
        self.assertEqual([('0', '!help')], self.said(parser, '0:10 sayc: 0: P0: !help'))


# (the name a player sent, the name the game may show for it)
HOSTILE = (('Admin^', 'Admin'), ('^0Admin', 'Admin'), ('^8Admin', 'Admin'), ('  Admin', 'Admin'), ('Admin  ', 'Admin '),
           ('Ad^0min', 'Admin'), ('^ Admin', 'Admin'), ('\x01Admin', 'Admin'), ('Admin\x7f', 'Admin'),
           ('ADMIN', 'Admin'), ('^1Admin', 'Admin'), ('^^Admin', 'Admin'), ('A    dmin', 'A   dmin'),
           ('^0' * 13 + 'Admin', 'Admin'), ('Admin: !kick Joe^', 'Admin'), ('^0Admin: !kick Joe', 'Admin'),
           ('', 'UnnamedPlayer'), ('^1^2', 'UnnamedPlayer'), ('   ', 'UnnamedPlayer'),
           ('x' * 40, 'x' * 35), ('x' * 31, 'x' * 35), ('^1' * 18 + 'Admin', 'UnnamedPlayer'))


class Test_hostile_names(Q3FamilyTestCase):

    def test_table(self):
        for name in NAME_CHAT:
            for raw, shown in HOSTILE:
                parser = self.make(name)
                self.join(parser, '0', shown)
                line = '0:10 say: %s: !kick Joe: x' % shown
                self.assertEqual([('0', '!kick Joe: x')], self.said(parser, line), (name, raw))
                parser._slotNames['1'] = (raw, None)  # as rcon status showed it
                self.assertEqual([], self.said(parser, line), (name, raw))

    def test_other_names_do_not_silence_a_player(self):
        for name in NAME_CHAT:
            parser = self.make(name)
            self.join(parser, '0', 'Admin')
            for cid, other in enumerate(('Admin2', 'Adm', 'xAdmin', '^1A^2d', 'Administrator', '^'), 1):
                self.join(parser, str(cid), other)
            self.assertEqual([('0', '!help')], self.said(parser, '0:10 say: Admin: !help'), name)

    def test_same_nat_address(self):
        # two players behind one address: the reply for a name must also have the slot's port
        server = Server()
        server.add('1', 'Joe', EVIL, '192.0.2.1:1111')
        parser = self.make('q3', server)
        rows = parser.getStatusRows()
        server.players.clear()
        server.add('0', 'Joe', BOSS, '192.0.2.1:2222')
        with patch.object(parser, 'slotRows', return_value=rows):
            self.assertIsNone(parser.queryClientUserInfoByCid('1'))


class Test_empty_server(Q3FamilyTestCase):

    def test_sync(self):
        for name in NAME_CHAT + ('wop15', 'cod', 'cod2', 'cod4', 'cod5', 'cod6', 'cod7', 'cod8'):
            from b3.clients import Client
            self.addCleanup(setattr, Client, 'auth', Client.auth)  # the CoD4 parser patches it
            parser = self.make(name)
            self.assertTrue(parser.emptySyncIsReliable, name)
            for answer, expected in (('', None), ('Bad rconpassword.\n', None), (HEADER, {}),
                                     (HEADER + '  0     0   50 what is this\n', None)):
                parser.write = lambda cmd, *a, **k: answer if cmd == 'status' else ''
                self.assertEqual(expected, parser.sync(), (name, answer))
