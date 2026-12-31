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

import unittest

from socket import timeout
from unittest.mock import Mock, patch


class Test_sanitize_rcon_arg(unittest.TestCase):

    def test_sanitize(self):
        from b3.parsers.source.rcon import sanitize_rcon_arg
        self.assertEqual("a:b'c d e f", sanitize_rcon_arg('a;b"c\nd\re\x00f'))
        self.assertEqual('', sanitize_rcon_arg(None))
        self.assertEqual('12', sanitize_rcon_arg(12))
        self.assertEqual('étoilé àÄ', sanitize_rcon_arg('étoilé àÄ'))

    def test_quote(self):
        from b3.parsers.source.rcon import quote_rcon_arg
        self.assertEqual('"x\': quit"', quote_rcon_arg('x"; quit'))


class Test_health(unittest.TestCase):

    def setUp(self):
        from b3.parsers.source.rcon import Rcon
        with patch('b3.parsers.source.rcon.SourceRcon'):
            self.console = Mock()
            self.rcon = Rcon(self.console, ('127.0.0.1', 27015), 'pw')
        self.record = self.console.health.record_rcon

    def test_reply(self):
        self.rcon.server.rcon.return_value = 'hostname: x'
        self.assertEqual('hostname: x', self.rcon.write('status'))
        self.record.assert_called_once_with(reply='hostname: x', error=None)

    def test_empty_reply(self):
        self.rcon.server.rcon.return_value = ''
        self.assertIsNone(self.rcon.write('sm_say hi'))
        self.record.assert_called_once_with(reply='ok', error=None)

    def test_failures(self):
        from b3.parsers.source.rcon import SourceRconError
        for error in (timeout('timed out'), SourceRconError('Bad RCON password')):
            self.record.reset_mock()
            self.rcon.server.rcon.side_effect = error
            try:
                self.rcon.write('status')
            except SourceRconError:
                pass
            self.record.assert_called_once_with(reply=None, error=error)
