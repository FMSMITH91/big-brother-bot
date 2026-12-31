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

__author__ = 'ThorN, xlr8or'
__version__ = '1.8.1'


import os
import re
import string
import threading
import time
import types
import b3
import b3.exitcodes
import b3.events
import b3.clients
import b3.functions
import b3.parser
import b3.cvar

from b3.parsers.q3a import rcon
from b3.parsers.punkbuster import PunkBuster
from b3.functions import prefixText


class LogLines(list):
    """
    The lines of one read of the game log, which knows how far they were handled.
    """
    taken = 0    # lines handed out
    handled = 0  # lines which were handled too

    def __iter__(self):
        for i, line in enumerate(list.__iter__(self)):
            self.handled, self.taken = i, i + 1
            yield line
        self.handled = len(self)


class AbstractParser(b3.parser.Parser):
    """
    An abstract base class to help with developing q3a parsers.
    """
    gameName = None
    privateMsg = True
    rconTest = True
    OutputClass = rcon.Rcon
    PunkBuster = None

    # sync() returns None when the server gave no player list: {} means that nobody is connected (see Clients.sync)
    emptySyncIsReliable = True

    _clientConnectID = None
    _logSync = 2

    _commands = {
        'ban': 'clientkick %(cid)s',
        'kick': 'clientkick %(cid)s',
        'kickbyfullname': 'kick %(name)s',
        'message': 'tell %(cid)s %(message)s',
        'moveToTeam': 'forceteam %(cid)s %(team)s',
        'say': 'say %(message)s',
        'set': 'set %(name)s "%(value)s"',
        'tempban': 'clientkick %(cid)s',
    }

    _eventMap = {
        #'warmup': b3.events.EVT_GAME_WARMUP,
        #'shutdowngame': b3.events.EVT_GAME_ROUND_END
    }

    # remove the time off of the line
    _lineTime = re.compile(r'^(?P<minutes>[0-9]+):(?P<seconds>[0-9]+).*')
    _lineClear = re.compile(r'^(?:[0-9:]+\s?)?')

    _lineFormats = (
        # 1579:03ConnectInfo: 0: E24F9B2702B9E4A1223E905BF597FA92: ^w[^2AS^w]^2Lead: 3: 3: 24.153.180.106:2794
        re.compile(r'^(?P<action>[a-z]+):\s*'
                   r'(?P<data>(?P<cid>[0-9]+):\s*'
                   r'(?P<pbid>[0-9A-Z]{32}):\s*'
                   r'(?P<name>[^:]+):\s*'
                   r'(?P<num1>[0-9]+):\s*'
                   r'(?P<num2>[0-9]+):\s*'
                   r'(?P<ip>[0-9.]+):(?P<port>[0-9]+))$', re.IGNORECASE),

        # 1536:17sayc: 0: ^w[^2AS^w]^2Lead:  sorry...
        # 1536:34sayteamc: 17: ^1[^7DP^1]^4Timekiller: ^4ammo ^2here !!!!!
        re.compile(r'^(?P<action>[a-z]+):\s*'
                   r'(?P<data>'
                   r'(?P<cid>[0-9]+):\s*'
                   r'(?P<name>.+):\s+'
                   r'(?P<text>.*))$', re.IGNORECASE),

        # Kill: <killer> <victim> <means of death>
        # 1536:37Kill: 1 18 9: ^1klaus killed ^1[pura]fox.nl by MOD_MP40
        re.compile(r'^(?P<action>[a-z]+):\s*'
                   r'(?P<data>'
                   r'(?P<acid>[0-9]+)\s'
                   r'(?P<cid>[0-9]+)\s'
                   r'(?P<aweap>[0-9]+):\s*'
                   r'(?P<text>.*))$', re.IGNORECASE),

        re.compile(r'^(?P<action>[a-z]+):\s*(?P<data>(?P<cid>[0-9]+):\s*(?P<text>.*))$', re.IGNORECASE),
        re.compile(r'^(?P<action>[a-z]+):\s*(?P<data>(?P<cid>[0-9]+)\s(?P<text>.*))$', re.IGNORECASE),
        re.compile(r'^(?P<action>[a-z]+):\s*(?P<data>.*)$', re.IGNORECASE)
    )
    
    # num score ping guid   name            lastmsg address               qport rate
    # --- ----- ---- ------ --------------- ------- --------------------- ----- -----
    # 2     0   29 465030   ThorN                50 68.63.6.62:-32085      6597  5000
    _regPlayer = re.compile(r'^(?P<slot>[0-9]+)\s+'
                            r'(?P<score>[0-9-]+)\s+'
                            r'(?P<ping>[0-9]+)\s+'
                            r'(?P<guid>[0-9a-zA-Z]+)\s+'
                            r'(?P<name>.*?)\s+'
                            r'(?P<last>[0-9]+)\s+'
                            r'(?P<ip>[0-9.]+):(?P<port>[0-9-]+)\s+'
                            r'(?P<qport>[0-9]+)'
                            r'\s+(?P<rate>[0-9]+)$', re.IGNORECASE)

    _regPlayerShort = re.compile(r'\s+(?P<slot>[0-9]+)\s+'
                                 r'(?P<score>[0-9]+)\s+'
                                 r'(?P<ping>[0-9]+)\s+'
                                 r'(?P<name>.*)\^7\s+', re.IGNORECASE)

    _reColor = re.compile(r'(\^[0-9a-z])|[\x80-\xff]')
    _reCvarName = re.compile(r'^[a-z0-9_.]+$', re.IGNORECASE)

    _reCvar = (
        # "sv_maxclients" is:"16^7" default:"8^7"
        # latched: "12"
        re.compile(r'^"(?P<cvar>[a-z0-9_.]+)"\s+is:\s*'
                   r'"(?P<value>.*?)(\^7)?"\s+default:\s*'
                   r'"(?P<default>.*?)(\^7)?"$', re.IGNORECASE | re.MULTILINE),

        # "g_maxGameClients" is:"0^7", the default
        # latched: "1"
        re.compile(r'^"(?P<cvar>[a-z0-9_.]+)"\s+is:\s*'
                   r'"(?P<default>(?P<value>.*?))(\^7)?",\s+the\sdefault$', re.IGNORECASE | re.MULTILINE),

        # "mapname" is:"ut4_abbey^7"
        re.compile(r'^"(?P<cvar>[a-z0-9_.]+)"\s+is:\s*"(?P<value>.*?)(\^7)?"$', re.IGNORECASE | re.MULTILINE),
    )

    _reMapNameFromStatus = re.compile(r'^map:\s+(?P<map>.+)$', re.IGNORECASE)

    ####################################################################################################################
    #                                                                                                                  #
    #   PARSER INITIALIZATION                                                                                          #
    #                                                                                                                  #
    ####################################################################################################################

    @property
    def _connectingSlots(self):
        """
        Client slots currently being connected (one list per parser instance: used by the q3,
        oa081 and smg11 parsers to avoid connecting the same slot twice at once).
        """
        try:
            return self.__connecting_slots
        except AttributeError:
            self.__connecting_slots = []
            return self.__connecting_slots

    def startup(self):
        """
        Called after the parser is created before run().
        """
        if not self.config.has_option('server', 'game_log'):
            self.critical("Your main config file is missing the 'game_log' setting in section 'server'", exitcode=b3.exitcodes.CONFIG)
            raise SystemExit(b3.exitcodes.CONFIG)

        # add the world client
        self.clients.newClient('1022', guid='WORLD', name='World', hide=True, pbid='WORLD')
        if self.config.has_option('server', 'punkbuster') and self.config.getboolean('server', 'punkbuster'):
            self.PunkBuster = PunkBuster(self)

        self._eventMap['warmup'] = self.getEventID('EVT_GAME_WARMUP')
        self._eventMap['shutdowngame'] = self.getEventID('EVT_GAME_ROUND_END')

        # force g_logsync
        self.debug('Forcing server cvar g_logsync to %s' % self._logSync)
        self.setCvar('g_logsync', self._logSync)

    ####################################################################################################################
    #                                                                                                                  #
    #   PARSING                                                                                                        #
    #                                                                                                                  #
    ####################################################################################################################

    def getLineParts(self, line):
        """
        Parse a log line returning extracted tokens.
        :param line: The line to be parsed
        """
        line = re.sub(self._lineClear, '', line, 1)
        m = None
        for f in self._lineFormats:
            m = re.match(f, line)
            if m:
                #self.debug('line matched %s' % f.pattern)
                break
        if m:
            client = None
            target = None
            return m, m.group('action').lower(), m.group('data').strip(), client, target
        elif '------' not in line:
            self.verbose('Line did not match format: %s' % line)

    def parseLine(self, line):
        """
        Parse a log line creating necessary events.
        :param line: The log line to be parsed
        """
        m = self.getLineParts(line)
        if not m:
            return False

        match, action, data, client, target = m
        if self._verifySlots:
            self.identifyPlayers()
            if action == 'initgame':
                self.forgetSlotRows()
            elif action == 'clientconnect':
                self.slotConnected(data.split(' ', 1)[0], match.groupdict().get('cl_guid'))
            elif action == 'clientdisconnect':
                self.forgetSlotRow(data)
                self._openSlots = self._openSlots - {data}
                self._slotChecks.pop(data, None)
                self._slotNames.pop(data, None)
                self._slotRetries.pop(data, None)
                self._slotLinks.pop(data, None)
                self._slotUnknown.pop(data, None)
            elif action in ('clientuserinfo', 'clientuserinfochanged'):
                self.rememberName(data)
                if not self.slotVerified(data):
                    return
            elif action == 'clientuserinfochangedguid':
                self.rememberName(re.sub(r'^([0-9]+) [^ ]+ ', r'\1 ', data))  # ET: "<cid> <guid> <userinfo>"

        func = 'On%s' % string.capwords(action).replace(' ', '')
        
        if hasattr(self, func):
            func = getattr(self, func)
            event = func(action, data, match)
            if event:
                self.queueEvent(event)
        elif action in self._eventMap:
            self.queueEvent(self.getEvent(self._eventMap[action], data=data, client=client, target=target))

        else:
            data = str(action) + ': ' + str(data)
            self.queueEvent(self.getEvent('EVT_UNKNOWN', data=data, client=client, target=target))

    # SECURITY: players add any key they like to their userinfo ("setu groupBits 128"), so B3 copies only these onto the
    # Client. This is an allow-list on purpose: Client also has groupBits, id, hide, authed, kick()...
    _userinfoAttributes = frozenset(('name', 'ip', 'port', 'team', 'gear', 'cl_guid', 'guid', 'pbid'))

    # keys dropped when an infostring is parsed: B3 sets them itself, from cl_guid. (A game which writes the guid in its
    # own log lines overrides this.)
    _userinfoIgnored = frozenset(('guid', 'pbid'))

    # the guid the engines (and PunkBuster) give a player: a MD5 sum
    _reUserinfoGuid = re.compile(r'[0-9A-F]{32}\Z', re.IGNORECASE)

    def splitUserInfo(self, info):
        """
        Split '<cid> \\key\\value\\key\\value...' into a dict (with 'cid'), without the keys only B3 may set.
        """
        cid, info = info.split(' ', 1)
        if info[:1] != '\\':
            info = '\\' + info
        data, seen = {}, set()
        for k, v in re.findall(r'\\([^\\]+)\\([^\\]+)', info):
            # SECURITY: the engine writes its own keys (ip) first: what the player adds under the same name is void
            if k.lower() not in seen:
                seen.add(k.lower())
                data[k] = v
        if 'ip' in data and 'name' in seen:
            # this is what the player sent, not a ClientUserinfoChanged line of the game: these keys are the game's
            for k in ('n', 't', 'id', 'guid'):
                data.pop(k, None)
        if data.get('ip', '')[:1].isdigit():
            data.pop('skill', None)  # only bots have a skill, and no address
        for k in self._userinfoIgnored:
            data.pop(k, None)
        for k in ('cl_guid', 'guid', 'id'):
            # SECURITY: no other text (an IP address, for the players known by that) may pass for a guid
            if k in data and not self._reUserinfoGuid.match(data[k]):
                self.verbose('Slot %s: %s %r is not a guid: ignored', cid, k, data[k])
                del data[k]
        data['cid'] = cid  # the slot number: OnClientuserinfo looks the client up with it
        return data

    def userinfoAttributes(self, bclient):
        """
        Return the entries of a parsed userinfo which may be stored on a Client.
        """
        return {k: v for k, v in bclient.items() if k in self._userinfoAttributes}

    def updateClientFromUserinfo(self, client, bclient):
        """
        Update a connected client from a parsed userinfo.
        """
        address_known = self._verifySlots and client.ip
        for k, v in self.userinfoAttributes(bclient).items():
            if k in ('ip', 'port') and address_known:
                continue  # he can write another address into his userinfo during the game
            setattr(client, k, v)
        # the name setter ignores a change of colours only, but the chat lines carry the new colours
        name = bclient.get('name')
        if name and client.exactName != name + '^7' and client.name == self.stripColors(name):
            client._exactName = name + '^7'

    def parseUserInfo(self, info):
        """
        Parse an infostring.
        :param info: The infostring to be parsed.
        """
        # 0 \g_password\none\cl_guid\0A337702493AF67BB0B0F8565CE8BC6C\cl_wwwDownload\1\name\thorn\rate\25000...
        data = self.splitUserInfo(info)
        if 'n' in data:
            data['name'] = data['n']

        t = None
        if 'team' in data:
            t = data['team']
        elif 't' in data:
            t = data['t']

        data['team'] = self.getTeam(t)

        if 'cl_guid' in data and 'pbid' not in data:
            data['pbid'] = data['cl_guid']

        if ':' in data.get('ip', ''):
            data['port'] = self.portOf(data['ip'])

        return data

    ####################################################################################################################
    #                                                                                                                  #
    #   WHAT B3 HAS NOT READ YET                                                                                       #
    #                                                                                                                  #
    ####################################################################################################################

    # SECURITY: B3 reads the log later than the game writes it, but an answer to rcon is about now. It only says who
    # wrote a line of the log when nobody joined or left the slot in what B3 has not read yet.
    _reSlotChange = re.compile(r'^[ \t]*(?:[0-9:.]+[ \t]*)?client(?:dis)?connect:[ \t]*([0-9]+)', re.IGNORECASE | re.MULTILINE)
    # lines which give a slot another name or player
    _reSlotName = re.compile(r'^[ \t]*(?:[0-9:.]+[ \t]*)?client(?:connect|disconnect|userinfo[a-z]*):[ \t]*([0-9]+)',
                             re.IGNORECASE | re.MULTILINE)
    _reNewGame = re.compile(r'^[ \t]*(?:[0-9:.]+[ \t]*)?initgame:', re.IGNORECASE | re.MULTILINE)
    # lines after which the names on the server may not be those of the lines before
    _reNameChange = re.compile(r'^[ \t]*(?:[0-9:.]+[ \t]*)?(?:client[a-z]*|initgame):', re.IGNORECASE | re.MULTILINE)
    _reChatLine = re.compile(r'^[ \t]*(?:[0-9:.]+[ \t]*)?(?:say|tell)[a-z]*:', re.IGNORECASE | re.MULTILINE)
    _maxUnread = 4 * 1024 * 1024  # bytes: with more to read, every slot may have changed
    _logLock = threading.RLock()
    _logLines = LogLines()

    def read(self):
        """
        Read from the game server log file.
        """
        with self._logLock:
            self._logLines = LogLines(super().read() or ())
            return self._logLines

    def unreadLog(self, current=False):
        """
        Return what the game wrote to its log and B3 did not handle yet, None when that is not known.
        :param current: whether the line which is handled now is part of it (for the other threads)
        """
        with self._logLock:
            lines = self._logLines
            text = '\n'.join(lines[lines.handled if current else lines.taken:])
            log = getattr(self, 'input', None)
            name = getattr(log, 'name', None)
            if not isinstance(name, str):
                return text  # no log file: B3 is given the lines one by one
            try:
                position, stat = log.tell(), os.fstat(log.fileno())
                if not 0 <= stat.st_size - position <= self._maxUnread:
                    return None
                partial = self._partialLine
                # without moving the position of B3's own file object: that belongs to the thread which reads the log
                if stat.st_size == position:
                    rest = b''
                elif hasattr(os, 'pread'):
                    # also right for a log which was renamed and which the server still writes to
                    rest = os.pread(log.fileno(), self._maxUnread, position)
                else:
                    with open(name, 'rb') as f:
                        if not os.path.samestat(stat, os.fstat(f.fileno())):
                            return None
                        f.seek(position)
                        rest = f.read(self._maxUnread)
            except (OSError, ValueError) as e:
                self.warning('Could not look ahead in the game log: %s', e)
                return None
        if isinstance(partial, bytes):
            partial = partial.decode('latin-1')
        return '%s\n%s%s' % (text, partial, rest.decode('latin-1'))

    def slotChanged(self, cid, current=False):
        """
        Whether somebody joined or left the slot in what B3 has not read yet: what the server says about the slot is
        then not about the player whose lines B3 reads now.
        """
        unread = self.unreadLog(current)
        return unread is None or str(cid) in self._reSlotChange.findall(unread)

    ####################################################################################################################
    #                                                                                                                  #
    #   WHO IS ON THE SLOT                                                                                             #
    #                                                                                                                  #
    ####################################################################################################################

    # SECURITY: the game logs ClientConnect for every player on each map change, but also for a new player on a slot
    # whose previous player never got a ClientDisconnect line (the game server was restarted or crashed). A client who
    # is still on the slot then has to be verified: until that worked, no chat line is given to him.
    # Parsers which use this set _verifySlots.
    _verifySlots = False
    _slotRetryDelay = 5   # seconds between two rcon verifications of a slot
    _slotRowsMaxAge = 15  # seconds a rcon status answer may be used for the slots nobody joined or left since
    _rconSilence = 10     # seconds without identity queries after one the server did not answer
    _rconBudget = 5       # seconds the identity queries may block the log reading ...
    _rconBudgetPeriod = 20  # ... in this many seconds
    _rconSpent = (0, 0)   # (start of the period, seconds spent in it)
    _chatReserve = 2      # seconds per period kept for the slot a chat line comes from, and as many once more for the
                          # slots of players with a level: neither other log lines nor other players use them up
    _speaker = None       # the slot whose chat line is being handled, when it may use the reserve
    _statusUnreadable = False  # B3 does not understand the status answers of this server
    _oddAnswers = 0       # number of them in a row
    _statusProbe = 0      # when to try again
    _rconSilentUntil = 0
    _slotRowsCache = (0, {})
    _identifyInterval = 3  # seconds between two runs of identifyPlayers()
    _identifying = False  # whether it runs: it may use the whole budget, the log lines only half of it
    _nextIdentify = 0
    _nextGhostCheck = 0
    _nextStatus = 0       # when a log line may ask for status again
    _slotRowsStale = ()   # the slots which changed in the unread log when the cached rows came (None: all may have)
    _slotRowsAt = 0       # number of the log event (see _slotEvents) before which the cached rows were requested
    _slotEvent = 0        # number of the last ClientConnect or ClientDisconnect line
    _statusComplete = True  # whether the last status answer was
    _cutAnswers = 0
    _namesPending = False  # the players who were there before B3 are not known by name yet
    _openSlots = frozenset()  # those of single slots, whose name changes in the log B3 has not read yet

    @property
    def _slotChecks(self):
        """
        {cid: {'line': last userinfo log line or None, 'next': time of the next rcon query}}
        """
        try:
            return self.__slot_checks
        except AttributeError:
            self.__slot_checks = {}
            return self.__slot_checks

    @property
    def _slotNames(self):
        """
        {cid: (name, userinfo log line or None)} for every player on the server, those without a Client included: a
        player B3 could not identify must still make a copied name ambiguous.
        """
        try:
            return self.__slot_names
        except AttributeError:
            self.__slot_names = {}
            return self.__slot_names

    @property
    def _slotRetries(self):
        """
        {cid: (time of the next try, delay after it)} for the players identifyPlayers() could not identify.
        """
        try:
            return self.__slot_retries
        except AttributeError:
            self.__slot_retries = {}
            return self.__slot_retries

    @property
    def _slotEvents(self):
        """
        {cid: number of the last ClientConnect or ClientDisconnect line of the slot}
        """
        try:
            return self.__slot_events
        except AttributeError:
            self.__slot_events = {}
            return self.__slot_events

    @property
    def _slotServed(self):
        """
        {cid: time identifyPlayers() last asked the server about the slot}: the one which waits longest is next.
        """
        try:
            return self.__slot_served
        except AttributeError:
            self.__slot_served = {}
            return self.__slot_served

    @property
    def _slotFailures(self):
        """
        {cid: (time, number of the last event of the slot)} of the dumpuser queries without a userinfo.
        """
        try:
            return self.__slot_failures
        except AttributeError:
            self.__slot_failures = {}
            return self.__slot_failures

    @property
    def _chatSpent(self):
        """
        {pool: (start of the period, seconds spent in it)} of the chat reserves.
        """
        try:
            return self.__chat_spent
        except AttributeError:
            self.__chat_spent = {}
            return self.__chat_spent

    @property
    def _chatTurns(self):
        """
        {cid: time the slot used a chat reserve last}
        """
        try:
            return self.__chat_turns
        except AttributeError:
            self.__chat_turns = {}
            return self.__chat_turns

    @property
    def _slotUnknown(self):
        """
        {cid: time since when B3 does not know who is on the slot, or None once that was reported}
        """
        try:
            return self.__slot_unknown
        except AttributeError:
            self.__slot_unknown = {}
            return self.__slot_unknown

    @property
    def _slotOtherNames(self):
        """
        {cid: (time, number of the last event of the slot)} since when the server has another name than the log
        """
        try:
            return self.__slot_other_names
        except AttributeError:
            self.__slot_other_names = {}
            return self.__slot_other_names

    @property
    def _slotLinks(self):
        """
        {cid: (guid, address, qport)} of the connection the server identified last on the slot.
        """
        try:
            return self.__slot_links
        except AttributeError:
            self.__slot_links = {}
            return self.__slot_links

    @property
    def _ghosts(self):
        """
        {cid: number of status answers without the slot} for the slots whose player may have left unseen.
        """
        try:
            return self.__ghosts
        except AttributeError:
            self.__ghosts = {}
            return self.__ghosts

    def forgetSlotRows(self):
        """
        Another game starts: the rows in the cache may show the players of the one before.
        """
        self._slotRowsCache = (0, {})
        self._ghosts.clear()

    def forgetSlotRow(self, cid):
        """
        Somebody joined or left the slot: what the server said about it before is about somebody else.
        """
        self._slotEvent += 1
        self._slotEvents[cid] = self._slotEvent
        self._ghosts.pop(cid, None)

    def rememberName(self, line):
        """
        Note the name in a "<cid> <userinfo>" log line.
        """
        if ' ' in line:
            bclient = self.parseUserInfo(line)
            self._ghosts.pop(bclient['cid'], None)
            if bclient.get('name'):
                self._slotNames[bclient['cid']] = (bclient['name'], line)
                self._openSlots = self._openSlots - {bclient['cid']}

    def rememberStatusNames(self, rows):
        """
        Note the names in rcon status, for the players the game log did not name yet.
        SECURITY: a slot which gets another name or player in the unread log had an older name when the lines B3 reads
        now were written, and that one is not known: the slot stays open until its line is read or the server is asked
        again. While one is open every chat line may be his, and belongs to nobody (see findSpeaker).
        """
        self._cutAnswers = self._cutAnswers + 1 if rows is not None and not self._statusComplete else 0
        if rows is None and self._statusUnreadable:
            self._namesPending = False  # nothing better will come: the names in the game log have to do
            self._openSlots = frozenset()
            return
        self._namesPending = rows is None or 0 < self._cutAnswers < 3  # always "cut": a row B3 cannot read
        unread = self.unreadLog()
        if unread is None or self._reNewGame.search(unread):
            self._namesPending = True  # they may have had other names when they wrote the lines B3 reads now
            return
        if rows is None:
            return
        self._openSlots = frozenset(self._reSlotName.findall(unread)) - set(self._slotNames)
        for cid, row in rows.items():
            if cid in self._openSlots:
                continue
            self._slotNames.setdefault(cid, (re.sub(r'\^7$', '', row['name']).lstrip(), None))

    def joinConnectedPlayers(self):
        """
        The game log only names the players who join or change something: get the others from rcon status.
        """
        if self._verifySlots:
            self.rememberStatusNames(self.getStatusRows())

    def mayAskServer(self, limited=True):
        """
        Whether askServer() would send a query now.
        """
        now = time.time()
        if now < self._rconSilentUntil:
            return False
        if not limited:
            return True
        start, spent = self._rconSpent
        budget = self._rconBudget if self._identifying else self._rconBudget / 2
        if self._speaker is not None:
            start, spent = self._chatSpent.get(self.chatPool(self._speaker), (0, 0))
            budget = self._chatReserve
        return spent < budget or now - start > self._rconBudgetPeriod

    def hasLevel(self, cid):
        """
        Whether the client B3 has on the slot is in a group.
        """
        client = self.clients.getByCID(cid)
        return bool(client and client.guid and not client.bot and client.maxLevel)

    def chatPool(self, cid):
        """
        Return the reserve which pays for finding out who is chatting on the slot.
        """
        return 'level' if self.hasLevel(cid) else 'chat'

    def hasChatTurn(self, cid):
        """
        Whether the slot may use a chat reserve now.
        """
        turn = self._slotRetryDelay if self.hasLevel(cid) else self._rconBudgetPeriod
        return time.time() - self._chatTurns.get(cid, -turn) >= turn

    def askAboutSpeaker(self, cid, ask):
        """
        Find out now who is on the slot a chat line comes from. That is paid from the chat reserves, for one player only
        once per period: who writes all the time does not use them up for the others.
        :param ask: the function which does it
        """
        reserve = self.hasChatTurn(cid) and self._speaker is None
        if reserve:
            self._chatTurns[cid] = time.time()
            self._speaker = cid
            self._slotFailures.pop(cid, None)
            if cid in self._slotChecks:
                self._slotChecks[cid]['next'] = 0
        try:
            ask(cid)
        finally:
            if reserve:
                self._speaker = None

    def askServer(self, command, limited=True, cid=None):
        """
        Send an identity query (status, dumpuser) and return the answer, '' without one.
        They run while the game log is read. After an unanswered one none is sent for some time, and together they
        may only take _rconBudget seconds per period: what they were for stays unverified and is tried again.
        :param limited: False when no log is read yet (B3 is starting)
        :param cid: the slot a dumpuser is for. After one without a userinfo the log lines do not repeat it for some
        time: a player's own lines must not use up what the others need
        """
        if not self.mayAskServer(limited):
            return ''
        if cid is not None and self.slotChanged(cid):
            self.debug('Slot %s: the log has more to read about who is there: the server is not asked yet', cid)
            return ''
        now = time.time()
        event = self._slotEvents.get(cid, 0)
        failed, failed_event = self._slotFailures.get(cid, (0, 0))
        if limited and not self._identifying and failed_event == event and now - failed < self._slotRetryDelay:
            return ''
        if command == 'status' and hasattr(self.output, 'forgetStatus'):
            self.output.forgetStatus()  # only an answer to a question asked now can tell who is there
        pool = self.chatPool(self._speaker) if self._speaker is not None else None
        start, spent = self._chatSpent.get(pool, (0, 0)) if pool else self._rconSpent
        if now - start > self._rconBudgetPeriod:
            start, spent = now, 0
        data = self.write(command)
        spent += time.time() - now
        if pool:
            self._chatSpent[pool] = (start, spent)
        else:
            self._rconSpent = (start, spent)
        if not data or re.match(r'(?:bad rconpassword|no rconpassword)', data.strip(), re.IGNORECASE):
            self._rconSilentUntil = time.time() + self._rconSilence
            data = ''
        if cid is not None:
            if data.lstrip().startswith('userinfo'):
                self._slotFailures.pop(cid, None)
            else:
                self._slotFailures[cid] = (now, event)
            if self.slotChanged(cid):
                self.warning('Slot %s: somebody joined or left while B3 read older log lines: answer ignored', cid)
                return ''
        return data

    @staticmethod
    def nameKey(text):
        """
        Return what is left of a name or chat line whatever the game does to a name. The name in the userinfo and in
        rcon status is the one the player sent; the game cleans it (g_client.c ClientCleanName): some colour codes, a
        '^' at the end and leading or repeated spaces go.
        """
        text = re.sub(r'[\x00-\x1f\x7f]', '', text)
        text = re.sub(r'\^.', '', text)
        return re.sub(r'[ ^]', '', text).lower()

    def mayBeSpeaker(self, line, name, prefixes):
        """
        Whether the game may have written this line for a player who sent this name.
        :param prefixes: see chatCandidates
        """
        key = self.nameKey(name) or 'unnamedplayer'  # ClientCleanName's name for a player without one
        line_key = self.nameKey(line)
        for prefix in prefixes('\0'):
            start, _, end = prefix.partition('\0')
            start, end = self.nameKey(start), self.nameKey(end)
            if line_key.startswith(start + key + end):
                return True
            if len(name) >= 31:
                # names are cut after 31 (rcon status) to 35 characters
                rest = line_key[len(start):]
                if rest.startswith((key, 'unnamedplayer' + end)):
                    return True
                at = rest.find(end, 1)
                while at > 0:
                    if key.startswith(rest[:at]):
                        return True
                    at = rest.find(end, at + 1)
        return False

    @staticmethod
    def portOf(address):
        """
        Return the port of an 'ip:port' address, or ''.
        """
        return address.partition(':')[2]

    def userinfoGuid(self, bclient):
        """
        Return the guid B3 gives to the player of a parsed userinfo, or None when the userinfo has none.
        """
        return bclient.get('guid') or bclient.get('cl_guid')

    def slotConnected(self, cid, guid=None):
        """
        A ClientConnect line was logged for this slot.
        :param guid: the player's guid, for the games which log it there
        """
        self.forgetSlotRow(cid)
        client = self.clients.getByCID(cid)
        if not client or client.hide:
            self._slotChecks.pop(cid, None)
        elif guid:
            self._slotChecks.pop(cid, None)
            self.keepOrDropClient(client, guid)
        else:
            self._slotChecks[cid] = {'line': None, 'next': 0}

    def keepOrDropClient(self, client, guid, ip=None):
        """
        Disconnect the client unless the given guid is his (a player without a guid is known by his IP).
        """
        known = [str(g).upper() for g in (client.guid, getattr(client, 'cl_guid', None)) if g]
        if (guid or ip or '').upper() in known or (not guid and not known):
            return
        self.info('Slot %s now has another player: disconnecting %s', client.cid, client.name)
        client.disconnect()

    def slotRows(self, cid=None):
        """
        Return the rcon status rows to look a slot up in: requested after the last line about somebody joining or
        leaving it, or {}. When the ones in the cache are older the server is asked, for one log line not more than
        about a quarter of the time: identifyPlayers() then asks once for all the slots which are left.
        """
        now = time.time()
        asked, rows = self._slotRowsCache
        if now - asked <= self._slotRowsMaxAge and self._slotRowsAt >= self._slotEvents.get(cid, 0):
            if self._slotRowsStale is None or cid in self._slotRowsStale:
                return {}  # B3 has to read the log up to there first
            return rows
        if not self._identifying and self._speaker is None and now < self._nextStatus:
            return {}
        if self._statusUnreadable and now < self._statusProbe:
            return {}
        event = self._slotEvent
        rows = self.getStatusRows()
        spent = time.time() - now
        self._nextStatus = now + 5 * spent if spent > 0.1 else 0
        if rows is None:
            return {}
        self.cacheSlotRows(rows, event)
        return {} if self._slotRowsStale is None or cid in self._slotRowsStale else rows

    def cacheSlotRows(self, rows, event):
        """
        Keep the rows of a status answer, which was asked for after this log event.
        """
        unread = self.unreadLog()
        self._slotRowsStale = None if unread is None else set(self._reSlotChange.findall(unread))
        self._slotRowsCache, self._slotRowsAt = (time.time(), rows), event

    def slotVerified(self, line=None, cid=None):
        """
        Return whether the client on the slot may be used and updated: True when nobody is there, when no
        verification is pending, or when it was made now (the client is then the right one, or was disconnected).
        :param line: a "<cid> <userinfo>" log line, kept until the slot is verified
        """
        cid = line.split(' ', 1)[0] if line else cid
        check = self._slotChecks.get(cid)
        client = self.clients.getByCID(cid)
        if check is None or not client:
            self._slotChecks.pop(cid, None)
            return True

        bclient = {}
        if line and ' ' in line:
            bclient = self.parseUserInfo(line)
            check['line'] = line

        guid = self.userinfoGuid(bclient)
        if guid:
            del self._slotChecks[cid]
            self.keepOrDropClient(client, guid)
            return True

        if time.time() < check['next']:
            return False
        check['next'] = time.time() + self._slotRetryDelay

        row = self.slotRows(cid).get(cid) or {}
        if row.get('name') and not self.fitsLog(cid, row['name']):
            return False
        ip, port = row.get('ip'), row.get('port')
        link = self.connectionOf(row)
        if row.get('local') == 'bot':
            # a bot has no guid to ask for: a player who was on the slot is gone
            del self._slotChecks[cid]
            if client.guid and not client.bot:
                self.keepOrDropClient(client, 'BOT' + cid)
            return True
        if (client.guid and ip and port and ip == client.ip and port == getattr(client, 'port', None)):
            # still the same connection: no need to ask for the guid
            del self._slotChecks[cid]
            return True
        if client.guid and link and self._slotLinks.get(cid) == (client.guid,) + link:
            # the same, where status has no port: the qport is a random number of the game client nobody else sees
            del self._slotChecks[cid]
            return True

        info = self.queryClientUserInfoByCid(cid)
        if not info:
            self.debug('Slot %s could not be verified: chat of %s is ignored', cid, client.name)
            return False
        bclient = self.parseUserInfo(info)
        address = bclient.get('ip') or ''
        del self._slotChecks[cid]
        self.keepOrDropClient(client, self.userinfoGuid(bclient), address.partition(':')[0])
        if client.connected:
            client.port = port or bclient.get('port') or self.portOf(address)
            self.rememberConnection(client, row)
        return True

    @staticmethod
    def connectionOf(row):
        """
        Return (address, qport) of a status row, or None when it does not tell one connection from another.
        """
        address = row.get('ip') or row.get('local')
        return (address, row['qport']) if address and address != 'bot' and row.get('qport') else None

    def rememberConnection(self, client, row):
        """
        Note the connection of a player the server identified.
        """
        link = self.connectionOf(row)
        if client and client.guid and link:
            self._slotLinks[client.cid] = (client.guid,) + link

    def verifySlot(self, cid):
        """
        Try again to verify a slot the server gave no answer for, and use the userinfo kept for it.
        """
        check = self._slotChecks.get(cid)
        if check and self.slotVerified(cid=cid) and check['line']:
            self.OnClientuserinfochanged('clientuserinfochanged', check['line'])

    def _userinfoHandler(self, action, userinfo):
        """
        Make a client from "<cid> <userinfo>" (discoverPlayers() replaces it by the parser's own function).
        """
        self.OnClientuserinfo(action, userinfo)

    def discoverPlayers(self, handler):
        """
        Create the clients of the players who were on the server before B3 started. A player the server does not
        identify (two players with one name) becomes a guest without a guid: his chat must not be taken for another's.
        :param handler: the parser's userinfo handler, called with (None, "<cid> <userinfo>")
        """
        self._userinfoHandler = handler
        rows = self.getStatusRows(limited=False)
        self.rememberStatusNames(rows)
        if rows:
            self.cacheSlotRows(rows, self._slotEvent)
        for cid, row in (rows or {}).items():
            if self.clients.getByCID(cid):
                continue
            self._rconSpent = (0, 0)  # no log is read yet
            userinfo = self.queryClientUserInfoByCid(cid)
            if userinfo:
                handler(None, userinfo)
            if row.get('local') not in ('bot', 'loopback') and not self.clients.getByCID(cid) and not self.slotChanged(cid):
                self.clients.newClient(cid, name=re.sub(r'\^7$', '', row['name']).lstrip(), ip=row.get('ip') or '',
                                       state=b3.STATE_ALIVE)

    def dropGhosts(self):
        """
        Forget the players whose slot is empty on the server (it restarted without logging their leaving). A lost part
        of one answer must not make a player disappear: two complete ones, both requested after the last line of his
        slot, have to say so. What was said before stays with nobody.
        """
        data = self.askServer('status')
        rows = self.parseStatusRows(data)
        if rows is None or not self.isStatusComplete(data):
            return
        unread = self.unreadLog()
        if unread is None or self._reNameChange.search(unread) or self._reChatLine.search(unread):
            return  # those who left may have written these lines
        present = set(rows) | set(re.findall(r'^\s*([0-9]+)\s', data, re.MULTILINE))
        for cid, missed in list(self._ghosts.items()):
            if cid in present:
                del self._ghosts[cid]
            elif not missed:
                self._ghosts[cid] = 1
            else:
                del self._ghosts[cid]
                self._slotNames.pop(cid, None)
                self._slotChecks.pop(cid, None)
                client = self.clients.getByCID(cid)
                if client:
                    self.info('Slot %s is empty on the server: disconnecting %s', cid, client.name)
                    client.disconnect()

    ####################################################################################################################
    #                                                                                                                  #
    #   EVENT HANDLERS                                                                                                 #
    #                                                                                                                  #
    ####################################################################################################################

    def chatPrefixes(self, name):
        """
        Return the texts a chat line of a player with this (coloured) name can start with.
        """
        return name + ':',

    def playerNames(self):
        """
        Return {cid: (client or None, name)} of every player on the server, the name in the server's own spelling.
        """
        names = {cid: (None, name or 'UnnamedPlayer') for cid, (name, _) in list(self._slotNames.items())}
        for client in self.clients.getList():
            name = client.exactName[:-2]  # Client.exactName is the coloured name plus '^7'
            if self._slotNames.get(client.cid, (None, None))[1]:
                name = names[client.cid][1]  # from the last userinfo line; rcon status cuts long names
            if name:
                names[client.cid] = (client, name)
        return names

    def chatCandidates(self, line, prefixes):
        """
        Return {cid: (client or None, rest of the line)} of the players whose name fits the start of the line.
        :param prefixes: a function returning the possible line starts for a name
        """
        found = {}
        for cid, (client, name) in self.playerNames().items():
            for prefix in prefixes(name):
                if line.startswith(prefix):
                    found[cid] = (client, line[len(prefix):])
                    break
        return found

    def speakers(self, line, prefixes):
        """
        Return chatCandidates() and the slots of all players who may have said the line: these, and those whose name
        the game may write in the same way.
        """
        found = self.chatCandidates(line, prefixes)
        return found, [cid for cid, (_, name) in self.playerNames().items()
                       if cid in found or found and self.mayBeSpeaker(line, name, prefixes)]

    def findSpeaker(self, line, prefixes=None):
        """
        Return (client, text) for a "<name>: <text>" chat line, or (None, None).

        SECURITY: these games log chat with the player's name only. Names are not unique and may contain ': ', so the
        whole line is compared with every player's name, and a line which fits no player, or more than one, belongs to
        nobody: a copied name must never run commands with the other player's level.
        """
        prefixes = prefixes or self.chatPrefixes
        if self._namesPending or self._openSlots:
            self.rememberStatusNames(self.getStatusRows())
            self.warning('Chat line ignored: the server had not said yet who is connected: %r', line)
            return None, None
        found, cids = self.speakers(line, prefixes)
        for cid in cids:
            self._ghosts.pop(cid, None)
        if len(cids) == 1 and self._verifySlots:
            cid = cids[0]
            if cid in self._slotChecks:
                self.askAboutSpeaker(cid, self.verifySlot)
            elif self.isWaiting(cid) and cid in self._slotNames and (found[cid][0] is None or self.hasChatTurn(cid)):
                # also for a guest: his level is not known yet (once per turn, he may stay a guest)
                self.askAboutSpeaker(cid, self.identifySlot)
            found, cids = self.speakers(line, prefixes)
            cids = cids or [cid]
        if len(cids) > 1:
            if self._verifySlots:
                self._ghosts.update((cid, 0) for cid in cids)
            self.warning('Chat line ignored: it fits the names of several players (slots %s): %r',
                         ', '.join(sorted(cids)), line)
        elif not found or cids[0] not in found:
            self.debug('No client found for chat line %r', line)
        elif cids[0] in self._slotChecks:
            self.warning('Chat line ignored: the player on slot %s is not verified yet: %r', cids[0], line)
        else:
            client, text = found[cids[0]]
            if client:
                return client, text.lstrip(' ')
            self.warning('Chat line ignored: the player on slot %s is not identified yet: %r', cids[0], line)
        return None, None

    def isWaiting(self, cid):
        """
        Whether B3 still has to find out who is on the slot: until then his bans are not checked.
        """
        if cid in self._slotChecks:
            return True
        client = self.clients.getByCID(cid)
        if not client:
            return cid in self._slotNames and cid not in getattr(self, '_counter', ())
        return not (client.guid or client.bot or client.hide or self.PunkBuster)

    def identifyPlayers(self):
        """
        Try again to verify the pending slots, and to identify the players the server gave no userinfo for when they
        joined. Runs with the log lines. The slot which waits longest since its last turn is first, so that nobody
        keeps the others waiting by joining or renaming himself all the time; a player who stays unknown is asked for
        ever less often.
        """
        now = time.time()
        if now < self._nextIdentify:
            return
        self._nextIdentify = now + self._identifyInterval
        self._identifying = True
        try:
            if (self._namesPending or self._openSlots) and self.mayAskServer():
                self.rememberStatusNames(self.getStatusRows())
            waiting = [cid for cid in set(self._slotNames) | set(self._slotChecks) if self.isWaiting(cid)]
            self.reportUnknown(waiting, now)
            # those with a level first: their commands wait for it (a slot which stays unknown has to wait longer)
            for cid in sorted(waiting, key=lambda c: (not self.hasLevel(c), self._slotServed.get(c, 0))):
                after, delay = self._slotRetries.get(cid, (0, self._slotRetryDelay))
                if now < after:
                    continue
                if not self.mayAskServer():
                    break
                self._slotServed[cid] = now
                self._slotRetries[cid] = (now + delay, min(delay * 2, 300))
                self.identifySlot(cid)
                if not self.isWaiting(cid):
                    self._slotRetries.pop(cid, None)
            if self._ghosts and now >= self._nextGhostCheck and self.mayAskServer():
                self._nextGhostCheck = now + 2 * self._slotRetryDelay
                self.dropGhosts()
        finally:
            self._identifying = False

    _unknownReport = 180  # seconds after which a player nobody could identify is reported

    def reportUnknown(self, waiting, now):
        """
        Log one warning for every player B3 cannot identify: his bans and his level are not known.
        """
        for cid in set(self._slotUnknown) - set(waiting):
            del self._slotUnknown[cid]
        for cid in waiting:
            since = self._slotUnknown.setdefault(cid, now)
            if since is None or now - since < self._unknownReport:
                continue
            self._slotUnknown[cid] = None
            client = self.clients.getByCID(cid)
            row = self._slotRowsCache[1].get(cid) or {}
            if row.get('local') == 'bot':
                continue
            name = self._slotNames.get(cid, (None,))[0] or (client.exactName if client else row.get('name'))
            self.warning('The player on slot %s cannot be identified: his bans were not checked. Name %r, IP %s', cid,
                         name, row.get('ip') or row.get('local') or (client.ip if client else '') or 'unknown')

    def isBot(self, cid):
        """
        Whether the server says that a bot is on the slot, None when it does not say who is there.
        SECURITY: the userinfo is what the player sent: neither a missing guid nor a "skill" in it makes him a bot.
        """
        row = self.slotRows(cid).get(cid)
        return row.get('local') == 'bot' if row else None

    def identifySlot(self, cid):
        """
        Ask the server who is on the slot.
        """
        if cid in self._slotChecks:
            self._slotChecks[cid]['next'] = 0
            self.verifySlot(cid)
            return
        client = self.clients.getByCID(cid)
        line = self._slotNames[cid][1]
        if client:
            if self.slotRows(cid).get(cid, {}).get('local') == 'bot':
                return
            userinfo = self.queryClientUserInfoByCid(cid)
            bclient = self.parseUserInfo(userinfo) if userinfo else {}
            if bclient.get('guid'):
                self.updateClientFromUserinfo(client, bclient)
                client.auth()
            elif self.userinfoGuid(bclient):
                # the parser makes the guid from it: the guest becomes a new client
                client.disconnect()
                self._userinfoHandler(None, userinfo)
        elif line:
            self.OnClientuserinfochanged('clientuserinfochanged', line)
        elif hasattr(self, 'getByCidOrJoinPlayer'):
            self.getByCidOrJoinPlayer(cid)
        else:
            userinfo = self.queryClientUserInfoByCid(cid)
            if userinfo:
                self._userinfoHandler(None, userinfo)

    def OnSay(self, action, data, match=None):
        client, text = self.findSpeaker(data)
        if not client or not text:
            return None
        return self.getEvent('EVT_CLIENT_SAY', text, client)

    def OnShutdowngame(self, action, data, match=None):
        #self.game.mapEnd()
        #self.clients.sync()
        return self.getEvent('EVT_GAME_ROUND_END', data)

    def OnClientdisconnect(self, action, data, match=None):
        # "ClientDisconnect: 7": some line formats carry no cid group for a line with nothing after the slot number
        if match and 'cid' in match.re.groupindex:
            client = self.getClient(match)
        else:
            client = self.clients.getByCID(str(data).strip())
        if client:
            client.disconnect()
        return None

    def OnSayteam(self, action, data, match=None):
        client, text = self.findSpeaker(data)
        if not client or not text:
            return None
        return self.getEvent('EVT_CLIENT_TEAM_SAY', text, client, client.team)

    def OnExit(self, action, data, match=None):
        self.game.mapEnd()
        return self.getEvent('EVT_GAME_EXIT', None)

    def OnItem(self, action, data, match=None):
        client = self.getClient(match)
        if client:
            return self.getEvent('EVT_CLIENT_ITEM_PICKUP', match.group('text'), client)
        return None

    def OnClientbegin(self, action, data, match=None):
        # we get user info in two parts:
        # 19:42.36 ClientBegin: 4
        # 19:42.36 Userinfo: \cg_etVersion\ET Pro, ET 2.56\cg_u
        # we need to store the ClientConnect ID for the next call to userinfo
        self._clientConnectID = data
        return None

    def OnClientconnect(self, action, data, match=None):
        # we get user info in two parts:
        # 19:42.36 ClientConnect: 4
        # 19:42.36 Userinfo: \cg_etVersion\ET Pro, ET 2.56\cg_u
        # we need to store the ClientConnect ID for the next call to userinfo
        self._clientConnectID = data
        return None

    def OnClientuserinfo(self, action, data, match=None):
        bclient = self.parseUserInfo(data)
        self.verbose('Parsed user info: %s' % bclient)
        if bclient:
            client = self.clients.getByCID(bclient['cid'])

            if client:
                # update existing client
                self.updateClientFromUserinfo(client, bclient)
            else:
                cid = bclient.pop('cid')
                self.clients.newClient(cid, **self.userinfoAttributes(bclient))

        return None

    def OnClientuserinfochanged(self, action, data, match=None):
        return self.OnClientuserinfo(action, data, match)

    def OnUserinfo(self, action, data, match=None):
        _id = self._clientConnectID
        self._clientConnectID = None

        if not _id:
            self.error('OnUserinfo called without a ClientConnect ID')
            return None

        data = '%s %s' % (_id, data)
        if self._verifySlots:
            self.rememberName(data)
            if not self.slotVerified(data):
                return None
        return self.OnClientuserinfo(action, data, match)

    def OnKill(self, action, data, match=None):
        # Kill: 1022 0 6: <world> killed <-NoX-ThorN-> by MOD_FALLING
        # 20:26.59 Kill: 3 2 9: ^9n^2@^9ps killed [^0BsD^7:^0Und^7erKo^0ver^7] by MOD_MP40
        # m = re.match(r'^([0-9]+)\s([0-9]+)\s([0-9]+): (.*?) killed (.*?) by ([A-Z_]+)$', data)
        attacker = self.getClient(attacker=match)
        if not attacker:
            self.bot('No attacker')
            return None

        victim = self.getClient(victim=match)
        if not victim:
            self.bot('No victim')
            return None

        return self.getEvent('EVT_CLIENT_KILL', (100, match.group('aweap'), None), attacker, victim)

    def OnInitgame(self, action, data, match=None):
        options = re.findall(r'\\([^\\]+)\\([^\\]+)', data)

        for o in options:
            if o[0] == 'mapname':
                self.game.mapName = o[1]
            elif o[0] == 'g_gametype':
                self.game.gameType = o[1]
            elif o[0] == 'fs_game':
                self.game.modName = o[1]
            else:
                setattr(self.game, o[0], o[1])

        self.game.startRound()
        return self.getEvent('EVT_GAME_ROUND_START', self.game)

    ####################################################################################################################
    #                                                                                                                  #
    #   OTHER METHODS                                                                                                  #
    #                                                                                                                  #
    ####################################################################################################################

    def getClient(self, match=None, attacker=None, victim=None):
        """
        Get a client object using the best availible data.
        :param match: The match group extracted from the log line parsing
        :param attacker: The attacker group extracted from the log line parsing
        :param victim: The victim group extracted from the log line parsing
        """
        if attacker:
            return self.clients.getByCID(attacker.group('acid'))
        elif victim:
            return self.clients.getByCID(victim.group('cid'))
        elif match:
            return self.clients.getByCID(match.group('cid'))

    def getTeam(self, team):
        """
        Return a B3 team given the team value.
        :param team: The team value
        """
        team = str(team).lower()
        if team == 'free' or team == '0':
            return b3.TEAM_FREE
        elif team == 'red' or team == '1':
            return b3.TEAM_RED
        elif team == 'blue' or team == '2':
            return b3.TEAM_BLUE
        elif team == 'spectator' or team == '3':
            return b3.TEAM_SPEC
        return b3.TEAM_UNKNOWN

    ####################################################################################################################
    #                                                                                                                  #
    #   B3 PARSER INTERFACE IMPLEMENTATION                                                                             #
    #                                                                                                                  #
    ####################################################################################################################

    def message(self, client, text):
        """
        Send a private message to a client.
        :param client: The client to who send the message.
        :param text: The message to be sent.
        """
        if client is None:
            # do a normal say
            self.say(text)
            return

        if client.cid is None:
            # skip this message
            return

        lines = []
        message = prefixText([self.msgPrefix, self.pmPrefix], text)
        message = message.strip()
        for line in self.getWrap(message):
            lines.append(self.getCommand('message', cid=client.cid, message=line))
        self.writelines(lines)

    def say(self, text):
        """
        Broadcast a message to all players.
        :param text: The message to be broadcasted
        """
        lines = []
        message = prefixText([self.msgPrefix], text)
        message = message.strip()
        for line in self.getWrap(message):
            lines.append(self.getCommand('say', message=line))
        self.writelines(lines)
    
    def saybig(self, text):
        """
        Broadcast a message to all players in a way that will catch their attention.
        :param text: The message to be broadcasted
        """
        for c in range(1, 6):
            self.say('^%i%s' % (c, text))

    def smartSay(self, client, text):
        """
        Send a message to the game chat area with visibility regulated by the client dead state.
        :param client: The client whose state will regulate the message visibility.
        :param text: The message to be sent.
        """
        if client and (client.state == b3.STATE_DEAD or client.team == b3.TEAM_SPEC):
            self.verbose('Say dead state: %s, team %s', client.state, client.team)
            self.sayDead(text)
        else:
            self.verbose('Say all')
            self.say(text)

    def sayDead(self, text):
        """
        Send a private message to all the dead clients.
        :param text: The message to be sent.
        """
        lines = []
        message = prefixText([self.msgPrefix, self.deadPrefix], text)
        message = message.strip()
        wrapped = self.getWrap(message)
        for client in self.clients.getClientsByState(b3.STATE_DEAD):
            if client.cid:                
                for line in wrapped:
                    lines.append(self.getCommand('message', cid=client.cid, message=line))
        self.writelines(lines)

    def kick(self, client, reason='', admin=None, silent=False, *kwargs):
        """
        Kick a given client.
        :param client: The client to kick
        :param reason: The reason for this kick
        :param admin: The admin who performed the kick
        :param silent: Whether or not to announce this kick
        """
        if isinstance(client, str) and re.match('^[0-9]+$', client):
            self.write(self.getCommand('kick', cid=client, reason=reason))
            return

        if self.PunkBuster:
            self.PunkBuster.kick(client, 0.5, reason)
        elif client.cid is not None:
            # not for a player who is offline: ET reads 'None' as slot 0
            self.write(self.getCommand('kick', cid=client.cid, reason=reason))

        if admin:
            variables = self.getMessageVariables(client=client, reason=reason, admin=admin)
            fullreason = self.getMessage('kicked_by', variables)
        else:
            variables = self.getMessageVariables(client=client, reason=reason)
            fullreason = self.getMessage('kicked', variables)

        if not silent and fullreason != '':
            self.say(fullreason)

        self.queueEvent(self.getEvent('EVT_CLIENT_KICK', {'reason': reason, 'admin': admin}, client))
        client.disconnect()

    def kickbyfullname(self, client, reason='', admin=None, silent=False, *kwargs):
        """
        Kick the client matching the given name.
        We get here if a name was given, and the name was not found as
        a client: this will allow the kicking of non autenticated players
        :param client: The client name
        :param reason: The reason for this kick
        :param admin: The admin who performed the kick
        :param silent: Whether or not to announce this kick
        """
        # We get here if a name was given, and the name was not found as a client
        # This will allow the kicking of non autenticated players
        if client.strip().lower() in ('all', 'allbots'):
            # not a name for the engine: "kick all" kicks everyone, whatever their level
            if admin:
                admin.message('^7Invalid parameters')
            return
        if 'kickbyfullname' in list(self._commands.keys()):
            self.debug('Trying kick by full name: %s for %s' % (client, reason))
            result = self.write(self.getCommand('kickbyfullname', name=client))
            if result.endswith('is not on the server\n'):
                admin.message('^7You need to use the full exact name to kick this player')
            elif result.endswith('was kicked.\n'):
                admin.message('^7Player kicked using full exact name')

    def ban(self, client, reason='', admin=None, silent=False, *kwargs):
        """
        Ban a given client.
        :param client: The client to ban
        :param reason: The reason for this ban
        :param admin: The admin who performed the ban
        :param silent: Whether or not to announce this ban
        """
        if isinstance(client, b3.clients.Client) and not client.guid:
            # client has no guid, kick instead
            return self.kick(client, reason, admin, silent)
        elif isinstance(client, str) and re.match('^[0-9]+$', client):
            self.write(self.getCommand('ban', cid=client, reason=reason))
            return
        elif not client.id:
            # no client id, database must be down, do tempban
            self.error('Q3AParser.ban(): no client id, database must be down, doing tempban')
            return self.tempban(client, reason, 1440, admin, silent)

        if self.PunkBuster:
            self.PunkBuster.ban(client, reason)
            # bans will only last 7 days, this is a failsafe incase a ban cant
            # be removed from punkbuster
            #self.PunkBuster.kick(client, 1440 * 7, reason)
        elif client.cid is not None:
            self.write(self.getCommand('ban', cid=client.cid, reason=reason))

        if admin:
            variables = self.getMessageVariables(client=client, reason=reason, admin=admin)
            fullreason = self.getMessage('banned_by', variables)
        else:
            variables = self.getMessageVariables(client=client, reason=reason)
            fullreason = self.getMessage('banned', variables)

        if not silent and fullreason != '':
            self.say(fullreason)

        self.queueEvent(self.getEvent('EVT_CLIENT_BAN', {'reason': reason, 'admin': admin}, client))
        client.disconnect()

    def unban(self, client, reason='', admin=None, silent=False, *kwargs):
        """
        Unban a client.
        :param client: The client to unban
        :param reason: The reason for the unban
        :param admin: The admin who unbanned this client
        :param silent: Whether or not to announce this unban
        """
        if self.PunkBuster:
            if client.pbid:
                result = self.PunkBuster.unBanGUID(client)

                if result and admin:
                    admin.message('^3Unbanned^7: %s^7: %s' % (client.exactName, result))
                
                if admin:
                    variables = self.getMessageVariables(client=client, reason=reason, admin=admin)
                    fullreason = self.getMessage('unbanned_by', variables)
                else:
                    variables = self.getMessageVariables(client=client, reason=reason)
                    fullreason = self.getMessage('unbanned', variables)

                if not silent and fullreason != '':
                    self.say(fullreason)
            elif admin:
                admin.message('%s^7 unbanned but has no punkbuster id' % client.exactName)
        elif admin:
            admin.message('^3Unbanned^7: %s^7. You may need to manually remove the user '
                          'from the game\'s ban file.' % client.exactName)

    def tempban(self, client, reason='', duration=2, admin=None, silent=False, *kwargs):
        """
        Tempban a client.
        :param client: The client to tempban
        :param reason: The reason for this tempban
        :param duration: The duration of the tempban
        :param admin: The admin who performed the tempban
        :param silent: Whether or not to announce this tempban
        """
        duration = b3.functions.time2minutes(duration)
        if isinstance(client, b3.clients.Client) and not client.guid:
            # client has no guid, kick instead
            return self.kick(client, reason, admin, silent)
        elif isinstance(client, str) and re.match('^[0-9]+$', client):
            self.write(self.getCommand('tempban', cid=client, reason=reason))
            return
        elif admin:
            banduration = b3.functions.minutesStr(duration)
            variables = self.getMessageVariables(client=client, reason=reason, admin=admin, banduration=banduration)
            fullreason = self.getMessage('temp_banned_by', variables)
        else:
            banduration = b3.functions.minutesStr(duration)
            variables = self.getMessageVariables(client=client, reason=reason, banduration=banduration)
            fullreason = self.getMessage('temp_banned', variables)

        if self.PunkBuster:
            # punkbuster acts odd if you ban for more than a day
            # tempban for a day here and let b3 re-ban if the player
            # comes back
            if duration > 1440:
                duration = 1440

            self.PunkBuster.kick(client, duration, reason)
        elif client.cid is not None:
            self.write(self.getCommand('tempban', cid=client.cid, reason=reason))

        if not silent and fullreason != '':
            self.say(fullreason)

        self.queueEvent(self.getEvent('EVT_CLIENT_BAN_TEMP', {'reason': reason,
                                                              'duration': duration,
                                                              'admin': admin}, client))
        client.disconnect()

    def rotateMap(self):
        """
        Load the next map/level.
        """
        self.say('^7Changing map to next map')
        time.sleep(1)
        self.write('map_rotate 0')
        
    def changeMap(self, mapname):
        """
        Load a given map/level.
        """
        self.say('^7Changing map to %s' % mapname)
        time.sleep(1)
        self.write('map %s' % mapname)

    def getPlayerPings(self, filter_client_ids=None):
        """
        Returns a dict having players' id for keys and players' ping for values.
        :param filter_client_ids: If filter_client_id is an iterable, only return values for the given client ids.
        """
        data = self.write('status')
        if not data:
            return {}

        players = {}
        for line in data.split('\n'):
            m = re.match(self._regPlayerShort, line)
            if not m:
                m = re.match(self.statusRegex(data), line.strip())
            
            if m and m.group('ping').isdigit():
                players[str(m.group('slot'))] = int(m.group('ping'))
        
        return players
        
    def getPlayerScores(self):
        """
        Returns a dict having players' id for keys and players' scores for values.
        """
        data = self.write('status')
        if not data:
            return {}

        players = {}
        for line in data.split('\n'):
            #self.debug('Line: ' + line + "-")
            m = re.match(self._regPlayerShort, line)
            if not m:
                m = re.match(self.statusRegex(data), line.strip())
            
            if m:  
                players[str(m.group('slot'))] = int(m.group('score'))
            #elif '------' not in line and 'map: ' not in line and 'num score ping' not in line:
                #self.verbose('getPlayerScores() = Line did not match format: %s' % line)
        
        return players

    def getPlayerList(self, maxRetries=None):
        """
        Query the game server for connected players.
        Return a dict having players' id for keys and players' data as another dict for values.
        """
        if self.PunkBuster:
            return self.PunkBuster.getPlayerList()
        else:
            data = self.write('status', maxRetries=maxRetries)
            if not data:
                return {}

            players = {}
            lastslot = -1
            regex = self._regPlayerModern if self._reModernHeader.search(data) else self.getStatusRegex(data)
            for line in data.split('\n')[3:]:
                m = re.match(regex, line.strip())
                if m:
                    d = m.groupdict()
                    if int(m.group('slot')) > lastslot:
                        lastslot = int(m.group('slot'))
                        d['pbid'] = None
                        players[str(m.group('slot'))] = d
                        
                    else:
                        self.debug('Duplicate or incorrect slot number - '
                                   'client ignored %s last slot %s' % (m.group('slot'), lastslot))

        return players

    # a name may go into "dumpuser" only as printable ASCII without the characters the engine's command parser treats
    # specially; the engine's Info_SetValueForKey never lets '"', ';' or '\' into a name anyway
    _reDumpuserName = re.compile(r"[\x20-\x7e]{1,64}")
    _dumpuserForbidden = ('"', ';', '\\', '//', '/*')

    @staticmethod
    def cleanName(name):
        """
        Return the name as the engine's Q_CleanStr makes it: a '^' followed by any other character than '^' is a colour
        code and is dropped with that character, and only printable ASCII is kept. dumpuser matches this form.
        """
        out = []
        i = 0
        while i < len(name):
            c = name[i]
            if c == '^' and i + 1 < len(name) and name[i + 1] != '^':
                i += 2
                continue
            if ' ' <= c <= '~':
                out.append(c)
            i += 1
        return ''.join(out)

    # the address column of the parsers' status patterns, and what it may hold: NET_AdrToString gives "bot" for bots
    _statusAddress = (r'(?P<ip>[0-9.]+):(?P<port>[0-9-]+)\s+', r'(?P<ip>[0-9.]+)\s+')
    _anyStatusAddress = r'(?:(?P<ip>[0-9.]+)(?::(?P<port>[0-9-]+))?|(?P<local>bot|\S+))\s+'

    def getStatusRows(self, limited=True):
        """
        Return {slot: row} from rcon status, players still connecting (CNCT) and bots (row['local'] is 'bot')
        included; None without an answer.
        """
        data = self.askServer('status', limited)
        if not data:
            return None
        rows = self.parseStatusRows(data)
        if rows is None:
            self._oddAnswers += 1
            if self._oddAnswers >= 3:
                self._statusUnreadable, self._statusProbe = True, time.time() + 60
                if self._oddAnswers == 3:
                    self.error('B3 does not understand what this server answers to "status": it can only use what the '
                               'game log says about the players. The answer starts with %r', data.strip().split('\n')[0][:100])
            return None
        self._oddAnswers, self._statusUnreadable = 0, False
        self._statusComplete = self.isStatusComplete(data)
        return rows

    # ioquake3 has "cl score ping name address rate" since 2017, the others "num score ping name lastmsg address ..."
    _reStatusHeader = re.compile(r'^\s*(?:num|cl)\s+score\s', re.MULTILINE)
    _reModernHeader = re.compile(r'^\s*cl\s+score\s+ping\s+name\s+address\s+rate\s*$', re.MULTILINE)
    _regPlayerModern = re.compile(r'^(?P<slot>[0-9]+)\s+'
                                  r'(?P<score>-?[0-9]+)\s+'
                                  r'(?P<ping>[0-9]+|CON|ZMB)\s+'
                                  r'(?P<name>.*?)\s+'
                                  r'\^7(?:(?P<ip>[0-9]+(?:\.[0-9]+){3})(?::(?P<port>[0-9]+))?|(?P<local>[^\s^]+))\s+'
                                  r'(?P<rate>[0-9]+)$')

    def statusRegex(self, status):
        """
        Return the regular expression for the player lines of this rcon status answer: the parser's own one, with the
        words the engine writes in place of a ping or an address, or the one of the current ioquake3.
        """
        if self._reModernHeader.search(status):
            return self._regPlayerModern
        regex = self.getStatusRegex(status)
        pattern = re.sub(r'\(\?P<ping>[^)]*\)', '(?P<ping>[0-9]+|CNCT|ZMBI|DEMO)', regex.pattern, count=1)
        if re.search(r'^\s*num\s+score\s.*\srate\s+lastConnectTime\s*$', status, re.MULTILINE):
            pattern = re.sub(r'\$$', r'\\s+[0-9]+$', pattern)  # ET: Legacy
        for address in self._statusAddress:
            if address in pattern:
                pattern = pattern.replace(address, self._anyStatusAddress)
                break
        return re.compile(pattern, regex.flags)

    def isStatusComplete(self, data):
        """
        Whether a rcon status answer has its header and its last line is not cut.
        """
        lines = [line for line in data.split('\n') if line.strip()]
        if not self._reStatusHeader.search(data):
            return False
        return bool(re.match(r'[\s-]+$', lines[-1]) or lines[-1].split()[0] in self.parseStatusRows(data))

    def parseStatusRows(self, data):
        """
        Return {slot: row}, or None when this is not a rcon status answer.
        """
        if not self._reStatusHeader.search(data):
            return None
        regex = self.statusRegex(data)
        rows = {}
        for line in data.split('\n'):
            line = line.strip()
            m = regex.match(line)
            if m:
                row = m.groupdict()
                # one blank follows the ping: the others are the name's
                gap = line[m.end('ping'):m.start('name')]
                if row['name'] and gap.isspace():
                    row['name'] = gap[1:] + row['name']
                rows.setdefault(m.group('slot'), row)
        return rows

    def parseDumpuser(self, data):
        """
        Return a dumpuser answer as a dict. SECURITY: the first value of a key counts, see splitUserInfo.
        """
        info, seen = {}, set()
        for line in data.split('\n'):
            line = line.strip()
            if not line or line == "userinfo" or line == "--------":
                continue
            # the key is padded to 20 columns in Quake 3 and to 24 (+2) in ET: Legacy: split on the first blanks
            var, _, val = line.partition(' ')
            if var.lower() not in seen:
                seen.add(var.lower())
                info[var] = val.strip()
        return info

    def queryClientUserInfoByCid(self, cid):
        r"""
        Return the userinfo of the player on this slot as "<cid> \key\value...", or None.

        Quake 3 1.32, Wolfenstein: ET 2.60b and ET: Legacy look the dumpuser argument up by player NAME only (raw or
        Q_CleanStr'd, SV_GetPlayerByName): "dumpuser 4" answers "Player 4 is not on the server". ioquake3 takes a name
        or a slot. So the slot's name is read from status and sent, and the reply is accepted only when its name (and
        its IP, when both sides show one) is that slot's: a player who copies someone's name never gets their guid.

        ]\rcon dumpuser "Courgette"
        userinfo
        --------
        ip                  81.56.143.41
        name                Courgette
        cl_guid             201AB4BBC40B4EC7445B49CE82D209EC
        """
        cid = str(cid)
        rows = self.slotRows(cid)
        if not rows and self._statusUnreadable:
            rows = {c: {'name': name} for c, (name, _) in self._slotNames.items()}
        row = rows.get(cid)
        if not row or row.get('local') == 'bot':
            self.debug('dumpuser: slot %s is not in status', cid)
            return None
        name = self.engineName(cid, row)
        others = [s for s, r in rows.items() if s != cid and self.engineName(s, r).lower() == name.lower()]
        if (self._reDumpuserName.fullmatch(name)
                and not any(f in name for f in self._dumpuserForbidden) and not others):
            # in quotes the engine compares the spaces around the name too
            target = '"%s"' % name
        else:
            # no name the engine could tell apart: ioquake3 still takes the slot number
            self.debug('dumpuser: slot %s has no unique sendable name (%r): asking by slot', cid, name)
            target = cid

        data = self.askServer('dumpuser %s' % target, cid=cid)
        if not name and not others and data.startswith('Player '):
            # a name without ASCII is empty for Q_CleanStr, and "" is an argument like any other (Cmd_TokenizeString)
            self._slotFailures.pop(cid, None)
            target = '""'
            data = self.askServer('dumpuser ""', cid=cid)
        if not data:
            return None
        if data.split('\n')[0].strip() != "userinfo":
            self.debug("dumpuser %s returned : %s" % (target, data))
            return None

        info = self.parseDumpuser(data)

        # deny by default: the reply must be this slot's player
        if self.cleanName(info.get('name', '')).strip().lower() != name.strip().lower():
            self.warning('dumpuser %s answered for %r, not for slot %s (%r): ignored', target, info.get('name'), cid, name)
            return None
        m = re.match(r'^([0-9.]+)(?::([0-9-]+))?$', info.get('ip', ''))
        reply_ip, reply_port = m.groups() if m else (None, None)
        if row.get('ip') and (reply_ip and reply_ip != row['ip']
                              or reply_port and row.get('port') and reply_port != row['port']):
            # either somebody else took the name, or the player wrote this address into his userinfo (Quake 3 1.32
            # only writes the ip there when it is empty): who has the name now tells the two apart
            again = self.askServer('status')
            now_there = self.parseStatusRows(again) if again and self.isStatusComplete(again) else None
            same = [s for s, r in (now_there or {}).items() if self.engineName(s, r).lower() == name.lower()]
            if same != [cid] or self.connectionOf(now_there[cid]) != self.connectionOf(row) \
                    or now_there[cid].get('port') != row.get('port') or self.slotChanged(cid):
                self.warning('dumpuser %s answered with IP %s, but slot %s is at %s: ignored', target, info.get('ip'),
                             cid, row['ip'])
                return None
            self.warning('The player on slot %s has a false address in his userinfo: %s, but he is at %s', cid,
                         info.get('ip'), row['ip'])

        return self.serverUserinfo(cid, info, row)

    def engineName(self, cid, row):
        """
        Return the name of a status row as dumpuser wants it. Status shows the spaces before a name; those after it only
        where a '^7' ends the name (Quake 3): else they look like the padding of the column, and the log line has them.
        """
        name = row.get('name') or ''
        if name.endswith('^7'):
            return self.cleanName(name)
        name = self.cleanName(name)
        logged = self.cleanName(self._slotNames.get(str(cid), ('',))[0] or '')
        if logged.strip().lower() == name.strip().lower():
            name = name.rstrip() + logged[len(logged.rstrip()):]
        return name

    _otherNameDelay = 60  # seconds after which the server is believed although the log has another name

    def fitsLog(self, cid, name):
        """
        Whether the server has the name on the slot which the game log gave last. Another one means that B3 does not have
        the end of the log yet (a copy of a remote log comes late), and the answer is about a later player. Some mods
        change the names, so that this holds only for a while.
        """
        cid = str(cid)
        logged, line = self._slotNames.get(cid, ('', None))
        server, log = self.nameKey(re.sub(r'\^7$', '', name)), self.nameKey(logged)
        # rcon status cuts the names after 31 characters
        if not line or not server or not log or server == log or len(name) >= 31 and log.startswith(server):
            self._slotOtherNames.pop(cid, None)
            return True
        now, event = time.time(), self._slotEvents.get(cid, 0)
        since, since_event = self._slotOtherNames.setdefault(cid, (now, event))
        if since_event != event:
            since = now
            self._slotOtherNames[cid] = (now, event)
        if now - since >= self._otherNameDelay:
            return True
        self.debug('Slot %s: the log has the name %r and the server %r: answer ignored for now', cid, logged, name)
        return False

    def serverUserinfo(self, cid, info, row):
        """
        Return a dumpuser answer as "<cid> \\key\\value...", with the address the server itself shows for the slot: the one
        in the userinfo can be the player's own text.
        """
        if not self.fitsLog(cid, info.get('name', '')):
            return None
        info = dict(info)
        if row and row.get('ip'):
            for k in [k for k in info if k.lower() == 'ip']:
                del info[k]
            info = dict({'ip': row['ip'] + (':' + row['port'] if row.get('port') else '')}, **info)
        return "%s " % cid + ''.join("\\%s\\%s" % (k, v) for k, v in info.items())

    def getStatusRegex(self, status):
        """
        Return the regular expression matching a player line of this rcon status output.
        :param status: The whole rcon status output (a parser may pick a layout from its header)
        """
        return self._regPlayer

    def getCvar(self, cvar_name):
        """
        Return a CVAR from the server.
        :param cvar_name: The CVAR name.
        """
        if self._reCvarName.match(cvar_name):
            val = self.write(cvar_name)
            self.debug('Get cvar %s = [%s]', cvar_name, val)

            m = None
            for f in self._reCvar:
                m = re.match(f, val)
                if m:
                    break

            if m:
                if m.group('cvar').lower() == cvar_name.lower():
                    try:
                        default_value = m.group('default')
                    except IndexError:
                        default_value = None
                    return b3.cvar.Cvar(m.group('cvar'), value=m.group('value'), default=default_value)
            else:
                return None

    def setCvar(self, cvar_name, value):
        """
        Set a CVAR on the server.
        :param cvar_name: The CVAR name
        :param value: The CVAR value
        """
        if re.match('^[a-z0-9_.]+$', cvar_name, re.IGNORECASE):
            self.debug('Set cvar %s = [%s]', cvar_name, value)
            self.write(self.getCommand('set', name=cvar_name, value=value))
        else:
            self.error('%s is not a valid cvar name', cvar_name)

    def set(self, cvar_name, value):
        """
        Set a CVAR on the server.
        :param cvar_name: The CVAR name
        :param value: The CVAR value
        """
        self.warning('Use of deprecated method: set(): please use: setCvar()')
        self.setCvar(cvar_name, value)

    def getMap(self):
        """
        Return the current map/level name.
        """
        data = self.write('status')
        if not data:
            return None

        line = data.split('\n')[0]
        m = re.match(self._reMapNameFromStatus, line.strip())
        if m:
            return str(m.group('map'))

        return None

    def getMaps(self):
        pass

    def getNextMap(self):
        pass

    def findNextMap(self, data, seen=()):
        """
        Return the map the "nextmap" cvar leads to, or None.
        """
        # "nextmap" is: "vstr next4; echo test; vstr aupo3; map oasago2"
        # the last command in the line is the one that decides what is the next map
        # in a case like : map oasago2; echo test; vstr nextmap6; vstr nextmap3
        # the parser will recursively look at the last vstr var, and if it can't find a map there,
        # fallback to the last map command
        self.debug('Extracting nextmap name from: %s' % data)
        commands = re.findall(r'(?:"|;)\s*(vstr|map) ([a-z0-9_]+)', data or '', re.IGNORECASE)
        if not commands:
            self.debug('No nextmap found in this string')
            return None
        kind, value = commands[-1]
        if kind.lower() == 'vstr':
            # cvars which lead back to one another have no next map
            if value.lower() not in seen:
                self.debug('Nextmap is redirecting to var: %s' % value)
                nextmap = self.findNextMap(self.write(value), seen + (value.lower(),))
                if nextmap:
                    return nextmap
            maps = [v for k, v in commands if k.lower() == 'map']
            value = maps[-1] if maps else None
        self.debug('Found nextmap: %s' % value)
        return value

    def getPlayerListForSync(self):
        """
        Return getPlayerList(), or None when it is empty although the server did not say that nobody is connected
        (no answer to rcon): Clients.sync() then keeps the clients.
        """
        players = self.getPlayerList(maxRetries=4)
        if players:
            return players
        data = self.write('status')
        if not data or not self._reStatusHeader.search(data):
            return None  # no answer, or not a player list (i.e. "Bad rconpassword")
        # a line which starts like a player's but is not understood is not "nobody"
        unknown = [line for line in data.split('\n') if re.match(r'\s*[0-9]+\s+-?[0-9]+\s+\S', line)
                   and not re.search(r'\s(?:bot|unknown|loopback)\s+-?[0-9]+\s+[0-9]+\s*$', line)]
        return None if unknown else players

    def sync(self):
        """
        For all connected players returned by self.get_player_list(), get the matching Client
        object from self.clients (with self.clients.get_by_cid(cid) or similar methods) and
        look for inconsistencies. If required call the client.disconnect() method to remove
        a client from self.clients.
        This is mainly useful for games where clients are identified by the slot number they
        occupy. On map change, a player A on slot 1 can leave making room for player B who
        connects on slot 1.
        """
        plist = self.getPlayerListForSync()
        if plist is None:
            self.warning('Skipping clients synchronization: could not retrieve the player list from the server')
            return None
        mlist = {}

        for cid, c in plist.items():
            client = self.clients.getByCID(cid)
            if client:
                if client.guid and 'guid' in list(c.keys()):
                    if client.guid == c['guid']:
                        # player matches
                        self.debug('in-sync %s == %s', client.guid, c['guid'])
                        mlist[str(cid)] = client
                    else:
                        self.debug('no-sync %s <> %s', client.guid, c['guid'])
                        client.disconnect()
                elif client.ip and 'ip' in list(c.keys()):
                    if client.ip == c['ip']:
                        # player matches
                        self.debug('in-sync %s == %s', client.ip, c['ip'])
                        mlist[str(cid)] = client
                    else:
                        self.debug('no-sync %s <> %s', client.ip, c['ip'])
                        client.disconnect()
                else:
                    self.debug('no-sync: no guid or ip found')
        
        return mlist

    def authorizeClients(self):
        """
        For all connected players, fill the client object with properties allowing to find
        the user in the database (usualy guid, or punkbuster id, ip) and call the
        Client.auth() method.
        """
        players = self.getPlayerList(maxRetries=4)
        self.verbose('authorizeClients() = %s' % players)

        for cid, p in players.items():
            sp = self.clients.getByCID(cid)
            if sp and not self.slotChanged(cid, current=True):
                # Only set provided data, otherwise use the currently set data (status without PunkBuster gives
                # pbid None: it must not wipe the pbid the game log gave)
                sp.ip = p.get('ip') or sp.ip
                sp.pbid = p.get('pbid') or sp.pbid
                sp.guid = p.get('guid') or sp.guid
                sp.data = p
                sp.auth()

    ####################################################################################################################
    #                                                                                                                  #
    #   ALTER THE WAY ADMIN.PY WORKS FOR SOME Q3A BASED GAMES                                                          #
    #                                                                                                                  #
    ####################################################################################################################

    def patch_b3_admin_plugin(self):
        """
        Monkey patches the admin plugin
        """
        def new_cmd_kick(this, data, client=None, cmd=None):
            """
            <name> [<reason>] - kick a player
            <fullexactname> [<reason>] - kick an incompletely authed player
            """
            m = this.parseUserCmd(data)
            if not m:
                client.message('^7Invalid parameters')
                return False

            cid, keyword = m
            reason = this.getReason(keyword)

            if not reason and client.maxLevel < this._noreason_level:
                client.message('^1ERROR: ^7You must supply a reason')
                return False

            sclient = this.findClientPrompt(cid, client)
            if sclient:
                if sclient.cid == client.cid:
                    this.console.say(this.getMessage('kick_self', client.exactName))
                    return True
                elif sclient.maxLevel >= client.maxLevel:
                    if sclient.maskGroup:
                        client.message('^7%s ^7is a masked higher level player, can\'t kick' % sclient.exactName)
                    else:
                        message = this.getMessage('kick_denied', sclient.exactName, client.exactName, sclient.exactName)
                        this.console.say(message)
                    return True
                else:
                    sclient.kick(reason, keyword, client)
                    return True
            elif re.match('^[0-9]+$', cid):
                # failsafe, do a manual client id kick
                this.console.kick(cid, reason, client)
            else:
                this.console.kickbyfullname(cid, reason, client)

        admin_plugin = self.getPlugin('admin')
        command = admin_plugin._commands['kick']
        command.func = types.MethodType(new_cmd_kick, admin_plugin)
        command.help = new_cmd_kick.__doc__.strip()