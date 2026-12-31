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
# ################################################################### #

from b3.config import CfgConfigParser
from b3.cvar import Cvar
from b3.plugins.pingwatch import PingwatchPlugin
from unittest.mock import patch

STATUS = '#  %s 1 "%s" %s %s 67 0 active 20000 11.22.33.44:27005\n'
BOSS = 'STEAM_1:0:33333333'
JOE = 'STEAM_1:0:44444444'


class SourceLogChecks(object):
    """
    Checks shared by the Source engine parsers (CS:GO, Insurgency) on player identities, the status command and maps.
    Mix into the TestCase of the parser (self.parser, self.status_response, self.evt_queue, self.clear_events).
    """

    def log(self, data):
        self.parser.parseLine('L 08/26/2012 - 05:38:36: ' + data)

    def connect_both(self):
        self.status_response = STATUS % ('2', 'Boss', BOSS, '10:00') + STATUS % ('9', 'Joe', JOE, '10:00')
        self.log('"Boss<2><%s><>" entered the game' % BOSS)
        self.log('"Joe<9><%s><>" entered the game' % JOE)
        self.clear_events()

    def events(self, key):
        return [e for e in self.evt_queue if e.type == self.parser.getEventID(key)]

    # ---- identities --------------------------------------------------------------------------------------------------

    def test_chat_with_quotes_and_brackets(self):
        self.connect_both()
        self.log('"Joe<9><%s><CT>" say "i <3 "this" <map>"' % JOE)
        say, = self.events('EVT_CLIENT_SAY')
        self.assertEqual('i <3 "this" <map>', say.data)
        self.assertEqual(JOE, say.client.guid)

    def test_line_with_a_second_identity_is_attributed_to_nobody(self):
        self.connect_both()
        boss = '<2><%s><CT>"' % BOSS
        for data in ('"Joe<9><%s><CT>" say "x%s say "!die"' % (JOE, boss),
                     '"Joe<9><%s><CT>" say_team "x%s say_team "!die"' % (JOE, boss),
                     '"Joe<9><%s><CT>" say "x%s killed "Joe<9><%s><CT>" with "ak47"' % (JOE, boss, JOE),
                     '"x%s say "!die<9><%s><CT>" say "hello"' % (boss, JOE)):  # in the name
            self.clear_events()
            with patch.object(self.parser, 'warning') as warning:
                self.log(data)
            self.assertEqual([], self.evt_queue, data)
            self.assertTrue(warning.called)
        self.assertEqual('Boss', self.parser.clients.getByCID('2').name)

    def test_kick_by_an_admin_in_game(self):
        self.connect_both()
        with patch.object(self.parser.storage, 'getClient', side_effect=lambda c: c):
            self.log('[basecommands.smx] "Boss<2><%s><>" kicked "Joe<9><%s><>" (reason "bye")' % (BOSS, JOE))
        kick, = self.events('EVT_CLIENT_KICK')
        self.assertEqual((JOE, 'bye'), (kick.client.guid, kick.data['reason']))

    def test_user_id_reused_by_somebody_else(self):
        self.connect_both()
        self.status_response = STATUS % ('2', 'New', 'STEAM_1:0:55555555', '00:02')
        self.log('"New<2><STEAM_1:0:55555555><CT>" say "hi"')
        say, = self.events('EVT_CLIENT_SAY')
        self.assertEqual('STEAM_1:0:55555555', say.client.guid)

    def test_player_back_with_a_new_user_id(self):
        self.connect_both()
        self.status_response = STATUS % ('12', 'Boss', BOSS, '00:02')
        self.log('"Boss<12><%s><CT>" say "hi"' % BOSS)
        say, = self.events('EVT_CLIENT_SAY')
        self.assertEqual(('12', BOSS), (say.client.cid, say.client.guid))

    # ---- status ------------------------------------------------------------------------------------------------------

    def test_player_connected_for_more_than_an_hour(self):
        self.connect_both()
        self.status_response = STATUS % ('2', 'Boss', BOSS, '1:00:18') + STATUS % ('9', 'Joe', JOE, '27:03:59')
        self.assertEqual({'2': 67, '9': 67}, self.parser.getPlayerPings())
        self.parser.clients.sync()
        self.assertIsNotNone(self.parser.clients.getByCID('2'))
        self.assertIsNotNone(self.parser.clients.getByCID('9'))

    def test_pingwatch(self):
        self.connect_both()
        plugin = PingwatchPlugin(self.parser, CfgConfigParser())
        plugin._maxPing = 50
        plugin.check()
        self.assertTrue(self.parser.clients.getByCID('2').isvar(plugin, 'highping'))

    def test_sync_empty_server_and_unusable_answer(self):
        self.connect_both()
        self.status_response = 'Unknown command'
        self.assertIsNone(self.parser.getPlayerList())
        self.parser.clients.sync()
        self.assertIsNotNone(self.parser.clients.getByCID('2'))
        self.status_response = 'hostname: test\nplayers : 0 humans, 0 bots (20/0 max)\n#end\n'
        self.assertEqual({}, self.parser.getPlayerList())

    def test_no_answer_to_status(self):
        self.connect_both()
        self.status_response = ''
        self.assertEqual({}, self.parser.getPlayerPings())
        self.parser.clients.sync()
        self.assertIsNotNone(self.parser.clients.getByCID('2'))
        self.log('World triggered "Round_Start"')
        self.log("Gamerules: entering state 'GR_STATE_STARTGAME'")

    # ---- maps --------------------------------------------------------------------------------------------------------

    def test_next_map(self):
        self.parser.sm_plugins = {'Nextmap': ('13', '1.5.0', 'AlliedModders LLC')}
        with patch.object(self.parser, 'getCvar', return_value=Cvar('sm_nextmap', value='market', default='')):
            self.assertEqual('market', self.parser.getNextMap())
            with patch('time.sleep'), patch.object(self.parser.output, 'write', return_value='') as write:
                self.parser.rotateMap()
            self.assertEqual('map market', write.call_args[0][0])

    def test_next_map_unknown(self):
        self.parser.sm_plugins = {}
        with patch.object(self.parser.output, 'write', return_value='') as write:
            self.assertIsNone(self.parser.getNextMap())
            self.parser.rotateMap()
        self.assertEqual([], [c for c in write.call_args_list if c[0][0].startswith('map ')])

    def test_change_map_to_the_map_found(self):
        def answer(cmd, *args, **kwargs):
            return 'PENDING:   (fs) de_dust2.bsp\nPENDING:   (fs) cs_office.bsp\n' if cmd == 'maps *' else ''
        with patch('time.sleep'), patch.object(self.parser.output, 'write', side_effect=answer) as write:
            self.parser.changeMap('dust2')
        self.assertIn('de_dust2', write.call_args[0][0])
