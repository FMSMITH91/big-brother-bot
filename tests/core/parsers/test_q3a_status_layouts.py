# -*- coding: utf-8 -*-
"""
rcon status as the engines print it. The functions below follow SV_Status_f (sv_ccmds.c) of each engine line by line.
"""
from unittest.mock import Mock

from tests.core.parsers.q3_engine_helpers import dumpuser_reply, fake_rcon
from tests.core.parsers.test_q3a_identity_limits import ClockTestCase
from tests.core.parsers.test_q3a_slot_identity import BOSS, EVIL, Server

# (slot, score, ping or client state, name, address)
PLAYERS = (
    (0, 12, 48, 'Boss', '192.0.2.1'),
    (3, -2, 9999, '^1Big Joe^7', '192.0.2.3'),
    (4, 0, 'CONNECTED', 'x 50 10.0.0.1', '192.0.2.4'),
    (7, 0, 'ZOMBIE', ' 12 7', '192.0.2.7'),
    (12, 5, 0, 'Anarki', 'bot'),
    (41, 105, 33, 'a name of twenty 9 9', '2001:db8:0:1:2:3:4:5'),
    (63, 1, 20, 'v6', '2001:db8::9'),
)


def ioquake3(players):
    out = 'map: q3dm17\ncl score ping name            address                                 rate \n' \
          '-- ----- ---- --------------- --------------------------------------- -----\n'
    for slot, score, ping, name, address in players:
        out += '%2i ' % slot + '%5i ' % score
        out += {'CONNECTED': 'CON ', 'ZOMBIE': 'ZMB '}.get(ping) or '%4i ' % ping
        out += name + ' ' * max(1, 16 - len(name))
        out += '^7' + address + ' ' * max(1, 39 - len(address))
        out += ' %5i' % 25000 + '\n'
    return out + '\n'


def quake3(players, colour='^7'):
    out = 'map: q3dm17\nnum score ping name            lastmsg address               qport rate\n' \
          '--- ----- ---- --------------- ------- --------------------- ----- -----\n'
    for slot, score, ping, name, address in players:
        out += '%3i ' % slot + '%5i ' % score
        out += {'CONNECTED': 'CNCT ', 'ZOMBIE': 'ZMBI '}.get(ping) or '%4i ' % ping
        out += name + colour + ' ' * (16 - len(name))
        out += '%7i ' % 50 + address + ' ' * (22 - len(address)) + '%5i' % 1773 + ' %5i' % 25000 + '\n'
    return out + '\n'


def et(players):
    return quake3(players, colour='')


def et_legacy(players):
    out = 'cpu utilization  : 1%\navg response time: 2 ms\nserver time      : 00:01:02\ninternal time    : 123\n' \
          'map              : oasis\n\n' \
          'num score ping name                                lastmsg address               qport rate  lastConnectTime\n' \
          '--- ----- ---- ----------------------------------- ------- --------------------- ----- ----- ---------------\n'
    for slot, score, ping, name, address in players:
        out += '%3i ' % slot + '%5i ' % score
        out += {'CONNECTED': 'CNCT ', 'ZOMBIE': 'ZMBI ', 'DEMO': 'DEMO '}.get(ping) or '%4i ' % ping
        out += '%-35s %7i %-21s %5i %5i %i\n' % (name, 50, address, 1773, 25000, 86)
    return out + '\n'


PORTS = tuple(p[:4] + (p[4] + ':27960' if p[4].startswith('192') else p[4],) for p in PLAYERS)
IPV4 = tuple(p for p in PORTS if '2001' not in p[4])
LAYOUTS = (('q3', ioquake3, PLAYERS), ('oa081', ioquake3, PLAYERS), ('smg11', ioquake3, PLAYERS), ('wop', ioquake3, PLAYERS),
           ('q3', quake3, IPV4), ('et', et, IPV4), ('et', et_legacy, PORTS + ((64, 0, 'DEMO', 'demo', 'bot'),)))


