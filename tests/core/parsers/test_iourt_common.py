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
        self.cut = False  # whether the last packet of the dumpuser answers is lost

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
                ('ip', ip + ':27960'), ('name', name), ('cl_guid', guid)) if kv[0] != 'cl_guid' or not self.cut)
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


class Test_getTeam(IourtTestCase):

    def test_names_letters_and_numbers(self):
        for parser in self.each():
            for team, values in ((TEAM_RED, ('red', 'RED', 'r', '1', 1)), (TEAM_BLUE, ('blue', 'b', '2', 2)),
                                 (TEAM_SPEC, ('spectator', 'SPECTATOR', 's', '3', 3)),
                                 (TEAM_UNKNOWN, ('free', 'f', '0', 0, -1, None, '', 'junk'))):
                for value in values:
                    self.assertEqual(team, parser.getTeam(value), repr(value))

    def test_team_of_the_userinfochanged_line(self):
        for parser in self.each():
            client = parser.clients.newClient('3', name='Joe', guid=GUID_JOE, ip='1.2.3.4')
            for number, team in (('1', TEAM_RED), ('2', TEAM_BLUE), ('3', TEAM_SPEC)):
                parser.parseLine(r'ClientUserinfochanged: 3 n\Joe\t' + '\\' + number + r'\r\2\tl\0')
                self.assertEqual(team, client.team)


class Test_userinfo(IourtTestCase):

    def test_unexpected_team_does_not_hide_the_player(self):
        for parser in self.each():
            parser.parseLine(r'ClientUserinfo: 3 \ip\1.2.3.4:27960\name\Joe\team\junk\cl_guid' + '\\' + GUID_JOE)
            self.assertIsNotNone(parser.clients.getByCID('3'))

    def test_player_cannot_pass_for_a_bot(self):
        for parser in self.each():
            parser.parseLine(r'ClientUserinfo: 3 \ip\1.2.3.4:27960\name\Joe\skill\5.000000')
            client = parser.clients.getByCID('3')
            self.assertFalse(client.bot)
            self.assertEqual('1.2.3.4', client.ip)

    def test_bot(self):
        for parser in self.each():
            parser.parseLine(r'ClientUserinfo: 0 \gear\GMIORAA\team\blue\skill\5.000000\characterfile'
                             r'\bots/ut_chicken_c.c\name\Chicken')
            client = parser.clients.getByCID('0')
            self.assertTrue(client.bot)
            self.assertEqual('BOT0', client.guid)


class Test_connected_players(IourtTestCase):

    PLAYERS = {'2': ('Joe', GUID_JOE, '1.2.3.4', 'RED'), '4': ('Jack', GUID_JACK, '5.6.7.8', 'SPECTATOR')}

    def connections(self, parser, guid):
        from b3.clients import Client
        return parser.storage.getClient(Client(guid=guid)).connections

    def test_authenticated_once_and_teams_known(self):
        for parser in self.each(self.PLAYERS):
            parser.pluginsStarted()
            joe, jack = parser.clients.getByCID('2'), parser.clients.getByCID('4')
            self.assertTrue(joe.authed and jack.authed)
            self.assertEqual((TEAM_RED, TEAM_SPEC), (joe.team, jack.team))
            # WHEN B3 reads the log again after a pause
            parser.unpause()
            # THEN these are the same clients, not authenticated again
            self.assertIs(joe, parser.clients.getByCID('2'))
            self.assertIs(jack, parser.clients.getByCID('4'))
            self.assertEqual(1, self.connections(parser, GUID_JOE))

    def test_slot_reused_during_a_pause(self):
        # the new player comes from another address, or from the same one
        for ip in ('9.9.9.9', '1.2.3.4'):
            for parser in self.each(self.PLAYERS):
                parser.pluginsStarted()
                joe = parser.clients.getByCID('2')
                joe.groupBits = 128
                joe.save()
                parser.server.players['2'] = ('Jim', 'C' * 32, ip, 'BLUE')
                # WHEN
                parser.unpause()
                # THEN the new player does not get the identity of the one who left
                jim = parser.clients.getByCID('2')
                self.assertIsNot(joe, jim)
                self.assertNotEqual(joe.id, jim.id)
                self.assertEqual(('Jim', 'C' * 32, 0, TEAM_BLUE), (jim.name, jim.guid, jim.maxLevel, jim.team))

    def test_teamlist_of_a_server_with_more_than_26_slots(self):
        for parser in self.each(self.PLAYERS):
            parser.cvarList = Mock(return_value={'g_redteamlist': 'AZ[', 'g_blueteamlist': 'B'})
            teams = parser.getPlayerTeams()
            self.assertEqual([TEAM_RED, TEAM_BLUE, TEAM_RED, TEAM_RED], [teams[c] for c in ('0', '1', '25', '26')])


class Test_spamcontrol_patch(IourtTestCase):

    def test_radio_message_counts_once_after_a_pause(self):
        from b3.plugins.spamcontrol import SpamcontrolPlugin
        for parser in self.each(versions=('42', '43')):
            parser.Events.createEvent('EVT_CLIENT_RADIO', 'Event client radio')
            plugin = SpamcontrolPlugin(parser, CfgConfigParser())
            plugin.onChat = Mock()
            parser.getPlugin = Mock(return_value=plugin)
            parser.pluginsStarted()
            parser.unpause()
            parser.unpause()
            plugin.parseEvent(parser.getEvent('EVT_CLIENT_RADIO', client=Mock(), data={}))
            self.assertEqual(1, plugin.onChat.call_count)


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


