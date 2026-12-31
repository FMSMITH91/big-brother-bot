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

import logging
import queue
import re
import unittest

from unittest.mock import Mock, patch, call
from b3.clients import Client
from b3.plugins.admin import AdminPlugin
from b3.config import XmlConfigParser
from b3.parsers.frostbite.abstractParser import AbstractParser
from b3.parsers.frostbite.connection import FrostbiteCommandFailedError as CommandFailedError
from functools import reduce


sleep_patcher = None
def setUpModule():
    # 'global' is required: without it the patcher was never stopped and time.sleep stayed mocked for every
    # test run after this module (busy-looping background threads and growing the mock's call list without limit)
    global sleep_patcher
    sleep_patcher = patch("time.sleep")
    sleep_patcher.start()

def tearDownModule():
    global sleep_patcher
    if sleep_patcher:
        sleep_patcher.stop()
        sleep_patcher = None



class ConcretegameParser(AbstractParser):
    gameName = 'thegame'


class AbstractParser_TestCase(unittest.TestCase):
    """
    Test case that is suitable for testing AbstractParser parser specific features
    """

    @classmethod
    def setUpClass(cls):
        from b3.fake import FakeConsole

        AbstractParser.__bases__ = (FakeConsole,)
        # Now parser inheritance hierarchy is :
        # AbstractParser -> FakeConsole -> Parser

    def tearDown(self):
        if hasattr(self, "parser"):
            self.parser.working = False # this tells some parser threads to end


########################################################################################################################
#
#  T E S T    B 3    P A R S E R    A P I    I M P L E M E N T A T I O N
#
########################################################################################################################


class Test_tempban(AbstractParser_TestCase):
    def setUp(self):
        AbstractParser_TestCase.setUp(self)
        log = logging.getLogger('output')
        log.setLevel(logging.NOTSET)

        self.conf = XmlConfigParser()
        self.conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(self.conf)
        self.parser.PunkBuster = None
        self.parser.ban_with_server = True

        self.getMessage_patcher = patch.object(self.parser, "getMessage")
        getMessage_mock = self.getMessage_patcher.start()
        getMessage_mock.return_value = ""

        self.foo = Mock(spec=Client)
        self.foo.cid = 'f00'
        self.foo.guid = 'EA_AAABBBBCCCCDDDDEEEEFFFF00000'
        self.foo.name = 'f00'

    def tearDown(self):
        AbstractParser_TestCase.tearDown(self)
        self.getMessage_patcher.stop()


    def test_kick_having_cid_and_guid(self):
        with patch.object(AbstractParser, 'write') as write_mock:
            # GIVEN
            self.assertTrue(self.foo.cid)
            self.assertTrue(self.foo.guid)

            # WHEN
            self.parser.tempban(self.foo)

            # THEN
            self.assertTrue(write_mock.called)
            write_mock.assert_has_calls([call(('banList.add', 'guid', self.foo.guid, 'seconds', '120', ''))])


    def test_kick_having_no_cid(self):
        with patch.object(AbstractParser, 'write') as write_mock:
            # GIVEN
            self.foo.cid = None
            self.assertFalse(self.foo.cid)

            # WHEN
            self.parser.tempban(self.foo)

            # THEN
            self.assertTrue(write_mock.called)
            write_mock.assert_has_calls([call(('banList.add', 'guid', self.foo.guid, 'seconds', '120', ''))])



