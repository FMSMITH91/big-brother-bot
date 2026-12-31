# -*- coding: utf-8 -*-
import socket
import threading
import unittest

from unittest.mock import Mock, patch

with patch('b3.getConfPath', return_value='/conf'):  # read at import time: only known once B3 has its config file
    from b3.tools.documentationBuilder import DocBuilder


class FtpServer(threading.Thread):
    """
    The few FTP commands needed to receive one file (passive mode), on a local port.
    """

    def __init__(self):
        threading.Thread.__init__(self, daemon=True)
        self.listener = socket.create_server(('127.0.0.1', 0))
        self.listener.settimeout(10)
        self.port = self.listener.getsockname()[1]
        self.commands = []
        self.received = b''

    def run(self):
        connection, _ = self.listener.accept()
        data_listener = socket.create_server(('127.0.0.1', 0))
        data_listener.settimeout(10)
        with connection, data_listener, connection.makefile('rb') as lines:
            connection.sendall(b'220 ready\r\n')
            for line in lines:
                command = line.decode().strip()
                self.commands.append(command)
                verb = command.split(' ')[0]
                if verb == 'PASV':
                    port = data_listener.getsockname()[1]
                    reply = '227 Entering Passive Mode (127,0,0,1,%s,%s)' % (port >> 8, port & 255)
                elif verb == 'STOR':
                    connection.sendall(b'150 send it\r\n')
                    data, _ = data_listener.accept()
                    with data, data.makefile('rb') as f:
                        self.received = f.read()
                    reply = '226 done'
                else:
                    reply = {'USER': '331 password?', 'PASS': '230 welcome', 'QUIT': '221 bye'}.get(verb, '200 ok')
                connection.sendall(reply.encode() + b'\r\n')
                if verb == 'QUIT':
                    break
        self.listener.close()


class Test_ftp_destination(unittest.TestCase):

    def test_upload(self):
        server = FtpServer()
        server.start()
        builder = DocBuilder.__new__(DocBuilder)
        builder._console = Mock()
        builder._outputUrl = 'ftp://joe:s3cr3t@127.0.0.1:%s/www/doc.html' % server.port
        builder._write('<p>caf\u00e9</p>')
        server.join(10)
        self.assertEqual('<p>caf\u00e9</p>'.encode('utf-8'), server.received)
        for command in ('USER joe', 'PASS s3cr3t', 'CWD /www', 'STOR doc.html'):
            self.assertIn(command, server.commands)


if __name__ == '__main__':
    unittest.main()
