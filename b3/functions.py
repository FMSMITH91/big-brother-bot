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

__author__    = 'ThorN, xlr8or, courgette'
__version__   = '1.23'

import collections
import os
import re
import sys
import shutil
import zipfile

from hashlib import md5
from b3.exceptions import ProgrammingError


def load_module_from_paths(name, paths):
    """
    Find and import a top-level module or package called `name` from the given search paths.
    Replacement for the removed imp.find_module()/imp.load_module() pair: like imp.load_module(),
    the module is (re)loaded and registered in sys.modules under `name`.
    :param name: The module name
    :param paths: A list of directories to search
    :raise ImportError: If the module cannot be found
    """
    import importlib.machinery
    import importlib.util
    spec = importlib.machinery.PathFinder.find_spec(name, [p for p in paths if p])
    if spec is None or spec.loader is None:
        raise ImportError('No module named %s' % name, name=name)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(name)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if previous is not None:
            sys.modules[name] = previous
        else:
            sys.modules.pop(name, None)
        raise
    return module


def hide_url_password(url):
    """
    Return the given URL with the password (if any) replaced by asterisks, so it can be logged safely.
    e.g. ftp://user:secret@host/path -> ftp://user:******@host/path
    :param url: The URL to sanitize
    """
    # the same reading of the URL as splitDSN(): a password may hold characters such as # / ? @
    return re.sub(r'^([a-z][a-z0-9+.-]*://[^:/]*:)' + _DSN_USERINFO_END + '@', r'\1******@', url, flags=re.IGNORECASE)


def own_class_containers(obj):
    """
    Give an object its own copy of every dict, list and set it inherits from its class hierarchy.

    Many B3 parsers and plugins declare mutable containers as class attributes (event maps, caches, command
    tables, client lists...) and then fill them in place. Those containers are shared by every instance of the
    class (and of its subclasses), so state leaks from one parser/plugin instance into another. Call this first
    thing in a constructor to make such state per instance; values are deep-copied (falling back to a shallow
    copy for anything that cannot be deep-copied).
    :param obj: The object (a Parser or Plugin instance)
    """
    import copy
    for name in dir(type(obj)):
        if name.startswith('__') or name in obj.__dict__:
            continue
        value = getattr(type(obj), name, None)
        if type(value) in (dict, list, set):
            try:
                value = copy.deepcopy(value)
            except Exception:
                value = copy.copy(value)
            setattr(obj, name, value)


def getModule(name):
    """
    Return a module given its name.
    :param name: The module name
    """
    mod = __import__(name)
    components = name.split('.')
    for comp in components[1:]:
        mod = getattr(mod, comp)
    return mod


def getCmd(instance, cmd):
    """
    Return a command function given the command name.
    :param instance: The plugin class instance.
    :param cmd: The command name.
    :return The command function reference.
    """
    cmd = 'cmd_%s' % cmd
    if hasattr(instance, cmd):
        func = getattr(instance, cmd)
        return func
    return None


def main_is_frozen():
    """
    Detect if B3 is running from compiled binary.
    """
    return hasattr(sys, "frozen")


# a password ends at the last @ before the path: it may contain @, and / as long as no @ comes before it
_DSN_USERINFO_END = r'[^@]*(?:@[^/@]*)*'