class Test_ban(AbstractParser_TestCase):
    def setUp(self):
        AbstractParser_TestCase.setUp(self)
        log = logging.getLogger('output')
        log.setLevel(logging.NOTSET)

        self.conf = XmlConfigParser()
        self.conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(self.conf)
        self.parser.PunkBuster = None
        self.parser.ban_with_server = True

        self.getMessage_patcher = patch.object(self.parser, "getMessage")
        getMessage_mock = self.getMessage_patcher.start()
        getMessage_mock.return_value = ""

        self.foo = Mock(spec=Client)
        self.foo.cid = 'f00'
        self.foo.guid = 'EA_AAABBBBCCCCDDDDEEEEFFFF00000'
        self.foo.name = 'f00'
        self.foo.ip = '11.22.33.44'

    def tearDown(self):
        AbstractParser_TestCase.tearDown(self)
        self.getMessage_patcher.stop()


    def test_kick_having_cid_and_guid(self):
        with patch.object(AbstractParser, 'write') as write_mock:
            # GIVEN
            self.assertTrue(self.foo.cid)
            self.assertTrue(self.foo.guid)

            # WHEN
            self.parser.ban(self.foo)

            # THEN
            self.assertTrue(write_mock.called)
            write_mock.assert_has_calls([call(('banList.add', 'guid', self.foo.guid, 'perm', ''))])


    def test_kick_having_no_cid(self):
        with patch.object(AbstractParser, 'write') as write_mock:
            # GIVEN
            self.foo.cid = None
            self.assertFalse(self.foo.cid)

            # WHEN
            self.parser.ban(self.foo)

            # THEN
            self.assertTrue(write_mock.called)
            write_mock.assert_has_calls([call(('banList.add', 'guid', self.foo.guid, 'perm', ''))])



########################################################################################################################
#
#  T E S T    G A M E    E V E N T S
#
########################################################################################################################
class Test_OnPlayerChat(AbstractParser_TestCase):
    def setUp(self):
        log = logging.getLogger('output')
        log.setLevel(logging.NOTSET)

        self.conf = XmlConfigParser()
        self.conf.loadFromString("""
                <configuration>
                </configuration>
            """)
        self.parser = ConcretegameParser(self.conf)

        self.admin_plugin_mock = Mock(spec=AdminPlugin)
        self.admin_plugin_mock._commands = {}
        self.admin_plugin_mock.cmdPrefix = '!'
        self.admin_plugin_mock.cmdPrefixLoud = '@'
        self.admin_plugin_mock.cmdPrefixBig = '&'
        self.parser.getPlugin = Mock(return_value=self.admin_plugin_mock)

        self.joe = Mock(spec=Client)
        self.parser.getClient = Mock(return_value=self.joe)



    def test_normal_text(self):
        self.assertEqual('foo', self.parser.OnPlayerChat(action=None, data=('joe', 'foo', 'all')).data)
        self.assertEqual('  foo', self.parser.OnPlayerChat(action=None, data=('joe', '  foo', 'all')).data)

    def test_command(self):
        self.assertEqual('!1', self.parser.OnPlayerChat(action=None, data=('joe', '!1', 'all')).data)
        self.assertEqual('!foo', self.parser.OnPlayerChat(action=None, data=('joe', '!foo', 'all')).data)
        self.assertEqual('!!foo', self.parser.OnPlayerChat(action=None, data=('joe', '!!foo', 'all')).data)
        self.assertEqual('@foo', self.parser.OnPlayerChat(action=None, data=('joe', '@foo', 'all')).data)
        self.assertEqual('@@foo', self.parser.OnPlayerChat(action=None, data=('joe', '@@foo', 'all')).data)
        self.assertEqual(r'&foo', self.parser.OnPlayerChat(action=None, data=('joe', r'&foo', 'all')).data)
        self.assertEqual(r'&&foo', self.parser.OnPlayerChat(action=None, data=('joe', r'&&foo', 'all')).data)

    def test_slash_prefix(self):
        self.assertEqual('!1', self.parser.OnPlayerChat(action=None, data=('joe', '/!1', 'all')).data)
        self.assertEqual('!foo', self.parser.OnPlayerChat(action=None, data=('joe', '/!foo', 'all')).data)
        self.assertEqual('@foo', self.parser.OnPlayerChat(action=None, data=('joe', '/@foo', 'all')).data)
        self.assertEqual(r'&foo', self.parser.OnPlayerChat(action=None, data=('joe', r'/&foo', 'all')).data)



