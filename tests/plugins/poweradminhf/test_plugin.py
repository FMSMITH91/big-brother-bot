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

from unittest.mock import Mock, patch
from b3.config import CfgConfigParser
from b3.parsers.homefront.protocol import Client as HomefrontClient
from b3.parsers.homefront.rcon import Rcon
from b3.plugins.poweradminhf import PoweradminhfPlugin
from tests import B3TestCase


class Test_poweradminhf(B3TestCase):

    def setUp(self):
        B3TestCase.setUp(self)
        self.admin_plugin = Mock(_commands={})
        self.players = [Mock(cid='joe'), Mock(cid='jack')]
        self.ready = {}
        for c in self.players:
            c.var.side_effect = lambda plugin, key, default=None, c=c: Mock(value=self.ready.get(c.cid, default))
            c.setvar.side_effect = lambda plugin, key, value, c=c: self.ready.__setitem__(c.cid, value)
        # the commands go through the real Homefront rcon module
        self.sent = []
        connection = Mock(spec=HomefrontClient, connected=True)
        connection._send.side_effect = lambda message_type, text: self.sent.append(text.encode('utf-8').decode('utf-8'))
        connection.command.side_effect = lambda text: HomefrontClient.command(connection, text)
        rcon = Rcon(Mock())
        rcon.set_homefront_client(connection)
        console = Mock()
        console.getPlugin.return_value = self.admin_plugin
        console.clients.getList.return_value = self.players
        console.write.side_effect = rcon.write
        self.game = console
        self.p = PoweradminhfPlugin(self.console, CfgConfigParser())
        self.p.console = console
        self.p._adminPlugin = self.admin_plugin

    def test_autobalance(self):
        self.p.cmd_paautobalance('on', Mock())
        self.p.cmd_paautobalance('off', Mock())
        self.assertEqual(['admin SetAutoBalance true', 'admin SetAutoBalance false'], self.sent)

    def test_teambalance_status(self):
        client = Mock()
        self.p._enableTeamBalancer = False
        self.p.cmd_pateambalance('', client)
        client.message.assert_called_once_with('team balancing is off')

    def test_match(self):
        with patch('b3.plugins.poweradminhf.threading.Timer') as timer:
            self.p.cmd_pamatch('on', Mock())
            manager = self.p._matchManager
            manager._checkIfEveryoneIsReady()
            for c in self.players:
                c.message.assert_called_once_with('we are waiting for you. type !ready')
            for c in self.players:
                manager.cmd_ready('', c)  # the last one starts the countdown
            self.assertEqual({'joe': True, 'jack': True}, self.ready)
            self.assertEqual(manager._countDown, timer.call_args[0][1])
            for _ in range(11):
                manager._countDown()
        self.game.saybig.assert_called_with('FIGHT !!!')
        self.assertEqual(['admin RestartMap'], self.sent)
        self.assertFalse(manager.running)
