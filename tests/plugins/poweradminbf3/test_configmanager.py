# -*- coding: utf-8 -*-

from unittest.mock import Mock
from b3.config import CfgConfigParser
from b3.plugins.poweradminbf3 import Poweradminbf3Plugin
from tests.plugins.poweradminbf3 import Bf3TestCase


class Test_config_manager_construct_file_names(Bf3TestCase):

    def setUp(self):
        super(Test_config_manager_construct_file_names, self).setUp()
        self.conf = CfgConfigParser()
        self.conf.loadFromString("[configmanager]\nstatus: on")
        self.p = Poweradminbf3Plugin(self.console, self.conf)
        self.p.onLoadConfig()
        self.rounds = ['1', '2']  # last round of the map
        self.maps = ['MP_001', 'ConquestLarge0', '2', 'MP_003', 'RushLarge0', '2']

        def write(cmd, *args, **kwargs):
            if cmd[0] == 'mapList.getRounds':
                return self.rounds
            elif cmd[0] == 'mapList.getMapIndices':
                return ['0', '1']
            elif cmd[0] == 'mapList.list':
                maps = self.maps[int(cmd[1]) * 3:]
                return [str(len(maps) // 3), '3'] + maps
            return []
        self.console.write = Mock(side_effect=write)
        self.console.game._mapName = 'MP_001'
        self.console.game.gameType = 'ConquestLarge0'

    def test_last_round(self):
        self.p.config_manager_construct_file_names()
        self.assertEqual('b3_rushlarge0_mp_003', self.p._next_typeandmap)
        self.assertEqual('b3_rushlarge0', self.p._next_gametype)

    def test_last_round_with_an_empty_rotation(self):
        self.maps = []
        self.p.config_manager_construct_file_names()
        self.assertEqual('b3_conquestlarge0_mp_001', self.p._next_typeandmap)

    def test_more_rounds_to_play(self):
        self.rounds = ['0', '2']
        self.p.config_manager_construct_file_names()
        self.assertEqual('b3_conquestlarge0_mp_001', self.p._next_typeandmap)
