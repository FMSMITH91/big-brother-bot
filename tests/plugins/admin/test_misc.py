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

from unittest.mock import Mock, patch
from b3.clients import Client, Group
from b3.fake import FakeClient
from tests.plugins.admin import Admin_TestCase, Admin_functional_test


class Test_parseUserCmd(Admin_TestCase):

    def setUp(self):
        Admin_TestCase.setUp(self)
        self.init()

    @unittest.expectedFailure
    def test_clientinfo_bad_arg(self):
        self.assertIsNone(self.p.parseUserCmd(None))

    def test_clientinfo_empty_arg(self):
        self.assertIsNone(self.p.parseUserCmd(''))

    def test_clientinfo_only_1_arg(self):
        self.assertEqual(('someone', None), self.p.parseUserCmd('someone'))
        # see https://github.com/xlr8or/big-brother-bot/issues/54
        self.assertIsNone(self.p.parseUserCmd('someone', req=True))

    def test_clientinfo_2_args(self):
        self.assertEqual(('someone', 'param1'), self.p.parseUserCmd('someone param1'))
        self.assertEqual(('someone', 'param1'), self.p.parseUserCmd('someone param1', req=True))

    def test_clientinfo_3_args(self):
        self.assertEqual(('someone', 'param1 param2'), self.p.parseUserCmd('someone param1 param2'))
        self.assertEqual(('someone', 'param1 param2'), self.p.parseUserCmd('someone param1 param2', req=True))

    def test_clientinfo_int(self):
        self.assertEqual(('45', None), self.p.parseUserCmd('45'))
        self.assertEqual(('45', None), self.p.parseUserCmd("'45'"))
        self.assertEqual(('45', 'some param'), self.p.parseUserCmd("'45' some param"))


class Test_getGroupLevel(Admin_TestCase):

    def setUp(self):
        Admin_TestCase.setUp(self)
        self.init()

    def test_nominal(self):
        for test_data, expected in list({
            'NONE': 'none',
            '0': 0,
            '1': 1,
            'guest': 0,
            'user': 1,
            'reg': 2,
            'mod': 20,
            'admin': 40,
            'fulladmin': 60,
            'senioradmin': 80,
            'superadmin': 100,
            '1-20': '1-20',
            '40-20': '40-20',
            'user-admin': '1-40',
        }.items()):
            result = self.p.getGroupLevel(test_data)
            if expected != result:
                self.fail("%r, expecting %r but got %r" % (test_data, expected, result))

    def test_failures(self):
        self.p.error = Mock()
        for test_data in ('foo', 'mod-foo', 'foo-mod'):
            self.assertFalse(self.p.getGroupLevel(test_data))
            assert self.p.error.called


class Test_spell_checker(Admin_functional_test):

    def setUp(self):
        Admin_functional_test.setUp(self)
        self.init()
        self.joe.connects(0)

    def test_existing_command(self):
        self.joe.says('!map')
        self.assertEqual(['You must supply a map to change to'], self.joe.message_history)

    def test_misspelled_command(self):
        self.joe.says('!mip')
        self.assertEqual(['Unrecognized command mip. Did you mean !map?'], self.joe.message_history)

    def test_unrecognized_command(self):
        self.joe.says('!qfsmlkjazemlrkjazemrlkj')
        self.assertEqual(['Unrecognized command qfsmlkjazemlrkjazemrlkj'], self.joe.message_history)

    def test_existing_command_loud(self):
        self.joe.says('@map')
        self.assertEqual(['You must supply a map to change to'], self.joe.message_history)

    def test_misspelled_command_loud(self):
        self.joe.says('@mip')
        self.assertEqual(['Unrecognized command mip. Did you mean @map?'], self.joe.message_history)

    def test_unrecognized_command_loud(self):
        self.joe.says('@qfsmlkjazemlrkjazemrlkj')
        self.assertEqual(['Unrecognized command qfsmlkjazemlrkjazemrlkj'], self.joe.message_history)

    def test_existing_command_private(self):
        self.joe.says('/map')
        self.assertEqual(['You must supply a map to change to'], self.joe.message_history)

    def test_misspelled_command_private(self):
        self.joe.says('/mip')
        self.assertEqual(['Unrecognized command mip. Did you mean /map?'], self.joe.message_history)

    def test_unrecognized_command_private(self):
        self.joe.says('/qfsmlkjazemlrkjazemrlkj')
        self.assertEqual(['Unrecognized command qfsmlkjazemlrkjazemrlkj'], self.joe.message_history)


