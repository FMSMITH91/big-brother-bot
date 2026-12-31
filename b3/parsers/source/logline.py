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

import re

# the identity the game engine writes after a player name: <userid><guid><team>"
_RE_LOG_IDENTITY = re.compile(r'<\d+><[^<>"]*><[^<>"]*>"')


def has_extra_identity(log_line, params):
    """
    Tell whether a game log line holds more player identities than the handler it was routed to expects.
    Names, chat texts and reasons are chosen by players and written unescaped in the game log, so such a line can be
    read in more than one way and must not be attributed to anybody.
    :param log_line: the game log line (without its timestamp)
    :param params: the groups captured by the handler regular expression (one "*guid" group per identity)
    """
    expected = len([name for name in params if name.endswith('guid')])
    return 0 < expected < len(_RE_LOG_IDENTITY.findall(log_line))
