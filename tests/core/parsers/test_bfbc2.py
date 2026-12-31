# -*- coding: utf-8 -*-

import logging
import queue
import unittest

from unittest.mock import patch
from b3.config import XmlConfigParser
from b3.parsers.bfbc2 import Bfbc2Parser
from b3.parsers.frostbite.abstractParser import AbstractParser
from b3.parsers.frostbite.connection import FrostbiteCommandFailedError


class Test_saybigqueuelistenerworker(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from b3.fake import FakeConsole
        AbstractParser.__bases__ = (FakeConsole,)

    def test_message_refused_by_the_server_does_not_stop_the_next_ones(self):
        logging.getLogger('output').setLevel(logging.CRITICAL)
        conf = XmlConfigParser()
        conf.loadFromString("<configuration/>")
        parser = Bfbc2Parser(conf)
        self.addCleanup(parser.cron.stop)
        parser.saybigqueue = queue.Queue()
        said = []

        def write(cmd):
            if 'too long' in cmd[1]:
                raise FrostbiteCommandFailedError(['TooLongMessage'])
            said.append(cmd)
            parser.working = False
        parser.write = write
        parser.getCommand = lambda name, **kwargs: ('admin.yell', kwargs['message'])
        parser.saybig('too long')
        parser.saybig('hello')
        with patch('time.sleep'):
            parser.saybigqueuelistenerworker()
        self.assertEqual(1, len(said))