########################################################################################################################
#
#  T E S T    P U N K B U S T E R    E V E N T S
#
########################################################################################################################
class Test_OnPBPlayerGuid(AbstractParser_TestCase):
    def setUp(self):
        log = logging.getLogger('output')
        log.setLevel(logging.NOTSET)

        self.conf = XmlConfigParser()
        self.conf.loadFromString("""
                <configuration>
                </configuration>
            """)
        self.parser = ConcretegameParser(self.conf)

        self.event_raw_data = ["punkBuster.onMessage", 'servername: Player GUID Computed 03121513135AAFF(-) (slot #12) 11.22.44.33:1254 Snoopy']
        regex_for_OnPBPlayerGuid = [x for (x, y) in self.parser._punkbusterMessageFormats if y == 'OnPBPlayerGuid'][0]
        self.event_match = Mock(wraps=re.match(regex_for_OnPBPlayerGuid, self.event_raw_data[1]))
        self.event_match.__eq__ = Test_OnPBPlayerGuid.SREMatch_equals

    @staticmethod
    def SREMatch_equals(m1, m2):
        """
        @return True if m1 and m2 could be re.match responses for the same regex and data to match
        """
        if m2 is None:
            return False
        else:
            return m1.groups() == m2.groups()

    def test_OnPBPlayerGuid_is_called(self):
        with patch.object(self.parser, "OnPBPlayerGuid") as OnPBPlayerGuid_mock:
            # WHEN
            self.parser.routeFrostbitePacket(self.event_raw_data)
            # THEN
            OnPBPlayerGuid_mock.assert_called_once_with(self.event_match, self.event_raw_data[1])

    def test_OnPBPlayerGuid_saves_client(self):
        with patch.object(self.parser, "getClient") as getClient_mock:
            # GIVEN
            snoopy = Mock()
            snoopy.guid = 'EA_AAAAAAAABBBBBBBBBBBBBB00000000000012222'
            getClient_mock.return_value = snoopy
            # WHEN
            self.parser.routeFrostbitePacket(self.event_raw_data)
            # THEN
            getClient_mock.assert_called_once_with("Snoopy")
            snoopy.save.assert_called_once_with()





########################################################################################################################
#
#  T E S T    C O N F I G
#
########################################################################################################################



########################################################################################################################
#
#  T E S T    O T H E R    S T U F F
#
########################################################################################################################
class Map_related_TestCase(AbstractParser_TestCase):
    """
    Test case that controls replies given by the parser write method as follow :

    ## mapList.list
    Responds with the maps found on test class properties 'maps'.
    Response contains 5 maps at most ; to get other maps, you have to use the 'StartOffset' command parameter that appears
    from BF3 R12 release.

    ## mapList.getMapIndices
    Responds with the value of the test class property 'map_indices'.

    ## getEasyName
    Responds with whatever argument was passed to it.

    ## getGameMode
    Responds with whatever argument was passed to it.
    """

    maps = (
        ('MP_001 ', 'ConquestLarge0', '2'),
        ('MP_002 ', 'Rush0', '2'),
        ('MP_003 ', 'ConquestLarge0', '2'),
        )
    map_indices = [1, 2]

    def setUp(self):
        self.conf = XmlConfigParser()
        self.conf.loadFromString("""
                <configuration>
                </configuration>
            """)
        self.parser = ConcretegameParser(self.conf)
        self.parser.startup()

        # simulate responses we can expect from the rcon command mapList.list
        def write(data):
            if type(data) in (tuple, list):
                if data[0].lower() == 'maplist.list':
                    offset = 0
                    if len(data) > 1:
                        try:
                            offset = int(data[1])
                        except ValueError:
                            raise CommandFailedError(['InvalidArguments'])
                            # simulate that the Frostbite2 server responds with 5 maps at most for the mapList.list command
                    maps_to_send = self.__class__.maps[offset:offset + 5]
                    return [len(maps_to_send), 3] + list(reduce(tuple.__add__, maps_to_send, tuple()))
                elif data[0].lower() == 'maplist.getmapindices':
                    return self.__class__.map_indices
            return []

        self.parser.write = Mock(side_effect=write)

        self.parser.getEasyName = Mock(side_effect=lambda x: x)
        self.parser.getGameMode = Mock(side_effect=lambda x: x)



