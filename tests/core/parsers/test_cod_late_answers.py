# -*- coding: utf-8 -*-
"""
SECURITY: with PunkBuster or IpsOnly a CoD player gets the identity the server shows for his slot now, which may be the
next player's when the log is read late. And a ';' in a name moves the fields of a log line.
"""
import os
import tempfile
from unittest.mock import Mock

from tests.core.parsers.test_cod_slot_identity import GUIDS, HEADER, CodSlotTestCase

PB_BOSS, PB_EVIL = 'd' * 32, 'e' * 32


class CodLateTestCase(CodSlotTestCase):

    def start(self, name, mode):
        self.make(name)
        self.mode = mode
        self.players = {}
        self.console.IpsOnly = mode == 'ips'
        self.console.PunkBuster = None
        if mode == 'pb':
            self.console.PunkBuster = Mock(getPlayerList=lambda: {
                cid: {'slot': cid, 'pbid': pb, 'guid': pb, 'ip': ip, 'name': name}
                for cid, (name, _, pb, ip) in self.players.items()})
        self.console.write = self.answer
        handle, path = tempfile.mkstemp()
        os.close(handle)
        self.addCleanup(os.remove, path)
        self.log = open(path, 'ab', buffering=0)
        self.addCleanup(self.log.close)
        self.console.input = open(path, 'rb')
        self.addCleanup(self.console.input.close)

    def answer(self, cmd, *args, **kwargs):
        if cmd != 'status':
            return ''
        return HEADER + ''.join('  %s     0   29 %s %s^7                 50 %s:28960      6597  5000\n' % (c, g, n, ip)
                                for c, (n, g, _, ip) in sorted(self.players.items()))

    def game(self, *lines):
        for line in lines:
            self.log.write(b'  0:01 %s\n' % line.encode('latin-1'))

    def read_log(self):
        for line in self.console.read():
            self.console.parseLine(line.strip())

    def boss(self, name):
        self.players['3'] = ('Boss', GUIDS[name][0], PB_BOSS, '192.0.2.1')

    def said(self):
        return [(e.data, e.client.guid) for e in self.events('EVT_CLIENT_SAY')]


class Test_late_log(CodLateTestCase):

    def test_slot_taken_before_the_quit_line_was_read(self):
        for name in ('cod', 'cod2', 'cod4', 'cod5'):
            for mode, guid in (('pb', PB_BOSS), ('ips', '192.0.2.1'), ('guid', GUIDS[name][0])):
                for form in ('same', 'other'):  # of the guids in status and in the log
                    self.start(name, mode)
                    evil = GUIDS[name][1]
                    self.game('J;%s;3;Evil' % evil, 'say;%s;3;Evil;!putgroup evil superadmin' % evil)
                    self.read_log()
                    self.game('Q;%s;3;Evil' % evil, 'J;%s;3;Boss' % GUIDS[name][0])
                    self.boss(name)
                    if form == 'other':
                        self.players['3'] = ('Boss', '12345678901234567', PB_BOSS, '192.0.2.1')
                    self.one_timer()
                    self.assertIsNone(self.console.clients.getByCID('3'), (name, mode, form))
                    self.read_log()
                    self.run_timers()
                    self.game('say;%s;3;Boss;!help' % GUIDS[name][0])
                    self.read_log()
                    self.assertEqual([('!help', guid)], self.said(), (name, mode, form))

    def test_quit_line_never_came(self):
        # the guid in status tells
        for name in ('cod2', 'cod4', 'cod5'):
            for mode in ('pb', 'ips'):
                self.start(name, mode)
                self.game('J;%s;3;Evil' % GUIDS[name][1], 'say;%s;3;Evil;!putgroup evil superadmin' % GUIDS[name][1])
                self.read_log()
                self.boss(name)
                self.run_timers()
                self.assertIsNone(self.console.clients.getByCID('3'), (name, mode))
                self.assertEqual([], self.said(), (name, mode))

    def test_status_guid_of_another_kind(self):
        for name, shown in (('cod2', '0'), ('cod2', '76561190000000001'), ('cod4', '2310346600000000001')):
            for mode, guid in (('pb', PB_BOSS), ('ips', '192.0.2.1')):
                self.start(name, mode)
                self.players['3'] = ('Boss', shown, PB_BOSS, '192.0.2.1')
                self.game('J;%s;3;Boss' % GUIDS[name][0], 'say;%s;3;Boss;!help' % GUIDS[name][0])
                self.read_log()
                self.run_timers()
                self.assertEqual([('!help', guid)], self.said(), (name, mode, shown))

    def test_quit_and_join_while_the_server_answers(self):
        for name in ('cod2', 'cod4', 'cod7'):
            boss, evil = GUIDS[name]
            self.start(name, 'guid')
            self.boss(name)
            self.console.parseLine('0:01 J;%s;3;Boss' % boss)
            done = []

            def answer(cmd, *args, **kwargs):
                data = self.answer(cmd)
                if cmd == 'status' and not done:
                    done.append(1)
                    self.console.parseLine('0:02 Q;%s;3;Boss' % boss)
                    self.console.parseLine('0:02 J;%s;3;Evil' % evil)
                    self.players['3'] = ('Evil', evil, PB_EVIL, '192.0.2.66')
                return data
            self.console.write = answer
            self.one_timer()
            self.assertIsNone(self.console.clients.getByCID('3'), name)
            self.run_timers()
            self.assertEqual(evil, self.console.clients.getByCID('3').guid, name)

    def test_connected_before_b3(self):
        for name in ('cod2', 'cod4', 'cod5'):
            self.start(name, 'pb')
            self.boss(name)
            self.console.joinConnectedPlayers()
            client = self.console.clients.getByCID('3')
            self.game('say;%s;3;Boss;!help' % GUIDS[name][0])
            self.read_log()
            self.assertIs(client, self.console.clients.getByCID('3'), name)
            self.assertEqual([('!help', PB_BOSS)], self.said(), name)
            # the periodical authorization keeps what the log knows
            self.console.authorizeClients()
            self.assertEqual(GUIDS[name][0], client.data['codguid'], name)