class Test_command_from_unauthenticated_player(Admin_functional_test):
    """
    Round 3b live test (2026-11-18, vanilla ET): a command from a player not authenticated yet raised
    "TypeError: '>' not supported between instances of 'tuple' and 'int'" (command.level is a (min, max) tuple), so the
    player got no answer at all.
    """

    def setUp(self):
        Admin_functional_test.setUp(self)
        self.init()
        self.joe.connects(0)
        self.joe.authed = False
        patcher = patch.object(self.console.clients, 'authorizeClients')
        self.authorize = patcher.start()
        self.addCleanup(patcher.stop)

    def test_is_told_to_wait_for_authentication(self):
        with patch.object(self.p, 'error') as error:
            self.joe.says('!map')
        error.assert_not_called()
        self.assertEqual(['Please try your command after you have been authenticated'], self.joe.message_history)
        self.authorize.assert_called_once()

    def test_guest_command_is_denied_too(self):
        # deny by default (OWASP A01): no command at all before authentication
        self.joe.says('!help')
        self.assertEqual(['Please try your command after you have been authenticated'], self.joe.message_history)


class Test_iamgod_needs_an_identified_player(Admin_functional_test):
    """
    SECURITY, round 3c (2026-11-18, vanilla ET): a player with a missing cl_guid (not authenticated, empty guid) typed
    !iamgod and was saved as the super admin (guid ''), which disabled !iamgod for the real owner.
    """

    def setUp(self):
        Admin_functional_test.setUp(self)
        self.init()
        patcher = patch.object(self.console.clients, 'authorizeClients')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.superadmin = self.console.storage.getGroup(Group(keyword='superadmin'))
        self.bad = FakeClient(self.console, name="BadGuid", exactName="BadGuid", guid="", groupBits=0)
        self.bad.connects(3)
        self.bad.authed = False

    def test_unauthenticated_empty_guid_cannot_become_superadmin(self):
        self.bad.says('!iamgod')
        self.assertFalse(self.bad.inGroup(self.superadmin))
        self.assertEqual([], self.console.clients.lookupSuperAdmins())

    def test_cmd_iamgod_refuses_even_when_called_directly(self):
        # defence in depth: the command itself checks, whatever path reaches it
        self.p.cmd_iamgod('', self.bad, self.p._commands['iamgod'])
        self.assertFalse(self.bad.inGroup(self.superadmin))
        self.assertIn('Please try your command after you have been authenticated', self.bad.message_history)

    def test_authenticated_but_no_guid_is_refused(self):
        self.bad.authed = True
        self.p.cmd_iamgod('', self.bad, self.p._commands['iamgod'])
        self.assertFalse(self.bad.inGroup(self.superadmin))

    def test_identified_player_can_still_use_it(self):
        self.mike.connects(1)
        self.mike.says('!iamgod')
        self.assertTrue(self.mike.inGroup(self.superadmin))

    def test_admin_cannot_change_groups_of_an_unidentified_player(self):
        self.joe.connects(0)
        for command in ('!putgroup BadGuid reg', '!makereg BadGuid', '!mask reg BadGuid', '!ungroup BadGuid reg'):
            self.joe.clearMessageHistory()
            self.joe.says(command)
            self.assertIn('BadGuid is not authenticated yet: try again later', self.joe.message_history, command)
        self.assertEqual(0, self.bad.groupBits)
        self.assertEqual(0, self.bad.maskLevel)