class Test_status_layouts(ClockTestCase):

    def test_rows(self):
        for name, layout, players in LAYOUTS:
            parser = self.make(name)
            rows = parser.parseStatusRows(layout(players))
            self.assertEqual([str(p[0]) for p in players], list(rows), (name, layout))
            for slot, score, _, player, address in players:
                row, case = rows[str(slot)], (name, layout, slot)
                self.assertEqual(player.replace('^7', ''), row['name'].replace('^7', ''), case)
                self.assertEqual(str(score), row['score'], case)
                ip = address.partition(':')[0] if address.startswith('192') else None
                self.assertEqual(ip, row['ip'], case)
                self.assertEqual(None if ip else address, row['local'], case)

    def test_complete(self):
        for name, layout, players in LAYOUTS:
            parser = self.make(name)
            data = layout(players)
            self.assertTrue(parser.isStatusComplete(data), (name, layout))
            self.assertTrue(parser.isStatusComplete(layout(())), (name, layout))
            self.assertFalse(parser.isStatusComplete(data.rstrip()[:-20]), (name, layout))

    def test_player_list(self):
        for name, layout, players in LAYOUTS:
            parser = self.make(name, lambda cmd, *a, **k: layout(players))
            known = parser.getPlayerListForSync()
            self.assertEqual('192.0.2.1', known['0']['ip'], (name, layout))
            self.assertEqual(48, parser.getPlayerPings()['0'], (name, layout))
            self.assertEqual(12, parser.getPlayerScores()['0'], (name, layout))
            parser.write.side_effect = lambda cmd, *a, **k: layout(())
            self.assertEqual({}, parser.getPlayerListForSync(), (name, layout))


class ModernServer(Server):
    """
    The current ioquake3: no port, no qport, and dumpuser takes the slot number.
    """
    def __call__(self, cmd, *args, **kwargs):
        if cmd != 'status' or self.down:
            answer = Server.__call__(self, cmd)
            return answer.replace(':27960', '')
        self.sent.append(cmd)
        return ioquake3([(int(c), 0, 48, p['name'], p['ip'].replace(':27960', ''))
                         for c, p in sorted(self.players.items(), key=lambda i: int(i[0]))])


class Test_modern_server(ClockTestCase):

    def test_chat(self):
        for name in ('q3', 'oa081', 'smg11'):
            self.server = ModernServer()
            self.server.ioq3 = True
            self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
            self.server.add('12', 'Six', EVIL, '2001:db8::9')
            parser = self.make(name, self.write)
            parser.startup()
            parser.joinConnectedPlayers()
            self.assertEqual(BOSS, parser.clients.getByCID('0').guid, name)
            self.assertEqual(EVIL, parser.clients.getByCID('12').guid, name)
            self.now += 30
            parser.parseLine('0:00 InitGame: \\mapname\\x')
            for cid in ('0', '12'):
                self.connect(parser, cid)
            self.now += 30
            for who, cid in (('Boss', '0'), ('Six', '12')):
                self.assertEqual([(cid, '!help')], self.said(parser, '0:10 say: %s: !help' % who), (name, who))

    def test_unknown_layout(self):
        # no answer B3 does not understand may silence the chat for ever
        for name in ('q3', 'et', 'oa081'):
            self.server = Server()
            self.server.ioq3 = name == 'oa081'
            self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
            real = self.server
            parser = self.make(name, lambda cmd, *a, **k: 'slot;who\n0;Boss\n' if cmd == 'status' else real(cmd))
            parser.error = Mock()
            parser.joinConnectedPlayers()
            self.connect(parser, '0')
            for _ in range(5):
                self.now += 30
                parser.parseLine('0:20 Item: 9 x')
            self.assertEqual([('0', '!help')], self.said(parser, '0:10 say: Boss: !help'), name)
            self.assertEqual(1, parser.error.call_count, name)
            self.assertIn('slot;who', parser.error.call_args[0], name)
            # a map change, and a name two players have
            self.connect(parser, '0')
            self.now += 30
            self.assertEqual([('0', '!help')], self.said(parser, '0:10 say: Boss: !help'), name)
            self.server.add('5', 'Boss', EVIL, '192.0.2.66:27960')
            self.connect(parser, '5')
            self.assertEqual([], self.said(parser, '0:10 say: Boss: !help'), name)


