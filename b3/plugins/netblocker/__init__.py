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
#
# netblocker module provided by siebenmann: https://github.com/siebenmann/python-netblock


__version__ = '1.0.2beta'
__author__ = 'xlr8or'

import b3
import b3.events
import b3.plugin
import ipaddress
import re
import b3.plugins.netblocker.netblock as netblock

class NetblockerPlugin(b3.plugin.Plugin):

    _adminPlugin = None
    _blocks = []
    _maxLevel = 1

    # address, address-address or address/size: octets have no leading zero (ambiguous: some tools read them as octal)
    # and only a CIDR netblock may omit the last octets (127.0/8)
    _re_block = re.compile(r'^(?:{o}(?:\.{o}){{3}}(?:-{o}(?:\.{o}){{3}})?|{o}(?:\.{o}){{0,3}}/[0-9]{{1,2}})$'.format(
        o=r'(?:0|[1-9][0-9]{0,2})'))

    ####################################################################################################################
    #                                                                                                                  #
    #    STARTUP                                                                                                       #
    #                                                                                                                  #
    ####################################################################################################################

    def onStartup(self):
        """
        Initialize plugin.
        """
        # get the admin plugin so we can register commands
        self._adminPlugin = self.console.getPlugin('admin')
        if not self._adminPlugin:
            raise AttributeError('could not find admin plugin')

        if self.console.isFrostbiteGame():
            self.registerEvent('EVT_PUNKBUSTER_NEW_CONNECTION', self.onPlayerConnect)
        else:
            self.registerEvent('EVT_CLIENT_AUTH', self.onPlayerConnect)

        self.debug('plugin started')

    def onLoadConfig(self):
        """
        Load plugin configuration
        """
        # b3.LIST would split the addresses themselves (on dots, slashes and dashes)
        self._blocks = self._parse_blocks(self.getSetting('settings', 'netblock', b3.STRING, ''))
        self.info('%s netblock(s) loaded', len(self._blocks))
        self._maxLevel = self.getSetting('settings', 'maxlevel', b3.LEVEL, self._maxLevel)

    def _parse_blocks(self, setting):
        """
        Convert the netblock setting: a comma separated list of IPv4 addresses, IP-IP ranges and CIDR netblocks.
        An entry which is not exactly one of those is logged and ignored: a typo must not block anybody.
        :param setting: The setting value
        :return: A list of (entry, first address, last address), addresses being integers
        """
        blocks = []
        for raw in (setting or '').split(','):
            entry = '-'.join(part.strip() for part in raw.split('-'))
            if not entry or entry == '0.0.0.0':
                continue  # nothing to block
            try:
                if not self._re_block.match(entry):
                    raise netblock.NBError('not an IPv4 address, an IP-IP range or a CIDR netblock')
                low, high = netblock.convert(entry)
            except netblock.NBError as e:
                self.error('ignoring invalid entry %r in settings/netblock: %s', raw.strip(), e)
                continue
            if (low, high) == (0, 0xffffffff):
                self.warning('settings/netblock entry %r blocks every IPv4 address', entry)
            blocks.append((entry, low, high))
        return blocks

    @staticmethod
    def _client_address(ip):
        """
        Return the IPv4 address of a client as an integer, None if it has no usable one.
        """
        try:
            address = ipaddress.ip_address(str(ip or '').strip())
        except ValueError:
            return None
        address = getattr(address, 'ipv4_mapped', None) or address
        if address.version != 4 or not int(address):
            return None
        return int(address)

    ####################################################################################################################
    #                                                                                                                  #
    #    EVENTS                                                                                                        #
    #                                                                                                                  #
    ####################################################################################################################

    def onPlayerConnect(self, event):
        """
        Examine players ip address and allow/deny connection.
        """
        client = event.client
        self.debug('checking client: %s, name: %s, ip: %s, level: %s', client.cid, client.name, client.ip, client.maxLevel)

        # check the level of the connecting client before applying the filters
        if client.maxLevel > self._maxLevel:
            self.debug('%s is a higher level user, and allowed to connect', client.name)
        else:
            if not self._blocks:
                return
            ip = self._client_address(client.ip)
            if ip is None:
                self.info('cannot check %s: no usable IPv4 address (%r), allowed to connect', client.name, client.ip)
                return
            for entry, low, high in self._blocks:
                # check if clients ip is in the disallowed range
                if low <= ip <= high:
                    # client not allowed to connect
                    self.info('client refused: %s (%s) is in %s', client.ip, client.name, entry)
                    client.kick("Netblocker: Client %s refused!" % client.name)
                    return