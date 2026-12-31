# -*- coding: utf-8 -*-
"""
What the Quake 3 family parsers read from the log and send to the server, against what the engines really take:
g_svcmds.c and g_combat.c of Wolfenstein: ET and ET: Legacy, sv_ccmds.c of Quake 3 1.32 and ioquake3.
"""
from unittest.mock import Mock, patch

from b3.config import CfgConfigParser
from b3.plugins.admin import AdminPlugin
from tests.core.parsers.test_q3a_chat_identity import Q3FamilyTestCase
from tests.core.parsers.test_q3a_slot_identity import HEADER


class CommandsTestCase(Q3FamilyTestCase):

    def make(self, name, write=None):
        self.sent = []

        def record(cmd, *args, **kwargs):
            self.sent.append(cmd)
            return write(cmd) if write else ''
        return Q3FamilyTestCase.make(self, name, record)

    def events(self, parser, line):
        del self.queued[:]
        parser.parseLine(line)
        return [(parser.getEventKey(e.type), e.client.cid, e.target.cid) for e in self.queued if e.target]


class Test_kills(CommandsTestCase):

    def test_et_killer_comes_first(self):
        # the example of et.py: klaus (1) killed fox (18)
        parser = self.make('et')
        klaus = self.join(parser, '1', 'klaus')
        fox = self.join(parser, '18', 'fox')
        line = '1536:37 Kill: 1 18 9: ^1klaus killed ^1[pura]fox.nl by MOD_MP40'
        self.assertEqual([('EVT_CLIENT_KILL', '1', '18')], self.events(parser, line))
        klaus.team = fox.team = 2
        self.assertEqual([('EVT_CLIENT_KILL_TEAM', '1', '18')], self.events(parser, line))

    def test_sof2_explosives(self):
        parser = self.make('sof2')
        self.join(parser, '0', 'a').team = 2
        self.join(parser, '1', 'b').team = 2
        for weapon in (15, 16, 17, 18, 19, 20, 40, 42, 43, 44, 45):
            self.assertEqual([('EVT_CLIENT_KILL_TEAM', '0', '1')],
                             self.events(parser, '1:00 Kill: 0 1 %s: a killed b by MOD_X' % weapon), weapon)
        self.assertEqual([('EVT_CLIENT_SUICIDE', '1', '1')],
                         self.events(parser, '1:00 Kill: 1 1 18: b killed b by MOD_SMOHG92_GRENADE'))
        for weapon in (21, 24, 25, 28):
            self.assertEqual([('EVT_CLIENT_SUICIDE', '1', '1')],
                             self.events(parser, '1:00 Kill: 1022 1 %s: <world> killed b by MOD_X' % weapon), weapon)


class Test_penalties(CommandsTestCase):

    KICK = {'et': 'clientkick 3 0'}
    BAN = {'q3': ['banaddr 3', 'clientkick 3'], 'oa081': ['banaddr 3', 'clientkick 3'],
           'wop15': ['banAddr 3', 'clientkick 3']}
    PARSERS = ('q3', 'oa081', 'et', 'etpro', 'sof2', 'sof2pm', 'wop', 'wop15', 'smg', 'smg11')

    def commands(self):
        return [c for c in self.sent if c.lower().startswith(('client', 'ban', 'addip'))]

    def test_commands(self):
        for name in self.PARSERS:
            for action, expected in (('kick', [self.KICK.get(name, 'clientkick 3')]), ('tempban', ['clientkick 3']),
                                     ('ban', self.BAN.get(name, ['clientkick 3']))):
                parser = self.make(name)
                client = self.join(parser, '3', 'Joe')
                del self.sent[:]
                getattr(parser, action)(client, 'spamming the chat', silent=True)
                self.assertEqual(expected, self.commands(), (name, action))

    def test_offline_player(self):
        # ET read "clientkick None" as slot 0
        from b3.clients import Client
        for name in ('et', 'etpro', 'sof2', 'wop', 'smg', 'smg11', 'cod', 'cod4'):
            parser = self.make(name)
            client = Client(console=parser, id=12, name='Joe', guid='A' * 32)
            for action in ('kick', 'tempban', 'ban'):
                getattr(parser, action)(client, 'x', silent=True)
            self.assertEqual([], self.commands(), name)

    def test_banned_player_comes_back(self):
        for name in ('et', 'sof2'):
            parser = self.make(name)
            client = self.join(parser, '3', 'Joe')
            client.ban('cheater')
            del self.sent[:]
            again = self.join(parser, '4', 'Joe', guid=client.guid)
            self.assertEqual(['clientkick 4'], self.commands(), name)
            self.assertFalse(again.connected, name)