class Test_auth_retry(IourtTestCase):

    USERINFO = r'3 \ip\1.2.3.4:27960\name\Joe\cl_guid' + '\\' + GUID_JOE

    def test_player_is_authenticated_when_the_database_is_back(self):
        lines = ('ClientUserinfo: ' + self.USERINFO, 'say: 3 Joe: hello', 'ClientBegin: 3')
        for line in lines:
            for parser in self.each(versions=('42', '43')):
                now = [1000]
                parser.time = lambda: now[0]
                known = Test_auth_database_error.known(parser, None)
                original, parser.storage.getClient = parser.storage.getClient, Mock(side_effect=Exception('gone away'))
                parser.parseLine('ClientUserinfo: ' + self.USERINFO)
                client = parser.clients.getByCID('3')
                self.assertFalse(client.authed)
                # WHEN lines arrive during the outage THEN the storage is not asked for each one
                now[0] += 60
                tried = parser.storage.getClient.call_count
                for _ in range(5):
                    parser.parseLine(line)
                self.assertEqual(tried + 1, parser.storage.getClient.call_count)
                self.assertFalse(client.authed)
                # WHEN the database is back
                parser.storage.getClient = original
                now[0] += 60
                parser.parseLine(line)
                # THEN
                self.assertIs(client, parser.clients.getByCID('3'))
                self.assertEqual((True, known, 128), (client.authed, client.id, client.groupBits))

    def test_failure_after_the_player_was_found_leaves_no_rights(self):
        for parser in self.each(versions=('42', '43')):
            Test_auth_database_error.known(parser, 'joe_fsa')
            parser.storage.setClient = Mock(side_effect=Exception('gone away'))
            client = parser.clients.newClient('3', name='Joe', guid=GUID_JOE, ip='1.2.3.4')
            self.assertEqual((False, 0, 0), (client.authed, client.id, client.maxLevel))
            # the account of the database row was not confirmed by the server
            self.assertFalse(client.pbid)


class Test_frozen_sand_account(IourtTestCase):

    def admin(self, parser):
        from b3.clients import Client
        client = Client(console=parser, name='Boss', guid=GUID_JACK, pbid='boss', groupBits=128)
        client.save()
        return client.id

    def join(self, parser, whois, extra=''):
        original = parser.write
        parser.write = lambda cmd, *a, **kw: whois if cmd == 'auth-whois 3' else original(cmd, *a, **kw)
        parser.server.players['3'] = ('Joe', GUID_JOE, '1.2.3.4', 'RED')
        parser.parseLine('ClientUserinfo: ' + Test_auth_retry.USERINFO + extra)
        return parser.clients.getByCID('3')

    def test_account_claimed_in_the_userinfo(self):
        for whois in ('auth: id: 3 - name: ^7Joe - login:  - notoriety: 0 - level: 0  - ^7no account',
                      'auth: id: 3 - name: ^7Joe - login: joe - notoriety: basic - level: -1', ''):
            for parser in self.each(versions=('42', '43')):
                admin_id = self.admin(parser)
                client = self.join(parser, whois, r'\authl\boss')
                self.assertTrue(client.authed)
                self.assertNotEqual(admin_id, client.id)
                self.assertEqual((0, 'joe' if 'joe' in whois else ''), (client.maxLevel, client.pbid))
                # WHEN the claim comes later
                parser.parseLine('ClientUserinfo: ' + Test_auth_retry.USERINFO + r'\authl\boss2')
                self.assertNotIn('boss', client.pbid)

    def test_account_confirmed_by_the_server(self):
        for parser in self.each(versions=('42', '43')):
            admin_id = self.admin(parser)
            client = self.join(parser, 'auth: id: 3 - name: ^7Joe - login: boss - notoriety: basic - level: -1')
            self.assertEqual((True, admin_id, 128), (client.authed, client.id, client.groupBits))

    def test_name_which_looks_like_an_answer(self):
        for parser in self.each(versions=('42', '43')):
            admin_id = self.admin(parser)
            client = self.join(parser, 'auth: id: 3 - name: ^7a - login: boss - notoriety: 1 - login:  - notoriety: 0'
                                       ' - level: 0  - ^7no account')
            self.assertNotEqual(admin_id, client.id)
            self.assertEqual('', client.pbid)

    def test_answer_about_another_slot(self):
        for parser in self.each(versions=('42', '43')):
            admin_id = self.admin(parser)
            client = self.join(parser, 'auth: id: 1 - name: ^7Boss - login: boss - notoriety: basic - level: -1')
            self.assertNotEqual(admin_id, client.id)