def splitDSN(url):
    """
    Return a dict containing the database connection
    arguments specified in the given input url.
    The user name and the password are taken as they are written: %40 is not decoded.
    """
    m = re.match(r'^(?:(?P<protocol>[a-z]+)://)?'
                 r'(?:(?P<user>[^:]+)'
                 r'(?::'
                 r'(?P<password>' + _DSN_USERINFO_END + r'))?@)?'
                 r'(?P<host>[^/:]+)?(?::'
                 r'(?P<port>\d+))?'
                 r'(?P<path>.*)', url)

    if not m:
        return None

    g = m.groupdict()

    if not g['protocol']:
        g['protocol'] = 'file'
    if g['protocol'] == 'file':
        if g['host'] and g['path']:
            g['path'] = '%s%s' % (g['host'], g['path'])
            g['host'] = None
        elif g['host']:
            g['path'] = g['host']
            g['host'] = None
    elif g['protocol'] == 'exec':
        if g['host'] and g['path']:
            g['path'] = '%s/%s' % (g['host'], g['path'])
            g['host'] = None
        elif g['host']:
            g['path'] = g['host']
            g['host'] = None
    elif g['protocol'] == 'mysql':
        if g['password'] is None:
            g['password'] = ''
    elif g['protocol'] == 'postgresql':
        if g['password'] is None:
            g['password'] = ''

    if g['port']:
        g['port'] = int(g['port'])
    elif g['protocol'] == 'ftp':
        g['port'] = 21
    elif g['protocol'] == 'sftp':
        g['port'] = 22
    elif g['protocol'] == 'mysql':
        g['port'] = 3306
    elif g['protocol'] == 'postgresql':
        g['port'] = 5432
    return g


def confirm(client):
    """
    Used to identify B3 developers.
    The confirmation service (www.bigbrotherbot.net/confirm.php) is no longer available: this function is kept
    for backwards compatibility (plugins may import it) but never contacts the network nor discloses client data.
    :param client: The client asking for confirmation (unused)
    :return: A message saying that the confirmation service is no longer available
    """
    return 'The B3 developer confirmation service is no longer available'


def minutes2int(mins):
    """
    Convert a given string to a float value which represents it.
    """
    if re.match('^[0-9.]+$', mins):
        return round(float(mins), 2)
    return 0


def time2minutes(timestr):
    """
    Return the amount of minutes the given string represent.
    :param timestr: A time string
    """
    if not timestr:
        return 0
    elif type(timestr) is int:
        return timestr

    timestr = str(timestr)
    if not timestr:
        return 0
    elif timestr[-1:] == 'h':
        return minutes2int(timestr[:-1]) * 60
    elif timestr[-1:] == 'm':
        return minutes2int(timestr[:-1])
    elif timestr[-1:] == 's':
        return minutes2int(timestr[:-1]) / 60
    elif timestr[-1:] == 'd':
        return minutes2int(timestr[:-1]) * 60 * 24
    elif timestr[-1:] == 'w':
        return minutes2int(timestr[:-1]) * 60 * 24 * 7
    else:
        return minutes2int(timestr)


def minutesStr(timestr):
    """
    Convert the given value in a string representing a duration.
    """
    mins = float(time2minutes(timestr))

    if mins < 1:
        num = round(mins * 60, 1)
        s = '%s second'
    elif mins < 60:
        num = round(mins, 1)
        s = '%s minute'
    elif mins < 1440:
        num = round(mins / 60, 1)
        s = '%s hour'
    elif mins < 10080:
        num = round((mins / 60) / 24, 1)
        s = '%s day'
    elif mins < 525600:
        num = round(((mins / 60) / 24) / 7, 1)
        s = '%s week'
    else:
        num = round(((mins / 60) / 24) / 365, 1)
        s = '%s year'

    # convert to int if num is whole
    num = int(num) if num % 1 == 0 else num

    if num >= 2:
        s += 's'

    return s % num


def vars2printf(inputstr):
    if inputstr is not None and inputstr != '':
        return re.sub(r'\$([a-zA-Z_]+)', r'%(\1)s', inputstr)
    else:
        return ''


def format_message(msg, args):
    """
    Apply printf-style substitution arguments to a chat message.
    Without arguments the message is returned untouched, so a literal '%' (typed by a player, or in a player
    name) never raises.
    :param msg: The message
    :param args: The tuple of substitution arguments (may be empty)
    """
    if args and msg:
        return msg % args
    return msg


def escape(text, esc):
    """
    Return a copy of 'text' with 'esc' character escaped
    :param text: The text where to execute the escape
    :param esc: The character to escape
    :return: string
    """
    return text.replace(esc, '\\%s' % esc)


def decode(text):
    """
    Return a copy of text decoded using the default system encoding.
    On Python 3 paths and strings are already unicode, so `str` input is returned unchanged.
    :param text: the text to decode
    :return: string
    """
    if isinstance(text, bytes):
        return text.decode(sys.getfilesystemencoding())
    return text


