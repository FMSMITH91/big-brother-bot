# -*- coding: utf-8 -*-
"""
SECURITY: B3 reads the game log later than the game writes it, but an answer to rcon is about now: it says nothing about
the lines of a player who left the slot in what B3 has not read yet.
"""
import os
import tempfile
from unittest.mock import Mock, patch

from tests.core.parsers.test_q3a_chat_identity import SAY
from tests.core.parsers.test_q3a_identity_limits import ClockTestCase
from tests.core.parsers.test_q3a_slot_identity import BOSS, EVIL, Server

# the parsers which ask the server who is on a slot, and how each of them logs a player
PARSERS = ('q3', 'oa081', 'et', 'etpro', 'smg11', 'sof2', 'wop', 'wop15')


class LateLogTestCase(ClockTestCase):

    def start(self, name):
        """
        A parser which reads a real log file, and Boss (superadmin) in the database.
        """
        from b3.clients import Client
        self.server = Server()
        self.server.ioq3 = name in ('oa081', 'smg11', 'wop15')
        parser = self.make(name, self.write)
        self.name = name
        handle, path = tempfile.mkstemp()
        os.close(handle)
        self.addCleanup(os.remove, path)
        self.log = open(path, 'ab', buffering=0)
        self.addCleanup(self.log.close)
        parser.input = open(path, 'rb')
        self.addCleanup(parser.input.close)
        guid = {'et': 'et:' + BOSS, 'etpro': BOSS.lower()}.get(name, BOSS)
        boss = Client(console=parser, guid=guid, name='Boss', ip='192.0.2.1')
        boss.groupBits = 128
        boss.save()
        return parser

    def joins(self, cid, name, guid, ip):
        self.server.add(cid, name, guid, ip + ':27960')
        connect = {'sof2': ' - %s:27960 [%s]' % (ip, guid), 'wop': ' %s %s:27960' % (guid, ip),
                   'wop15': ' %s %s:27960' % (guid, ip)}.get(self.name, '')
        self.game('ClientConnect: ' + cid + connect, 'ClientUserinfoChanged: %s n\\%s\\t\\1' % (cid, name))
        if self.name == 'etpro':
            self.game('Userinfo: \\ip\\%s:27960\\name\\%s\\cl_guid\\%s' % (ip, name, guid))

    def leaves(self, cid):
        del self.server.players[cid]
        self.game('ClientDisconnect: ' + cid)

    def says(self, cid, text):
        speaker = cid if self.name == 'wop15' else self.server.players[cid]['name'] + ':'
        self.game('say: %s %s' % (speaker, text))

    def game(self, *lines):
        for line in lines:
            self.log.write(b'  0:01 %s\n' % line.encode('latin-1'))

    def read_log(self, parser):
        """
        What Parser.run() does with the lines of one read.
        """
        del self.queued[:]
        for line in parser.read():
            parser.parseLine(line.strip())
        return [(e.data, e.client.maxLevel) for e in self.queued if e.type == parser.getEventID(SAY)]


