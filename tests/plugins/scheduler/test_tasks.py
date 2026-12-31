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

import calendar
import time

from unittest.mock import Mock
from mockito import when
from b3.plugins.scheduler import DaylyTask, HourlyTask
from tests.plugins.scheduler import SchedulerTestCase


class Test_frostbite_tasks(SchedulerTestCase):

    def setUp(self):
        SchedulerTestCase.setUp(self)
        when(self.console).isFrostbiteGame().thenReturn(True)
        when(self.console).getPlugin('tk').thenReturn(Mock(name='tk'))

    def test_task_without_frostbite_command(self):
        # GIVEN a task having only a disable_plugin command on a frostbite game
        self.load_plugin("""<configuration plugin="scheduler">
            <hourly name="no rcon">
                <disable_plugin plugin="tk" />
            </hourly>
        </configuration>""")
        # THEN the task is loaded
        self.assertEqual(1, len(self.p._tasks))
        self.assertIsInstance(self.p._tasks[0], HourlyTask)

    def test_task_with_many_frostbite_commands(self):
        self.load_plugin("""<configuration plugin="scheduler">
            <hourly name="2 commands">
                <frostbite command="admin.say"><arg>hello</arg><arg>all</arg></frostbite>
                <frostbite command="punkBuster.pb_sv_command"><arg>pb_sv_update</arg></frostbite>
            </hourly>
        </configuration>""")
        self.assertEqual(1, len(self.p._tasks))
        self.assertEqual(2, self.p._tasks[0]._init_rcon_commands())

    def test_second_frostbite_command_without_command_attribute(self):
        # every frostbite element must be validated, not only the 1st one
        self.load_plugin("""<configuration plugin="scheduler">
            <hourly name="bad">
                <frostbite command="admin.say"><arg>hello</arg><arg>all</arg></frostbite>
                <frostbite><arg>pb_sv_update</arg></frostbite>
            </hourly>
        </configuration>""")
        self.assertEqual(0, len(self.p._tasks))


class Test_daily_task(SchedulerTestCase):

    def test_daily_task_without_hour(self):
        # GIVEN
        self.load_plugin("""<configuration plugin="scheduler">
            <daily name="midnight">
                <rcon>say hello</rcon>
            </daily>
        </configuration>""")
        # THEN
        self.assertEqual(1, len(self.p._tasks))
        task = self.p._tasks[0]
        self.assertIsInstance(task, DaylyTask)
        self.assertIsNotNone(task.cronTab)

    def test_daily_task_with_hour(self):
        self.load_plugin("""<configuration plugin="scheduler">
            <daily name="3am" hour="3" minutes="30">
                <rcon>say hello</rcon>
            </daily>
        </configuration>""")
        self.assertEqual(1, len(self.p._tasks))



class Test_task_config(SchedulerTestCase):

    def test_task_without_name(self):
        # the name attribute is optional (only used in log messages): this used to raise KeyError
        self.load_plugin("""<configuration plugin="scheduler">
            <hourly>
                <rcon>say hello</rcon>
            </hourly>
        </configuration>""")
        self.assertEqual(1, len(self.p._tasks))
        self.assertTrue(self.p._tasks[0].name)

    def test_restart_tasks_are_per_instance(self):
        p1 = self.load_plugin("""<configuration plugin="scheduler">
            <restart name="r1"><rcon>say restarted</rcon></restart>
        </configuration>""")
        p2 = self.load_plugin("""<configuration plugin="scheduler"/>""")
        self.assertEqual(1, len(p1._restart_tasks))
        self.assertEqual(0, len(p2._restart_tasks))
        for t in p1._tasks:
            t.cancel()


class Test_cron_syntax(SchedulerTestCase):
    """
    The fields of a task have the meaning documented in crontab(5), in the time zone of the B3 main config.
    """
    def runs(self, attributes, start='2026-12-27 00:00', hours=24 * 7, tz='GMT', tag='cron'):
        """
        Return the UTC times ('Sun 07:00') a task runs at, checking every minute from a Sunday.
        """
        when(self.console.config).get('b3', 'time_zone').thenReturn(tz)
        self.load_plugin("""<configuration plugin="scheduler">
            <%s name="t" %s><rcon>say hello</rcon></%s></configuration>""" % (tag, attributes, tag))
        self.assertEqual(1, len(self.p._tasks), 'task not loaded: %s' % attributes)
        first = calendar.timegm(time.strptime(start, '%Y-%m-%d %H:%M'))
        times = [time.gmtime(first + 60 * m) for m in range(hours * 60)]
        return [time.strftime('%a %H:%M', t) for t in times if self.p._tasks[0].cronTab.match(t)]

    def test_day_of_week(self):
        for dow, expected in (('0', ['Sun']), ('7', ['Sun']), ('1', ['Mon']), ('6', ['Sat']), ('1,3', ['Mon', 'Wed']),
                              ('1-5', ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']), ('5-7', ['Sun', 'Fri', 'Sat']),
                              ('0,2-3', ['Sun', 'Tue', 'Wed']), ('*/3', ['Sun', 'Wed', 'Sat']),
                              ('*', ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'])):
            self.assertEqual([d + ' 07:00' for d in expected], self.runs('minutes="0" hour="7" dow="%s"' % dow), dow)

    def test_invalid_day_of_week(self):
        self.load_plugin("""<configuration plugin="scheduler">
            <cron name="t" dow="8"><rcon>say hello</rcon></cron></configuration>""")
        self.assertEqual(0, len(self.p._tasks))

    def test_hour_lists_and_ranges(self):
        self.assertEqual(['Sun 02:00', 'Sun 14:00'], self.runs('minutes="0" hour="2,14"', hours=24))
        self.assertEqual(['Sun 18:30', 'Sun 19:30', 'Sun 20:30'], self.runs('minutes="30" hour="18-20"', hours=24))
        self.assertEqual(['Sun 08:00', 'Sun 10:00', 'Sun 12:00'], self.runs('minutes="0" hour="8-12/2"', hours=24))

    def test_minute_and_day_lists_and_ranges(self):
        self.assertEqual(['Sun 05:10', 'Sun 05:11', 'Sun 05:40'], self.runs('minutes="10-11,40" hour="5"', hours=24))
        self.assertEqual(['Mon 00:00', 'Tue 00:00'], self.runs('minutes="0" hour="0" day="28-29" month="6,12"'))

    def test_time_zone(self):
        # 01:00 on Monday in Paris is still Sunday in UTC
        self.assertEqual(['Sun 00:00'], self.runs('minutes="0" hour="1" dow="0"', tz='CET'))
        self.assertEqual(['Sun 23:30'], self.runs('minutes="30" hour="0" dow="1"', tz='CET'))
        self.assertEqual(['Sun 03:00'], self.runs('hour="22" dow="6"', tz='EST', tag='daily', hours=24))

    def test_half_hour_time_zone(self):
        self.assertEqual(['Sun 21:30'], self.runs('minutes="0" hour="7"', tz='ACST', hours=24))
