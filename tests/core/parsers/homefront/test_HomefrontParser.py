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

import b3
import b3.clients
import unittest

from b3.parsers.homefront import HomefrontParser
from unittest.mock import Mock, sentinel

 
class Test_HomefrontParser(unittest.TestCase):

    def setUp(self):
        # prepare mocks
        self.mock_parser = Mock(spec=HomefrontParser)
        self.mock_parser._reSteamId64 = HomefrontParser._reSteamId64
        self.mock_parser.onServerKill = HomefrontParser.onServerKill

        self.courgette = Mock(spec=b3.clients.Client, name="courgette")
        self.freelander = Mock(spec=b3.clients.Client, name="freelander")
        
        def getClient(name):
            if name == 'courgette': return self.courgette
            elif name == 'Freelander': return self.freelander
            else: return Mock(spec=b3.clients.Client)
        self.mock_parser.getClient = getClient

        def getByGUID(guid):
            if guid == '12311111111111111': return self.courgette
            elif guid == '12300000000000000': return self.freelander
            else: return Mock(spec=b3.clients.Client)
        self.mock_parser.clients.getByGUID = getByGUID


    def tearDown(self):
        if hasattr(self, "parser"):
            del self.parser.clients
            self.parser.working = False


    def test_unmeaningful_data(self):
        self.assertIsNone(self.mock_parser.onServerKill(self.mock_parser, "qsdf"))


    def test_teamkill_with_names(self):
        self.mock_parser.reset_mock()
        self.courgette.team = self.freelander.team = sentinel.DEFAULT
        self.mock_parser.onServerKill(self.mock_parser, "courgette EXP_Frag Freelander")
        self.assertTrue(self.mock_parser.getEvent.called)
        getEvent_args = self.mock_parser.getEvent.call_args[0]
        self.assertEqual('EVT_CLIENT_KILL_TEAM', getEvent_args[0])
        self.assertEqual('EXP_Frag', getEvent_args[1][1])
        self.assertEqual(self.courgette, getEvent_args[2])
        self.assertEqual(self.freelander, getEvent_args[3])

    def test_teamkill_with_steamid(self):
        self.mock_parser.reset_mock()
        self.courgette.team = self.freelander.team = sentinel.DEFAULT
        self.mock_parser.onServerKill(self.mock_parser, "12311111111111111 EXP_Frag 12300000000000000")
        self.assertTrue(self.mock_parser.getEvent.called)
        getEvent_args = self.mock_parser.getEvent.call_args[0]
        self.assertEqual('EVT_CLIENT_KILL_TEAM', getEvent_args[0])
        self.assertEqual('EXP_Frag', getEvent_args[1][1])
        self.assertEqual(self.courgette, getEvent_args[2])
        self.assertEqual(self.freelander, getEvent_args[3])


    def test_kill_with_names(self):
        self.mock_parser.reset_mock()
        self.mock_parser.onServerKill(self.mock_parser, "courgette EXP_Frag Freelander")
        self.assertTrue(self.mock_parser.getEvent.called)
        getEvent_args = self.mock_parser.getEvent.call_args[0]
        self.assertEqual('EVT_CLIENT_KILL', getEvent_args[0])
        self.assertEqual('EXP_Frag', getEvent_args[1][1])
        self.assertEqual(self.courgette, getEvent_args[2])
        self.assertEqual(self.freelander, getEvent_args[3])

    def test_kill_with_steamid(self):
        self.mock_parser.reset_mock()
        self.mock_parser.onServerKill(self.mock_parser, "12311111111111111 EXP_Frag 12300000000000000")
        self.assertTrue(self.mock_parser.getEvent.called)
        getEvent_args = self.mock_parser.getEvent.call_args[0]
        self.assertEqual('EVT_CLIENT_KILL', getEvent_args[0])
        self.assertEqual('EXP_Frag', getEvent_args[1][1])
        self.assertEqual(self.courgette, getEvent_args[2])
        self.assertEqual(self.freelander, getEvent_args[3])


    def test_suicide_with_names(self):
        self.mock_parser.reset_mock()
        self.mock_parser.onServerKill(self.mock_parser, "courgette EXP_Frag courgette")
        self.assertTrue(self.mock_parser.getEvent.called)
        getEvent_args = self.mock_parser.getEvent.call_args[0]
        self.assertEqual('EVT_CLIENT_SUICIDE', getEvent_args[0])
        self.assertEqual('EXP_Frag', getEvent_args[1][1])
        self.assertEqual(self.courgette, getEvent_args[2])
        self.assertEqual(self.courgette, getEvent_args[3])

    def test_suicide_with_steamid(self):
        self.mock_parser.reset_mock()
        self.mock_parser.onServerKill(self.mock_parser, "12311111111111111 EXP_Frag 12311111111111111")
        self.assertTrue(self.mock_parser.getEvent.called)
        getEvent_args = self.mock_parser.getEvent.call_args[0]
        self.assertEqual('EVT_CLIENT_SUICIDE', getEvent_args[0])
        self.assertEqual('EXP_Frag', getEvent_args[1][1])
        self.assertEqual(self.courgette, getEvent_args[2])
        self.assertEqual(self.courgette, getEvent_args[3])