def clamp(value, minv=None, maxv=None):
    """
    Clamp a value so it's bounded within min and max
    :param value: the value to be clamped
    :param minv: the minimum value
    :param maxv: the maximum value
    :return: a value which fits between the imposed limits
    """
    if minv is not None:
        value = max(value, minv)
    if maxv is not None:
        value = min(value, maxv)
    return value


def console_exit(message='', code=None):
    """
    Terminate the current console application displaying the given message.
    Will make sure that the user is able to see the exit message.
    :param message: the message to prompt to the user
    :param code: the exit status (default: 1, or 0 for the frozen build)
    """
    if main_is_frozen():
        if sys.stdout != sys.__stdout__:
            sys.stdout = sys.__stdout__
            sys.stderr = sys.__stderr__
        print(message)
        input("press any key to continue...")
        raise SystemExit(code)
    elif code is None:
        raise SystemExit(message)
    else:
        sys.stderr.write('%s\n' % message)
        raise SystemExit(code)


def clearscreen():
    """
    Clear the current shell screen according to the OS being used.
    """
    if not sys.stdout.isatty():
        # nothing to clear (output redirected to a file, a service journal...): 'clear' would only print an error
        return
    if sys.platform == 'win32':
        os.system('cls')
    elif os.environ.get('TERM') not in (None, '', 'dumb', 'unknown'):
        os.system('clear')


def levenshteinDistance(a, b):
    """
    Return the levenshtein distance between 2 strings.
    :param a: The 1st string to match.
    :param b: The second string to match
    :return The levenshtein distance between a and b
    """
    c = {}
    n = len(a)
    m = len(b)

    for i in range(0, n + 1):
        c[i, 0] = i
    for j in range(0, m + 1):
        c[0, j] = j

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            x = c[i - 1, j] + 1
            y = c[i, j - 1] + 1
            if a[i - 1] == b[j - 1]:
                z = c[i - 1, j - 1]
            else:
                z = c[i - 1, j - 1] + 1
            c[i, j] = min(x, y, z)
    return c[n, m]


def soundex(s1):
    """
    Return the soundex value to a string argument.
    """
    ignore = "~!@#$%^&*()_+=-`[]\\|;:'/?.,<>\" \t\f\v"
    table = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', '01230120022455012623010202', ignore)

    s1 = s1.upper().strip()
    if not s1:
        return "Z000"
    s2 = s1[0]
    s1 = s1.encode('ascii', 'ignore').decode('ascii').translate(table)
    if not s1:
        return "Z000"
    prev = s1[0]
    for x in s1[1:]:
        if x != prev and x != "0":
                s2 = s2 + x
        prev = x
    # pad with zeros
    s2 += "0000"
    return s2[:4]


def meanstdv(x):
    """
    Calculate mean and standard deviation of data x[]:
        mean = {\\sum_i x_i \\over n}
        std = sqrt(\\sum_i (x_i - mean)^2 \\over n-1)
    credit: http://www.physics.rutgers.edu/~masud/computing/WPark_recipes_in_python.html
    """
    from math import sqrt
    n, mean, std = len(x), 0, 0
    for a in x:
        mean = mean + a
    try:
        mean /= float(n)
    except ZeroDivisionError:
        mean = 0
    for a in x:
        std += (a - mean) ** 2
    try:
        std = sqrt(std / float(n-1))
    except ZeroDivisionError:
        std = 0
    return mean, std


def fuzzyGuidMatch(a, b):
    """
    Matches guid using the levenshtein distance if necessary,
    so it's possible to match truncated GUIDs
    """
    a = a.upper()
    b = b.upper()

    if a == b:
        return True

    # put the longest first
    if len(b) > len(a):
        a, b = b, a

    if len(a) == 32 and len(b) == 31:
        # Looks like a truncated id, check using levenshtein
        # Use levenshtein_distance to find GUIDs off by 1 char, as caused by a bug in COD Punkbuster
        distance = levenshteinDistance(a, b)
        if distance <= 1:
            return True
    
    return False

