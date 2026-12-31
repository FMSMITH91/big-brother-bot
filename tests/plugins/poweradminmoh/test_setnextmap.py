# -*- coding: utf-8 -*-

import unittest

from unittest.mock import Mock, call
from b3.plugins.poweradminmoh import PoweradminmohPlugin


class Test_cmd_setnextmap(unittest.TestCase):

    def test_map_not_in_rotation(self):
        replies = {'mapList.list': ['levels/mp_01', 'levels/mp_02'], 'mapList.nextLevelIndex': ['1']}
        plugin = Mock()
        plugin.console.write.side_effect = lambda cmd: replies.get(cmd[0], [])
        plugin.console.getMapsSoundingLike.return_value = ['levels/mp_05']
        PoweradminmohPlugin.cmd_setnextmap(plugin, 'kandahar', Mock(), Mock())
        self.assertIn(call(('mapList.insert', '1', 'levels/mp_05')), plugin.console.write.call_args_list)