class Test_names_dumpuser_finds(ClockTestCase):

    def identified(self, name, status, player):
        self.server = Server()
        players = [{'name': 'Vic', 'ip': '192.0.2.1:27960', 'cl_guid': BOSS},
                   {'name': player, 'ip': '192.0.2.66:27960', 'cl_guid': EVIL}]
        rows = [(i, 0, 48, p['name'], p['ip']) for i, p in enumerate(players)]
        parser = self.make(name, fake_rcon(status(rows), players))
        parser.warning = Mock()
        parser.parseLine('0:01 ClientConnect: 1')
        parser.parseLine('0:01 ClientUserinfoChanged: 1 n\\%s\\t\\1' % player.lstrip(' '))
        for _ in range(30):
            self.now += 20
            parser.parseLine('0:20 Item: 9 x')
        client = parser.clients.getByCID('1')
        warnings = [c[0] for c in parser.warning.call_args_list if 'cannot be identified' in c[0][0]]
        return bool(client and client.guid and EVIL in client.guid), warnings

    def test_spaces_and_other_alphabets(self):
        for name, status in (('q3', quake3), ('et', et), ('et', et_legacy)):
            for player in ('Evil ', ' Evil', '  Ev il ', '\xe9\xe8', '^1\xe9 '):
                self.assertEqual((True, []), self.identified(name, status, player), (name, status, player))

    def test_one_warning_for_a_player_nobody_can_identify(self):
        for name, status in (('q3', quake3), ('et', et)):
            known, warnings = self.identified(name, status, 'Vic')
            self.assertFalse(known)
            self.assertEqual(1, len(warnings), name)
            self.assertEqual(('1', 'Vic', '192.0.2.66'), warnings[0][1:], name)


class Test_guests(ClockTestCase):

    def test_malformed_guid(self):
        for name in ('q3', 'oa081', 'smg11', 'et'):
            self.server = Server()
            self.server.ioq3 = name in ('oa081', 'smg11')
            parser = self.make(name, self.write)
            self.server.add('5', 'Evil', 'junk\\skill\\5', '192.0.2.66:27960')
            self.connect(parser, '5')
            client = parser.clients.getByCID('5')
            self.assertIsNotNone(client, name)
            self.assertFalse(client.bot, name)
            self.assertFalse(client.guid, name)
            self.assertEqual('192.0.2.66', client.ip, name)

    def test_smg(self):
        from unittest.mock import patch
        timers = []
        with patch('b3.parsers.smg.threading.Timer', side_effect=lambda t, f, args=(): timers.append((f, args)) or Mock()):
            parser = self.make('smg', self.write)
            self.addCleanup(parser._counter.clear)
            self.server.add('5', 'Evil', 'junk', '192.0.2.66:27960')
            self.server.add('6', 'Sheriff', '', 'bot')
            for cid in ('5', '6'):
                parser.parseLine('0:01 ClientConnect: ' + cid)
                parser.parseLine('0:01 ClientUserinfoChanged: %s n\\%s\\t\\1' % (cid, self.server.players[cid]['name']))
            for function, args in timers:
                function(*args)
        evil, bot = parser.clients.getByCID('5'), parser.clients.getByCID('6')
        self.assertEqual((False, '192.0.2.66', False), (evil.bot, evil.ip, bool(evil.guid)))
        self.assertTrue(bot.bot)
        # his guid turns up later: the same client gets it, once
        self.server.players['5']['cl_guid'] = EVIL
        for _ in range(4):
            self.now += 60
            parser.parseLine('0:20 Item: 9 x')
        self.assertIs(evil, parser.clients.getByCID('5'))
        self.assertEqual(EVIL, evil.guid)

    def test_wop15_silent_player(self):
        self.server.ioq3 = True
        parser = self.make('wop15', self.write)
        self.server.add('5', 'Evil', EVIL, '192.0.2.66:27960')
        self.connect(parser, '5')
        self.assertEqual(EVIL, parser.clients.getByCID('5').guid)

    def test_guest_is_identified_in_the_parsers_own_form(self):
        for name, guid in (('etpro', BOSS.lower()), ('sof2', BOSS)):
            self.server = Server()
            self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
            real = self.server
            silent = [True]
            parser = self.make(name, lambda cmd, *a, **k: '' if silent[0] and cmd.startswith('dumpuser') else real(cmd))
            parser.discoverPlayers(parser.OnClientuserinfo)
            self.assertFalse(parser.clients.getByCID('0').guid, name)
            silent[0] = False
            for _ in range(5):
                self.now += 30
                parser.parseLine('0:20 Item: 9 x')
            self.assertEqual(guid, parser.clients.getByCID('0').guid, name)

    def test_names_arrive_without_chat(self):
        self.server.add('0', 'Boss', BOSS, '192.0.2.1:27960')
        self.server.down = True
        parser = self.make('q3', self.write)
        parser.joinConnectedPlayers()
        self.server.down = False
        for _ in range(3):
            self.now += 30
            parser.parseLine('0:20 Item: 9 x')
        self.assertEqual([('0', '!help')], self.said(parser, '0:10 say: Boss: !help'))

    def test_address_in_the_userinfo(self):
        # Quake 3 1.32 keeps what the player writes there (SV_UserinfoChanged)
        for false in ('x', '198.51.100.9:1'):
            real = self.server = Server()
            self.server.add('5', 'Evil', EVIL, '192.0.2.66:27960')

            def answer(cmd, *args, **kwargs):
                if cmd.startswith('dumpuser'):
                    return dumpuser_reply({'ip': false, 'name': 'Evil', 'cl_guid': EVIL})
                return real(cmd)
            parser = self.make('q3', answer)
            self.connect(parser, '5')
            client = parser.clients.getByCID('5')
            self.assertEqual((EVIL, '192.0.2.66'), (client.guid, client.ip), false)
            parser.updateClientFromUserinfo(client, {'ip': false})
            self.assertEqual('192.0.2.66', client.ip)