class Test_slot_taken_over_without_disconnect_line(IourtTestCase):

    @staticmethod
    def line(name='Boss', guid=GUID_JOE, ip='1.2.3.4', extra=''):
        return r'ClientUserinfo: 3 \ip\%s:27960\name\%s' % (ip, name) + (r'\cl_guid' + '\\' + guid if guid else '') + extra

    def join_admin(self, parser):
        parser.parseLine(self.line())
        boss = parser.clients.getByCID('3')
        boss.groupBits = 128
        boss.save()
        return boss

    def test_next_player_gets_his_own_identity(self):
        for other in (dict(guid=GUID_JACK, ip='9.9.9.9'), dict(guid=GUID_JACK), dict(guid=None, ip='9.9.9.9'),
                      dict(guid=None)):
            for parser in self.each():
                boss = self.join_admin(parser)
                # WHEN
                parser.parseLine(self.line(name='Evil', **other))
                # THEN
                evil = parser.clients.getByCID('3')
                self.assertIsNot(boss, evil)
                self.assertFalse(boss.connected)
                self.assertEqual(('Evil', 0), (evil.name, evil.maxLevel))
                self.assertNotEqual(boss.id, evil.id)
                self.assertEqual((GUID_JOE, '1.2.3.4'), (boss.guid, boss.ip))

    def test_bot_and_player(self):
        for parser in self.each():
            boss = self.join_admin(parser)
            parser.parseLine(r'ClientUserinfo: 3 \gear\GMIORAA\team\blue\skill\5.000000\name\Chicken')
            bot = parser.clients.getByCID('3')
            self.assertEqual((True, 'BOT3', 0), (bot.bot, bot.guid, bot.maxLevel))
            # the userinfo of a bot is written again on each map
            parser.parseLine(r'ClientUserinfo: 3 \gear\GMIORAA\team\red\skill\5.000000\name\Chicken')
            self.assertIs(bot, parser.clients.getByCID('3'))
            # WHEN a player calls himself like the bot
            parser.parseLine(self.line(guid='BOT3'))
            self.assertIsNot(bot, parser.clients.getByCID('3'))
            self.assertFalse(parser.clients.getByCID('3').bot)
            self.assertFalse(boss.connected)

    def test_same_player(self):
        for parser in self.each():
            boss = self.join_admin(parser)
            for line in (self.line(name='Boss2', extra=r'\gear\GZAAVWT'), self.line(ip='5.5.5.5'),
                         r'ClientUserinfo: 3 \name\Boss3'):  # an incomplete line
                parser.parseLine(line)
                self.assertIs(boss, parser.clients.getByCID('3'))
            self.assertEqual((True, 128, 'Boss3', '5.5.5.5'), (boss.authed, boss.groupBits, boss.name, boss.ip))

    def test_same_player_whose_guid_is_not_his_cl_guid(self):
        # the record found by Frozen Sand account keeps its guid when the cl_guid belongs to another record
        from b3.clients import Client
        for parser in self.each(versions=('42', '43')):
            Client(console=parser, name='Boss', guid='C' * 32, pbid='boss', groupBits=128).save()
            Client(console=parser, name='Old', guid=GUID_JOE).save()
            parser.queryClientFrozenSandAccount = Mock(return_value={'login': 'boss'})
            parser.parseLine(self.line())
            boss = parser.clients.getByCID('3')
            self.assertEqual(('C' * 32, 128), (boss.guid, boss.groupBits))
            parser.parseLine(self.line())
            self.assertIs(boss, parser.clients.getByCID('3'))


class Test_player_without_cl_guid(IourtTestCase):

    def test_guest_who_is_not_stored(self):
        for parser in self.each(versions=('42', '43')):
            stored = parser.storage.getCounts()['clients']
            parser.parseLine(r'ClientUserinfo: 3 \ip\1.2.3.4:27960\name\Joe')
            parser.parseLine(r'ClientUserinfo: 4 \ip\1.2.3.4:27960\name\Jack')
            joe, jack = parser.clients.getByCID('3'), parser.clients.getByCID('4')
            self.assertIsNot(joe, jack)
            for client in joe, jack:
                client.save()
                self.assertEqual((False, 0, 0), (client.authed, client.id, client.maxLevel))
            self.assertEqual(stored, parser.storage.getCounts()['clients'])
            # the same guest on his next lines
            parser.parseLine(r'ClientUserinfo: 3 \ip\1.2.3.4:27960\name\Joe')
            self.assertIs(joe, parser.clients.getByCID('3'))
            # and he can be kicked
            joe.kick('bye')
            self.assertTrue([c for c in parser.server.sent if 'kick' in c and ' 3' in c], parser.server.sent)
            self.assertIsNone(parser.clients.getByCID('3'))

    def test_player_who_sends_an_address_as_cl_guid(self):
        for parser in self.each(versions=('42', '43')):
            parser.parseLine(r'ClientUserinfo: 3 \ip\1.2.3.4:27960\name\Joe')
            parser.parseLine(r'ClientUserinfo: 4 \ip\9.9.9.9:27960\name\Evil\cl_guid\1.2.3.4')
            evil = parser.clients.getByCID('4')
            self.assertEqual(('', False, 0), (evil.guid, evil.authed, evil.id))


