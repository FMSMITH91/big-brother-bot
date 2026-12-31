# -*- coding: utf-8 -*-
"""
SECURITY: while a CoD player is being authenticated (a timer waits for him in rcon status) his slot may go to somebody
else: neither the first player's guid nor his chat lines may reach the next one.
"""
import importlib
import logging
import unittest
from unittest.mock import Mock, patch

from b3.config import XmlConfigParser
from tests.core.parsers.cod_auth_helpers import CodAuthMixin

HEADER = ('map: mp_toujane\nnum score ping guid   name            lastmsg address               qport rate\n'
          '--- ----- ---- ------ --------------- ------- --------------------- ----- -----\n')
GUIDS = {'cod': ('111111', '222222'), 'cod2': ('111111', '222222'), 'cod4': ('a' * 32, 'b' * 32),
         'cod5': ('111111111', '222222222'), 'cod7': ('1111111', '2222222')}


class CodSlotTestCase(CodAuthMixin, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from b3.parsers.q3a.abstractParser import AbstractParser
        from b3.fake import FakeConsole
        AbstractParser.__bases__ = (FakeConsole,)
        logging.getLogger('output').setLevel(logging.CRITICAL)

    def setUp(self):
        from b3.clients import Client
        self.addCleanup(setattr, Client, 'auth', Client.auth)  # the CoD4 parser patches it for good

    def make(self, name):
        conf = XmlConfigParser()
        conf.loadFromString('<configuration><settings name="server"><set name="game_log"/></settings></configuration>')
        self.console = getattr(importlib.import_module('b3.parsers.' + name), name.title() + 'Parser')(conf)
        self.status = ''
        self.setUpAuthQueue('')
        self.console.write = lambda cmd, *a, **k: HEADER + self.status if cmd == 'status' else ''
        if name == 'cod7':
            patcher = patch('b3.parsers.cod7.Timer', side_effect=self._timer)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.console._counter.clear()
        self.addCleanup(self.console.cron.stop)

    def row(self, guid, name):
        self.status = '  3     0   29 %s %s^7                 50 192.0.2.9:28960      6597  5000\n' % (guid, name)

    def one_timer(self):
        function, args = self.timers.pop(0)
        function(*args)


class Test_slot_identity(CodSlotTestCase):

    def test_slot_taken_by_another_player(self):
        for quit_line in (True, False):  # without: the game server was restarted
            for name, (boss, evil) in GUIDS.items():
                self.make(name)
                self.console.parseLine('0:01 J;%s;3;Boss' % boss)
                self.one_timer()  # not in status yet: tried again later
                self.console.parseLine('0:02 say;%s;3;Boss;!first' % boss)
                if quit_line:
                    self.console.parseLine('0:04 Q;%s;3;Boss' % boss)
                self.console.parseLine('0:05 J;%s;3;Evil' % evil)
                self.row(evil, 'Evil')
                self.one_timer()
                client = self.console.clients.getByCID('3')
                self.assertNotEqual(boss, client.guid if client else None, name)
                self.run_timers()
                self.assertEqual(evil, self.console.clients.getByCID('3').guid, name)
                self.assertEqual([], self.events('EVT_CLIENT_SAY'), name)

    def test_chat_of_a_player_without_a_valid_guid(self):
        for name, (boss, evil) in GUIDS.items():
            self.make(name)
            self.row('0', 'Evil')
            self.console.parseLine('0:01 say;0;3;Evil;!putgroup evil superadmin')
            self.run_timers()
            self.assertIsNone(self.console.clients.getByCID('3'), name)
            self.console.parseLine('0:02 Q;0;3;Evil')
            self.row(boss, 'Boss')
            self.console.parseLine('0:05 J;%s;3;Boss' % boss)
            self.run_timers()
            self.assertEqual(boss, self.console.clients.getByCID('3').guid, name)
            self.assertEqual([], self.events('EVT_CLIENT_SAY'), name)


class Test_smokin_guns(CodSlotTestCase):

    def test_slot_taken_by_another_player(self):
        self.make('smg')
        self.console.write = lambda cmd, *a, **k: ''
        with patch('b3.parsers.smg.threading.Timer', side_effect=self._timer):
            self.console.parseLine('0:01 ClientUserinfoChanged: 3 n\\Boss\\t\\1\\guid\\' + 'B' * 32)
            self.one_timer()
            self.console.parseLine('0:02 ClientDisconnect: 3')
            self.console.parseLine('0:03 ClientUserinfoChanged: 3 n\\Evil\\t\\1\\guid\\' + 'E' * 32)
            self.console.getPlayerList = Mock(return_value={'3': {'ip': '192.0.2.9'}})
            self.one_timer()
            self.assertIsNone(self.console.clients.getByCID('3'))
            self.run_timers()
        self.assertEqual('E' * 32, self.console.clients.getByCID('3').guid)


class Test_cod4_auth(CodSlotTestCase):

    def test_database_errors(self):
        from b3.clients import Client
        self.make('cod4')
        client = Client(console=self.console, cid='3', name='Joe', guid='a' * 32, ip='192.0.2.9')
        for method, error in (('getClient', RuntimeError), ('setClient', RuntimeError)):
            with patch.object(self.console.storage, method, side_effect=error('gone')):
                try:
                    self.assertFalse(client.auth())
                except RuntimeError:
                    pass
            self.assertFalse(client.authed, method)
            self.assertFalse(client.authorizing, method)
            self.assertEqual(0, client.id)
        self.assertTrue(client.auth())
        self.assertTrue(client.id)


class Test_unban_without_an_admin(CodSlotTestCase):

    def test_punkbuster(self):
        for name in ('cod', 'cod4', 'cod5'):
            self.make(name)
            client = self.console.clients.newClient('3', name='Joe', guid='a' * 32, pbid='a' * 32, ip='192.0.2.9')
            self.console.PunkBuster = Mock()
            self.console.PunkBuster.unBanGUID.return_value = 'unbanned'
            self.console.unban(client, admin=None, silent=True)
            admin = self.console.clients.newClient('4', name='Boss', guid='b' * 32, ip='192.0.2.4')
            admin.message = Mock()
            self.console.unban(client, admin=admin, silent=True)
            self.assertEqual(1, admin.message.call_count, name)