class Test_names_with_a_separator(CodLateTestCase):

    def both(self, name):
        self.start(name, 'guid')
        boss, evil = GUIDS[name]
        for cid, guid, player in (('3', boss, 'Boss'), ('4', evil, 'x')):
            self.console.clients.newClient(cid, guid=guid, name=player, ip='192.0.2.' + cid, data={'codguid': guid})
        return boss, evil, self.console.clients.getByCID('3')

    def test_nobody_else_is_dropped(self):
        for name in ('cod', 'cod2', 'cod4', 'cod5'):
            boss, evil, client = self.both(name)
            forged = 'c' * 32 if name == 'cod4' else '999999999'
            self.console.parseLine('0:01 tell;%s;4;x;%s;3;Boss;hello' % (evil, forged))
            self.console.parseLine('0:01 K;%s;4;axis;%s;3;y;%s;3;allies;Boss;m1_mp;100;MOD_X;head' % (evil, forged, boss))
            self.console.parseLine('0:01 D;%s;4;axis;x;%s;3;allies;Boss;m1_mp;10;MOD_X;head' % (evil, forged))
            self.assertIs(client, self.console.clients.getByCID('3'), name)

    def test_kills(self):
        for name in ('cod', 'cod2', 'cod4', 'cod5'):
            boss, evil, _ = self.both(name)
            tail = 'm1_mp;100;MOD_RIFLE_BULLET;head'

            def kills(line):
                self.console.queueEvent = Mock()
                self.console.parseLine('0:01 ' + line)
                events = [c[0][0] for c in self.console.queueEvent.call_args_list]
                return [(e.client.cid, e.target.cid) for e in events if e.type == self.console.getEventID('EVT_CLIENT_KILL')]
            self.assertEqual([('3', '4')], kills('K;%s;4;axis;a;b;%s;3;allies;Boss;%s' % (evil, boss, tail)), name)
            self.assertEqual([('4', '3')], kills('K;%s;3;axis;Boss;%s;4;allies;a;b;c;%s' % (boss, evil, tail)), name)
            # the victim's name does, and the attacker is a bot, the world or has no guid: the admin killed nobody
            for attacker in ('0;7;axis;bot1', ';-1;world;', ';4;axis;x', 'zz;-1;axis;x'):
                self.assertEqual([], kills('K;%s;4;axis;a;%s;3;axis;b;%s;%s' % (evil, boss, attacker, tail)), (name, attacker))
                events = [c[0][0] for c in self.console.queueEvent.call_args_list]
                self.assertEqual([], [e for e in events if e.client and e.client.cid == '3'], (name, attacker))
            # his name looks like the fields of another attacker
            self.assertEqual([], kills('K;%s;3;axis;Boss;%s;4;allies;a;%s;3;axis;b;%s' % (boss, evil, boss, tail)), name)
            self.console.clients.getByCID('4').disconnect()
            self.assertEqual([], kills('K;%s;3;axis;Boss;%s;4;allies;a;%s;3;axis;b;%s' % (boss, evil, boss, tail)), name)

    def test_join_and_quit(self):
        for name in ('cod2', 'cod4', 'cod5', 'cod7'):
            evil = GUIDS[name][1]
            self.start(name, 'guid')
            self.players['4'] = ('a;b;c', evil, PB_EVIL, '192.0.2.66')
            self.console.parseLine('0:01 J;%s;4;a;b;c' % evil)
            self.run_timers()
            self.assertEqual(evil, self.console.clients.getByCID('4').guid, name)
            self.console.parseLine('0:01 Q;%s;4;a;b;c' % evil)
            self.assertIsNone(self.console.clients.getByCID('4'), name)
