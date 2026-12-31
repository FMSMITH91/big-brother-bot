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

import threading
import time
import unittest

from unittest.mock import Mock, patch
from b3.config import XmlConfigParser
from b3.fake import FakeConsole
from b3.parsers.ro2 import Ro2Parser

ROW = '''<tr class="even"><td style="background: #8FB9B0;">0</td><td>%s</td><td class="right">52</td><td>1.2.3.4</td>
<td>%s</td><td>%s</td><td class="center">No</td><td class="center">No</td>
<td><input type="hidden" name="playerid" value="%s" /><input type="hidden" name="playerkey" value="k" /></td></tr>'''
BOSS = ('Boss', '0x0110000100000001', '1', '256')
JOE = '0x0110000100000002'


def players_page(*players):
    return '<table id="players" class="grid"><tbody>%s</tbody></table>' % ''.join(ROW % p for p in players)


def chat(name, message):
    return ('<div class="chatmessage"><span class="teamcolor" style="background: #8FB9B0;">&#160;</span>'
            '<span class="username">%s </span>: <span class="message">%s</span></div>' % (name, message))


class Ro2TestCase(unittest.TestCase):

    def setUp(self):
        bases = Ro2Parser.__bases__
        Ro2Parser.__bases__ = (FakeConsole,)
        self.addCleanup(setattr, Ro2Parser, '__bases__', bases)
        conf = XmlConfigParser()
        conf.loadFromString('<configuration><settings name="b3"><set name="logfile">b3.log</set></settings></configuration>')
        self.parser = Ro2Parser(conf)
        self.parser.output = Mock()
        self.parser.screen = Mock()
        self.parser._paused = False
        self.events = []
        patcher = patch.object(self.parser, 'queueEvent', side_effect=self.events.append)
        patcher.start()
        self.addCleanup(patcher.stop)


class Test_chat(Ro2TestCase):

    def setUp(self):
        Ro2TestCase.setUp(self)
        self.page = players_page(BOSS)
        self.web = patch.object(self.parser, 'readwriteweb', side_effect=lambda *args: self.page)
        self.web.start()
        self.addCleanup(self.web.stop)
        self.parser.retrievePlayerList()

    def speakers(self, name, message):
        del self.events[:]
        self.parser._read_queue = []
        self.parser.decode_chat_data(chat(name, message))
        for line in self.parser._read_queue:
            self.parser.handle_chat(line)
        return [e.client.guid for e in self.events if e.type == self.parser.getEventID('EVT_CLIENT_SAY')]

    def test_command(self):
        self.assertEqual([BOSS[1]], self.speakers('Boss', '!help'))

    def test_name_differing_by_case(self):
        self.page = players_page(BOSS, ('boss', JOE, '2', '257'))
        self.assertEqual([JOE], self.speakers('boss', '!help'))
        self.assertEqual([BOSS[1]], self.speakers('Boss', '!help'))

    def test_names_which_look_the_same_in_the_chat(self):
        # the second player joined after the last refresh of the player list
        self.page = players_page(BOSS, ('Boss ', JOE, '2', '257'))
        self.assertEqual([], self.speakers('Boss', '!help'))

    def test_command_when_the_player_list_is_not_available(self):
        self.page = None
        self.assertEqual([], self.speakers('Boss', '!help'))
        self.assertEqual([BOSS[1]], self.speakers('Boss', 'hello'))
        self.assertEqual(1, len(self.parser.clients.getList()))

    def test_first_command_after_coming_back_under_another_player_id(self):
        self.page = players_page((BOSS[0], BOSS[1], '2', '300'))
        self.assertEqual([BOSS[1]], self.speakers('Boss', '!help'))
        self.assertEqual(['300'], [c.cid for c in self.parser.clients.getList()])

    def test_players_who_swapped_ids(self):
        self.page = players_page(BOSS, ('Joe', JOE, '2', '257'))
        self.parser.retrievePlayerList()
        self.page = players_page(BOSS[:3] + ('257',), ('Joe', JOE, '2', '256'))
        self.assertEqual([BOSS[1]], self.speakers('Boss', '!help'))
        self.assertEqual([JOE], self.speakers('Joe', '!help'))


class Test_main_loop(Ro2TestCase):

    def run_for(self, seconds):
        self.parser.exitcode = 0
        self.parser.exiting = threading.Lock()
        with patch.object(self.parser, 'runTick') as tick, patch.object(self.parser, 'stopHealth') as stop, \
                patch.object(self.parser, 'updateDocumentation'):
            thread = threading.Thread(target=self.parser.run, daemon=True)
            thread.start()
            time.sleep(seconds)
            self.parser.working = False
            thread.join(5)
            self.assertFalse(thread.is_alive())
        stop.assert_called_once_with(0)
        return tick

    def test_quiet_server(self):
        with patch.object(self.parser, 'webconnect', return_value=True), \
                patch.object(self.parser, 'readwriteweb', return_value=''):
            self.run_for(2).assert_called_with(reading=True)

    def test_server_not_answering(self):
        with patch.object(self.parser, 'webconnect', return_value=None), \
                patch.object(self.parser, 'readwriteweb', return_value=None):
            self.run_for(2).assert_called_with(reading=False)

    def test_stop_while_the_web_server_is_down(self):
        self.parser.url = 'http://127.0.0.1:1/ServerAdmin'
        with patch('urllib.request.urlopen', side_effect=OSError('refused')):
            self.run_for(1)