class Test_names_with_spaces(unittest.TestCase):

    def setUp(self):
        self.parser = Mock(spec=HomefrontParser)
        self.parser.clients = Mock()
        self.parser.clients.getByGUID.return_value = None
        self.parser._server_banlist = {}

    def test_player(self):
        HomefrontParser.onServerPlayer(self.parser, '71897609803318218\n1\nB3 bot\nJohn Doe\n4\n0')
        client = self.parser.clients.newClient.return_value
        self.assertEqual(('John Doe', 'B3 bot', '4'), (client.name, client.clan, client.kills))
        self.assertEqual('John Doe', self.parser.clients.newClient.call_args[0][0])

    def test_ban_item(self):
        HomefrontParser.onServerBan_item(self.parser, 'John Doe 71897609803318218')
        self.assertEqual({'71897609803318218': 'John Doe'}, self.parser._server_banlist)

    def test_ban_added(self):
        HomefrontParser.onServerBan_added(self.parser, 'John Doe 71897609803318218')
        self.assertEqual('71897609803318218', self.parser.storage.getClient.call_args[0][0].guid)

    def test_banned_player_unknown_to_b3(self):
        # the storage raises KeyError for an unknown guid: the ban list was not refreshed then
        self.parser.storage.getClient.side_effect = KeyError
        self.parser.getCommand.side_effect = lambda cmd, **kwargs: kwargs['message']
        HomefrontParser.onServerBan_added(self.parser, 'John Doe 71897609803318218')
        self.parser.error.assert_called_once_with('Cannot find banned client')
        self.assertEqual(1, self.parser.retrieveBanList.call_count)
        HomefrontParser.onServerBan_remove(self.parser, '71897609803318218')
        self.parser.write.assert_called_once_with('71897609803318218 unbanned')
        self.assertEqual(2, self.parser.retrieveBanList.call_count)

    def test_malformed_ban_line(self):
        for line in ('', '71897609803318218', 'John Doe', 'John ' * 5000):
            HomefrontParser.onServerBan_added(self.parser, line)
        self.assertFalse(self.parser.storage.getClient.called)


if __name__ == '__main__':
    unittest.main()

class Test_HomefrontParser_ban_command(unittest.TestCase):

    def setUp(self):
        from b3.parser import Parser
        self.parser = Mock(spec=HomefrontParser)
        self.parser._commands = HomefrontParser._commands
        self.parser.getCommand = lambda cmd, **kwargs: Parser.getCommand(self.parser, cmd, **kwargs)
        self.parser.stripColors = lambda text: text
        self.parser.getMessage.return_value = ''
        self.client = Mock(spec=b3.clients.Client)
        self.client.guid = '12311111111111111'
        self.client.cid = 'courgette'

    def written_command(self):
        self.assertEqual(1, self.parser.write.call_count)
        return self.parser.write.call_args[0][0]

    def test_ban_with_quotes_in_admin_name_and_reason(self):
        admin = Mock(spec=b3.clients.Client)
        admin.name = 'evil" "x'
        HomefrontParser.ban(self.parser, self.client, reason='bye" "admin quit\\', admin=admin)
        cmd = self.written_command()
        # exactly 3 quoted arguments: playerid, admin, reason
        self.assertEqual(6, cmd.count('"'), cmd)
        self.assertEqual('admin kickban "12311111111111111" "evil\' \'x" "[B3] bye\' \'admin quit/"', cmd)

    def test_ban_with_control_chars_in_reason(self):
        admin = Mock(spec=b3.clients.Client)
        admin.name = 'admin'
        HomefrontParser.ban(self.parser, self.client, reason='a\nadmin kickban "x"\r', admin=admin)
        cmd = self.written_command()
        self.assertNotIn('\n', cmd)
        self.assertNotIn('\r', cmd)
        self.assertEqual(6, cmd.count('"'), cmd)

    def test_ban_without_admin(self):
        HomefrontParser.ban(self.parser, self.client, reason='test')
        self.assertEqual('admin kickban "12311111111111111" "B3" "[B3] test"', self.written_command())