class Test_bans(IourtTestCase):

    def test_ban_and_tempban(self):
        for parser in self.each():
            for guid, ban, penalty in ((GUID_JOE, lambda c: c.ban('cheating'), 'Ban'),
                                       (GUID_JACK, lambda c: c.tempban('spam', '', 60), 'TempBan')):
                parser.parseLine(r'ClientUserinfo: 3 \ip\1.2.3.4:27960\name\Joe\cl_guid' + '\\' + guid)
                joe = parser.clients.getByCID('3')
                self.assertTrue(joe.authed)
                del parser.server.sent[:]
                ban(joe)
                self.assertTrue([c for c in parser.server.sent if ' 3' in c or '1.2.3.4' in c], parser.server.sent)
                self.assertEqual(penalty, joe.lastBan.type)
                self.assertIsNone(parser.clients.getByCID('3'))

    def test_ban_by_slot_number(self):
        for parser in self.each():
            parser.ban('3', 'cheating')
            parser.tempban('3', 'spam', 60)
            self.assertEqual(2, len([c for c in parser.server.sent if ' 3' in c]), parser.server.sent)

    def test_guest_is_kicked_instead(self):
        for parser in self.each(versions=('42', '43')):
            for action in ('ban', 'tempban'):
                parser.parseLine(r'ClientUserinfo: 3 \ip\1.2.3.4:27960\name\Joe')
                del parser.server.sent[:]
                getattr(parser, action)(parser.clients.getByCID('3'), 'cheating')
                self.assertTrue([c for c in parser.server.sent if 'kick' in c], parser.server.sent)
                self.assertIsNone(parser.clients.getByCID('3'))


class Test_answer_without_cl_guid(IourtTestCase):

    def join_admin(self, parser):
        parser.pluginsStarted()
        joe = parser.clients.getByCID('2')
        joe.groupBits = 128
        joe.save()
        parser.server.cut = True
        return joe

    def test_same_address(self):
        for parser in self.each(Test_connected_players.PLAYERS):
            joe = self.join_admin(parser)
            parser.unpause()
            self.assertIs(joe, parser.clients.getByCID('2'))
            self.assertEqual((True, GUID_JOE, 128), (joe.authed, joe.guid, joe.groupBits))

    def test_other_address(self):
        for parser in self.each(Test_connected_players.PLAYERS):
            joe = self.join_admin(parser)
            parser.OnClientuserinfo(None, r'2 \ip\9.9.9.9:27960\name\Joe')
            self.assertIsNot(joe, parser.clients.getByCID('2'))
            self.assertEqual(0, parser.clients.getByCID('2').maxLevel)

    def test_log_line(self):
        # it is complete: this is another player behind the same address
        for parser in self.each(Test_connected_players.PLAYERS):
            joe = self.join_admin(parser)
            parser.parseLine(r'ClientUserinfo: 2 \ip\1.2.3.4:27960\name\Joe')
            self.assertIsNot(joe, parser.clients.getByCID('2'))
            self.assertEqual(0, parser.clients.getByCID('2').maxLevel)


class Test_sync(IourtTestCase):

    def test_no_answer_is_not_an_empty_server(self):
        for parser in self.each(Test_connected_players.PLAYERS):
            self.assertTrue(parser.emptySyncIsReliable)
            parser.pluginsStarted()
            joe = parser.clients.getByCID('2')
            self.assertEqual({'2', '4'}, set(parser.sync()))
            # WHEN the server is empty
            parser.server.players = {}
            self.assertEqual({}, parser.sync())
            # WHEN it does not answer, or not with a status
            for answer in ('', None, 'Bad rconpassword.\n'):
                parser.write = Mock(return_value=answer)
                self.assertIsNone(parser.sync())
            self.assertIs(joe, parser.clients.getByCID('2'))


class Test_cl_guid(IourtTestCase):

    def test_only_what_the_game_makes(self):
        for sent in ('1.2.3.4', 'WORLD', 'BOT4', 'A' * 31, 'A' * 33, 'G' * 32, 'A' * 31 + '\u0663'):
            for parser in self.each():
                # GIVEN an admin known by his address (4.1), or by a guid which the game does not make
                from b3.clients import Client
                for guid in {sent, '1.2.3.4'}:
                    Client(console=parser, name='Boss', guid=guid, groupBits=128).save()
                # WHEN
                parser.parseLine(r'ClientUserinfo: 4 \ip\9.9.9.9:27960\name\Evil\cl_guid' + '\\' + sent)
                # THEN he is treated like a player without cl_guid
                evil = parser.clients.getByCID('4')
                self.assertEqual(('9.9.9.9' if parser.gameName == 'iourt41' else '', 0), (evil.guid, evil.maxLevel))

    def test_real_ones(self):
        for guid in (GUID_JOE, '58D4069246865BB5A85F20FB60ED6F65', '58d4069246865bb5a85f20fb60ed6f65'):
            for parser in self.each():
                parser.parseLine(r'ClientUserinfo: 4 \ip\9.9.9.9:27960\name\Joe\cl_guid' + '\\' + guid)
                self.assertEqual(guid, parser.clients.getByCID('4').guid)