def sanitizeMe(s):
    """
    Remove unprintable characters from a given string.
    """
    return re.sub(r'[\x00-\x1F]|[\x7F-\xff]', '?', s) if s else ''


def getStuffSoundingLike(stuff, expected_stuff):
    """
    Found matching stuff for the given expected_stuff list.
    If no exact match is found, then return close candidates using by substring match.
    If no subtring matches, then use soundex and then LevenshteinDistance algorithms
    """
    re_not_text = re.compile("[^a-z0-9]", re.IGNORECASE)

    def clean(txt):
        """
        Return a lowercased copy of the given string
        with non-alpha characters removed.
        """
        return re.sub(re_not_text, '', txt.lower())

    clean_stuff = clean(stuff)
    soundex1 = soundex(stuff)

    clean_expected_stuff = dict()
    for i in expected_stuff:
        clean_expected_stuff[clean(i)] = i

    match = []
    # given stuff could be the exact match
    if stuff in expected_stuff:
        match = [stuff]
    elif clean_stuff in clean_expected_stuff:
        match = [clean_expected_stuff[clean_stuff]]
    else:
        # stuff could be a substring of one of the expected value
        matching_subset = [x for x in list(clean_expected_stuff.keys()) if x.lower().find(clean_stuff) >= 0]
        if len(matching_subset) == 1:
            match = [clean_expected_stuff[matching_subset[0]]]
        elif len(matching_subset) > 1:
            match = [clean_expected_stuff[i] for i in matching_subset]
        else:
            # no luck with subset lookup, fallback on soundex magic
            for m in list(clean_expected_stuff.keys()):
                s = soundex(m)
                if s == soundex1:
                    match.append(clean_expected_stuff[m])

    if not len(match):
        match = sorted(list(expected_stuff))
        match.sort(key=lambda _map: levenshteinDistance(clean_stuff, _map.strip()))
    # dedupe while keeping the closest-sounding matches first
    return list(dict.fromkeys(match))


# OWASP Password Storage Cheat Sheet: PBKDF2-HMAC-SHA256 with 600,000 iterations and a random salt per password
LOGIN_HASH_SCHEME = 'pbkdf2_sha256'
LOGIN_HASH_ITERATIONS = 600000
# legacy unsalted MD5 hashes wrapped in PBKDF2 ("layering", OWASP), until the next login replaces them
LAYERED_MD5_SCHEME = 'pbkdf2_sha256_md5'
_LEGACY_MD5_RE = re.compile(r'^[0-9a-f]{32}$', re.I)


def _pbkdf2(password, salt, iterations):
    import hashlib
    if isinstance(password, str):
        password = password.encode('utf-8')
    return hashlib.pbkdf2_hmac('sha256', password, bytes.fromhex(salt), iterations).hex()


def _pbkdf2_hash(algorithm, password):
    import os
    salt = os.urandom(16).hex()
    return '%s$%d$%s$%s' % (algorithm, LOGIN_HASH_ITERATIONS, salt, _pbkdf2(password, salt, LOGIN_HASH_ITERATIONS))


def _md5_hex(password):
    if isinstance(password, str):
        password = password.encode('utf-8')
    return md5(password).hexdigest()


def is_legacy_md5_hash(stored):
    """
    Tell whether a stored password hash is a legacy unsalted MD5 hex digest (as stored by older B3 versions).
    """
    return bool(stored) and bool(_LEGACY_MD5_RE.match(stored))


def layer_legacy_md5_hash(stored):
    """
    Wrap a legacy unsalted MD5 hash in salted PBKDF2 without knowing the password (OWASP "layering"), so no
    plain MD5 digest stays in the database. verify_password() accepts the result; the next successful login
    replaces it with a direct hash_password() hash (see password_needs_rehash()).
    """
    return _pbkdf2_hash(LAYERED_MD5_SCHEME, stored.lower())


def hash_password(password):
    """
    Return a salted hash of the given password, to be stored (e.g. in clients.password):
    'pbkdf2_sha256$<iterations>$<salt>$<hash>' (118 characters). Use verify_password() to check a password
    against it: the salt is random, so hashing the same password twice gives different results.
    (B3 used to store unsalted MD5 hex digests; verify_password() still accepts those.)
    """
    return _pbkdf2_hash(LOGIN_HASH_SCHEME, password)