class Test_unidentified_target(Admin_functional_test):

    def setUp(self):
        Admin_functional_test.setUp(self)
        self.init()
        self.joe.connects(0)

    def test_ban_players_without_guid(self):
        # a client record with an empty guid was saved for the 1st one: the 2nd one could not be banned
        for command, method in (('!ban', 'tempban'), ('!permban', 'ban')):
            for cid in ('1', '2'):
                player = FakeClient(self.console, name='NoGuid%s' % cid, guid='')
                player.connects(cid)
                with patch.object(self.console, method) as ban:
                    self.joe.says('%s %s cheater' % (command, cid))
                self.assertEqual(1, ban.call_count, (command, cid))
                self.assertEqual(0, player.id)

    def test_ban_still_removes_the_groups(self):
        self.mike.connects('1')
        self.mike.says('hi')
        self.joe.says('!permban 1 cheater')
        self.assertEqual(0, self.console.storage.getClient(Client(id=self.mike.id)).groupBits)

    def test_no_spelling_suggestion_before_authentication(self):
        player = FakeClient(self.console, name='NoGuid', guid='')
        player.connects('1')
        with patch.object(self.p, 'get_cmdSoundingLike', return_value='help') as spell:
            player.says('!hlep')
            self.assertEqual(0, spell.call_count)
            self.assertEqual(['Unrecognized command hlep'], player.message_history)
            self.joe.says('!hlep')
            self.assertEqual(1, spell.call_count)


class Test_command_arguments(Admin_functional_test):

    def setUp(self):
        Admin_functional_test.setUp(self)
        self.init()
        self.joe.connects('0')
        self.mike.connects('4')

    def test_putgroup_and_ungroup_with_a_slot_number(self):
        self.joe.says('!putgroup 4 mod')
        self.assertEqual(8, self.mike.groupBits)
        self.joe.says('!ungroup 4 mod')
        self.assertEqual(0, self.mike.groupBits)

    def test_missing_argument(self):
        for command in ('!notice 4', '!runas 4'):
            self.joe.clearMessageHistory()
            self.joe.says(command)
            self.assertEqual(['Invalid parameters'], self.joe.message_history, command)
        self.assertEqual(0, self.console.storage.numPenalties(self.mike, 'Notice'))

    def test_mask_as_guest(self):
        # mask level 0 is "not masked"
        self.joe.says('!mask reg')
        self.joe.clearMessageHistory()
        self.joe.says('!mask guest')
        self.assertEqual(['Cannot mask as Guest: choose a group of level 1 or higher'], self.joe.message_history)
        self.assertEqual(2, self.joe.maskLevel)


class Test_offline_target(Admin_functional_test):
    """
    Groups and mask levels of a player who is not connected (@id): his database record says who he is, there is nothing
    to authenticate. Refused since 2.0.0, so an offline admin could not be demoted.
    """

    def setUp(self):
        Admin_functional_test.setUp(self)
        self.init()
        from b3.fake import FakeClient
        self.boss = FakeClient(self.console, name='Boss', guid='bossguid0001', groupBits=128)
        self.boss.connects('0')
        gone = FakeClient(self.console, name='Gone', guid='goneguid0001')
        gone.connects('1')
        self.gone_id = gone.id
        gone.disconnects()

    def row(self):
        return self.console.storage.query('SELECT group_bits, mask_level, guid FROM clients WHERE id = %s',
                                          (self.gone_id,)).getRow()

    def test_promote_and_demote(self):
        self.boss.says('!putgroup @%s mod' % self.gone_id)
        self.assertEqual(8, self.row()['group_bits'])
        self.boss.says('!ungroup @%s mod' % self.gone_id)
        self.assertEqual(0, self.row()['group_bits'])

    def test_mask(self):
        self.boss.says('!mask reg @%s' % self.gone_id)
        self.assertEqual(2, self.row()['mask_level'])
        self.boss.says('!unmask @%s' % self.gone_id)
        self.assertEqual(0, self.row()['mask_level'])

    def test_connected_but_not_authenticated_is_still_refused(self):
        from b3.clients import Client
        anon = Client(console=self.console, cid='5', name='Anon', id=self.gone_id, guid='goneguid0001')
        self.assertFalse(self.p.isIdentified(anon))
        self.assertFalse(self.p.isIdentified(Client(console=self.console, name='NoRecord', guid='goneguid0001')))
        self.assertFalse(self.p.isIdentified(Client(console=self.console, name='NoGuid', id=self.gone_id)))
