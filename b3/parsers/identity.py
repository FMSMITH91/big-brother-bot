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

"""
Find who a game server line is about when the server only gives a player name.

Names are chosen by players: they may differ from another one by case only, or contain the separators of the line. So a
line is attributed to a player only when he is the only connected one whose exact name fits, else to nobody.
"""

from b3.clients import Client


def stored_client(console, guid):
    """
    Return the client B3 has in its database for this guid, or None. For players who are not connected (banned...).
    """
    try:
        return console.storage.getClient(Client(guid=guid))
    except KeyError:
        return None


def has_name(console, client, name):
    """
    Tell whether the given name, as received from the game server, is the one of this client (case-sensitive).
    Client.name is stored without colour codes and surrounding spaces: two names differing by those only both fit.
    """
    return bool(client.name) and client.name == console.stripColors(name)


def _single(console, fitting, line):
    if len(fitting) == 1:
        return fitting[0]
    console.warning('%s connected player fits: attributing to nobody %r',
                    'more than one' if fitting else 'no', line)
    return None


def find_by_name(console, name):
    """
    Return the only connected player having exactly this name, or None.
    """
    return _single(console, [c for c in console.clients.getList() if has_name(console, c, name)], name)


def find_speaker(console, line, separator=': '):
    """
    Return (client, text) for a "<name><separator><text>" line, or (None, None) unless exactly one player fits.
    """
    fitting = []
    for client in console.clients.getList():
        end = line.find(separator)
        while end != -1:
            if has_name(console, client, line[:end]):
                fitting.append((client, line[end + len(separator):]))
                break
            end = line.find(separator, end + 1)
    return _single(console, fitting, line) or (None, None)
