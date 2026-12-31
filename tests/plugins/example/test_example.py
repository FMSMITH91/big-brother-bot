# -*- coding: utf-8 -*-
"""
The example plugin is meant to be copied: it has to work.
"""
import importlib.util
import os
import b3.config

from mockito import when
from b3.fake import FakeClient
from b3.plugins.admin import AdminPlugin
from tests import B3TestCase, logging_disabled

EXAMPLE = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'examples', 'plugins', 'example')


class Test_example(B3TestCase):

    def setUp(self):
        B3TestCase.setUp(self)
        spec = importlib.util.spec_from_file_location('b3_example_plugin', os.path.join(EXAMPLE, '__init__.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with logging_disabled():
            self.adminPlugin = AdminPlugin(self.console, '@b3/conf/plugin_admin.ini')
            when(self.console).getPlugin('admin').thenReturn(self.adminPlugin)
            self.adminPlugin.onLoadConfig()
            self.adminPlugin.onStartup()
            self.p = module.ExamplePlugin(self.console, b3.config.load(os.path.join(EXAMPLE, 'conf', 'plugin_example.ini')))
            self.p.onLoadConfig()
            self.p.onStartup()
        self.mod = FakeClient(self.console, name='Mod', guid='modguid', groupBits=8)
        self.joe = FakeClient(self.console, name='Joe', guid='joeguid', groupBits=0)
        self.mod.connects('1')
        self.joe.connects('2')
        self.set_cookies(10, 3)

    def set_cookies(self, mod, joe):
        self.mod.setvar(self.p, 'cookies', mod)
        self.joe.setvar(self.p, 'cookies', joe)

    def cookies(self):
        return self.mod.var(self.p, 'cookies').value, self.joe.var(self.p, 'cookies').value

    def test_config(self):
        self.assertTrue(self.p.use_saybig)
        self.assertIn('hello', self.adminPlugin._commands)
        self.assertIn('cookie', self.adminPlugin._commands)

    def test_give_cookies(self):
        self.p.cmd_cookie('joe 4', self.mod)
        self.assertEqual((6, 7), self.cookies())

    def test_cannot_take_cookies(self):
        self.p.cmd_cookie('joe -3', self.mod)
        self.assertEqual((10, 3), self.cookies())

    def test_cannot_give_cookies_to_self(self):
        self.p.cmd_cookie('mod 3', self.mod)
        self.assertEqual((10, 3), self.cookies())

    def test_refill_client_without_cookies(self):
        self.joe.delvar(self.p, 'cookies')
        self.p.scheduled_refill()
        self.assertEqual((11, 1), self.cookies())
