# -*- coding: utf-8 -*-

import logging
import unittest

from unittest.mock import Mock
from b3.config import XmlConfigParser
from b3.parsers.frostbite.abstractParser import AbstractParser
from b3.parsers.frostbite.connection import FrostbiteCommandFailedError
from b3.parsers.moh import MohParser


class Test_ban_and_tempban(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from b3.fake import FakeConsole
        AbstractParser.__bases__ = (FakeConsole,)

    def setUp(self):
        logging.getLogger('output').setLevel(logging.CRITICAL)
        conf = XmlConfigParser()
        conf.loadFromString("<configuration/>")
        self.parser = MohParser(conf)
        self.addCleanup(self.parser.cron.stop)
        self.parser.PunkBuster = None
        self.parser.say = Mock()
        self.joe = self.parser.clients.newClient('Joe', guid='EA_JOE', name='Joe')
        self.commands = []

        def write(cmd, *args, **kwargs):
            self.commands.append(cmd)
            if cmd[0] == 'admin.kickPlayer':
                # the player is gone
                raise FrostbiteCommandFailedError(['PlayerNotFound'])
            return []
        self.parser.write = write
        self.events = []
        self.parser.queueEvent = lambda event, *args: self.events.append(event.type)

    def test_tempban_player_not_connected(self):
        self.joe.cid = None
        self.joe.tempban('spam', duration=10)
        self.assertNotIn('admin.kickPlayer', [c[0] for c in self.commands])
        self.assertIn(self.parser.getEventID('EVT_CLIENT_BAN_TEMP'), self.events)
        self.assertEqual(1, self.joe.numBans)

    def test_tempban_player_already_gone(self):
        self.joe.tempban('spam', duration=10)
        self.assertIn(('admin.kickPlayer', 'Joe', 'spam'), self.commands)
        self.assertEqual(1, self.joe.numBans)

    def test_ban(self):
        self.joe.ban('cheat')
        self.assertEqual([('banList.add', 'guid', 'EA_JOE', 'perm', 'cheat'), ('admin.kickPlayer', 'Joe', 'cheat')],
                         self.commands)
        self.assertIn(self.parser.getEventID('EVT_CLIENT_BAN'), self.events)
        self.assertTrue(self.parser.say.called)
        self.assertEqual(1, self.joe.numBans)