def verify_password(password, stored):
    """
    Check a password against a stored hash: either a hash_password() result or a legacy unsalted MD5 hex digest.
    :return: True if the password matches
    """
    import hmac
    if not stored or password is None:
        return False
    algorithm = stored.split('$', 1)[0]
    if algorithm in (LOGIN_HASH_SCHEME, LAYERED_MD5_SCHEME):
        try:
            _, iterations, salt, expected = stored.split('$')
            secret = _md5_hex(password) if algorithm == LAYERED_MD5_SCHEME else password
            actual = _pbkdf2(secret, salt, int(iterations))
        except ValueError:
            return False
        return hmac.compare_digest(actual, expected)
    if is_legacy_md5_hash(stored):
        return hmac.compare_digest(_md5_hex(password), stored.lower())
    return False


def password_needs_rehash(stored):
    """
    Tell whether a stored password hash uses an outdated scheme (legacy MD5, layered MD5, or fewer PBKDF2
    iterations than the current setting) and should be replaced with hash_password() the next time the password
    is known.
    """
    if not stored:
        return False
    if not stored.startswith(LOGIN_HASH_SCHEME + '$'):
        return True
    try:
        return int(stored.split('$')[1]) < LOGIN_HASH_ITERATIONS
    except (IndexError, ValueError):
        return True


def hash_file(filepath):
    """
    Calculate the MD5 digest of a given file.
    """
    with open(filepath, 'rb') as afile:
        digest = md5(afile.read()).hexdigest()
    return digest


def corrent_spell(c_word, wordbook):
    """
    Simplified spell checker after Peter Norvig (http://www.norvig.com/spell-correct.html): return the word of the
    wordbook which is one or else two edits away from the given word, or False.
    The work only depends on the size of the wordbook: any player can send an unknown command of any length.
    """
    max_edits = 2

    def words(text):
        return re.findall('[a-z]+', text.lower())

    def train(features):
        model = collections.defaultdict(lambda: 1)
        for f in features:
            model[f] += 1
        return model

    nwords = train(words(wordbook))

    def edits(a, b):
        """
        Return the number of letters to insert, delete, replace or swap with the next one to turn a into b.
        """
        before, previous = None, list(range(len(b) + 1))
        for i in range(1, len(a) + 1):
            current = [i]
            for j in range(1, len(b) + 1):
                cost = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a[i - 1] != b[j - 1]))
                if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                    cost = min(cost, before[j - 2] + 1)
                current.append(cost)
            before, previous = previous, current
        return previous[-1]

    def correct(word):
        candidates = {}
        for known in list(nwords):
            # words whose lengths differ more than that cannot match: do not compare them
            if abs(len(known) - len(word)) <= max_edits:
                candidates.setdefault(edits(word, known), []).append(known)
        for distance in range(max_edits + 1):
            if distance in candidates:
                return max(candidates[distance], key=nwords.get)
        return word

    result = correct(c_word)
    if result == c_word:
        result = False

    return result


def prefixText(prefixes, text):
    """
    Add prefixes to a given text.
    :param prefixes: list[basestring] the list of prefixes to preprend to the text
    :param text: basestring the text to be prefixed
    :return basestring

    >>> prefixText(None, None)
    ''
    >>> prefixText(None, 'f00')
    'f00'
    >>> prefixText([], 'f00')
    'f00'
    >>> prefixText(['p1'], 'f00')
    'p1 f00'
    >>> prefixText(['p1', 'p2'], 'f00')
    'p1 p2 f00'
    >>> prefixText(['p1'], None)
    ''
    >>> prefixText(['p1'], '')
    ''
    """
    buff = ''
    if text:
        if prefixes:
            for prefix in prefixes:
                if prefix:
                    buff += prefix + ' '
        buff += text
    return buff


def right_cut(text, cut):
    """
    Remove 'cut' from 'text' if found as ending suffix
    :param text: The string we want to clean
    :param cut: The suffix of the string
    :return: A string with the given suffix removed
    """
    if text.endswith(cut):
        return text[:-len(cut)]
    return text