class Test_late_log(LateLogTestCase):

    def test_slot_taken_before_the_log_was_read(self):
        for name in PARSERS:
            for evil_name in ('Evil', 'Boss'):
                parser = self.start(name)
                self.joins('0', evil_name, EVIL, '192.0.2.66')
                self.says('0', '!putgroup @7 superadmin')
                self.leaves('0')
                self.joins('0', 'Boss', BOSS, '192.0.2.1')
                self.assertNotIn(100, [level for _, level in self.read_log(parser)], (name, evil_name))
                for _ in range(3):
                    self.now += 30
                    self.game('Item: 0 x')
                    self.read_log(parser)
                self.says('0', '!help')
                self.assertEqual([('!help', 100)], self.read_log(parser), (name, evil_name))

    def test_slot_taken_while_the_server_answers(self):
        for name in PARSERS:
            parser = self.start(name)
            self.joins('0', 'Evil', EVIL, '192.0.2.66')
            self.says('0', '!putgroup @7 superadmin')
            write, done = self.server, []

            def answer(cmd, *args, **kwargs):
                if not done:
                    done.append(1)
                    self.leaves('0')
                    self.joins('0', 'Boss', BOSS, '192.0.2.1')
                return write(cmd)
            parser.write.side_effect = answer
            self.assertNotIn(100, [level for _, level in self.read_log(parser)], name)

    def test_known_slot(self):
        # the admin was on the slot before: his client is still there when the server restarts without a word
        for name in ('q3', 'et', 'smg11', 'oa081'):
            parser = self.start(name)
            self.joins('0', 'Boss', BOSS, '192.0.2.1')
            self.read_log(parser)
            self.joins('0', 'Evil', EVIL, '192.0.2.66')
            self.says('0', '!putgroup @7 superadmin')
            self.leaves('0')
            self.joins('0', 'Boss', BOSS, '192.0.2.1')
            self.assertNotIn(100, [level for _, level in self.read_log(parser)], name)

    def test_nothing_is_lost_when_b3_is_up_to_date(self):
        # other players' lines, and somebody else who joins, are no reason to wait
        for name in PARSERS:
            parser = self.start(name)
            self.joins('0', 'Boss', BOSS, '192.0.2.1')
            self.says('0', '!help')
            self.joins('5', 'Joe', 'A' * 32, '192.0.2.5')
            self.assertEqual([('!help', 100)], self.read_log(parser), name)

    def test_names_from_status_are_about_now(self):
        # Boss is named by status only; whoever had the same name before is not in it any more
        for name in ('q3', 'et', 'sof2'):
            for last in ('leaves', 'renames'):
                parser = self.start(name)
                self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
                self.server.add('5', 'Boss', EVIL, '192.0.2.66:27960')
                self.says('5', '!putgroup @7 superadmin')
                if last == 'leaves':
                    self.leaves('5')
                else:
                    self.server.players['5']['name'] = 'Bob'
                    self.game('ClientUserinfoChanged: 5 n\\Bob\\t\\1')
                if name == 'q3':
                    parser.startup()
                parser.joinConnectedPlayers()
                self.assertEqual([], self.read_log(parser), (name, last))
                self.now += 30
                self.game('Item: 0 x')
                self.read_log(parser)
                self.now += 30
                self.says('0', '!help')
                self.assertEqual(['!help'], [text for text, _ in self.read_log(parser)], (name, last))

    def test_one_player_who_renames_himself_all_the_time(self):
        for name in ('q3', 'et', 'sof2', 'wop'):
            parser = self.start(name)
            self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
            self.server.add('5', 'Evil', EVIL, '192.0.2.66:27960')

            def rename(n):
                self.server.players['5']['name'] = '^%dEvil' % n
                self.game('ClientUserinfoChanged: 5 n\\^%dEvil\\t\\1' % n)
            rename(1)
            parser.joinConnectedPlayers()
            for n in range(2, 5):  # there is always a line of his left to read
                batch = parser.read()
                rename(n)
                for line in batch:
                    parser.parseLine(line.strip())
                self.now += 4
            self.assertFalse(parser._namesPending or parser._openSlots, name)
            self.assertEqual('Boss', parser._slotNames['0'][0], name)
            self.says('0', '!help')
            rename(5)
            self.assertEqual(['!help'], [text for text, _ in self.read_log(parser)], name)

    def test_userinfo_line_with_guid(self):
        parser = self.start('et')
        parser._openSlots = frozenset('5')
        parser.parseLine('0:01 ClientUserinfoChangedGUID: 5 %s n\\Big Evil\\t\\1' % EVIL)
        self.assertEqual('Big Evil', parser._slotNames['5'][0])
        self.assertFalse(parser._openSlots)

    def test_open_slot_is_a_possible_speaker(self):
        # slot 5 was Boss too when the line was written; his next name is unread
        for name in ('q3', 'et', 'sof2', 'wop'):
            parser = self.start(name)
            self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
            self.server.add('5', 'Bob', EVIL, '192.0.2.66:27960')
            self.says('0', 'x')
            batch = parser.read()
            self.game('ClientUserinfoChanged: 5 n\\Bob\\t\\1')
            parser.joinConnectedPlayers()
            self.assertEqual({'5'}, set(parser._openSlots), name)
            self.assertNotIn('5', parser._slotNames, name)
            del self.queued[:]
            for _ in range(3):
                self.now += 30
                parser.parseLine('0:10 say: Boss: !putgroup @7 superadmin')
            self.assertEqual([], [e for e in self.queued if e.type == parser.getEventID(SAY)], name)
            self.read_log(parser)
            self.assertFalse(parser._openSlots, name)
            self.assertTrue(batch)

    def test_first_command_of_a_guest(self):
        # the server did not answer when he joined: his level is looked up before his command runs
        for name in ('et', 'q3', 'smg11'):
            parser = self.start(name)
            self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
            parser.clients.newClient('0', name='Boss', ip='192.0.2.1')
            parser._slotNames['0'] = ('Boss', None)
            parser._nextIdentify = self.now + 100
            self.says('0', '!help')
            self.assertEqual([('!help', 100)], self.read_log(parser), name)

    def test_a_guest_who_stays_one_does_not_cost_a_query_per_line(self):
        parser = self.start('et')
        self.server.add('0', 'Joe', 'junk', '192.0.2.1:27960')
        parser.clients.newClient('0', name='Joe', ip='192.0.2.1')
        parser._slotNames['0'] = ('Joe', None)
        parser._nextIdentify = self.now + 100
        for _ in range(10):
            self.says('0', 'hi')
        self.assertEqual(10, len(self.read_log(parser)))
        self.assertEqual(1, len([cmd for cmd in self.server.sent if cmd.startswith('dumpuser')]))

    def test_renamed_log_file(self):
        parser = self.start('q3')
        path = parser.input.name
        os.rename(path, path + '.1')
        self.addCleanup(os.rename, path + '.1', path)
        self.joins('0', 'Boss', BOSS, '192.0.2.1')
        self.says('0', '!help')
        self.joins('5', 'Joe', 'A' * 32, '192.0.2.5')
        position = parser.input.tell()
        self.assertTrue(parser.slotChanged('0'))
        self.assertFalse(parser.slotChanged('7'))  # the rest of the log is known, and has nothing about him
        self.assertEqual(position, parser.input.tell())
        self.assertEqual([('!help', 100)], self.read_log(parser))

    def test_look_ahead_without_pread(self):
        parser = self.start('q3')
        self.joins('0', 'Boss', BOSS, '192.0.2.1')
        with patch('b3.parsers.q3a.abstractParser.os', Mock(spec=['fstat', 'path'], fstat=os.fstat, path=os.path)):
            self.assertTrue(parser.slotChanged('0'))
            self.assertFalse(parser.slotChanged('5'))

    def test_ghost_with_unread_chat(self):
        parser = self.start('q3')
        self.joins('0', 'Boss', BOSS, '192.0.2.1')
        self.joins('5', 'Boss', EVIL, '192.0.2.66')
        self.read_log(parser)
        self.says('0', 'hi')
        self.read_log(parser)
        self.says('5', '!putgroup @7 superadmin')
        del self.server.players['5']  # the server gave up on him without a line in the log
        for _ in range(3):
            self.now += 30
            parser.parseLine('0:20 Item: 0 x')  # an older line
        self.assertEqual([], self.read_log(parser))

    def test_the_log_is_shorter_or_another_file(self):
        parser = self.start('q3')
        self.joins('0', 'Boss', BOSS, '192.0.2.1')
        self.read_log(parser)
        self.assertFalse(parser.slotChanged('0'))
        self.log.truncate(0)
        self.assertTrue(parser.slotChanged('0'))

    def test_g_logsync_is_forced(self):
        # else the lines stay in the memory of the game server
        for name in ('q3', 'oa081'):
            parser = self.start(name)
            parser.startup()
            self.assertIn('set g_logsync "2"', [call[0][0] for call in parser.write.call_args_list], name)