class Test_sync(CommandsTestCase):

    def test_etpro_round_start(self):
        parser = self.make('etpro', lambda cmd: HEADER + '  1     0   48 Joe^7   0 192.0.2.1:27960  1773 25000\n')
        joe = self.join(parser, '1', 'Joe')
        parser.parseLine('0:00 InitGame: \\mapname\\oasis\\g_gametype\\4')
        self.assertIn(parser.getEventID('EVT_GAME_ROUND_START'), [e.type for e in self.queued])
        self.assertIs(joe, parser.clients.getByCID('1'))

    def test_no_answer_keeps_the_clients(self):
        for name in ('q3', 'oa081', 'et', 'etpro', 'sof2', 'wop', 'smg', 'smg11', 'cod', 'cod2', 'cod4', 'cod5'):
            parser = self.make(name)
            joe = self.join(parser, '1', 'Joe')
            self.assertIsNone(parser.sync(), name)
            parser.clients.sync()
            self.assertIs(joe, parser.clients.getByCID('1'), name)

    def test_nobody_connected(self):
        for name in ('q3', 'et', 'cod'):
            parser = self.make(name, lambda cmd: HEADER)
            self.join(parser, '1', 'Joe')
            self.assertEqual({}, parser.sync(), name)


class Test_unban_and_nextmap(CommandsTestCase):

    def test_unban(self):
        bans = 'Ban #1: 192.0.2.3/32\nBan #2: 192.0.2.77/32\nBan #3: 192.0.2.3/32\n'
        for name in ('q3', 'oa081'):
            parser = self.make(name, lambda cmd: bans if cmd == 'listbans' else '')
            joe = self.join(parser, '3', 'Joe')
            parser.say = Mock()
            del self.sent[:]
            parser.unban(joe)
            self.assertEqual(['listbans', 'bandel 3', 'bandel 1'], self.sent, name)
            self.assertEqual(1, parser.say.call_count, name)

    def test_nextmap(self):
        cvars = {'nextmap': 'vstr d1', 'd1': 'map q3dm1; set nextmap vstr d2', 'a': 'vstr b', 'b': 'vstr a',
                 'c': 'map x1; vstr gone', 'e': 'vstr gone'}
        for name in ('q3', 'oa081', 'smg', 'smg11'):
            parser = self.make(name, lambda cmd: '"%s" is:"%s^7" default:"^7"' % (cmd, cvars[cmd]) if cmd in cvars
                               else 'unknown command: %s' % cmd)
            self.assertEqual('q3dm1', parser.getNextMap(), name)
            self.assertEqual('x1', parser.findNextMap(parser.write('c')), name)
            for cvar in ('a', 'e'):
                self.assertIsNone(parser.findNextMap(parser.write(cvar)), name)


class Test_patched_kick(CommandsTestCase):

    def test_kick(self):
        for name in ('cod4', 'cod5'):
            parser = self.make(name)
            admin_plugin = AdminPlugin(parser, None)
            admin_plugin.config = CfgConfigParser()
            command = Mock()
            admin_plugin._commands = {'kick': command}
            with patch.object(parser, 'getPlugin', return_value=admin_plugin):
                parser.patch_b3_admin_plugin()
            boss = self.join(parser, '3', 'Boss')
            boss.message = Mock()
            boss._maxLevel = 100
            parser.say = Mock()
            command.func('3 reason', boss)
            self.assertIn("Can't kick yourself", parser.say.call_args[0][0])
            for who in ('all', 'ALL', 'allbots'):
                command.func(who + ' reason', boss)
            self.assertEqual([], [c for c in self.sent if c.startswith('kick')])
            command.func('somebody reason', boss)
            self.assertIn('kick somebody', self.sent)