class Test_chat_line(IourtTestCase):

    LINES = ('say: %s %s: !hi', 'sayteam: %s %s: !hi', 'saytell: %s 0 %s: !hi')

    def each(self, players=None, versions=VERSIONS):
        for parser in super(Test_chat_line, self).each(players, versions):
            self.now = 1000
            parser.time = lambda: self.now
            parser.queueEvent = Mock()
            # an admin on slot 0
            self.connect(parser, '0', 'Boss', GUID_JOE, '1.2.3.4')
            boss = parser.clients.getByCID('0')
            boss.groupBits = 128
            boss.save()
            yield parser

    @staticmethod
    def connect(parser, slot, name, guid, ip):
        parser.server.players[slot] = (name, guid, ip, 'RED')
        parser.parseLine(r'ClientUserinfo: %s \ip\%s:27960\name\%s\cl_guid\%s' % (slot, ip, name, guid))
        parser.parseLine(r'ClientUserinfoChanged: %s n\%s\t\1' % (slot, name))

    def speaker(self, parser, line):
        """
        Return (slot, name) of the player to whom B3 gives this line, or None.
        """
        parser.queueEvent.reset_mock()
        parser.parseLine(line)
        events = [c[0][0] for c in parser.queueEvent.call_args_list]
        events = [e for e in events if 'SAY' in parser.getEventKey(e.type)]
        for event in events:
            self.assertEqual('!hi', event.data)
        return (events[0].client.cid, events[0].client.name) if events else None

    def test_player_who_left_and_had_the_name_of_an_admin(self):
        for line in self.LINES:
            for parser in self.each():
                self.connect(parser, '5', 'Boss', GUID_JACK, '9.9.9.9')
                self.assertEqual(('5', 'Boss'), self.speaker(parser, line % ('5', 'Boss')))
                # WHEN B3 kicks him while the log has more of his lines
                parser.clients.getByCID('5').kick('bye')
                del parser.server.players['5']
                # THEN
                self.now += 60
                self.assertIsNone(self.speaker(parser, line % ('5', 'Boss')))
                # WHEN someone else is on the slot
                parser.server.players['5'] = ('Jim', 'C' * 32, '7.7.7.7', 'RED')
                self.now += 60
                self.assertIsNone(self.speaker(parser, line % ('5', 'Boss')))

    def test_name_of_an_admin_on_the_slot_of_another_player(self):
        for line in self.LINES:
            for parser in self.each():
                self.connect(parser, '5', 'Jack', GUID_JACK, '9.9.9.9')
                self.assertIsNone(self.speaker(parser, line % ('5', 'Boss')))
                self.assertEqual('Jack', parser.clients.getByCID('5').name)

    def test_lost_rename_line(self):
        for line in self.LINES:
            for parser in self.each():
                self.connect(parser, '5', 'Jack', GUID_JACK, '9.9.9.9')
                jack = parser.clients.getByCID('5')
                parser.server.players['5'] = ('Jack2', GUID_JACK, '9.9.9.9', 'RED')
                self.assertEqual(('5', 'Jack2'), self.speaker(parser, line % ('5', 'Jack2')))
                self.assertIs(jack, parser.clients.getByCID('5'))

    def test_next_player_on_the_slot(self):
        # his join lines were lost: he speaks as himself, not as the admin who was there
        for line in self.LINES:
            for parser in self.each():
                parser.server.players['0'] = ('Evil', GUID_JACK, '9.9.9.9', 'RED')
                # this line only makes B3 look who is there, and the log did not show him yet
                self.assertIsNone(self.speaker(parser, line % ('0', 'Evil')))
                self.assertIsNone(self.speaker(parser, line % ('0', 'Evil')))
                self.connect(parser, '0', 'Evil', GUID_JACK, '9.9.9.9')
                self.assertEqual(('0', 'Evil'), self.speaker(parser, line % ('0', 'Evil')))
                evil = parser.clients.getByCID('0')
                self.assertEqual((GUID_JACK, 0), (evil.guid, evil.maxLevel))

    def test_player_not_known_yet(self):
        for parser in self.each():
            parser.server.players['5'] = ('Jack', GUID_JACK, '9.9.9.9', 'RED')
            self.assertIsNone(self.speaker(parser, 'say: 5 Jack: !hi'))
            self.assertEqual(('5', 'Jack'), self.speaker(parser, 'say: 5 Jack: !hi'))

    def impostor_kicked_and_admin_on_his_slot(self, parser):
        """
        B3 kicks a player with the name of the admin, who then joins on the same slot. B3 did not read these lines yet.
        """
        parser.parseLine('ClientDisconnect: 0')
        self.connect(parser, '5', 'Boss', GUID_JACK, '9.9.9.9')
        parser.clients.getByCID('5').kick('bye')
        parser.server.players = {'5': ('Boss', GUID_JOE, '1.2.3.4', 'RED')}
        self.now += 60

    def admin_joins(self, parser):
        parser.parseLine('ClientDisconnect: 5')
        self.connect(parser, '5', 'Boss', GUID_JOE, '1.2.3.4')

    def test_old_lines_of_a_player_with_the_name_of_the_next_one(self):
        for line in self.LINES:
            for parser in self.each():
                self.impostor_kicked_and_admin_on_his_slot(parser)
                parser.warning = Mock()
                for count in 1, 2, 3:  # the first one makes B3 look up the admin
                    self.assertIsNone(self.speaker(parser, line % ('5', 'Boss')))
                    self.assertEqual(count, parser.warning.call_count)
                    self.now += 60
                self.assertEqual(100, parser.clients.getByCID('5').maxLevel)
                self.admin_joins(parser)
                self.assertEqual(('5', 'Boss'), self.speaker(parser, line % ('5', 'Boss')))
                self.assertEqual(100, parser.clients.getByCID('5').maxLevel)
                self.assertEqual(3, parser.warning.call_count)

    def events(self, parser, line):
        """
        Return the keys of the events of a line which have a player, those of his connection excepted.
        """
        parser.queueEvent.reset_mock()
        parser.parseLine(line)
        events = [c[0][0] for c in parser.queueEvent.call_args_list]
        return [key for key in (parser.getEventKey(e.type) for e in events if e.client)
                if key not in ('EVT_CLIENT_CONNECT', 'EVT_CLIENT_AUTH', 'EVT_CLIENT_TEAM_CHANGE')]

    def test_old_lines_without_a_name(self):
        common = ('ClientBegin: 5', 'Item: 5 ut_item_helmet', 'Item: 5 team_CTF_redflag', 'Bomb was planted by 5',
                  'Bombholder is 5', 'Flag: 5 2: team_CTF_blueflag', 'Kill: 5 7 16: Boss killed Jim by UT_MOD_SPAS',
                  'Hit: 7 5 1 19: Boss hit Jim in the Helmet')
        later = ('Radio: 5 - 7 - 2 - "New Alley" - "hi"', 'Callvote: 5 - "map x"', 'Vote: 5 - 2', 'ClientSpawn: 5',
                 'FlagCaptureTime: 5: 1234', 'ClientJumpRunStarted: 5 - way: 1', 'SurvivorWinner: 5',
                 'ClientSavePosition: 5 - 335.3 - 67.4 - -23.8', 'Freeze: 5 7 16: Boss froze Jim by UT_MOD_SPAS')
        for version in VERSIONS:
            for line in common + (later if version != '41' else ()):
                for parser in self.each(versions=(version,)):
                    for key in ('RADIO', 'CALLVOTE', 'VOTE', 'SPAWN', 'JUMP_RUN_START', 'SURVIVOR_WINNER', 'POS_SAVE',
                                'FREEZE'):
                        parser.Events.createEvent('EVT_CLIENT_' + key, key)
                    parser.Events.createEvent('EVT_FLAG_CAPTURE_TIME', 'time')
                    self.connect(parser, '7', 'Jim', 'C' * 32, '7.7.7.7')
                    self.impostor_kicked_and_admin_on_his_slot(parser)
                    for _ in 1, 2:
                        self.assertEqual([], self.events(parser, line), line)
                    self.admin_joins(parser)
                    self.assertEqual(1, len(self.events(parser, line)), line)

    def test_join_lines_lost(self):
        for parser in self.each():
            self.impostor_kicked_and_admin_on_his_slot(parser)
            line = 'say: 5 Boss: !hi'
            self.assertIsNone(self.speaker(parser, line))
            # WHEN the server shows him soon after, THEN there may still be old lines to read
            self.now += 59
            parser.clients.sync()
            self.assertIsNone(self.speaker(parser, line))
            # WHEN later, but without a clear answer
            self.now += 1
            parser.server.cut = True
            parser.clients.sync()
            self.assertIsNone(self.speaker(parser, line))
            parser.server.cut = False
            parser.clients.sync()
            # THEN
            self.assertEqual(('5', 'Boss'), self.speaker(parser, line))
            self.assertEqual(100, parser.clients.getByCID('5').maxLevel)

    def test_after_a_pause(self):
        for parser in self.each():
            self.impostor_kicked_and_admin_on_his_slot(parser)
            # WHEN the lines of the change are skipped
            parser.unpause()
            # THEN
            self.assertEqual(('5', 'Boss'), self.speaker(parser, 'say: 5 Boss: !hi'))

    def test_colors(self):
        for parser in self.each():
            self.connect(parser, '5', '^1Ja^xck^', GUID_JACK, '9.9.9.9')
            del parser.server.sent[:]
            self.assertIsNotNone(self.speaker(parser, 'say: 5 ^1Ja^xck^: !hi'))
            self.assertEqual([], parser.server.sent)

    def test_rcon_queries_are_limited(self):
        for line in self.LINES:
            for parser in self.each():
                self.connect(parser, '5', 'Jack', GUID_JACK, '9.9.9.9')
                for slot in ('5', '6'):  # a known player and nobody
                    del parser.server.sent[:]
                    for _ in range(10):
                        self.assertIsNone(self.speaker(parser, line % (slot, 'Other')))
                    self.assertEqual(['dumpuser ' + slot], parser.server.sent)
                    self.now += 60
                    self.speaker(parser, line % (slot, 'Other'))
                    self.assertEqual(2, parser.server.sent.count('dumpuser ' + slot))

    def test_name_with_a_blank_which_is_not_a_space(self):
        for blank in '\t\x1f\xa0':
            for line in self.LINES:
                for parser in self.each():
                    name = '0%sBoss' % blank
                    self.connect(parser, '5', name, GUID_JACK, '9.9.9.9')
                    self.assertEqual(('5', name), self.speaker(parser, line % ('5', name)))


