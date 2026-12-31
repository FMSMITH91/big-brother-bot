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

__author__ = 'Fenix'
__version__ = '3.3'

import b3
import b3.plugin
import b3.events

# translate utility that utilize google translator
# Note that the order or arguments in the URL matters.

import requests
import urllib.request
from urllib.parse import urlencode
from urllib.parse import urlparse

try:
    # only necessary if using exclude_language setting
    import langdetect
except ImportError:
    pass

import http.client
import json
import re
import sys
import time

from b3.functions import getCmd


REQUEST_TIMEOUT = 10              # seconds: B3 handles no other event while waiting for a translation
MAX_REPLY_SIZE = 256 * 1024       # max size (in bytes) of a translation service reply


class TranslatorPlugin(b3.plugin.Plugin):
    
    adminPlugin = None
    cmdPrefix = None

    lastTime = None

    # configuration values
    settings = {
        'default_source_language': 'auto',
        'default_target_language': 'en',
        'display_translator_name': True,
        'translator_name': '^7[^1T^7]',
        'min_sentence_length': 6,
        'min_time_between': 30,
        'always_loud': False,
        'max_history': 10,
        'exclude_language': 'en',
    }

    last_message_said = []

    # available languages
    languages = {
        'ca': 'Catalan', 'cs': 'Czech', 'da': 'Danish', 'nl': 'Dutch', 'en': 'English', 'et': 'Estonian',
        'fi': 'Finnish', 'fr': 'French', 'de': 'German', 'el': 'Greek', 'ht': 'Haitian Creole', 'he': 'Hebrew',
        'hi': 'Hindi', 'hu': 'Hungarian', 'id': 'Indonesian', 'it': 'Italian', 'lv': 'Latvian', 'lt': 'Lithuanian',
        'no': 'Norwegian', 'pl': 'Polish', 'pt': 'Portuguese', 'ro': 'Romanian', 'sl': 'Slovenian', 'es': 'Spanish',
        'sv': 'Swedish', 'th': 'Thai', 'tr': 'Turkish', 'uk': 'Ukrainian', 'ru': 'Russian', 'zh': 'Chinese',
    }

    def onLoadConfig(self):
        """
        Load the configuration file
        """
        def validate_source(x):
            """helper used to validate the source language"""
            acceptable = list(self.languages.keys())
            acceptable.append('auto')
            if x not in acceptable and x != 'auto':
                raise ValueError('value must be one of [%s]' % ', '.join(acceptable))
            return x

        def validate_target(x):
            """helper used to validate the target language"""
            acceptable = list(self.languages.keys())
            if x not in acceptable and x != 'auto':
                raise ValueError('value must be one of [%s]' % ', '.join(acceptable))
            return x

        self.settings['default_source_language'] = self.getSetting('settings', 'default_source_language', b3.STR, 'auto', validate_source)
        self.settings['default_target_language'] = self.getSetting('settings', 'default_target_language', b3.STR, 'en', validate_target)
        self.settings['display_translator_name'] = self.getSetting('settings', 'display_translator_name', b3.BOOL, True)
        self.settings['translator_name'] = self.getSetting('settings', 'translator_name', b3.STR, '^7[^1T^7]')
        self.settings['min_sentence_length'] = self.getSetting('settings', 'min_sentence_length', b3.INT, 6)
        self.settings['min_time_between'] = self.getSetting('settings', 'min_time_between', b3.INT, 30)
        self.settings['always_loud'] = self.getSetting('settings', 'always_loud', b3.BOOL, True)
        self.settings['max_history'] = self.getSetting('settings', 'max_history', b3.INT, 10)
        self.settings['exclude_language'] = self.getSetting('settings', 'exclude_language', b3.STR, 'en', validate_target)

        def validate_service(x):
            """helper used to validate the translation service"""
            if x not in ('google', 'libretranslate'):
                raise ValueError('value must be one of [google, libretranslate]')
            return x

        self.settings['service'] = self.getSetting('settings', 'service', b3.STR, 'google', validate_service)
        self.settings['libretranslate_url'] = self.getSetting('settings', 'libretranslate_url', b3.STR, '').rstrip('/')
        self.settings['libretranslate_api_key'] = self.getSetting('settings', 'libretranslate_api_key', b3.STR, '')
        if self.settings['service'] == 'libretranslate':
            url = urlparse(self.settings['libretranslate_url'])
            if not url.netloc:
                self.error('settings/libretranslate_url is missing: translations will fail')
            elif url.scheme != 'https' and url.hostname not in ('localhost', '127.0.0.1', '::1'):
                self.warning('settings/libretranslate_url does not use https: chat text will cross the network in '
                             'clear text')

    def onStartup(self):
        """
        Initialize plugin settings
        """
        self.adminPlugin = self.console.getPlugin('admin')
        self.last_message_said = []

        # register our commands
        if 'commands' in self.config.sections():
            for cmd in self.config.options('commands'):
                level = self.config.get('commands', cmd)
                sp = cmd.split('-')
                alias = None
                if len(sp) == 2: 
                    cmd, alias = sp

                func = getCmd(self, cmd)
                if func: 
                    self.adminPlugin.registerCommand(self, cmd, level, func, alias)

        self.registerEvent('EVT_CLIENT_SAY', self.onSay)
        self.registerEvent('EVT_CLIENT_TEAM_SAY', self.onSay)

        self.cmdPrefix = (self.adminPlugin.cmdPrefix, self.adminPlugin.cmdPrefixLoud,
                          self.adminPlugin.cmdPrefixBig, self.adminPlugin.cmdPrefixPrivate)

        # notice plugin startup
        self.debug('plugin started')

    ####################################################################################################################
    #                                                                                                                  #
    #   HANDLE EVENTS                                                                                                  #
    #                                                                                                                  #
    ####################################################################################################################

    def onSay(self, event):
        """
        Handle EVT_CLIENT_SAY and EVT_CLIENT_SAY_TEAM
        """
        client = event.client
        message = event.data.strip()

        # if not enough length
        if len(message) < self.settings['min_sentence_length']:
            return

        # if it's not a B3 command
        if message[0] not in self.cmdPrefix:

            # save for future use
            self.last_message_said.append(message)
            # remove old messages
            if len(self.last_message_said) > self.settings['max_history']:
                self.last_message_said.pop(0)

            # we have now to send a translation to all the
            # clients that enabled the automatic translation
            collection = []
            for c in self.console.clients.getList():
                if c != client and c.isvar(self, 'transauto'):
                    collection.append(c)

            if not collection:
                # no one has transauto enabled
                return

            # check if we are not spamming requests
            curTime = time.time()
            if self.lastTime and curTime - self.lastTime <= self.settings['min_time_between']:
                return
            else:
                # update last time with current time
                self.lastTime = curTime

            translation = self.translate(message, to_lang=self.settings['default_target_language'])
            if not translation:
                # we didn't managed to get a valid translation
                # no need to spam the chat of everyone with a silly message
                return

            for c in collection:
                # send the translation to all the clients
                self.send_translation(c, translation)

    ####################################################################################################################
    #                                                                                                                  #
    #   OTHER METHODS                                                                                                  #
    #                                                                                                                  #
    ####################################################################################################################

    @staticmethod
    def to_byte_string(s):
        """
        Convert the given string to a bytestring, using utf-8 encoding.
        If it is already a bytestring, just return the string given.
        """
        return s if isinstance(s, bytes) else s.encode('utf-8')

    @staticmethod
    def str_sanitize(s):
        """
        Sanitize the given string.
        Will remove color codes, XML tags, control characters and substitute unprintable characters with their alphabetical representation.
        """
        s = re.sub(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]+', ' ', s)
        return re.sub('\\^[0-9]', '', re.sub(r'<[^>]*>', '', s)).replace('ß', 'ss').replace('ü', 'ue').\
               replace('ö', 'oe').replace('ä', 'ae').replace('à', 'a').replace('è', 'e').replace('é', 'e').\
               replace('ì', 'i').replace('ò', 'o').replace('ù', 'u').replace('ç', 'c').replace('€', 'euro').\
               replace('$', 'dollar').replace('£', 'pound').replace('%', 'pc').replace('"', "''").strip()

    ####################################################################################################################
    #                                                                                                                  #
    #   TRANSLATION METHODS                                                                                            #
    #                                                                                                                  #
    ####################################################################################################################

    def format_json(self, result, max_entries=5):
        if max_entries is None:
            max_entries = 999999

        ret = []
        for sentence in result['sentences']:
            ret.append(sentence['orig'] + ': ' + sentence['trans'])
            ret.append('')

        # format pos
        if 'dict' in result:
            for pos in result['dict']:
                ret.append(pos['pos'])
                for entry in pos['entry'][:max_entries]:
                    ret.append(entry['word'] + ': ' + ', '.join(entry['reverse_translation']))
                ret.append('')

        return '\n'.join(ret)

    def translate(self, text, from_lang="auto", to_lang="en-EN"):
        """translate text, return the result as a string (None if it could not be translated)"""
        self.debug('attempting to translate message -> %s : %s' % (to_lang, text))
        try:
            if self.settings.get('service') == 'libretranslate':
                return self.translate_libretranslate(text, from_lang, to_lang)
            return self.translate_google(text, from_lang, to_lang)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as e:
            # OSError: network errors and timeouts (requests exceptions included). Others: unexpected reply
            self.warning('could not translate message: %s: %s', e.__class__.__name__, e)
            return None

    @staticmethod
    def read_reply(blocks):
        """
        Return the content of a reply given its blocks, limiting its size and the total time spent on it.
        :param blocks: An iterable over the blocks of bytes
        :raise ValueError: If the reply is too big or too slow
        """
        deadline = time.monotonic() + REQUEST_TIMEOUT
        content = b''
        for block in blocks:
            content += block
            if len(content) > MAX_REPLY_SIZE:
                raise ValueError('reply bigger than %s bytes' % MAX_REPLY_SIZE)
            if time.monotonic() > deadline:
                raise ValueError('reply not received within %s seconds' % REQUEST_TIMEOUT)
        return content

    def translate_google(self, text, from_lang="auto", to_lang="en-EN"):
        """Translate text with Google Translate"""
        url = 'https://translate.googleapis.com/translate_a/single?'

        params = []
        params.append('client=gtx')
        params.append('sl=' + from_lang)
        params.append('tl=' + to_lang)
        params.append('hl=en-US')
        params.append('dt=t')
        params.append('dt=bd')
        params.append('dj=1')
        params.append('source=input')
        params.append(urlencode({'q': text}))
        url += '&'.join(params)

        request = urllib.request.Request(url)
        browser = "Mozilla/5.0 (X11; Linux x86_64; rv:45.0) Gecko/20100101 Firefox/45.0"
        request.add_header('User-Agent', browser)
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            # read1: at most one read on the socket, so the deadline is checked even if the server is slow
            content = self.read_reply(iter(lambda: response.read1(65536), b''))
        rtn = json.loads(content.decode('utf8'))
        self.verbose('translation done and received, sanitizing...')

        # formatting the string
        msg = self.format_json(rtn)
        msg = self.str_sanitize(msg)
        if not msg:
            self.debug('could not translate message (%s): empty string returned' % text)
            return None

        # print as verbose not to spam too many log lines in debug configuration
        self.verbose('message translated [ source <%s> : %s | result <%s> : %s ]' % (from_lang, text, to_lang, msg))
        return msg

    def translate_libretranslate(self, text, from_lang="auto", to_lang="en"):
        """
        Translate text with a LibreTranslate server (https://libretranslate.com, open source and self-hostable:
        run it on the game server box and chat text never leaves it).
        """
        data = {'q': text, 'source': from_lang.split('-')[0], 'target': to_lang.split('-')[0], 'format': 'text'}
        if self.settings.get('libretranslate_api_key'):
            data['api_key'] = self.settings['libretranslate_api_key']
        response = requests.post(self.settings['libretranslate_url'] + '/translate', json=data,
                                 timeout=REQUEST_TIMEOUT, stream=True)
        try:
            rtn = json.loads(self.read_reply(response.iter_content(8192)).decode('utf8'))
        finally:
            response.close()
        if response.status_code != 200 or 'translatedText' not in rtn:
            self.debug('could not translate message (%s): %s' % (text, rtn.get('error', response.status_code)))
            return None
        msg = self.str_sanitize(rtn['translatedText'])
        if not msg:
            self.debug('could not translate message (%s): empty string returned' % text)
            return None
        self.verbose('message translated [ source <%s> : %s | result <%s> : %s ]' % (from_lang, text, to_lang, msg))
        return msg

    def send_translation(self, client, message, cmd=None):
        """
        Send a translated message to a client
        """
        # prepend translator name if specified
        if self.settings['display_translator_name']:
            message = '%s %s' % (self.settings['translator_name'], message)

        # display the translated message
        if self.settings['always_loud']:
            # Loudly
            self.console.say(message)
        else:
            # Only to the player that asked for translation
            if not cmd:
                client.message(message)
                return

            # Or let's decide depending on the prefix
            cmd.sayLoudOrPM(client, message)

    ####################################################################################################################
    #                                                                                                                  #
    #   COMMANDS                                                                                                       #
    #                                                                                                                  #
    ####################################################################################################################

    def cmd_translate(self, data, client, cmd=None):
        """
        [<source>]*[<target>] <message> - translate a message
        """
        if not data: 
            client.message('^7missing data, try ^3!^7help translate')
            return

        src = self.settings['default_source_language']
        tar = self.settings['default_target_language']

        if '*' in data:

            # language codes specified for this translation
            r = re.compile(r'''^(?P<source>\w*)[*]?(?P<target>\w*)\s*(?P<message>.+)$''')
            m = r.match(data)
            if not m:
                client.message('^7invalid data, try ^3!^7help translate')
                return

            source = m.group('source').strip()
            target = m.group('target').strip()

            if source and source != 'auto':
                if source not in self.languages:
                    self.verbose('invalid source language (%s) specified in !translate command: unable to translate' % source)
                    client.message('^7invalid ^1source ^7language specified, try ^3!^7translang')
                    return
                # use the given source language code
                src = source

            if target:
                if target not in self.languages:
                    self.verbose('invalid target language (%s) specified in !translate command: unable to translate' % target)
                    client.message('^7invalid ^1target ^7language specified, try ^3!^7translang')
                    return
                # use the given target language code
                tar = target

            # get the real message to be translated
            data = m.group('message')

        translation = self.translate(data, src, tar)
        if not translation:
            client.message('^7unable to translate')
            return

        # send the translation to the given client
        self.send_translation(client, translation, cmd)

    def cmd_translast(self, data, client, cmd=None):
        """
        [<target>] - translate the last available sentence from the chat
        """
        if not self.last_message_said:
            client.message('^7unable to translate, no last message found')
            return

        # set default target language
        tar = self.settings['default_target_language']

        if data:
            if data not in self.languages:
                self.verbose('invalid target language (%s) specified in !translast command: unable to translate' % data)
                client.message('^7Invalid ^1target ^7language specified, try ^3!^7translang')
                return

            # use the provided language code
            tar = data

        # exclude last messages with language we know well
        excl_lang = self.settings['exclude_language']
        if excl_lang:
            for msg in self.last_message_said[::-1]:
                # keep this message as the one to translate
                last_msg = msg
                # Detect language: if not an excluded language, we break and keep this message
                try:
                    if langdetect.detect(msg) != excl_lang:
                        break
                except Exception as exc:
                    break
        else:
            # else, just pick the last message in the list
            last_msg = self.last_message_said[-1]

        # translate
        message = self.translate(last_msg, to_lang=tar)
        if not message:
            client.message('^7unable to translate')
            return

        # send the translation to the given client
        self.send_translation(client, message, cmd)
    
    def cmd_transauto(self, data, client, cmd=None):
        """
        <on|off> - turn on/off the automatic translation
        """
        if not data: 
            client.message('^7missing data, try ^3!^7help transauto')
            return

        data = data.lower()
        if data not in ('on', 'off'):
            client.message('invalid data, try ^3!^7help transauto')
            return

        if data == 'on':
            client.setvar(self, 'transauto', True)
            client.message('^7Transauto: ^2ON')
        elif data == 'off':
            client.delvar(self, 'transauto')
            client.message('^7Transauto: ^1OFF')

    def cmd_translang(self, data, client, cmd=None):
        """
        Display the list of available language codes
        """
        codes = []
        for k, v in list(self.languages.items()):
            codes.append('^2%s^7:%s' % (k, v))

        cmd.sayLoudOrPM(client, '^7Languages: %s' % ', '.join(codes))