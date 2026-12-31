# -*- coding: utf-8 -*-
import b3

from unittest.mock import Mock
from mockito import when
from b3.config import CfgConfigParser
from b3.plugins.admin import AdminPlugin
from b3.plugins.netblocker import NetblockerPlugin
from tests import B3TestCase, logging_disabled


class NetblockerTestCase(B3TestCase):

    def setUp(self):
        B3TestCase.setUp(self)
        with logging_disabled():
            self.adminPlugin = AdminPlugin(self.console, '@b3/conf/plugin_admin.ini')
        when(self.console).getPlugin('admin').thenReturn(self.adminPlugin)
        self.errors = []
        self.console.error = lambda msg, *args, **kwargs: self.errors.append(msg % args)

    def load(self, netblock):
        conf = CfgConfigParser()
        conf.loadFromString('[settings]\nnetblock: %s\nmaxlevel: user\n' % netblock)
        self.p = NetblockerPlugin(self.console, conf)
        self.p.onLoadConfig()
        self.p.onStartup()

    def kicked(self, ip, level=0):
        client = Mock(cid='1', ip=ip, maxLevel=level)
        client.name = 'Joe'
        self.p.onPlayerConnect(Mock(client=client))
        self.assertLessEqual(client.kick.call_count, 1)
        return client.kick.called


class Test_blocks(NetblockerTestCase):

    def test_single_address(self):
        self.load('11.22.33.44')
        self.assertTrue(self.kicked('11.22.33.44'))
        self.assertFalse(self.kicked('11.22.33.45'))

    def test_range(self):
        self.load('11.22.33.44 - 11.22.34.10')
        self.assertFalse(self.kicked('11.22.33.43'))
        self.assertTrue(self.kicked('11.22.33.44'))
        self.assertTrue(self.kicked('11.22.34.10'))
        self.assertFalse(self.kicked('11.22.34.11'))

    def test_cidr(self):
        self.load('192.168.100.0/24')
        self.assertTrue(self.kicked('192.168.100.255'))
        self.assertFalse(self.kicked('192.168.101.0'))

    def test_readme_example(self):
        self.load('127.0.0.1, 127.0.0.1-127.0.10.225, 168.0.0.0/8, 127.0/8')
        self.assertEqual([], self.errors)
        self.assertEqual(4, len(self.p._blocks))
        self.assertTrue(self.kicked('127.200.0.1'))
        self.assertTrue(self.kicked('168.1.2.3'))
        self.assertFalse(self.kicked('169.1.2.3'))

    def test_higher_level_is_not_checked(self):
        self.load('11.22.33.44')
        self.assertTrue(self.kicked('11.22.33.44', level=1))
        self.assertFalse(self.kicked('11.22.33.44', level=2))

    def test_nothing_blocked_by_default(self):
        default = CfgConfigParser()
        default.load(b3.getAbsolutePath('@b3/conf/plugin_netblocker.ini'))
        for value in ('', '0.0.0.0', ' , ', default.get('settings', 'netblock')):
            self.load(value)
            self.assertEqual([], self.p._blocks)
            self.assertFalse(self.kicked('11.22.33.44'))
            self.assertFalse(self.kicked('0.0.0.0'))
        self.assertEqual([], self.errors)

    def test_invalid_entries_are_ignored(self):
        invalid = ['11', '11.22', '11.22.33', '11.22.33.', '11.22.33.256', '11.22.33.44.55', '011.22.33.44',
                   '11.22.33.44/8', '11.0.0.0/33', '11.0.0.0/', '/8', '11.22.33.44-11.22.33.43', '11.22.33.44-',
                   '11.22.33.44-55', '11.22.33.44 11.22.33.45', '1_1.22.33.44', 'joe', '2001:db8::/32', '*']
        self.load(', '.join(invalid + ['22.33.44.55']))
        self.assertEqual(['22.33.44.55'], [x[0] for x in self.p._blocks])
        self.assertEqual(len(invalid), len(self.errors))
        self.assertFalse(self.kicked('11.22.33.44'))
        self.assertTrue(self.kicked('22.33.44.55'))

    def test_client_without_usable_address(self):
        self.load('0.0.0.0/0')
        for ip in (None, '', '0.0.0.0', 'bot', '2001:db8::1', '11.22.33'):
            self.assertFalse(self.kicked(ip), ip)
        self.assertTrue(self.kicked('11.22.33.44'))
        self.assertTrue(self.kicked('::ffff:11.22.33.44'))

    def test_reload(self):
        self.load('11.22.33.44')
        self.p.config.set('settings', 'netblock', '22.33.44.55')
        self.p.onLoadConfig()
        self.assertFalse(self.kicked('11.22.33.44'))
        self.assertTrue(self.kicked('22.33.44.55'))
