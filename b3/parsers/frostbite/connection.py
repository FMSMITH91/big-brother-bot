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

__author__  = 'Courgette'
__version__ = '2.1'

debug = True

import select
import socket
import time
import b3.parsers.frostbite.protocol as protocol


# seconds to wait for the game server to accept a connection or to answer a command
SOCKET_TIMEOUT = 10
# seconds without any packet before asking the game server for a sign of life, then before giving up on the connection
IDLE_PROBE = 50
IDLE_LIMIT = IDLE_PROBE + SOCKET_TIMEOUT


class FrostbiteException(Exception):
    @property
    def message(self):
        # Python 2 BaseException.message compatibility
        return self.args[0] if len(self.args) == 1 else ''

    pass


class FrostbiteNetworkException(FrostbiteException):
    pass


class FrostbiteBadPasswordException(FrostbiteException):
    pass


class FrostbiteCommandFailedError(Exception):
    @property
    def message(self):
        # Python 2 BaseException.message compatibility
        return self.args[0] if len(self.args) == 1 else ''

    pass


class FrostbiteConnection(object):
    
    console = None

    _serverSocket = None
    _receiveBuffer = None
    _lastReceived = 0
    _probed = False
    _host = None
    _port = None
    _password = None

    def __init__(self, console, host, port, password):
        """
        Object constructor.
        :param console: The console implementation
        :param host: The host where to connect
        :param port: The port to use for the connection
        :param password: The password for authentication
        """
        self.console = console
        self._host = host
        self._port = port
        self._password = password
        
        self._open()
   
    def __del__(self):
        self.close()
   
    def _open(self):
        """
        Connect and log in. No half-open connection is left behind on failure.
        """
        self._connect()
        try:
            self._auth()
        except Exception:
            self._drop()
            raise

    def _drop(self):
        """
        Close the socket without a word to the server: the connection is dead or out of sync.
        """
        sock, self._serverSocket = self._serverSocket, None
        self._receiveBuffer = b''
        if sock is not None:
            sock.close()

    def _connect(self):
        """
        Establish the connection with the Frostbite server.
        """
        try:
            self.console.debug('opening FrostbiteConnection socket')
            self._receiveBuffer = b''
            self._serverSocket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # without a timeout a server which vanishes would block the calling thread (and the rcon lock) for good
            self._serverSocket.settimeout(SOCKET_TIMEOUT)
            self._serverSocket.connect((self._host, self._port))
            self._lastReceived = time.monotonic()
            self._probed = False
        except Exception as err:
            self._drop()
            raise FrostbiteException(err)
    
    def close(self):
        """
        Close the connection with the Frostbite server.
        """
        if self._serverSocket is not None:
            self.console.debug('closing FrostbiteConnection socket')
            try:
                self.sendRequest('quit')
            except Exception:
                pass
            self._drop()

    def sendRequest(self, *command):
        """
        Send a request to the Frostbite server.
        """
        if command is None:
            return None
        if self._serverSocket is None:
            self.console.info("sendRequest: reconnecting...")
            self._open()

        if len(command) == 1 and type(command[0]) == tuple:
            words = command[0]
        else:
            words = command

        request = protocol.EncodeClientRequest(words)
        self.printPacket(protocol.DecodePacket(request))

        try:
            self._serverSocket.sendall(request)
            [response, self._receiveBuffer] = protocol.receivePacket(self._serverSocket, self._receiveBuffer)
        except socket.error as detail:
            # a late response would be taken for the response of the next command
            self._drop()
            raise FrostbiteNetworkException(detail)
        
        if response is None:
            return None

        decodedResponse = protocol.DecodePacket(response)
        self.printPacket(decodedResponse)
        #[isFromServer, isResponse, sequence, words] = decodedResponse
        return decodedResponse[3]
        
    def _auth(self):
        """
        Authorize against the Frostbite server.
        """
        self.console.debug('authing to Frostbite server')
        if self._serverSocket is None:
            raise FrostbiteNetworkException("cannot auth, need to be connected")
            
        # retrieve this connection's 'salt' (magic value used when encoding password) from server
        words = self.sendRequest("login.hashed")

        # if the server doesn't understand "login.hashed" command, abort
        if words[0] != "OK":
            raise FrostbiteException("Could not retrieve salt")

        # given the salt and the password, combine them and compute hash value
        salt = bytes.fromhex(words[1])
        passwordHash = protocol.generatePasswordHash(salt, self._password)
        passwordHashHexString = passwordHash.hex().upper()

        # send password hash to server
        loginResponse = self.sendRequest("login.hashed", passwordHashHexString)

        # if the server didn't like our password, abort
        if loginResponse[0] != "OK":
            raise FrostbiteBadPasswordException("The Frostbite server refused our password")

            
    def subscribeToEvents(self):
        """
        Tell the frostbite server to send us events.
        """
        self.console.debug('subscribing to Frostbite events')
        response = self.sendRequest("eventsEnabled", "true")
        # if the server didn't know about the command, abort
        if response[0] != "OK":
            raise FrostbiteCommandFailedError(response)

    def readEvent(self, timeout=1):
        """
        Wait for an event from the server.
        :param timeout: The number of seconds to wait
        :return: The words of the event, or None if there was none in the given time.
        """
        if self._serverSocket is None:
            raise FrostbiteNetworkException('readEvent: not connected')

        deadline = time.monotonic() + timeout
        try:
            while True:
                while protocol.containsCompletePacket(self._receiveBuffer):
                    [packet, self._receiveBuffer] = protocol.receivePacket(self._serverSocket, self._receiveBuffer)
                    decodedPacket = protocol.DecodePacket(packet)
                    self.printPacket(decodedPacket)
                    [isFromServer, isResponse, sequence, words] = decodedPacket
                    if isFromServer and not isResponse:
                        # this is a command from the server, we should respond to it
                        # For now, we always respond with an "OK"
                        response = protocol.EncodePacket(True, True, sequence, ["OK"])
                        self.printPacket(protocol.DecodePacket(response))
                        self._serverSocket.sendall(response)
                        return words
                    self.console.verbose2('received a packet which is not an event: %s' % decodedPacket)

                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([self._serverSocket], [], [], remaining)[0]:
                    self._checkIdle()
                    return None
                data = self._serverSocket.recv(4096)
                if not data:
                    raise socket.error('no data received: remote end unexpectedly closed socket')
                self._receiveBuffer += data
                self._lastReceived = time.monotonic()
                self._probed = False
        except Exception as err:
            # network error or undecodable data
            self._drop()
            raise FrostbiteNetworkException('readEvent: %r' % err)

    def _checkIdle(self):
        """
        Make sure that the server is still there when it has been quiet for a while.
        """
        idle = time.monotonic() - self._lastReceived
        if idle >= IDLE_LIMIT:
            raise socket.timeout('nothing received for %d seconds' % idle)
        if idle >= IDLE_PROBE and not self._probed:
            self.console.verbose2('checking connection...')
            self._probed = True
            self._serverSocket.sendall(protocol.EncodeClientRequest(['eventsEnabled', 'true']))

    def printPacket(self, packet):
        """
        Display contents of packet in user-friendly format, useful for debugging purposes.
        """
        if debug:
            isFromServer = packet[0]
            isResponse = packet[1]
            msg = ""
            if isFromServer and isResponse:
                msg += "<-R-"
            elif isFromServer and not isResponse:
                msg += "-Q->"
            elif not isFromServer and isResponse:
                msg += "-R->"
            elif not isFromServer and not isResponse:
                msg += "<-Q-"
        
            msg += " (%s)" %  packet[2]
        
            if packet[3]:
                msg += " :"
                for word in packet[3]:
                    msg += " \"" + word + "\""
        
            self.console.verbose2(msg)

########################################################################################################################
# EXAMPLE PROGRAM
########################################################################################################################
# if __name__ == '__main__':
#
#     import sys
#
#     if len(sys.argv) != 4:
#         host = raw_input('Enter game server host IP/name: ')
#         port = int(raw_input('Enter host port: '))
#         pw = raw_input('Enter password: ')
#     else:
#         host = sys.argv[1]
#         port = int(sys.argv[2])
#         pw = sys.argv[3]
#
#     class MyConsole:
#         def debug(self, msg):
#             print "   DEBUG: " + msg
#         def info(self, msg):
#             print "    INFO: " + msg
#         def verbose2(self, msg):
#             print "VERBOSE2: " + msg
#         def warning(self, msg):
#             print "WARNING : " + msg
#     myConsole = MyConsole()
#
#     bc2server = FrostbiteConnection(myConsole, host, port, pw)
#     print "connected"
#
#     reponse = bc2server.sendRequest(('version',))
#     print reponse[1]
#
#     reponse = bc2server.sendRequest(('help',))
#     for command in reponse[1:]:
#         print '\t' + command
#
#     bc2server.close()
#     print "closed"
#
#     bc2server.readEvent()