class Test_chat_after_a_map_change(ClockTestCase):

    def test_the_speaker_is_verified_first(self):
        # 32 players, a status without anything which tells the connections apart, and everybody talks
        for level in (0, 128):
            self.server = ModernServer()
            self.server.ioq3 = True
            parser = self.make('q3', self.write)
            for i in range(32):
                self.server.add(str(i), 'P%d' % i, '%032X' % (i + 1), '192.0.2.%d:27960' % (i + 1))
                self.connect(parser, str(i))
                self.now += 60
            parser.clients.getByCID('31').groupBits = level
            self.map_restart(parser)
            start, heard = self.now, False
            while not heard and self.now - start < 60:
                self.now += 0.5
                for i in range(20) if level else ():
                    self.said(parser, '0:12 say: P%d: spam' % i)
                heard = bool(self.said(parser, '0:12 say: P31: !help'))
            self.assertLess(self.now - start, 10, level)

    def test_one_status_verifies_everybody_by_qport(self):
        self.server = Server()
        parser = self.make('q3', lambda cmd, *a, **k: self.write(cmd).replace(':27960', ''))
        for i in range(16):
            self.server.add(str(i), 'P%d' % i, '%032X' % (i + 1), '192.0.2.%d:27960' % (i + 1))
            self.connect(parser, str(i))
            self.now += 60
        for _ in range(2):  # the first time B3 learns the qports of those it did not see in status yet
            self.map_restart(parser)
            for _ in range(20):
                self.now += 20
                parser.parseLine('0:03 Item: 99 x')
            self.assertEqual({}, parser._slotChecks)
        self.map_restart(parser)
        self.now += 60
        parser.parseLine('0:03 Item: 99 x')
        self.assertEqual({}, parser._slotChecks)
        self.assertEqual([], [cmd for cmd in self.server.sent if cmd != 'status'])
        # another player on the slot has another qport
        self.server.add('0', 'P0', EVIL, '192.0.2.1:27960')
        self.write = lambda cmd, *a: self.server(cmd).replace(' 1773', ' 1774')
        self.connect(parser, '0')
        self.now += 60
        parser.parseLine('0:03 Item: 99 x')
        self.assertEqual(EVIL, parser.clients.getByCID('0').guid)
