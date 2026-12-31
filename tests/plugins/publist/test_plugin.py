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

import urllib.error

from unittest.mock import patch
from tests import B3TestCase
from b3.plugins.publist import PublistPlugin


class PublistPluginTestCase(B3TestCase):
    def test_load_plugin(self):
        p = PublistPlugin(self.console)
        p.onLoadConfig()
        p.onStartup()


    def heartbeat_tabs(self):
        return [t for t in self.console.cron._tabs.values() if t.command in (self.p.update, self.p.initialUpdate)]

    def test_remove_crontab(self):
        self.console._publicIp = '11.22.33.44'
        self.p = PublistPlugin(self.console)
        self.p.onStartup()
        self.assertEqual(2, len(self.heartbeat_tabs()))
        # WHEN the master server refuses the heartbeat
        error = urllib.error.HTTPError('http://master', 403, 'Forbidden', {}, None)
        with patch('urllib.request.OpenerDirector.open', side_effect=error):
            self.p.sendInfoToMaster('http://master')
        # THEN neither the daily nor the initial heartbeat is still scheduled
        self.assertEqual([], self.heartbeat_tabs())

    def test_initial_heartbeat_keeps_the_daily_one(self):
        self.console._publicIp = '11.22.33.44'
        self.p = PublistPlugin(self.console)
        self.p.onStartup()
        with patch.object(self.p, 'sendInfo') as sendInfo:
            self.p.initialUpdate()
        self.assertEqual(1, sendInfo.call_count)
        self.assertEqual([self.p._cronTab], self.heartbeat_tabs())