class Test_sync_when_player_list_query_fails(AbstractParser_TestCase):
    """
    The Frostbite rcon returns None after its retries: B3 must not consider the server empty and drop every client.
    """

    def setUp(self):
        AbstractParser_TestCase.setUp(self)
        self.conf = XmlConfigParser()
        self.conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(self.conf)
        self.joe = self.parser.clients.newClient('Joe', guid='EA_JOE', name='Joe')

    def test_sync_returns_None(self):
        with patch.object(self.parser, 'write', return_value=None):
            self.assertIsNone(self.parser.sync())

    def test_clients_sync_keeps_clients(self):
        with patch.object(self.parser, 'write', return_value=None):
            self.parser.clients.sync()
        self.assertIs(self.joe, self.parser.clients.getByCID('Joe'))

    def test_getPlayerList_still_returns_a_dict(self):
        with patch.object(self.parser, 'write', return_value=None):
            self.assertDictEqual({}, self.parser.getPlayerList())

    def test_clients_sync_empty_server(self):
        with patch.object(self.parser, 'write', return_value=['2', 'name', 'teamId', '0']):
            self.parser.clients.sync()
        self.assertIsNone(self.parser.clients.getByCID('Joe'))

    def test_clients_sync_player_still_connected(self):
        with patch.object(self.parser, 'write', return_value=['2', 'name', 'teamId', '1', 'Joe', '1']), \
                patch.object(self.parser, 'getTeam', return_value=None):
            self.parser.clients.sync()
        self.assertIs(self.joe, self.parser.clients.getByCID('Joe'))


class Test_run_when_connection_cannot_be_established(AbstractParser_TestCase):

    def test_FrostbiteException_from_FrostbiteConnection_constructor(self):
        from b3.parsers.frostbite.connection import FrostbiteNetworkException
        self.conf = XmlConfigParser()
        self.conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(self.conf)
        self.parser._serverConnection = None
        self.parser.output = Mock()
        self.parser.screen = Mock()
        self.parser.updateDocumentation = Mock()
        self.parser.exitcode = None

        def failing_connection(*args, **kwargs):
            self.parser.working = False  # make run() exit after this attempt
            raise FrostbiteNetworkException('cannot create FrostbiteConnection: connection refused')

        with patch('b3.parsers.frostbite.abstractParser.FrostbiteConnection', side_effect=failing_connection), \
                patch.object(self.parser.config, 'getpath', return_value='b3.log'):
            self.parser.working = True
            self.parser.run()  # must not raise AttributeError: 'NoneType' object has no attribute 'close'
        self.assertIsNone(self.parser._serverConnection)


class Test_ban_is_announced(AbstractParser_TestCase):

    def setUp(self):
        conf = XmlConfigParser()
        conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(conf)
        self.parser.PunkBuster = None
        self.parser.write = Mock(return_value=[])
        self.parser.say = Mock()
        self.parser.queueEvent = Mock()
        self.joe = Mock(spec=Client, cid='Joe', guid='EA_JOE', id=5, exactName='Joe')
        self.joe.name = 'Joe'
        self.admin = Mock(spec=Client, cid='Bob', exactName='Bob')
        self.admin.name = 'Bob'

    def assert_banned_and_announced(self):
        self.parser.write.assert_called_once_with(('banList.add', 'guid', 'EA_JOE', 'perm', 'cheating'))
        self.assertTrue(self.parser.say.called)
        self.assertTrue(self.admin.message.called)
        event = self.parser.queueEvent.call_args[0][0]
        self.assertEqual(self.parser.getEventID('EVT_CLIENT_BAN'), event.type)
        self.assertEqual({'reason': 'cheating', 'admin': self.admin}, event.data)

    def test_connected_player(self):
        self.parser.ban(self.joe, 'cheating', self.admin)
        self.assert_banned_and_announced()

    def test_player_not_connected(self):
        self.joe.cid = None
        self.parser.ban(self.joe, 'cheating', self.admin)
        self.assert_banned_and_announced()

    def test_guid(self):
        self.parser.ban('EA_JOE', 'cheating')
        self.parser.write.assert_called_once_with(('banList.add', 'guid', 'EA_JOE', 'perm', 'cheating'))
        self.assertFalse(self.parser.queueEvent.called)