class Test_frozen_sand_account_of_a_delayed_log(IourtTestCase):

    def each(self, players=None, versions=('42', '43')):
        from b3.clients import Client
        for parser in super(Test_frozen_sand_account_of_a_delayed_log, self).each(players, versions):
            self.now = 1000
            parser.time = lambda: self.now
            self.accounts = {}
            self.names = {}  # those the game changed
            original = parser.write
            parser.write = lambda cmd, *a, **kw: self.whois(parser, cmd) or original(cmd, *a, **kw)
            Client(console=parser, name='Boss', guid=GUID_JOE, pbid='bossfsa', groupBits=128).save()
            yield parser

    def whois(self, parser, cmd, sent=True):
        if not cmd.startswith('auth-whois '):
            return None
        if sent:
            parser.server.sent.append(cmd)
        slot = cmd.split()[1]
        if slot == 'all':
            return ''.join(self.whois(parser, 'auth-whois ' + s, False).rstrip() + '\n' for s in parser.server.players)
        if slot not in parser.server.players:
            return 'Client %s is not active.' % slot
        name = self.names.get(slot, parser.server.players[slot][0])
        if slot in self.accounts:
            return 'auth: id: %s - name: ^7%s - login: %s - notoriety: serious - level: -1  \n' % (
                slot, name, self.accounts[slot])
        return 'auth: id: %s - name: ^7%s - login:  - notoriety: 0 - level: 0  - ^7no account' % (slot, name)

    @staticmethod
    def join(parser, name, guid=GUID_JACK):
        parser.parseLine(r'ClientUserinfo: 3 \ip\9.9.9.9:27960\name\%s\cl_guid\%s' % (name, guid))
        return parser.clients.getByCID('3')

    def test_answer_about_the_next_player(self):
        for name in ('Evil', 'Boss'):  # the second one copied the name
            for parser in self.each():
                # GIVEN the admin is on the slot, but B3 still reads the line of the player before him
                parser.server.players['3'] = ('Boss', GUID_JOE, '1.2.3.4', 'RED')
                self.accounts['3'] = 'bossfsa'
                evil = self.join(parser, name)
                # THEN
                self.assertEqual((True, 0, ''), (evil.authed, evil.maxLevel, evil.pbid))
                # WHEN B3 asks again later
                self.now += 60
                parser.parseLine('ClientBegin: 3')
                evil = parser.clients.getByCID('3')
                self.assertEqual((GUID_JACK, 0, ''), (evil.guid, evil.maxLevel, evil.pbid))

    def test_account_known_later(self):
        for parser in self.each():
            # GIVEN the admin with a new cl_guid, about whom the server does not answer at first
            self.assertEqual(0, self.join(parser, 'Boss').maxLevel)
            parser.clients.getByCID('3').team = TEAM_BLUE
            parser.server.players['3'] = ('Boss', GUID_JACK, '9.9.9.9', 'RED')
            self.accounts['3'] = 'bossfsa'
            # WHEN
            parser.parseLine('ClientBegin: 3')
            self.assertEqual(0, parser.clients.getByCID('3').maxLevel)
            self.now += 60
            parser.parseLine('ClientBegin: 3')
            # THEN
            boss = parser.clients.getByCID('3')
            self.assertEqual((True, 100, 'bossfsa', TEAM_BLUE), (boss.authed, boss.maxLevel, boss.pbid, boss.team))
            # and that was the last question
            del parser.server.sent[:]
            self.now += 60
            parser.parseLine('ClientBegin: 3')
            self.assertEqual([], parser.server.sent)

    AUTHL = r'\authl\bossfsa\authc\2708'

    def join_before_validation(self, parser, extra=''):
        """
        The admin joins with a new cl_guid, and the server does not know his account yet.
        """
        parser.server.players['3'] = ('Boss', GUID_JACK, '9.9.9.9', 'RED')
        parser.parseLine(r'ClientUserinfo: 3 \ip\9.9.9.9:27960\name\Boss\cl_guid' + '\\' + GUID_JACK + extra)
        self.assertEqual(0, parser.clients.getByCID('3').maxLevel)
        self.now += 5

    def assertBoss(self, parser):
        boss = parser.clients.getByCID('3')
        self.assertEqual((True, 100, 'bossfsa'), (boss.authed, boss.maxLevel, boss.pbid))

    PLAYERS = {'3': ('Boss', GUID_JACK, '9.9.9.9', 'RED'), '4': ('Al', 'C' * 32, '7.7.7.7', 'RED'),
               '5': ('Bob', 'D' * 32, '8.8.8.8', 'BLUE')}

    def queries(self, parser):
        return sorted(c for c in parser.server.sent if c.startswith(('auth-whois', 'dumpuser')))

    def test_queries_for_the_connected_players(self):
        for parser in self.each(self.PLAYERS):
            self.accounts['3'] = 'bossfsa'
            parser.pluginsStarted()
            self.assertBoss(parser)
            self.assertEqual([(True, ''), (True, '')],
                             [(c.authed, c.pbid) for c in map(parser.clients.getByCID, ('4', '5'))])
            # one query per player, and a second answer only about the one with an account
            self.assertEqual(['auth-whois 3', 'auth-whois all', 'dumpuser 3', 'dumpuser 4', 'dumpuser 5'],
                             self.queries(parser))

    def test_one_query_for_a_player_who_joins(self):
        for parser in self.each(self.PLAYERS):
            self.join(parser, 'Boss')
            self.assertEqual(['auth-whois 3'], self.queries(parser))

    def test_player_who_left_after_the_answer_about_all(self):
        # the next one may have his name
        for name in ('Boss', 'Evil'):
            for parser in self.each(self.PLAYERS):
                self.accounts['3'] = 'bossfsa'
                write = parser.write

                def then_changes(cmd, *args, **kwargs):
                    answer = write(cmd, *args, **kwargs)
                    if cmd == 'auth-whois all':
                        parser.server.players['3'] = (name, 'E' * 32, '6.6.6.6', 'RED')
                        self.accounts.clear()
                    return answer
                parser.write = then_changes
                parser.pluginsStarted()
                evil = parser.clients.getByCID('3')
                self.assertEqual((True, 'E' * 32, 0, ''), (evil.authed, evil.guid, evil.maxLevel, evil.pbid))

    def test_account_missing_in_the_answer_about_all(self):
        for parser in self.each(self.PLAYERS):
            self.accounts['3'] = 'bossfsa'
            write = parser.write
            parser.write = lambda cmd, *a, **kw: '' if cmd == 'auth-whois all' else write(cmd, *a, **kw)
            parser.pluginsStarted()
            self.assertBoss(parser)

    def test_account_validated_line(self):
        for parser in self.each():
            self.join_before_validation(parser)
            self.accounts['3'] = 'bossfsa'
            parser.parseLine('AccountValidated: 3 - bossfsa - 6 - "basic"')
            self.assertBoss(parser)

    def test_account_validated_line_is_only_a_hint(self):
        for parser in self.each():
            self.join_before_validation(parser)
            for _ in range(10):
                parser.parseLine('AccountValidated: 3 - bossfsa - 6 - "basic"')
            self.assertEqual(0, parser.clients.getByCID('3').maxLevel)
            # and it does not cause a query each time
            self.assertEqual(2, parser.server.sent.count('auth-whois 3'))
            # WHEN the answer is about the player who is on the slot now
            parser.server.players['3'] = ('Boss', GUID_JOE, '1.2.3.4', 'RED')
            self.accounts['3'] = 'bossfsa'
            self.now += 60
            parser.parseLine('AccountValidated: 3 - bossfsa - 6 - "basic"')
            self.assertEqual((GUID_JACK, 0), (parser.clients.getByCID('3').guid, parser.clients.getByCID('3').maxLevel))
            # WHEN there is nobody
            parser.parseLine('AccountValidated: 7 - bossfsa - 6 - "basic"')

    def test_account_claimed_in_the_userinfo_and_validated_later(self):
        for later in (False, True):
            for parser in self.each():
                self.join_before_validation(parser, '' if later else self.AUTHL)
                if later:
                    parser.parseLine(r'ClientUserinfo: 3 \ip\9.9.9.9:27960\name\Boss\cl_guid' + '\\' + GUID_JACK + self.AUTHL)
                self.accounts['3'] = 'bossfsa'
                self.now += 60
                parser.parseLine('ClientBegin: 3')
                self.assertBoss(parser)

    def test_false_claim(self):
        for parser in self.each():
            self.join_before_validation(parser, self.AUTHL)
            del parser.server.sent[:]
            for _ in range(10):
                self.now += 60
                parser.parseLine(r'ClientUserinfo: 3 \ip\9.9.9.9:27960\name\Boss\cl_guid' + '\\' + GUID_JACK + self.AUTHL)
            self.assertEqual(0, parser.clients.getByCID('3').maxLevel)
            self.assertEqual(3, parser.server.sent.count('auth-whois 3'))

    def test_name_changed_by_the_game(self):
        for parser in self.each():
            parser.server.players['3'] = ('\x01', GUID_JACK, '9.9.9.9', 'RED')
            self.names['3'] = 'UnnamedPlayer'
            self.accounts['3'] = 'bossfsa'
            self.join(parser, '\x01')
            self.assertBoss(parser)

    def test_other_player_between_the_answers(self):
        for parser in self.each():
            # GIVEN the admin leaves after the first answer and the player of the line comes back
            parser.server.players['3'] = ('Boss', GUID_JOE, '1.2.3.4', 'RED')
            self.accounts['3'] = 'bossfsa'
            write = parser.write

            def then_changes(cmd, *args, **kwargs):
                answer = write(cmd, *args, **kwargs)
                if cmd == 'auth-whois 3':
                    parser.server.players['3'] = ('Boss', GUID_JACK, '9.9.9.9', 'RED')
                    self.accounts.clear()
                return answer
            parser.write = then_changes
            self.assertEqual((0, ''), (self.join(parser, 'Boss').maxLevel, parser.clients.getByCID('3').pbid))

    def test_cut_answer_when_the_account_is_known_later(self):
        for parser in self.each():
            self.join_before_validation(parser)
            client = parser.clients.getByCID('3')
            self.accounts['3'] = 'bossfsa'
            parser.server.cut = True
            parser.parseLine('AccountValidated: 3 - bossfsa - 6 - "basic"')
            self.assertIs(client, parser.clients.getByCID('3'))
            self.assertTrue(client.authed)

    def test_server_which_never_answers(self):
        for parser in self.each():
            self.join(parser, 'Joe')
            del parser.server.sent[:]
            for _ in range(10):
                self.now += 60
                parser.parseLine('ClientBegin: 3')
            self.assertEqual(['auth-whois 3'] * 3, parser.server.sent)

    def test_player_without_account(self):
        for parser in self.each():
            parser.server.players['3'] = ('Joe', GUID_JACK, '9.9.9.9', 'RED')
            self.assertTrue(self.join(parser, 'Joe').authed)
            del parser.server.sent[:]
            self.now += 60
            parser.parseLine('ClientBegin: 3')
            self.assertEqual([], parser.server.sent)
