# -*- coding: utf-8 -*-
"""
SECURITY: the Quake 3 family logs chat with the player's name only. Names are not unique and may contain ': ', so a line
which fits several connected players must not be given to one of them.
Log formats: G_Say / G_Tell in g_cmds.c of Quake 3 and Wolfenstein: ET ("say: %s: %s\\n" with pers.netname).
"""
import importlib
import logging
import unittest
from unittest.mock import Mock

from b3.config import XmlConfigParser

SAY = 'EVT_CLIENT_SAY'
TEAM = 'EVT_CLIENT_TEAM_SAY'
PM = 'EVT_CLIENT_PRIVATE_SAY'


class Q3FamilyTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from b3.parsers.q3a.abstractParser import AbstractParser
        from b3.fake import FakeConsole
        AbstractParser.__bases__ = (FakeConsole,)
        logging.getLogger('output').setLevel(logging.CRITICAL)

    def make(self, name, write=None):
        conf = XmlConfigParser()
        conf.loadFromString('<configuration><settings name="server"><set name="game_log"/></settings></configuration>')
        parser = getattr(importlib.import_module('b3.parsers.' + name), {'sof2pm': 'Sof2Pm'}.get(name, name.title()) + 'Parser')(conf)
        parser.write = Mock(side_effect=write or (lambda cmd, *a, **k: ''))
        parser.PunkBuster = None
        self.queued = []
        parser.queueEvent = lambda event, expire=10: self.queued.append(event)
        self.addCleanup(setattr, parser, 'working', False)
        self.addCleanup(parser.cron.stop)
        return parser

    def join(self, parser, cid, name, guid=None):
        return parser.clients.newClient(cid, name=name, guid=guid or (cid * 32)[:32], ip='192.0.2.%s' % cid)

    def said(self, parser, line, key=SAY):
        del self.queued[:]
        parser.parseLine(line)
        return [(e.client.cid, e.data) for e in self.queued if e.type == parser.getEventID(key)]


NAME_CHAT = ('q3', 'oa081', 'et', 'etpro', 'sof2', 'sof2pm', 'wop', 'smg', 'smg11')


class Test_chat_identity(Q3FamilyTestCase):

    def test_the_speaker_is_found(self):
        for name in NAME_CHAT:
            parser = self.make(name)
            self.join(parser, '1', '^1Big Bob')
            self.join(parser, '2', 'Joe: x')
            self.assertEqual([('1', '!help me')], self.said(parser, '0:10 say: ^1Big Bob: !help me'), name)
            self.assertEqual([('2', 'a: b')], self.said(parser, '0:10 say: Joe: x: a: b'), name)

    def test_a_copied_name_gets_nobody_s_level(self):
        for name in NAME_CHAT:
            parser = self.make(name)
            self.join(parser, '1', 'Bob')
            copy = self.join(parser, '2', 'Bob')
            for kind in ('say', 'sayteam'):
                for key in (SAY, TEAM):
                    self.assertEqual([], self.said(parser, '0:10 %s: Bob: !kick Joe' % kind, key), name)
            copy.disconnect()
            self.assertEqual([('1', '!kick Joe')], self.said(parser, '0:10 say: Bob: !kick Joe'), name)

    def test_a_name_which_contains_a_chat_line(self):
        for name in NAME_CHAT:
            parser = self.make(name)
            self.join(parser, '1', 'Bob')
            self.join(parser, '2', 'Bob: !kick Joe')
            self.assertEqual([], self.said(parser, '0:10 say: Bob: !kick Joe: x'), name)

    def test_renamed_players(self):
        # an index of names kept the previous owner of a name
        for name in NAME_CHAT:
            parser = self.make(name)
            bob = self.join(parser, '1', 'Bob')
            joe = self.join(parser, '2', 'Joe')
            self.said(parser, '0:10 say: Bob: hi')
            parser.updateClientFromUserinfo(bob, {'name': 'Boss'})
            parser.updateClientFromUserinfo(joe, {'name': 'Bob'})
            self.assertEqual([('2', '!help')], self.said(parser, '0:10 say: Bob: !help'), name)
            # a change of colours only
            parser.updateClientFromUserinfo(bob, {'name': '^1Boss'})
            self.assertEqual([('1', '!help')], self.said(parser, '0:10 say: ^1Boss: !help'), name)
            self.assertEqual([], self.said(parser, '0:10 say: Boss: !help'), name)

    def test_unknown_and_empty(self):
        for name in NAME_CHAT:
            parser = self.make(name)
            self.join(parser, '1', 'Bob')
            for line in ('0:10 say: Nobody: !help', '0:10 say: Bob: ', '0:10 say: World: x'):
                self.assertEqual([], self.said(parser, line), (name, line))

    def test_etlegacy_format(self):
        parser = self.make('et')
        self.join(parser, '1', 'Bob')
        self.assertEqual([('1', '!help')], self.said(parser, '0:10 say: ^7Bob^7: ^2!help'))
        self.join(parser, '2', 'Bob^7: ^2!kick Joe')
        self.assertEqual([], self.said(parser, '0:10 say: ^7Bob^7: ^2!kick Joe^7: ^2x'))

    def test_tell(self):
        for name in ('q3', 'oa081'):
            parser = self.make(name)
            self.join(parser, '1', 'Bob')
            self.join(parser, '2', 'Joe')
            line = '0:10 tell: Bob to Joe: !help 3'
            self.assertEqual([('1', '!help 3')], self.said(parser, line, PM), name)
            self.join(parser, '3', 'Bob')
            self.assertEqual([], self.said(parser, line, PM), name)

    def test_etpro_privmsg(self):
        parser = self.make('etpro')
        self.join(parser, '1', 'xlr8or[*]')
        line = '16:33.29 etpro privmsg: xlr8or[*] to xlr: hi: you'
        self.assertEqual([('1', 'hi: you')], self.said(parser, line, PM))
        self.join(parser, '2', 'xlr8or[*]')
        self.assertEqual([], self.said(parser, line, PM))


class Test_trailing_digits(Q3FamilyTestCase):

    def test_what_the_player_typed_is_kept(self):
        for name in ('q3', 'oa081'):
            parser = self.make(name)
            self.join(parser, '1', 'Bob')
            for text in ('!kick 3', '!map q3dm17', '!tempban joe 30', '!lookup @12', '42'):
                self.assertEqual([('1', text)], self.said(parser, '0:10 say: Bob: ' + text), name)
                self.assertEqual([('1', text)], self.said(parser, '0:10 sayteam: Bob: ' + text, TEAM), name)

    def test_excessive_plus_number_is_removed(self):
        for name in ('q3', 'oa081'):
            parser = self.make(name)
            parser.game.modName = 'excessiveplus'
            self.join(parser, '1', 'Bob')
            self.assertEqual([('1', '!help')], self.said(parser, '0:10 say: Bob: !help12'), name)