class Test_sayqueuelistenerworker(AbstractParser_TestCase):

    def test_message_refused_by_the_server_does_not_stop_the_next_ones(self):
        conf = XmlConfigParser()
        conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(conf)
        self.parser.sayqueue = queue.Queue()
        said = []

        def write(cmd):
            if 'too long' in cmd[1]:
                raise CommandFailedError(['TooLongMessage'])
            said.append(cmd)
            self.parser.working = False
        self.parser.write = write
        self.parser.say('too long')
        self.parser.say('hello')
        # WHEN
        self.parser.working = True
        self.parser.sayqueuelistenerworker()
        # THEN
        self.assertEqual(1, len(said))
        self.assertIn('hello', said[0][1])


class Test_getMapsSoundingLike(AbstractParser_TestCase):

    def setUp(self):
        conf = XmlConfigParser()
        conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(conf)
        names = {'Levels/MP_001': 'Panama Canal', 'Levels/MP_003': 'Laguna Alta', 'Levels/MP_009': 'Laguna Preza',
                 'Levels/MP_012': 'Port Valdez'}
        self.parser.getSupportedMaps = Mock(return_value=list(names))
        self.parser.getEasyName = names.get

    def test_one_partial_match_gives_the_level_name(self):
        self.assertEqual(['Levels/MP_012'], self.parser.getMapsSoundingLike('Valdez'))

    def test_several_partial_matches_give_suggestions(self):
        self.assertEqual({'Laguna Alta', 'Laguna Preza'}, set(self.parser.getMapsSoundingLike('Laguna')))


class Test_write_updates_the_health_file(AbstractParser_TestCase):

    def setUp(self):
        conf = XmlConfigParser()
        conf.loadFromString("<configuration/>")
        self.parser = ConcretegameParser(conf)
        self.parser.output = Mock()
        self.parser.health = Mock()

    def test_command_answered_without_data(self):
        self.parser.output.write.return_value = []
        self.parser.write(('admin.say', 'hi', 'all'))
        self.parser.health.record_rcon.assert_called_once_with(reply='OK')

    def test_command_refused(self):
        self.parser.output.write.side_effect = CommandFailedError(['PlayerNotFound'])
        self.assertRaises(CommandFailedError, self.parser.write, ('admin.killPlayer', 'Joe'))
        self.parser.health.record_rcon.assert_called_once_with(reply='OK')

    def test_no_response(self):
        self.parser.output.write.return_value = None
        self.parser.write(('serverInfo',))
        self.parser.health.record_rcon.assert_called_once_with(error='no response')


class Test_client_sequence_numbers(unittest.TestCase):

    def test_sequence_numbers_are_unique_across_threads(self):
        import sys
        import threading
        from b3.parsers.frostbite import protocol
        seen = []
        lock = threading.Lock()

        def worker():
            local = []
            for _ in range(5000):
                packet = protocol.EncodeClientRequest(('admin.say', 'hello', 'all'))
                local.append(protocol.DecodePacket(packet)[2])
            with lock:
                seen.extend(local)

        old_interval = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)
        try:
            threads = [threading.Thread(target=worker) for _ in range(4)]
            [t.start() for t in threads]
            [t.join() for t in threads]
        finally:
            sys.setswitchinterval(old_interval)
        self.assertEqual(len(seen), len(set(seen)))
