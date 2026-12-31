# -*- coding: utf-8 -*-

from unittest.mock import Mock, patch
from b3.parsers.frostbite.connection import FrostbiteCommandFailedError
from tests.plugins.poweradminbfbc2 import Poweradminbfbc2TestCase


class Test_map_commands(Poweradminbfbc2TestCase):

    def setUp(self):
        Poweradminbfbc2TestCase.setUp(self)
        self.replies = {
            'admin.currentLevel': ['Levels/MP_001'],
            'mapList.list': ['Levels/MP_001', 'Levels/MP_003'],
            'mapList.nextLevelIndex': ['1'],
        }
        self.console.write = Mock(side_effect=lambda cmd: self.replies.get(cmd[0], []))
        self.client = Mock()

    def commands(self):
        return [c[0][0] for c in self.console.write.call_args_list]

    def test_pamaplist(self):
        self.p.cmd_pamaplist('foo.txt', self.client)
        self.assertEqual([('mapList.load', 'foo.txt')], self.commands())

    def test_pamaplist_refused_by_the_server(self):
        self.console.write.side_effect = FrostbiteCommandFailedError(['InvalidArguments'])
        self.p.cmd_pamaplist('foo.txt', self.client)
        self.assertIn('InvalidArguments', self.client.message.call_args[0][0])

    def test_pamapreload(self):
        with patch('time.sleep'):
            self.p.cmd_pamapreload('', self.client)
        self.assertIn(('mapList.append', 'Levels/MP_001'), self.commands())

    def test_pasetnextmap_map_not_in_rotation(self):
        self.console.getMapsSoundingLike = Mock(return_value=['Levels/MP_012'])
        self.console.getEasyName = Mock(return_value='Port Valdez')
        self.p.cmd_pasetnextmap('valdez', self.client, Mock())
        self.assertIn(('mapList.insert', '1', 'Levels/MP_012'), self.commands())
