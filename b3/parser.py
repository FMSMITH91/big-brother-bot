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

__author__ = 'ThorN, Courgette, xlr8or, Bakes, Ozon, Fenix'
__version__ = '1.43.6'


import os
import sys
import re
import time
import _thread
import threading
import datetime
import dateutil.tz
import queue
import atexit
import socket
import glob

import b3
import b3.config
import b3.exitcodes
import b3.health
import b3.eventfeed
import b3.control
import b3.storage
import b3.events
import b3.output
import b3.game
import b3.cron
import b3.parsers.q3a.rcon
import b3.timezones

from configparser import NoOptionError
from collections import OrderedDict
from b3 import __version__ as currentVersion
from b3.clients import Clients
from b3.clients import Group
from b3.decorators import Memoize
from b3.exceptions import MissingRequirement
from b3.functions import getModule
from b3.functions import vars2printf
from b3.functions import main_is_frozen
from b3.functions import splitDSN
from b3.functions import right_cut
from b3.functions import topological_sort
from b3.plugin import PluginData
from b3.update import B3version
from textwrap import TextWrapper
from traceback import extract_tb


try:
    from xml.etree import cElementTree as ElementTree
except ImportError:
    from xml.etree import ElementTree


class Parser(object):

    OutputClass = b3.parsers.q3a.rcon.Rcon  # default output class set to the q3a rcon class

    _commands = {}  # will hold RCON commands for the current game
    _cron = None  # cron instance
    _events = {}  # available events (K=>EVENT)
    _eventNames = {}  # available event names (K=>NAME)
    _eventsStats_cronTab = None  # crontab used to log event statistics
    _handlers = {}  # event handlers
    _lineTime = None  # used to track log file time changes
    _lineFormat = re.compile('^([a-z ]+): (.*?)', re.IGNORECASE)
    _line_color_prefix = ''  # a color code prefix to be added to every line resulting from getWrap
    _line_length = 80  # max wrap length
    _messages = {}  # message template cache
    _message_delay = 0  # delay between consequent sent say messages (apply also to private messages)
    _multiline = False # whether linebreaks \n can be manually used in messages
    _multiline_noprefix = False # whether B3 adds > to multiline messages
    _paused = False  # set to True when B3 is paused
    _pauseNotice = False  # whether to notice B3 being paused
    _partialLine = ''  # trailing game log bytes read before the game server finished writing the line
    _plugins = OrderedDict()  # plugin instances
    _port = 0  # the port used by the gameserver for clients connection
    _publicIp = ''  # game server public ip address
    _rconIp = ''  # the ip address where to forward RCON commands
    _rconPort = None  # the virtual port where to forward RCON commands
    _rconPassword = ''  # the rcon password set on the server
    _reColor = re.compile(r'\^[0-9a-z]') # regex used to strip out color codes from a given string
    _timeStart = None  # timestamp when B3 has first started
    _use_color_codes = True  # whether the game supports color codes or not

    autorestart = False  # whether B3 has been started in autorestart mode
    clients = None
    config = None  # parser configuration file instance
    delay = 0.33  # time between each game log lines fetching
    _min_delay = 0.01  # minimum accepted value for the configured delay (avoid busy-spinning)
    delay2 = 0.02  # time between each game log line processing: max number of lines processed in one second
    encoding = 'latin-1'
    game = None
    gameName = None # console name
    log = None  # logger instance
    logTime = 0  # time in seconds of epoch of game log
    name = 'b3'  # bot name
    output = None  # will contain the instance used to send data to the game server (default to b3.parsers.q3a.rcon.Rcon)
    privateMsg = False  # will be set to True if the game supports private messages
    queue = None  # event queue
    rconTest = False  # whether to perform RCON testing or not
    remoteLog = False
    screen = None
    storage = None  # storage module instance
    health = None  # b3.health.Health: the health file writer (None when disabled)
    eventFeed = None  # b3.eventfeed.EventFeed: events.jsonl (None when disabled)
    control = None  # b3.control.ControlServer: the local control socket (None unless b3::control_socket is set)
    type = None
    working = True  # whether B3 is running or not
    _lastAuthRetry = 0
    _authRetryInterval = 10  # seconds
    _reloadRequested = False  # set by SIGHUP: the main loop reloads the plugin configurations
    wrapper = None  # textwrapper instance

    deadPrefix = '[DEAD]^7'  # say dead prefix
    msgPrefix = ''  # say prefix
    pmPrefix = '^8[pm]^7'  # private message prefix
    prefix = '^2%s:^3'  # B3 prefix

    # default messages in case one is missing from config file
    _messages_default = {
        "kicked_by": "$clientname^7 was kicked by $adminname^7 $reason",
        "kicked": "$clientname^7 was kicked $reason",
        "banned_by": "$clientname^7 was banned by $adminname^7 $reason",
        "banned": "$clientname^7 was banned $reason",
        "temp_banned_by": "$clientname^7 was temp banned by $adminname^7 for $banduration^7 $reason",
        "temp_banned": "$clientname^7 was temp banned for $banduration^7 $reason",
        "unbanned_by": "$clientname^7 was un-banned by $adminname^7 $reason",
        "unbanned": "$clientname^7 was un-banned $reason",
    }

    _frostBiteGameNames = ['bfbc2', 'moh', 'bf3', 'bf4']

    # === Exiting ===
    #
    # The parser runs two threads: main and handler.  The main thread is
    # responsible for the main loop parsing and queuing events, and process
    # termination. The handler thread is responsible for processing queued events
    # including raising ``SystemExit'' when a user-requested exit is needed.
    #
    # The ``SystemExit'' exception bubbles up only as far as the top of the handler
    # thread -- the ``handleEvents'' method.  To expose the exit status to the
    # ``run'' method in the main thread, we store the value in ``exitcode''.
    #
    # Since the teardown steps in ``run'' and ``handleEvents'' would occur in
    # parallel, we use a lock (``exiting'') to ensure that ``run'' waits for
    # ``handleEvents'' to finish before proceeding.
    #
    # How exiting works, in detail:
    #
    #   - the parallel loops in run() and handleEvents() are terminated only when working==False.
    #   - die() or restart() invokes shutdown() from the handler thread.
    #   - the exiting lock is acquired by shutdown() in the handler thread before it sets working=False to
    #     end both loops.
    #   - die() or restart() raises SystemExit in the handler thread after shutdown() and a few seconds delay.
    #   - when SystemExit is caught by handleEvents(), its exit status is pushed to the main context via exitcode.
    #   - handleEvents() ensures the exiting lock is released when it finishes.
    #   - run() waits to acquire the lock in the main thread before proceeding with teardown, repeating
    #     sys.exit(exitcode) from the main thread if set.
    #
    #   In the case of an abnormal exception in the handler thread, ``exitcode''
    #   will be None and the ``exiting'' lock will be released when``handleEvents''
    #   finishes so the main thread can still continue.
    #
    #   Exits occurring in the main thread do not need to be synchronised.
    #
    #   shutdown() may also be called by another thread (SIGTERM, critical() in a crontab or a timer): the handler
    #   thread then waits for it to finish before releasing the lock.
    #
    #   SIGTERM: the signal handler only calls requestStop(). The b3-stop thread runs shutdown(), so the main thread is
    #   free to release whatever lock it held when the signal came, and ends the process itself if the main thread is
    #   still there after _stopTimeout seconds.

    exiting = _thread.allocate_lock()
    exitcode = None
    stopRequested = False  # set by requestStop(): B3 stops with exit status 0
    _stopEvent = None  # wakes up the b3-stop thread
    _stopTimeout = 20  # seconds; containers are killed 30 seconds after SIGTERM
    _shuttingDown = False  # True while shutdown() is running

    def __new__(cls, *args, **kwargs):
        cls.__read = cls.__read_input
        if sys.platform == 'darwin':
            cls.__read = cls.___read_input_darwin
        return object.__new__(cls)

    def __init__(self, conf, options):
        """
        Object contructor.
        :param conf: The B3 configuration file
        :param options: command line options
        """
        # per-instance copies of the class-level containers (event maps, handlers, message cache...)
        b3.functions.own_class_containers(self)
        self._timeStart = self.time()

        # store in the parser whether we are running B3 in autorestart mode so
        # plugins can react on this and perform different operations
        self.autorestart = options.autorestart

        if not self.loadConfig(conf):
            print('CRITICAL ERROR : COULD NOT LOAD CONFIG')
            raise SystemExit(b3.exitcodes.CONFIG)

        # set game server encoding
        if self.config.has_option('server', 'encoding'):
            self.encoding = self.config.get('server', 'encoding')

        # set up logging
        logfile = self.config.getpath('b3', 'logfile')
        log2console = self.config.has_option('devmode', 'log2console') and \
            self.config.getboolean('devmode', 'log2console')

        # make sure the logfile is writable
        logfile = b3.getWritableFilePath(logfile, True)

        try:
            logsize = b3.functions.getBytes(self.config.get('b3', 'logsize'))
        except (TypeError, NoOptionError):
            logsize = b3.functions.getBytes('10MB')

        # create the main logger instance
        self.log = b3.output.getInstance(logfile, self.config.getint('b3', 'log_level'), logsize, log2console)

        # save screen output to self.screen
        self.screen = sys.stdout
        self.screen.write('Activating log   : %s\n' % b3.getShortPath(os.path.abspath(b3.getAbsolutePath(logfile, True))))
        self.screen.flush()

        sys.stdout = b3.output.STDOutLogger(self.log)
        sys.stderr = b3.output.STDErrLogger(self.log)

        # the health file (b3::health_file): started now so a failure later in the startup is reported in it
        self.health = b3.health.from_config(self)
        # the event feed (b3::events_file): penalties and admin commands, one JSON line each
        self.eventFeed = b3.eventfeed.from_config(self)

        # setup ip addresses
        if self.gameName in 'bf3':
            self._publicIp = ''
            if self.config.has_option('server', 'public_ip'):
                self._publicIp = self.config.get('server', 'public_ip')
            self._port = ''
            if self.config.has_option('server', 'port'):
                self._port = self.config.getint('server', 'port')
        else:
            self._publicIp = self.config.get('server', 'public_ip')
            self._port = self.config.getint('server', 'port')

        self._rconPort = self._port    # if rcon port is the same as the game port, rcon_port can be ommited
        self._rconIp = self._publicIp  # if rcon ip is the same as the game port, rcon_ip can be ommited

        if self.config.has_option('server', 'rcon_ip'):
            self._rconIp = self.config.get('server', 'rcon_ip')
        if self.config.has_option('server', 'rcon_port'):
            self._rconPort = self.config.getint('server', 'rcon_port')
        if self.config.has_option('server', 'rcon_password'):
            self._rconPassword = self.config.get('server', 'rcon_password')

        if self._publicIp and self._publicIp[0:1] in ('~', '/'):
            # load ip from a file
            f = open(b3.getAbsolutePath(self._publicIp, decode=True))
            self._publicIp = f.read().strip()
            f.close()

        if self._rconIp[0:1] in ('~', '/'):
            # load ip from a file
            f = open(b3.getAbsolutePath(self._rconIp, decode=True))
            self._rconIp = f.read().strip()
            f.close()

        try:
            # resolve domain names
            self._rconIp = socket.gethostbyname(self._rconIp)
        except socket.gaierror:
            pass

        self.bot('%s', b3.getB3versionString())
        self.bot('Python: %s', sys.version.replace('\n', ''))
        self.bot('Default encoding: %s', sys.getdefaultencoding())
        self.bot('Starting %s v%s for server %s:%s (autorestart = %s)', self.__class__.__name__,
                                                     getattr(getModule(self.__module__), '__version__', ' Unknown'),
                                                     self._rconIp, self._port, 'ON' if self.autorestart else 'OFF')

        # get events
        self.Events = b3.events.eventManager
        self._eventsStats = b3.events.EventsStats(self)

        self.bot('--------------------------------------------')

        # setup bot
        bot_name = self.config.get('b3', 'bot_name')
        if bot_name:
            self.name = bot_name

        bot_prefix = self.config.get('b3', 'bot_prefix')
        if bot_prefix:
            self.prefix = bot_prefix
        else:
            self.prefix = ''

        self.msgPrefix = self.prefix

        # delay between log reads and between each log's line processing
        self.load_config_delays()

        try:
            # setup storage module
            dsn = self.config.get('b3', 'database')
            self.storage = b3.storage.getStorage(dsn=dsn, dsnDict=splitDSN(dsn), console=self)
        except (AttributeError, ImportError) as e:
            # exit if we don't manage to setup the storage module: B3 will stop working upon Admin
            # Plugin loading so it makes no sense to keep going with the console initialization
            self.critical('Could not setup storage module: %s', e, exitcode=b3.exitcodes.DATABASE)

        # establish a connection with the database: without it at startup B3 cannot load the admin plugin's data
        if self.storage.connect() is None:
            self.critical('Could not connect to the database (see the error above)', exitcode=b3.exitcodes.DATABASE)

        # data.b3_schema_version / b3_version / b3_commit: which table layout and which B3 use this database
        if hasattr(self.storage, 'writeSchemaInfo'):
            try:
                self.storage.writeSchemaInfo()
            except Exception as e:
                self.warning('Could not record the schema version in the database: %s', e)

        if self.config.has_option('server', 'game_log'):
            # open log file
            game_log = self.config.get('server', 'game_log')
            if game_log[0:6] == 'ftp://' or game_log[0:7] == 'sftp://' or game_log[0:7] == 'http://':
                self.remoteLog = True
                # the URL may embed ftp/sftp/http credentials: never write the password to the log
                self.bot('Working in remote-log mode: %s', b3.functions.hide_url_password(game_log))
                
                if self.config.has_option('server', 'local_game_log'):
                    f = self.config.getpath('server', 'local_game_log')
                else:
                    logext = str(self._rconIp.replace('.', '_'))
                    logext = 'games_mp_' + logext + '_' + str(self._port) + '.log'
                    f = os.path.normpath(os.path.expanduser(logext))

                # make sure game log file can be written
                f = b3.getWritableFilePath(f, True)

                if self.config.has_option('server', 'log_append'):
                    if not (self.config.getboolean('server', 'log_append') and os.path.isfile(f)):
                        self.screen.write('Creating gamelog : %s\n' % b3.getShortPath(os.path.abspath(f)))
                        ftptempfile = open(f, "w")
                        ftptempfile.close()
                    else:
                        self.screen.write('Append to gamelog: %s\n' % b3.getShortPath(os.path.abspath(f)))
                else:
                    self.screen.write('Creating gamelog : %s\n' % b3.getShortPath(os.path.abspath(f)))
                    ftptempfile = open(f, "w")
                    ftptempfile.close()
                    
            else:
                self.bot('Game log is: %s', game_log)
                f = self.config.getpath('server', 'game_log')

            self.bot('Starting bot reading file: %s', os.path.abspath(f))
            self.screen.write('Using gamelog    : %s\n' % b3.getShortPath(os.path.abspath(f)))

            if os.path.isfile(f):
                self.input = open(f, 'rb')  # bytes: lines are decoded once complete, see Parser.completeLines()
                if self.config.has_option('server', 'seek'):
                    seek = self.config.getboolean('server', 'seek')
                    if seek:
                        self.input.seek(0, os.SEEK_END)
                else:
                    self.input.seek(0, os.SEEK_END)
            else:
                self.screen.write(">>> Cannot read file: %s\n" % os.path.abspath(f))
                self.screen.flush()
                self.critical("Cannot read file: %s", os.path.abspath(f), exitcode=b3.exitcodes.GAME_LOG)

        try:
            # setup rcon
            self.output = self.OutputClass(self, (self._rconIp, self._rconPort), self._rconPassword)
        except Exception as err:
            self.screen.write(">>> Cannot setup RCON: %s\n" % err)
            self.screen.flush()
            self.critical("Cannot setup RCON: %s" % err, exc_info=err, exitcode=b3.exitcodes.RCON)
        
        if self.config.has_option('server', 'rcon_timeout'):
            custom_socket_timeout = self.config.getfloat('server', 'rcon_timeout')
            self.output.socket_timeout = custom_socket_timeout
            self.bot('Setting rcon socket timeout to: %0.3f sec', custom_socket_timeout)

        # allow configurable max line length
        if self.config.has_option('server', 'max_line_length'):
            self._line_length = self.config.getint('server', 'max_line_length')
            self.bot('Setting line_length to: %s', self._line_length)

        # allow configurable line color prefix
        if self.config.has_option('server', 'line_color_prefix'):
            self._line_color_prefix = self.config.get('server', 'line_color_prefix')
            self.bot('Setting line_color_prefix to: "%s"', self._line_color_prefix)

        # allow configurable multiline (manual line breaks)
        if self.config.has_option('server', 'multiline'):
            self._multiline = self.config.getboolean('server', 'multiline')
            self.bot('Setting multiline to: %s', self._multiline)

        # allow configurable multiline (manual line breaks)
        if self.config.has_option('server', 'multiline_noprefix'):
            self._multiline_noprefix = self.config.getboolean('server', 'multiline_noprefix')
            self.bot('Setting multiline_noprefix to: %s', self._multiline_noprefix)

        if self.rconTest:
            self.testRcon()

        self.loadEvents()
        self.screen.write('Loading events   : %s events loaded\n' % len(self._events))
        self.clients = Clients(self)

        self.loadPlugins()
        self.loadArbPlugins()

        self.game = b3.game.Game(self, self.gameName)

        try:
            queuesize = self.config.getint('b3', 'event_queue_size')
        except NoOptionError:
            queuesize = 50
        except ValueError as err:
            queuesize = 50
            self.warning(err)

        self.debug("Creating the event queue with size %s", queuesize)
        self.queue = queue.Queue(queuesize)

        atexit.register(self.shutdown)

    def getAbsolutePath(self, path, decode=False):
        """
        Return an absolute path name and expand the user prefix (~)
        :param path: the relative path we want to expand
        """
        return b3.getAbsolutePath(path, decode=decode)

    def _dumpEventsStats(self):
        """
        Dump event statistics into the B3 log file.
        """
        self._eventsStats.dumpStats()

    def start(self):
        """
        Start B3
        """
        self.bot("Starting parser..")
        self.startup()
        self.say('%s ^2[ONLINE]' % b3.version)
        self.call_plugins_onLoadConfig()
        self.bot("Starting plugins")
        self.startPlugins()
        self._eventsStats_cronTab = b3.cron.CronTab(self._dumpEventsStats)
        self.cron.add(self._eventsStats_cronTab)
        self.bot("All plugins started")
        self.pluginsStarted()
        self.setupAliasPurge()
        # the control socket opens once plugins are ready to act on its commands
        self.control = b3.control.from_config(self)
        self.joinConnectedPlayers()
        self.bot("Starting event dispatching thread")
        _thread.start_new_thread(self.handleEvents, ())
        self.bot("Start reading game events")
        if self.health:
            self.health.running()
        self.run()

    def die(self):
        """
        Stop B3 with the die exit status (222)
        """
        # before shutdown(): it lets the main thread exit with this status when called outside the handler thread
        self.exitcode = 222
        self.shutdown()
        self.finalize()
        time.sleep(5)

    def restart(self):
        """
        Stop B3 with the restart exit status (221)
        """
        self.exitcode = 221
        self.shutdown()
        time.sleep(5)
        self.bot('Restarting...')

    def upTime(self):
        """
        Amount of time B3 has been running
        """
        return self.time() - self._timeStart

    def loadConfig(self, conf):
        """
        Set the config file to load
        """
        if not conf:
            return False

        self.config = conf
        """:type : MainConfig"""
        return True

    def saveConfig(self):
        """
        Save configration changes
        """
        self.bot('Saving config: %s', self.config.fileName)
        return self.config.save()

    def startup(self):
        """
        Called after the parser is created before run(). Overwrite this
        for anything you need to initialize you parser with.
        """
        pass

    def pluginsStarted(self):
        """
        Called after the parser loaded and started all plugins. 
        Overwrite this in parsers to take actions once plugins are ready
        """
        pass

    def setupAliasPurge(self):
        """
        b3::purge_aliases_days (off by default): delete the name and IP aliases not seen for that many days, now and
        every day at 04:17.
        """
        if not self.config.has_option('b3', 'purge_aliases_days'):
            return
        try:
            days = int(self.config.get('b3', 'purge_aliases_days') or 0)
        except ValueError:
            self.warning('b3::purge_aliases_days must be a number of days: aliases are not purged')
            return
        if days < 1 or not hasattr(self.storage, 'purgeAliases'):
            return

        def purge():
            try:
                cutoff = self.storage.purgeAliases(days)
                self.bot('Purged the name and IP aliases not seen since %s (b3::purge_aliases_days = %s)',
                         time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(cutoff)), days)
            except Exception as e:
                self.error('Could not purge old aliases: %s', e)

        purge()
        self.cron.add(b3.cron.CronTab(purge, second=0, minute=17, hour=4))

    def joinConnectedPlayers(self):
        """
        Called once the plugins are started: parsers that only learn about players from the game log
        override this to authenticate the players who were already connected when B3 started.
        """
        pass

    def pause(self):
        """
        Pause B3 log parsing
        """
        self.bot('PAUSING')
        self._paused = True

    def unpause(self):
        """
        Unpause B3 log parsing
        """
        self._paused = False
        self._pauseNotice = False
        self.input.seek(0, os.SEEK_END)
        self._partialLine = ''

    def testRcon(self):
        """
        Send "status" to check the RCON connection and password: the result goes to the console and to b3.log.
        """
        res = self.output.write('status')
        self.output.flush()
        self.screen.write('Testing RCON     : ')
        self.screen.flush()
        badRconReplies = list(b3.health.BAD_RCON_REPLIES)
        if self.health:
            self.health.record_rcon(reply=res) if res else self.health.record_rcon(error='no response')
        if res in badRconReplies:
            self.error('Testing RCON: bad RCON password: B3 will not be able to act on the server')
            self.screen.write('>>> Oops: Bad RCON password\n'
                              '>>> Hint: This will lead to errors and render B3 without any power to interact!\n')
            self.screen.flush()
            time.sleep(2)
        elif res == '':
            self.warning('Testing RCON: no response (is the server running? check the server ip and port)')
            self.screen.write('>>> Oops: No response\n'
                              '>>> Could be something wrong with the rcon connection to the server!\n'
                              '>>> Hint 1: The server is not running or it is changing maps.\n'
                              '>>> Hint 2: Check your server-ip and port.\n')
            self.screen.flush()
            time.sleep(2)
        else:
            self.bot('Testing RCON: OK')
            self.screen.write('OK\n')

    def loadEvents(self):
        """
        Load events from event manager
        """
        self._events = self.Events.events

    def createEvent(self, key, name=None):
        """
        Create a new event
        """
        self.Events.createEvent(key, name)
        self._events = self.Events.events
        return self._events[key]

    def getEventID(self, key):
        """
        Get the numeric ID of an event key
        """
        return self.Events.getId(key)

    def getEvent(self, key, data=None, client=None, target=None):
        """
        Return a new Event object for an event name
        """
        return b3.events.Event(self.Events.getId(key), data, client, target)

    def getEventName(self, key):
        """
        Get the name of an event by its key
        """
        return self.Events.getName(key)

    def getEventKey(self, event_id):
        """
        Get the key of a given event ID
        """
        return self.Events.getKey(event_id)

    def getPlugin(self, plugin):
        """
        Get a reference to a loaded plugin
        """
        try:
            return self._plugins[plugin]
        except KeyError:
            return None

    def reloadConfigs(self):
        """
        Reload all config files (!reconfig)
        """
        # reload main config
        self.config.load(self.config.fileName)
        report = self.reloadPluginConfigs()
        self.updateDocumentation()
        return report

    def reloadPluginConfigs(self):
        """
        Re-read every plugin's configuration file and apply it (onLoadConfig). A plugin whose new file cannot be read or
        applied keeps its previous configuration. b3.ini itself is not re-applied: its changes need a restart.
        Called on SIGHUP, by !reconfig and by the control socket's reload_plugins.
        :return: {"reloaded": [plugin names], "failed": {plugin name: reason}}
        """
        reloaded, failed = [], {}
        for name, plugin in list(self._plugins.items()):
            previous = plugin.config
            try:
                if previous is None and not getattr(plugin, 'requiresConfigFile', False):
                    continue  # nothing to re-read
                if plugin.loadConfig() is False:
                    raise ValueError('the configuration file could not be loaded')
                plugin.onLoadConfig()
                reloaded.append(name)
            except Exception as e:
                failed[name] = ' '.join(('%s: %s' % (e.__class__.__name__, e)).split())[:200]
                self.error('Reload of the %s plugin configuration failed, keeping the previous one: %s', name, e)
                plugin.config = previous
                try:
                    plugin.onLoadConfig()
                except Exception as e2:
                    self.error('Could not re-apply the previous %s plugin configuration: %s', name, e2)
        self.bot('Plugin configurations reloaded: %s%s', ', '.join(reloaded) or 'none',
                 ('; kept the previous one for: %s' % ', '.join(sorted(failed))) if failed else '')
        report = {'reloaded': reloaded, 'failed': failed}
        if self.eventFeed:
            self.eventFeed.record('config_reload', **report)
        return report

    def runTick(self, reading=True):
        """
        To be called on every pass of a parser's main loop (a parser which overrides run() must call it): reload the
        plugin configurations when asked to (SIGHUP) and tell the health file that the game events are being read.
        :param reading: False when this pass did not read from the game server (yet)
        """
        if self._reloadRequested:
            self._reloadRequested = False
            try:
                self.reloadPluginConfigs()
            except Exception as e:
                self.error('Plugin configuration reload failed: %s', e)
        self.retryFailedAuths()
        if reading and self.health:
            self.health.record_read()

    def retryFailedAuths(self):
        """
        Authenticate the connected players whose authentication ended with an error (most likely a database outage):
        their bans have not been checked. Players who are not authenticated for another reason (i.e. the game server has
        not verified their guid yet) are left alone.
        """
        now = time.time()
        if 0 <= now - self._lastAuthRetry < self._authRetryInterval:
            return
        self._lastAuthRetry = now
        for client in self.clients.getList() if self.clients else ():
            if client._authFailed and not client.authed:
                self.debug('Trying again to authenticate %s', client.name)
                try:
                    client.auth()
                except Exception as e:
                    self.error('Could not authenticate %s: %s', client.name, e)

    def requestReload(self):
        """
        Ask the main loop to reload the plugin configurations (safe to call from a signal handler).
        """
        self._reloadRequested = True

    def loadPlugins(self):
        """
        Load plugins specified in the config
        """
        self.screen.write('Loading plugins  : ')
        self.screen.flush()

        extplugins_dir = self.config.get_external_plugins_dir()
        self.bot('Loading plugins (external plugin directory: %s)' % extplugins_dir)

        def _get_plugin_config(p_name, p_clazz, p_config_path=None):
            """
            Helper that load and return a configuration file for the given Plugin
            :param p_name: The plugin name
            :param p_clazz: The class implementing the plugin
            :param p_config_path: The plugin configuration file path
            """
            def _search_config_file(match):
                """
                Helper that returns a list of configuration files.
                :param match: The plugin name
                """
                # first look in the built-in plugins directory
                search = '%s%s*%s*' % (b3.getAbsolutePath('@conf\\', decode=True), os.path.sep, match)
                self.debug('Searching for configuration file(s) matching: %s' % search)
                collection = glob.glob(search)
                if len(collection) > 0:
                    return collection
                # if none is found, then search in the extplugins directory
                search = '%s%s*%s*' % (os.path.join(b3.getAbsolutePath(extplugins_dir, decode=True), match, 'conf'), os.path.sep, match)
                self.debug('Searching for configuration file(s) matching: %s' % search)
                collection = glob.glob(search)
                return collection

            if not p_config_path:
                # no plugin configuration file path specified (None, or an empty 'name:' entry in the [plugins]
                # section, which would otherwise resolve to the current directory): we can still load the plugin
                # if there is non need for a configuration file, otherwise we will lookup one
                if not p_clazz.requiresConfigFile:
                    self.debug('No configuration file specified for plugin %s: is not required either' % p_name)
                    return None

                # lookup a configuration file for this plugin
                self.warning('No configuration file specified for plugin %s: searching a valid configuration file...' % p_name)

                search_path = _search_config_file(p_name)
                if len(search_path) == 0:
                    # raise an exception so the plugin will not be loaded (since we miss the needed config file)
                    raise b3.config.ConfigFileNotFound('could not find any configuration file for plugin %s' % p_name)
                if len(search_path) > 1:
                    # log all the configuration files found so users can decide to remove some of them on the next B3 startup
                    self.warning('Multiple configuration files found for plugin %s: %s', p_name, ', '.join(search_path))

                # if the load fails, an exception is raised and the plugin won't be loaded
                self.warning('Using %s as configuration file for plugin %s', search_path[0], p_name)
                self.bot('Loading configuration file %s for plugin %s', search_path[0], p_name)
                return b3.config.load(search_path[0])
            else:
                # configuration file specified: load it if it's found. If we are not able to find the configuration
                # file, then keep loading the plugin if such a plugin doesn't require a configuration file (optional)
                # otherwise stop loading the plugin and loag an error message.
                p_config_absolute_path = b3.getAbsolutePath(p_config_path, decode=True)
                if os.path.exists(p_config_absolute_path):
                    self.bot('Loading configuration file %s for plugin %s', p_config_absolute_path, p_name)
                    return b3.config.load(p_config_absolute_path)

                # notice missing configuration file
                self.warning('Could not find specified configuration file %s for plugin %s', p_config_absolute_path, p_name)

                if p_clazz.requiresConfigFile:
                    # stop loading the plugin
                    raise b3.config.ConfigFileNotFound('plugin %s cannot be loaded without a configuration file' % p_name)

                self.warning('Not loading a configuration file for plugin %s: plugin %s can work also without a configuration file', p_name, p_name)
                self.info('NOTE: plugin %s may behave differently from what expected since no user configuration file has been loaded', p_name)
                return None

        plugin_list = []            # hold an unsorted plugins list used to filter plugins that needs to be excluded
        plugin_required = []        # hold a list of required plugin names which have not been specified in b3.ini
        sorted_plugin_list = []     # hold the list of plugins sorted according requirements
        plugins = OrderedDict()     # no need for OrderedDict anymore but keep for backwards compatibility!

        # here below we will parse the plugins section of b3.ini, looking for plugins to be loaded.
        # we will import needed python classes and generate configuration file instances for plugins.
        for p in self.config.get_plugins():

            if p['name'] in [plugins[i].name for i in plugins if plugins[i].name == p['name']]:
                # do not load a plugin multiple times
                self.warning('Plugin %s already loaded: avoid multiple entries of the same plugin', p['name'])
                continue

            try:
                mod = self.pluginImport(p['name'], p['path'])
                clz = getattr(mod, '%sPlugin' % p['name'].title())
                cfg = _get_plugin_config(p['name'], clz, p['conf'])
                plugins[p['name']] = PluginData(name=p['name'], module=mod, clazz=clz, conf=cfg, disabled=p['disabled'])
            except Exception as err:
                self.error('Could not load plugin %s' % p['name'], exc_info=err)

        # check for AdminPlugin
        if not 'admin' in plugins:
            # critical will exit, admin plugin must be loaded!
            self.critical('Plugin admin is essential and MUST be loaded! Cannot continue without admin plugin',
                          exitcode=b3.exitcodes.CONFIG)

        # at this point we have an OrderedDict of PluginData of plugins listed in b3.ini and which can be loaded correctly:
        # all the plugins which have not been installed correctly, but are specified in b3.ini, have been already excluded.
        # next we build a list of PluginData instances and then we will sort it according to plugin order importance:
        #   - we'll try to load other plugins required by a listed one
        #   - we'll remove plugin that do not meet requirements

        def _get_plugin_data(p_data):
            """
            Return a list of PluginData of plugins needed by the current one
            :param p_data: A PluginData containing plugin information
            :return: list[PluginData] a list of PluginData of plugins needed by the current one
            """
            if p_data.clazz:

                # check for correct B3 version
                if p_data.clazz.requiresVersion and B3version(p_data.clazz.requiresVersion) > B3version(currentVersion):
                    raise MissingRequirement('plugin %s requires B3 version %s (you have version %s) : please update your '
                                             'B3 if you want to run this plugin' % (p_data.name, p_data.clazz.requiresVersion, currentVersion))

                # check if the current game support this plugin (this may actually exclude more than one plugin
                # in case a plugin is built on top of an incompatible one, due to plugin dependencies)
                if p_data.clazz.requiresParsers and self.gameName not in p_data.clazz.requiresParsers:
                    raise MissingRequirement('plugin %s is not compatible with %s parser : supported games are : %s' % (
                                             p_data.name, self.gameName, ', '.join(p_data.clazz.requiresParsers)))

                # check if the plugin needs a particular storage protocol to work
                if p_data.clazz.requiresStorage and self.storage.protocol not in p_data.clazz.requiresStorage:
                    raise MissingRequirement('plugin %s is not compatible with the storage protocol being used (%s) : '
                                             'supported protocols are : %s' % (p_data.name, self.storage.protocol,
                                                                               ', '.join(p_data.clazz.requiresStorage)))

                # check for plugin dependency
                if p_data.clazz.requiresPlugins:
                    # DFS: look first at the whole requirement tree and try to load from ground up
                    collection = [p_data]
                    for r in p_data.clazz.requiresPlugins:
                        if r not in plugins and r not in plugin_required:
                            try:
                                # missing requirement, try to load it
                                self.debug('Plugin %s has unmet dependency : %s : trying to load plugin %s...' % (p_data.name, r, r))
                                collection += _get_plugin_data(PluginData(name=r))
                                self.debug('Plugin %s dependency satisfied: %s' % (p_data.name, r))
                            except Exception as ex:
                                raise MissingRequirement('missing required plugin: %s : %s' % (r, extract_tb(sys.exc_info()[2])), ex)

                    return collection

            # plugin has not been loaded manually nor a previous automatic load attempt has been done
            if p_data.name not in plugins and p_data.name not in plugin_required:
                # we are at the bottom step where we load a new requirement by importing the
                # plugin module, class and configuration file. If the following generate an exception, recursion
                # will catch it here above and raise it back so we can exclude the first plugin in the list from load
                self.debug('Looking for plugin %s module and configuration file...' % p_data.name)
                p_data.module = self.pluginImport(p_data.name)
                p_data.clazz = getattr(p_data.module, '%sPlugin' % p_data.name.title())
                p_data.conf = _get_plugin_config(p_data.name, p_data.clazz)
                # a requirement which is not listed in the plugins section can still be disabled in the configuration
                p_data.disabled = self.config.is_plugin_disabled(p_data.name)
                plugin_required.append(p_data.name) # load just once

            return [p_data]

        # construct a list of all the plugins which needs to be loaded
        # here below we will discard all the plugin which have unmet dependency
        for plugin_name, plugin_data in list(plugins.items()):
            already_required = list(plugin_required)
            try:
                plugin_list += _get_plugin_data(plugin_data)
            except MissingRequirement as err:
                # forget the requirements loaded for this plugin only: another plugin may still need them
                plugin_required[:] = already_required
                self.error('Could not load plugin %s' % plugin_name, exc_info=err)

        # a listed plugin may have been discarded above: also discard the plugins which require it, and so on
        while True:
            names = set([x.name for x in plugin_list])
            broken = [x for x in plugin_list if x.name != 'admin' and not names.issuperset(x.clazz.requiresPlugins)]
            if not broken:
                break
            for x in broken:
                self.error('Could not load plugin %s: it requires plugin(s) which could not be loaded: %s', x.name,
                           ', '.join([r for r in x.clazz.requiresPlugins if r not in names]))
                plugin_list.remove(x)

        plugin_dict = {x.name: x for x in plugin_list}      # dict(str, PluginData)
        plugin_data = plugin_dict.pop('admin')              # remove admin plugin from dict
        plugin_list.remove(plugin_data)                     # remove admin plugin from unsorted list
        sorted_plugin_list.append(plugin_data)              # put admin plugin as first and discard from the sorting

        # sort remaining plugins according to their inclusion requirements: since the admin plugin is always loaded
        # first it is removed from the dependency sets (a plugin requiring 'admin' is otherwise reported as having a
        # missing dependency, the admin plugin not being part of the sorting)
        self.bot('Sorting plugins according to their dependency tree...')
        sorted_list = [y for y in \
                        topological_sort([(x.name, set([r for r in x.clazz.requiresPlugins if r != 'admin'] + [z for z in \
                            x.clazz.loadAfterPlugins if z in plugin_dict])) for x in plugin_list])]

        for plugin_name in sorted_list:
            sorted_plugin_list.append(plugin_dict[plugin_name])

        # make sure that required plugins are enabled (both if loaded in b3.ini or loaded automatically): the admin
        # plugin can never be disabled, while a plugin that requires a disabled plugin is itself loaded as disabled
        # (with a warning) since it cannot work without its requirement. The explicit configuration (disabling the
        # required plugin) is honoured rather than silently overridden. The list is sorted by dependency, so the
        # check propagates down the whole dependency chain.
        disabled_names = set()
        for plugin_data in sorted_plugin_list:
            if plugin_data.name == 'admin':
                plugin_data.disabled = False
                continue
            if not plugin_data.disabled:
                disabled_reqs = [r for r in plugin_data.clazz.requiresPlugins if r in disabled_names]
                if disabled_reqs:
                    self.warning('Plugin %s requires plugin(s) %s which are disabled: plugin %s will be disabled too',
                                 plugin_data.name, ', '.join(disabled_reqs), plugin_data.name)
                    plugin_data.disabled = True
            if plugin_data.disabled:
                disabled_names.add(plugin_data.name)

        # notice in log for later inspection
        self.bot('Ready to create plugin instances: %s' % ', '.join([x.name for x in sorted_plugin_list]))

        plugin_num = 1
        self._plugins = OrderedDict()
        for plugin_data in sorted_plugin_list:

            plugin_conf_path = '--' if plugin_data.conf is None else plugin_data.conf.fileName

            try:
                self.bot('Loading plugin #%s : %s [%s]', plugin_num, plugin_data.name, plugin_conf_path)
                self._plugins[plugin_data.name] = plugin_data.clazz(self, plugin_data.conf)
            except Exception as err:
                self.error('Could not load plugin %s' % plugin_data.name, exc_info=err)
                self.screen.write('x')
            else:
                if plugin_data.disabled:
                    self.info("Disabling plugin %s" % plugin_data.name)
                    self._plugins[plugin_data.name].disable()
                plugin_num += 1
                version = getattr(plugin_data.module, '__version__', 'Unknown Version')
                author = getattr(plugin_data.module, '__author__', 'Unknown Author')
                self.bot('Plugin %s (%s - %s) loaded', plugin_data.name, version, author)
                self.screen.write('.')
            finally:
                self.screen.flush()

    def call_plugins_onLoadConfig(self):
        """
        For each loaded plugin, call the onLoadConfig hook.
        """
        for plugin_name in self._plugins:
            p = self._plugins[plugin_name]
            p.onLoadConfig()

    def loadArbPlugins(self):
        """
        Load must have plugins.
        """
        # if we fail to load one of those plugins, B3 will exit
        _mandatory_plugins = ['ftpytail', 'sftpytail', 'httpytail']

        def _load_plugin(console, plugin_name):
            """
            Helper which takes care of loading a single plugin.
            :param console: The current console instance
            :param plugin_name: The name of the plugin to load
            """
            try:
                console.bot('Loading plugin : %s', plugin_name)
                plugin_module = console.pluginImport(plugin_name)
                console._plugins[plugin_name] = getattr(plugin_module, '%sPlugin' % plugin_name.title())(console)
                version = getattr(plugin_module, '__version__', 'Unknown Version')
                author = getattr(plugin_module, '__author__', 'Unknown Author')
            except Exception as e:
                console.screen.write('x')
                if plugin_name in _mandatory_plugins:
                    # critical will stop B3 from running
                    console.screen.write('\n')
                    console.screen.write('>>> CRITICAL: missing mandatory plugin: %s\n' % plugin_name)
                    console.critical('Could not start B3 without %s plugin' % plugin_name, exc_info=e)
                else:
                    console.error('Could not load plugin %s' % plugin_name, exc_info=e)
            else:
                console.screen.write('.')
                console.bot('Plugin %s (%s - %s) loaded', plugin_name, version, author)
            finally:
                console.screen.flush()

        if self.config.has_option('server', 'game_log'):
            game_log = self.config.get('server', 'game_log')
            remote_log_plugin = None
            if game_log.startswith('ftp://'):
                remote_log_plugin = 'ftpytail'
            elif game_log.startswith('sftp://'):
                remote_log_plugin = 'sftpytail'
            elif game_log.startswith('http://'):
                remote_log_plugin = 'httpytail'

            if remote_log_plugin and remote_log_plugin not in self._plugins:
                _load_plugin(self, remote_log_plugin)

        self.screen.write(' (%s)\n' % len(list(self._plugins.keys())))
        self.screen.flush()

    def pluginImport(self, name, path=None):
        """
        Import a single plugin.
        :param name: The plugin name
        """
        if path is not None:
            # import error is being handled in loadPlugins already
            self.info('Loading plugin from specified path: %s', path)
            return b3.functions.load_module_from_paths(name, [path])

        try:
            return b3.functions.load_module_from_paths(name, [os.path.join(b3.getB3Path(True), 'plugins')])
        except ImportError as m:
            self.verbose('%s is not a built-in plugin (%s)' % (name.title(), m))
            self.verbose('Trying external plugin directory : %s', self.config.get_external_plugins_dir())
            return b3.functions.load_module_from_paths(name, [self.config.get_external_plugins_dir()])

    def startPlugins(self):
        """
        Start all loaded plugins.
        """
        self.screen.write('Starting plugins : ')
        self.screen.flush()

        def start_plugin(console, p_name):
            """
            Helper which handles the startup of a single plugin
            :param console: the console instance
            :param p_name: the plugin name
            """
            p = console._plugins[p_name]
            p.onStartup()
            p.start()

        plugin_num = 1

        for plugin_name in self._plugins:

            try:
                self.bot('Starting plugin #%s : %s' % (plugin_num, plugin_name))
                start_plugin(self, plugin_name)
            except Exception as err:
                self.error("Could not start plugin %s" % plugin_name, exc_info=err)
                self.screen.write('x')
            else:
                self.screen.write('.')
                plugin_num += 1
            finally:
                self.screen.flush()

        self.screen.write(' (%s)\n' % str(plugin_num - 1))

    def disablePlugins(self):
        """
        Disable all plugins except for 'admin', 'publist', 'ftpytail', 'sftpytail', 'httpytail', 'cod7http'
        """
        for k in self._plugins:
            if k not in ('admin', 'publist', 'ftpytail', 'sftpytail', 'httpytail', 'cod7http'):
                p = self._plugins[k]
                self.bot('Disabling plugin: %s', k)
                p.disable()

    def enablePlugins(self):
        """
        Enable all plugins except for 'admin', 'publist', 'ftpytail', 'sftpytail', 'httpytail', 'cod7http'
        """
        for k in self._plugins:
            if k not in ('admin', 'publist', 'ftpytail', 'sftpytail', 'httpytail', 'cod7http'):
                p = self._plugins[k]
                self.bot('Enabling plugin: %s', k)
                p.enable()

    def getMessage(self, msg, *args):
        """
        Return a message from the config file
        """
        try:
            msg = self._messages[msg]
        except KeyError:
            try:
                msg = self._messages[msg] = self.config.getTextTemplate('messages', msg)
            except Exception as err:
                self.warning("Falling back on default message for '%s': %s" % (msg, err))
                msg = vars2printf(self._messages_default.get(msg, '')).strip()

        if len(args):
            if type(args[0]) == dict:
                return msg % args[0]
            else:
                return msg % args
        else:
            return msg

    @staticmethod
    def getMessageVariables(*args, **kwargs):
        """
        Dynamically generate a dictionary of fields available for messages in config file.
        """
        variables = {}
        for obj in args:
            if obj is None:
                continue
            if type(obj).__name__ in ('str', 'unicode'):
                if obj not in variables:
                    variables[obj] = obj
            else:
                for attr in vars(obj):
                    pattern = re.compile(r'[\W_]+')
                    cleanattr = pattern.sub('', attr)  # trim any underscore or any non alphanumeric character
                    variables[cleanattr] = getattr(obj, attr)

        for key, obj in kwargs.items():
            #self.debug('Type of kwarg %s: %s' % (key, type(obj).__name__))
            if obj is None:
                continue
            if type(obj).__name__ in ('str', 'unicode'):
                if key not in variables:
                    variables[key] = obj
            #elif type(obj).__name__ == 'instance':
                #self.debug('Classname of object %s: %s' % (key, obj.__class__.__name__))
            else:
                for attr in vars(obj):
                    pattern = re.compile(r'[\W_]+')
                    cleanattr = pattern.sub('', attr)  # trim any underscore or any non alphanumeric character
                    currkey = ''.join([key, cleanattr])
                    variables[currkey] = getattr(obj, attr)

        return variables

    def getCommand(self, cmd, **kwargs):
        """
        Return a reference to a loaded command
        """
        try:
            cmd = self._commands[cmd]
        except KeyError:
            return None

        return cmd % kwargs

    @Memoize
    def getGroup(self, data):
        """
        Return a valid Group from storage.
        <data> can be either a group keyword or a group level.
        Raises KeyError if group is not found.
        """
        if type(data) is int or isinstance(data, str) and data.isdigit():
            g = Group(level=data)
        else:
            g = Group(keyword=data)
        return self.storage.getGroup(g)

    def getGroupLevel(self, data):
        """
        Return a valid Group level.
        <data> can be either a group keyword or a group level.
        Raises KeyError if group is not found.
        """
        group = self.getGroup(data)
        return group.level

    def load_config_delays(self):
        """
        Load the delay between log reads (server::delay) and between each log line
        processing (server::lines_per_second) from the main configuration file.
        """
        if self.config.has_option('server', 'delay'):
            delay = self.config.getfloat('server', 'delay')
            if delay >= self._min_delay:
                self.delay = delay
            else:
                # a negative delay would crash run() (time.sleep raises ValueError) and a zero delay would
                # make the main loop busy-spin: keep a sane minimum
                fallback = max(self._min_delay, self.delay)
                self.warning('Invalid value for server::delay (%s): must be at least %s, using %s',
                             delay, self._min_delay, fallback)
                self.delay = fallback

        if self.config.has_option('server', 'lines_per_second'):
            delay2 = self.config.getfloat('server', 'lines_per_second')
            if delay2 > 0:
                self.delay2 = 1/delay2

    def getTzOffsetFromName(self, tz_name=None):
        """
        Returns the timezone offset given its name.
        :param tz_name: The timezone name
        :return: tuple
        """
        if tz_name:
            if not tz_name in b3.timezones.timezones:
                self.warning("Unknown timezone name [%s]: falling back to auto-detection mode. Valid timezone codes can "
                             "be found on http://wiki.bigbrotherbot.net/doku.php/usage:available_timezones" % tz_name)
            else:
                self.info("Using timezone: %s : %s" % (tz_name, b3.timezones.timezones[tz_name]))
                return b3.timezones.timezones[tz_name], tz_name

        # AUTO-DETECT TZ NAME/OFFSET
        self.debug("Auto detecting timezone information...")

        # this will compute the timezone offset from from UTC
        tz_local = dateutil.tz.tzlocal()
        tz_info = tz_local.utcoffset(datetime.datetime.now(tz_local)).total_seconds() / 3600, \
                  tz_local.tzname(datetime.datetime.now(tz_local))

        self.info("Using timezone: %s : %s" % (tz_info[1], tz_info[0]))
        return tz_info

    def formatTime(self, gmttime, tz_name=None):
        """
        Return a time string formatted to local time in the b3 config time_format
        :param gmttime: The current GMT time
        :param tz_name: The timezone name to be used for time formatting
        """
        if tz_name:
            # if a timezone name has been specified try to use it to format the given gmttime
            tz_name = str(tz_name).strip().upper()
            try:
                # used when the user manually specifies the offset (i.e: !time +4): the offset is expressed
                # in hours, like the one returned by getTzOffsetFromName (converted to seconds below)
                tz_offset = float(tz_name)
            except ValueError:
                # treat it as a timezone name (can potentially fallback to autodetection mode)
                tz_offset, tz_name = self.getTzOffsetFromName(tz_name)
        else:
            # use the timezone name specified in b3 main configuration file (if specified),
            # or make use of the timezone offset autodetection implemented in getTzOffsetFromName
            tz_name = None
            if self.config.has_option('b3', 'time_zone'):
                tz_name = self.config.get('b3', 'time_zone').strip().upper()
                tz_name = tz_name if tz_name and tz_name != 'AUTO' else None
            tz_offset, tz_name = self.getTzOffsetFromName(tz_name)

        time_format = self.config.get('b3', 'time_format').replace('%Z', tz_name).replace('%z', tz_name)
        self.debug('Formatting time with timezone [%s], tzOffset : %s' % (tz_name, tz_offset))
        return time.strftime(time_format, time.gmtime(gmttime + int(tz_offset * 3600)))

    def run(self):
        """
        Main worker thread for B3
        """
        self.screen.write('Startup complete : B3 is running! Let\'s get to work!\n\n')
        self.screen.write('If you run into problems check your B3 log file for more information\n')
        self.screen.flush()
        self.updateDocumentation()

        log_time_start = None
        log_time_last = 0
        while self.working:
            self.runTick(reading=False)
            if self._paused:
                if not self._pauseNotice:
                    self.bot('PAUSED - not parsing any lines: B3 will be out of sync')
                    self._pauseNotice = True
            else:
                lines = self.read()
                if self.health:
                    self.health.record_read()
                if lines:
                    for line in lines:
                        line = str(line).strip()
                        if line and self._lineTime is not None:
                            # Track the log file time changes. This is mostly for
                            # parsing old log files for testing and to have time increase
                            # predictably
                            m = self._lineTime.match(line)
                            if m:
                                log_time_current = (int(m.group('minutes')) * 60) + int(m.group('seconds'))
                                if log_time_start and log_time_current - log_time_start < log_time_last:
                                    # Time in log has reset
                                    log_time_start = log_time_current
                                    log_time_last = 0
                                    self.debug('log time reset %d' % log_time_current)
                                elif not log_time_start:
                                    log_time_start = log_time_current

                                # Remove starting offset, we want the first line to be at 0 seconds
                                log_time_current -= log_time_start
                                self.logTime += log_time_current - log_time_last
                                log_time_last = log_time_current

                            self.console(line)
                            if self.health:
                                self.health.record_line()

                            try:
                                self.parseLine(line)
                            except SystemExit:
                                raise
                            except Exception as msg:
                                self.error('Could not parse line %s: %s', msg, extract_tb(sys.exc_info()[2]))
                            
                            time.sleep(self.delay2)

            time.sleep(self.delay)

        self.bot('Stop reading')

        with self.exiting:
            self.stopHealth(self.exitcode)
            self.input.close()
            self.output.close()

            if self.exitcode:
                sys.exit(self.exitcode)

    def parseLine(self, line):
        """
        Parse a single line from the log file
        """
        m = re.match(self._lineFormat, line)
        if m:
            self.queueEvent(b3.events.Event(self.getEventID('EVT_UNKNOWN'), m.group(2)[:1]))

    def registerHandler(self, event_name, event_handler):
        """
        Register an event handler.
        """
        self.debug('%s: register event <%s>', event_handler.__class__.__name__, self.getEventName(event_name))
        if not event_name in self._handlers:
            self._handlers[event_name] = []
        if event_handler not in self._handlers[event_name]:
            self._handlers[event_name].append(event_handler)

    def unregisterHandler(self, event_handler):
        """
        Unregister an event handler.
        """
        for event_name in self._handlers:
            if event_handler in self._handlers[event_name]:
                self.debug('%s: unregister event <%s>', event_handler.__class__.__name__, self.getEventName(event_name))
                self._handlers[event_name].remove(event_handler)

    def queueEvent(self, event, expire=10):
        """
        QueEvents.gevent for processing.
        """
        if not hasattr(event, 'type'):
            return False
        if self.eventFeed:
            self.eventFeed.handle(event)
        if event.type in self._handlers:  # queue only if there are handlers to listen for this event
            self.verbose('Queueing event %s : %s', self.getEventName(event.type), event.data)
            try:
                time.sleep(0.001)  # wait a bit so event doesnt get jumbled
                self.queue.put((self.time(), self.time() + expire, event), True, 2)
                return True
            except queue.Full:
                self.error('**** Event queue was full (%s)', self.queue.qsize())
                return False

        return False

    def handleEvents(self):
        """
        Event handler thread.
        """
        while self.working:
            try:
                # with a timeout: when another thread shuts B3 down no event may ever come to end this loop
                added, expire, event = self.queue.get(True, 1)
            except queue.Empty:
                continue
            if event.type == self.getEventID('EVT_EXIT') or event.type == self.getEventID('EVT_STOP'):
                self.working = False

            event_name = self.getEventName(event.type)
            self._eventsStats.add_event_wait((self.time() - added)*1000)
            if self.time() >= expire:  # events can only sit in the queue until expire time
                self.error('**** Event sat in queue too long: %s %s', event_name, self.time() - expire)
            else:
                nomore = False
                for hfunc in self._handlers[event.type]:
                    if not hfunc.isEnabled():
                        continue
                    elif nomore:
                        break

                    self.verbose('Parsing event: %s: %s', event_name, hfunc.__class__.__name__)
                    timer_plugin_begin = time.perf_counter()
                    try:
                        hfunc.parseEvent(event)
                        time.sleep(0.001)
                    except b3.events.VetoEvent:
                        # plugin called for event hault, do not continue processing
                        self.bot('Event %s vetoed by %s', event_name, str(hfunc))
                        nomore = True
                    except SystemExit as e:
                        self.exitcode = e.code
                    except Exception as msg:
                        self.error('Handler %s could not handle event %s: %s: %s %s', hfunc.__class__.__name__,
                                   event_name, msg.__class__.__name__, msg, extract_tb(sys.exc_info()[2]))
                    finally:
                        elapsed = time.perf_counter() - timer_plugin_begin
                        self._eventsStats.add_event_handled(hfunc.__class__.__name__, event_name, elapsed * 1000)
                    
        self.bot('Shutting down event handler')

        # releasing lock if it was set by self.shutdown() for instance
        self.waitShutdown()
        if self.exiting.locked():
            self.exiting.release()

    def write(self, msg, maxRetries=None, socketTimeout=None):
        """
        Write a message to Rcon/Console
        """
        if self.output:
            try:
                res = self.output.write(msg, maxRetries=maxRetries, socketTimeout=socketTimeout)
            except Exception as e:
                if self.health:
                    self.health.record_rcon(error=e)
                raise
            if self.health:
                self.health.record_rcon(reply=res)
            self.output.flush()
            return res

    def writelines(self, msg):
        """
        Write a sequence of messages to Rcon/Console. Optimized for speed.
        :param msg: The message to be sent to Rcon/Console.
        """
        if self.output and msg:
            res = self.output.writelines(msg)
            self.output.flush()
            return res

    def __read_input(self, game_log):
        """
        Read lines from the log file
        :param game_log: The gamelog file pointer
        """
        return game_log.readlines()

    def ___read_input_darwin(self, game_log):
        """
        Read lines from the log file (darwin version)
        :param game_log: The gamelog file pointer
        """
        return [game_log.readline()]

    def read(self):
        """
        Read from game server log file
        """
        if not hasattr(self, 'input'):
            self.critical("Cannot read game log file: check that you have a correct "
                          "value for the 'game_log' setting in your main config file", exitcode=b3.exitcodes.GAME_LOG)

        # Getting the stats of the game log (we are looking for the size)
        filestats = os.fstat(self.input.fileno())
        # Compare the current cursor position against the current file size,
        # if the cursor is at a number higher than the game log size, then
        # there's a problem
        if self.input.tell() > filestats.st_size:   
            self.debug('Parser: game log is suddenly smaller than it was before (%s bytes, now %s), '
                       'the log was probably either rotated or emptied. B3 will now re-adjust to the new '
                       'size of the log' % (str(self.input.tell()), str(filestats.st_size)))
            self.input.seek(0, os.SEEK_END)
            self._partialLine = ''
        # NOTE: __read is defined at runtime in __new__
        return self.completeLines(self.__read(self.input))

    def completeLines(self, lines):
        """
        Return only complete game log lines. If the game server was still writing the last line when we read it
        (no trailing newline yet), keep that fragment and prepend it to the next read instead of parsing it twice
        as two broken lines (and, for multi-byte encodings, decoding a split character as garbage).
        :param lines: The lines just read from the game log
        """
        if not lines:
            return []
        lines = list(lines)
        if self._partialLine:
            lines[0] = self._partialLine + lines[0]
            self._partialLine = ''
        newlines = (b'\n', b'\r') if isinstance(lines[-1], bytes) else ('\n', '\r')
        if not lines[-1].endswith(newlines):
            self._partialLine = lines.pop()
        # the game log is read as bytes so that a multi-byte character split across two reads stays intact
        encoding = self.encoding or 'latin-1'
        return [x.decode(encoding, 'replace') if isinstance(x, bytes) else x for x in lines]

    def shutdown(self):
        """
        Shutdown B3.
        """
        if not self.working:
            return
        self.exiting.acquire()
        if not self.working:
            # another thread shut B3 down while this one was waiting for the lock
            self.exiting.release()
            return
        self._shuttingDown = True
        try:
            self.bot('Shutting down...')
            self.working = False
            # a step which fails must not prevent the next ones
            for k, plugin in list(self._plugins.items()):
                try:
                    plugin.parseEvent(b3.events.Event(self.getEventID('EVT_STOP'), ''))
                except Exception as e:
                    self.error('Plugin %s could not handle the shutdown: %s: %s', k, e.__class__.__name__, e)
            if self._cron:
                self.bot('Stopping cron')
                try:
                    self._cron.stop()
                except Exception as e:
                    self.error('Could not stop cron: %s', e)
            if self.storage:
                self.bot('Shutting down database connection')
                try:
                    self.storage.shutdown()
                except Exception as e:
                    self.error('Could not shut down the database connection: %s', e)
        finally:
            self._shuttingDown = False

    def waitShutdown(self, timeout=15):
        """
        Wait (at most timeout seconds) for a shutdown() running in another thread to finish.
        """
        deadline = time.monotonic() + timeout
        while self._shuttingDown and time.monotonic() < deadline:
            time.sleep(0.05)

    def requestStop(self):
        """
        Ask B3 to stop with exit status 0. Safe to call from a signal handler: it takes no lock another part of B3 uses
        and does not log. watchStopRequest() must have been called before.
        """
        if not self.stopRequested:
            self.stopRequested = True
            self._stopEvent.set()

    def watchStopRequest(self):
        """
        Start the thread which stops B3 once requestStop() is called.
        """
        self._stopEvent = threading.Event()
        threading.Thread(target=self._stopWhenRequested, name='b3-stop', daemon=True).start()

    def _stopWhenRequested(self):
        def stop():
            self.bot('TERM signal received: shutting down')
            self.shutdown()

        def give_up():
            self.stopHealth(0)
            self.warning('B3 did not stop within %s seconds: ending the process', self._stopTimeout)

        self._stopEvent.wait()
        try:
            # in threads of their own: whatever blocks them, the process ends in time
            threading.Thread(target=stop, name='b3-shutdown', daemon=True).start()
            threading.Event().wait(self._stopTimeout)  # normally the main thread ends the process meanwhile
            last = threading.Thread(target=give_up, name='b3-give-up', daemon=True)
            last.start()
            last.join(3)
        finally:
            os._exit(0)

    def readsGameLog(self):
        """
        Whether this parser reads a game log. Those which override run() get the events from the game server instead.
        """
        return type(self).run is Parser.run

    def stopHealth(self, exitcode=None):
        """
        Close the control socket, write the health file one last time ("stopped", with the exit status) and stop
        updating it.
        """
        if self.stopRequested:
            exitcode = 0
        control, self.control = self.control, None
        if control:
            control.stop()
        if self.health:
            self.health.stop(exitcode)

    def finalize(self):
        """
        Commons operation to be done on B3 shutdown.
        Called internally by b3.parser.die()
        """
        if b3.getPlatform() in ('linux', 'darwin'):
            # check for PID file if B3 has been started using the provided BASH initialization scripts.
            b3_name = os.path.basename(self.config.fileName)
            for x in ('.xml', '.ini'):
                b3_name = right_cut(b3_name, x)

            pidpath = os.path.join(b3.getAbsolutePath('@b3/', decode=True), '..', 'scripts', 'pid', '%s.pid' % b3_name)
            if os.path.isfile(pidpath):
                self.bot('Found PID file : %s : attempt to remove it' % pidpath)
                try:
                    os.unlink(pidpath)
                except Exception as e:
                    self.error('Could not remove PID file (%s) : %s' % (pidpath, e))
                else:
                    self.bot('PID file removed (%s)' % pidpath)

    def getWrap(self, text):
        """
        Returns a sequence of lines for text that fits within the limits.
        And wrap if \n character encountered.
        :param text: The text that needs to be splitted.
        """
        if not text:
            return []

        # remove all color codes if not needed
        if not self._use_color_codes:
            text = self.stripColors(text)

        if not self.wrapper:
            # initialize the text wrapper if not already instantiated
            self.wrapper = TextWrapper(width=self._line_length, drop_whitespace=True,
                                       break_long_words=True, break_on_hyphens=False)

        # Apply wrap + manual linebreak
        if self._multiline:
            wrapped_text = []
            for line in text.split(r'\n'):
                if line.strip() != '':
                    wrapped_text.extend( self.wrapper.wrap(line) )
        # Apply only wrap
        else:
            wrapped_text = self.wrapper.wrap(text)

        if not wrapped_text:
            # the text was made only of whitespace (and/or color codes which have been stripped)
            return []

        if self._use_color_codes:
            lines = []
            color = self._line_color_prefix
            for line in wrapped_text:
                if not lines or self._multiline_noprefix:
                    lines.append('%s%s' % (color, line))
                else:
                    lines.append('^3>%s%s' % (color, line))
                match = re.findall(self._reColor, line)
                if match:
                    color = match[-1]
            return lines
        else:
            if self._multiline_noprefix:
                lines = wrapped_text
            else:
                # we still need to add the > prefix w/o color codes
                # to all the lines except the first one
                lines = [wrapped_text[0]]
                if len(wrapped_text) > 1:
                    for line in wrapped_text[1:]:
                        lines.append('>%s' % line)
            return lines

    def error(self, msg, *args, **kwargs):
        """
        Log an ERROR message.
        """
        self.log.error(msg, *args, **kwargs)

    def debug(self, msg, *args, **kwargs):
        """
        Log a DEBUG message.
        """
        self.log.debug(msg, *args, **kwargs)

    def bot(self, msg, *args, **kwargs):
        """
        Log a BOT message.
        """
        self.log.bot(msg, *args, **kwargs)

    def verbose(self, msg, *args, **kwargs):
        """
        Log a VERBOSE message.
        """
        self.log.verbose(msg, *args, **kwargs)

    def verbose2(self, msg, *args, **kwargs):
        """
        Log an EXTRA VERBOSE message.
        """
        self.log.verbose2(msg, *args, **kwargs)

    def console(self, msg, *args, **kwargs):
        """
        Log a CONSOLE message.
        """
        self.log.console(msg, *args, **kwargs)

    def warning(self, msg, *args, **kwargs):
        """
        Log a WARNING message.
        """
        self.log.warning(msg, *args, **kwargs)

    def info(self, msg, *args, **kwargs):
        """
        Log an INFO message.
        """
        self.log.info(msg, *args, **kwargs)

    def exception(self, msg, *args, **kwargs):
        """
        Log an EXCEPTION message.
        """
        self.log.exception(msg, *args, **kwargs)

    def critical(self, msg, *args, exitcode=b3.exitcodes.CRITICAL, **kwargs):
        """
        Log a CRITICAL message and shutdown B3.
        :param exitcode: the process exit status, one of b3.exitcodes
        """
        self.log.critical(msg, *args, **kwargs)
        # set the exit code before shutting down: shutdown() ends the main loop which will then
        # exit with this code (see run()) when critical() is invoked from a thread other than the main one
        self.exitcode = exitcode
        self.shutdown()
        self.finalize()
        self.stopHealth(exitcode)
        time.sleep(2)
        raise SystemExit(self.exitcode)

    @staticmethod
    def time():
        """
        Return the current time in GMT/UTC.
        """
        return int(time.time())

    def _get_cron(self):
        """
        Instantiate the main Cron object.
        """
        if not self._cron:
            self._cron = b3.cron.Cron(self)
            self._cron.start()
        return self._cron

    cron = property(_get_cron)

    def stripColors(self, text):
        """
        Remove color codes from the given text.
        :param text: the text to clean from color codes.
        :return: str
        """
        return re.sub(self._reColor, '', text).strip()

    def isFrostbiteGame(self, gamename=None):
        """
        Tells whether we are running a Frostbite based game.
        :return: True if we are running a Frostbite game, False otherwise
        """
        if not gamename:
            gamename = self.gameName
        return gamename in self._frostBiteGameNames

    def updateDocumentation(self):
        """
        Create a documentation for all available commands.
        """
        if self.config.has_section('autodoc'):
            try:
                from b3.tools.documentationBuilder import DocBuilder
                docbuilder = DocBuilder(self)
                docbuilder.save()
            except Exception as err:
                self.error("Failed to generate user documentation")
                self.exception(err)
        else:
            self.info('No user documentation generated: to enable update your configuration file')

    ####################################################################################################################
    #                                                                                                                  #
    #   INHERITING CLASSES MUST IMPLEMENTS THE FOLLOWING METHODS                                                       #
    #   PLUGINS THAT ARE GAME INDEPENDANT ASSUME THOSE METHODS EXIST                                                   #
    #                                                                                                                  #
    ####################################################################################################################

    def getPlayerList(self):
        """
        Query the game server for connected players.
        return a dict having players' id for keys and players' data as another dict for values
        """
        raise NotImplementedError

    def authorizeClients(self):
        """
        For all connected players, fill the client object with properties allowing to find 
        the user in the database (usualy guid, or punkbuster id, ip) and call the 
        Client.auth() method 
        """
        raise NotImplementedError
    
    def sync(self):
        """
        For all connected players returned by self.getPlayerList(), get the matching Client
        object from self.clients (with self.clients.getByCID(cid) or similar methods) and
        look for inconsistencies. If required call the client.disconnect() method to remove
        a client from self.clients.
        This is mainly useful for games where clients are identified by the slot number they
        occupy. On map change, a player A on slot 1 can leave making room for player B who
        connects on slot 1.
        """
        raise NotImplementedError
    
    def say(self, msg, *args):
        """
        Broadcast a message to all players
        """
        raise NotImplementedError

    def saybig(self, msg, *args):
        """
        Broadcast a message to all players in a way that will catch their attention.
        """
        raise NotImplementedError

    def message(self, client, text, *args):
        """
        Display a message to a given player
        """
        raise NotImplementedError

    def kick(self, client, reason='', admin=None, silent=False, *kwargs):
        """
        Kick a given player
        """
        raise NotImplementedError

    def ban(self, client, reason='', admin=None, silent=False, *kwargs):
        """
        Ban a given player on the game server and in case of success
        fire the event ('EVT_CLIENT_BAN', data={'reason': reason, 
        'admin': admin}, client=target)
        """
        raise NotImplementedError

    def unban(self, client, reason='', admin=None, silent=False, *kwargs):
        """
        Unban a given player on the game server
        """
        raise NotImplementedError

    def tempban(self, client, reason='', duration=2, admin=None, silent=False, *kwargs):
        """
        Tempban a given player on the game server and in case of success
        fire the event ('EVT_CLIENT_BAN_TEMP', data={'reason': reason, 
        'duration': duration, 'admin': admin}, client=target)
        """
        raise NotImplementedError

    def getMap(self):
        """
        Return the current map/level name
        """
        raise NotImplementedError

    def getNextMap(self):
        """
        Return the next map/level name to be played
        """
        raise NotImplementedError

    def getMaps(self):
        """
        Return the available maps/levels name
        """
        raise NotImplementedError

    def rotateMap(self):
        """
        Load the next map/level
        """
        raise NotImplementedError
        
    def changeMap(self, map_name):
        """
        Load a given map/level
        Return a list of suggested map names in cases it fails to recognize the map that was provided
        """
        raise NotImplementedError

    def getPlayerPings(self, filter_client_ids=None):
        """
        Returns a dict having players' id for keys and players' ping for values
        :param filter_client_ids: If filter_client_id is an iterable, only return values for the given client ids.
        """
        raise NotImplementedError

    def getPlayerScores(self):
        """
        Returns a dict having players' id for keys and players' scores for values
        """
        raise NotImplementedError
        
    def inflictCustomPenalty(self, penalty_type, client, reason=None, duration=None, admin=None, data=None):
        """
        Called if b3.admin.penalizeClient() does not know a given penalty type. 
        Overwrite this to add customized penalties for your game like 'slap', 'nuke', 
        'mute', 'kill' or anything you want.
        /!\\ This method must return True if the penalty was inflicted.
        """
        pass


class StubParser(object):
    """
    Parser implementation used when dealing with the Storage module while updating B3 database.
    """

    screen = sys.stdout

    def __init__(self):

        class StubSTDOut(object):
            def write(self, *args, **kwargs):
                pass

        if not main_is_frozen():
            self.screen = StubSTDOut()

    def bot(self, msg, *args, **kwargs):
        pass

    def info(self, msg, *args, **kwargs):
        pass

    def debug(self, msg, *args, **kwargs):
        pass

    def error(self, msg, *args, **kwargs):
        pass

    def warning(self, msg, *args, **kwargs):
        pass

    def verbose(self, msg, *args, **kwargs):
        pass

    def verbose2(self, msg, *args, **kwargs):
        pass

    def critical(self, msg, *args, **kwargs):
        pass
