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

from queue import Queue
from unittest.mock import Mock
from tests.plugins.urtserversidedemo import PluginTestCase
from b3.fake import FakeClient


class Test_demo_manager_shutdown(PluginTestCase):
    CONF = """\
[commands]
startserverdemo = 20
"""

    def setUp(self):
        PluginTestCase.setUp(self)
        self.p.onStartup()
        self.p.stop_recording_all_players = Mock()
        self.joe = FakeClient(self.console, name="Joe", guid="01230123012301230123", groupBits=1)
        self.joe.connects('1')

    def test_shutdown_with_pending_autostop_timer(self):
        # GIVEN a pending auto-stop timer
        self.p.demo_manager._start_autostop_timer(self.joe, 3600)
        timer = self.p.demo_manager._auto_stop_timers[self.joe.guid]
        try:
            # WHEN B3 stops
            self.p.onStop(None)
            # THEN the timer is cancelled and forgotten
            timer.join(2)
            self.assertFalse(timer.is_alive())
            self.assertDictEqual({}, self.p.demo_manager._auto_stop_timers)
        finally:
            timer.cancel()

    def test_autostop_timer_is_daemon(self):
        self.p.demo_manager._start_autostop_timer(self.joe, 3600)
        timer = self.p.demo_manager._auto_stop_timers[self.joe.guid]
        try:
            self.assertTrue(timer.daemon)
        finally:
            timer.cancel()


class Test_demo_starter(PluginTestCase):

    def setUp(self):
        PluginTestCase.setUp(self)
        self.p.onStartup()
        self.joe = FakeClient(self.console, name="Joe", guid="01230123012301230123", groupBits=1)
        self.joe.connects('1')
        self.manager = self.p.demo_manager
        self.playing = False
        self.asked = Queue()
        self.p.start_recording_player = self.start_recording_player

    def start_recording_player(self, *_):
        self.asked.put(True)
        return 'startserverdemo: recording Joe to serverdemos/x.urtdemo' if self.playing else 'client 1 is not active'

    def test_second_request_while_the_player_is_not_active(self):
        # GIVEN two requests, the first one being replaced
        self.manager.take_demo(self.joe)
        first = self.manager._demo_starters[self.joe.guid]
        self.asked.get(timeout=2)
        self.manager.take_demo(self.joe)
        second = self.manager._demo_starters[self.joe.guid]
        self.asked.get(timeout=2)
        first.join(2)
        self.assertFalse(first.is_alive())
        # WHEN the player joins
        self.playing = True
        self.manager.on_player_join(self.joe)
        # THEN the demo is started
        second.join(2)
        self.assertFalse(second.is_alive())
        self.assertDictEqual({}, self.manager._demo_starters)

    def test_cancelled_while_asking_the_server(self):
        # GIVEN
        self.manager.take_demo(self.joe)
        starter = self.manager._demo_starters[self.joe.guid]
        self.assertTrue(starter.daemon)
        self.asked.get(timeout=2)
        original = self.p.start_recording_player

        def disconnect_meanwhile(*args):
            starter.cancel()
            return original(*args)
        self.p.start_recording_player = disconnect_meanwhile
        # WHEN
        self.manager.on_player_join(self.joe)
        # THEN
        starter.join(2)
        self.assertFalse(starter.is_alive())
