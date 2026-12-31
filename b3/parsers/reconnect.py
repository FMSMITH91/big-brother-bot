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

import asyncore
import socket
import time

from b3.parsers.frostbite2.protocol import ThreadSafeDispatcherWithSend


class ReconnectingDispatcher(ThreadSafeDispatcherWithSend):
    """
    TCP connection to a game server which is opened again when it is lost, for as long as B3 runs. The delay between two
    attempts grows from RECONNECT_MIN_DELAY to RECONNECT_MAX_DELAY seconds; a successful login (see logged_in) resets it.
    The main loop must call poll() instead of asyncore.loop().
    """
    RECONNECT_MIN_DELAY = 1
    RECONNECT_MAX_DELAY = 30
    # longest sleep in poll(), so that the main loop notices quickly that B3 is stopping
    MAX_SLEEP = .5

    def __init__(self, console, host, port, keepalive=True):
        ThreadSafeDispatcherWithSend.__init__(self)
        self.console = console
        self._host = host
        self._port = port
        self.keepalive = keepalive
        self._reconnect_at = None
        self._reconnect_delay = self.RECONNECT_MIN_DELAY

    def open_connection(self):
        """
        Start connecting to the game server. A failure (host name not resolved, network down...) is retried later.
        """
        self._reconnect_at = None
        self.out_buffer = b''  # never send on a new connection what was left from the previous one
        try:
            self.create_socket(socket.AF_INET, socket.SOCK_STREAM)
            self.connect((self._host, self._port))
        except OSError as err:
            self.console.error('could not connect to the game server: %s' % err)
            self.connection_lost()

    def connection_lost(self):
        """
        Close the connection and plan the next attempt. Safe to call several times for the same connection.
        """
        self.close()
        if self.keepalive and self._reconnect_at is None:
            self.console.info('not connected to the game server: next attempt in %s seconds' % self._reconnect_delay)
            self._reconnect_at = time.monotonic() + self._reconnect_delay
            self._reconnect_delay = min(self._reconnect_delay * 2, self.RECONNECT_MAX_DELAY)
            self._record_health(error='not connected to the game server')

    def logged_in(self):
        """
        To be called when the game server accepted our credentials.
        """
        self._reconnect_delay = self.RECONNECT_MIN_DELAY
        self._record_health(reply='logged in')

    def _record_health(self, reply=None, error=None):
        health = getattr(self.console, 'health', None)
        if health:
            health.record_rcon(reply=reply, error=error)

    def poll(self, timeout=3):
        """
        Handle the network activity, or the wait before the next connection attempt.
        """
        if self._reconnect_at is not None:
            remaining = self._reconnect_at - time.monotonic()
            if remaining > 0:
                time.sleep(min(remaining, self.MAX_SLEEP))
                return
            self.open_connection()
        asyncore.loop(timeout=timeout, use_poll=True, count=1)