def left_cut(text, cut):
    """
    Remove 'cut' from 'text' if found as starting prefix
    :param text: The string we want to clean
    :param cut: The prefix of the string
    :return: A string with the given prefix removed
    """
    if text.startswith(cut):
        return text[len(cut):]
    return text


def copy_file(src, dst):
    """
    Copy the file src to the file or directory dst.
    If dst is a directory, a file with the same basename as src is created (or overwritten) in the directory specified.
    """
    if os.path.isfile(src):
        shutil.copy2(src, dst)


def rm_file(filepath):
    """
    Remove a file from the filesystem.
    :raise: OSError if the file can't be removed.
    """
    if os.path.isfile(filepath):
        os.remove(filepath)


def rm_dir(directory):
    """
    Delete an entire directory tree.
    :raise: OSError if the directory can't be removed.
    """
    if os.path.isdir(directory):
        shutil.rmtree(directory, False)


def mkdir(directory):
    """
    Create a directory (if it doesn't exists).
    """
    if not os.path.isdir(directory):
        os.mkdir(directory)


def split_extension(filename):
    """
    Remove the extension from the given filename and construct a Tuple containing
    the filename (without the extension) and the file extension itself.
    :return: A Tuple with filename and file extension separated
    """
    r = re.compile(r'''^(?P<filename>.+)\.(?P<extension>.*)$''')
    m = r.match(filename)
    if m:
        return m.group('filename'), m.group('extension')
    return filename, None


def unzip(filepath, directory):
    """
    Unzip a file in the specified directory. Will create the directory
    where to store zip content if such directory does not exists.
    :raise: OSError if the directory can't be created.
    """
    if os.path.isfile(filepath):
        if not os.path.isdir(directory):
            mkdir(directory)
        with zipfile.ZipFile(filepath, 'r') as z:
            z.extractall(directory)


def getBytes(size):
    """
    Convert the given size in the correspondent amount of bytes.
    :param size: The size we want to convert in bytes
    :raise TypeError: If an invalid input is given
    :return: The given size converted in bytes
    >>> getBytes(10)
    10
    >>> getBytes('10')
    10
    >>> getBytes('1KB')
    1024
    >>> getBytes('1K')
    1024
    >>> getBytes('1MB')
    1048576
    >>> getBytes('1M')
    1048576
    >>> getBytes('1GB')
    1073741824
    >>> getBytes('1G')
    1073741824
    """
    size = str(size).upper()
    r = re.compile(r'''^(?P<size>\d+)\s*(?P<mult>KB|MB|GB|TB|K|M|G|T?)$''')
    m = r.match(size)
    if not m:
        raise TypeError('invalid input given: %s' % size)

    multipliers = {
        'K': 1024, 'KB': 1024,
        'M': 1048576, 'MB': 1048576,
        'G': 1073741824, 'GB': 1073741824,
        'T': 1099511627776, 'TB': 1099511627776,
    }

    try:
        return int(m.group('size')) * multipliers[m.group('mult')]
    except KeyError:
        return int(m.group('size'))


def topological_sort(source):
    """
    Perform topological sort on elements using generators
    Source: http://stackoverflow.com/questions/11557241/python-sorting-a-dependency-list
    :param source: list of ``(name, set(names of dependancies))`` pairs
    """
    pending = [(name, set(deps)) for name, deps in source] # copy deps so we can modify set in-place
    emitted = []
    while pending:
        next_pending = []
        next_emitted = []
        for entry in pending:
            name, deps = entry
            deps.difference_update(emitted) # remove deps we emitted last pass
            if deps: # still has deps? recheck during next pass
                next_pending.append(entry)
            else: # no more deps? time to emit
                yield name
                emitted.append(name) # <-- not required, but helps preserve original ordering
                next_emitted.append(name) # remember what we emitted for difference_update() in next pass
        if not next_emitted: # all entries have unmet deps, one of two things is wrong...
            raise ProgrammingError("cyclic or missing dependancy detected: %r" % (next_pending,))
        pending = next_pending
        emitted = next_emitted