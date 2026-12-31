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

import b3
import os
import unittest

from b3.clients import Client
from b3.functions import splitDSN
from b3.storage.common import DatabaseStorage
from b3.storage.mysql import MysqlStorage
from unittest.mock import Mock
from unittest.mock import patch
from unittest.mock import sentinel
from mockito import when
from mockito import any as ANY

# checks whether we can perform tests on SQL script file parsing
B3_SQL_FILE_AVAILABLE = os.path.exists(b3.getAbsolutePath("@b3/sql/mysql/b3.sql"))
B3_DB_SQL_FILE_AVAILABLE = os.path.exists(b3.getAbsolutePath("@b3/sql/mysql/b3-db.sql"))
B3_DEFAULT_TABLES = ['aliases' ,'clients', 'data', 'groups', 'ipaliases', 'penalties']

class Test_DatabaseStorage(unittest.TestCase):

    def test_construct(self):
        self.assertRaises(AttributeError, MysqlStorage, 'foo://bar', splitDSN('foo://bar'), Mock())

    def test_getClient_connectionfailed(self):
        mock_storage = Mock(spec=MysqlStorage)
        mock_storage.getClient = MysqlStorage.getClient
        mock_storage.db = None
        mock_storage.query = Mock(side_effect=Exception('lost connection with the storage layer during query'))
        mock_storage.console = Mock()
        mock_storage.console.config = Mock()
        mock_storage.console.config.get = Mock(return_value="123,myname,100")
        
        mock_storage.console.config.has_option = Mock(return_value=True)
        c1 = Client()
        c2 = mock_storage.getClient(mock_storage, c1)
        self.assertIs(c2, c1)
        self.assertEqual(123, c1.id)
        self.assertEqual("myname", c1.name)
        self.assertEqual(100, c1._tempLevel)
        
        # not a KeyError: callers take it for an unknown player and create a new client
        mock_storage.console.config.has_option = Mock(return_value=False)
        with self.assertRaises(Exception) as cm:
            mock_storage.getClient(mock_storage, Client())
        self.assertNotIsInstance(cm.exception, KeyError)

    def test_getConnection_mysql(self):
        # mock the pymysql module so we can test in an environement which does not have this module installed
        dsn = "mysql://someuser:somepasswd@somehost:someport/somedbname"
        mock_pymysql = Mock()
        mock_pymysql.connect = Mock(return_value=sentinel)
        with patch.dict('sys.modules', {'pymysql': mock_pymysql}):

            # verify that a correct dsn does work as expected
            mock_pymysql.connect.reset_mock()
            storage = MysqlStorage(dsn, splitDSN(dsn), Mock())
            when(storage).getTables().thenReturn(B3_DEFAULT_TABLES)
            storage.connect()
            assert mock_pymysql.connect.called, "expecting pymysql.connect to be called"
            self.assertEqual(sentinel, storage.db)

            # verify that B3 creates necessary tables when they are missing
            mock_pymysql.connect.reset_mock()
            storage = MysqlStorage(dsn, splitDSN(dsn), Mock())
            when(storage).getTables().thenReturn([])
            storage.queryFromFile = Mock()
            storage.connect()
            assert storage.queryFromFile.called, "expecting MysqlStorage.queryFromFile to be called"
            self.assertEqual(sentinel, storage.db)

            # verify that whenever B3 is not able to create necessary tables, it stops
            mock_pymysql.connect.reset_mock()
            console_mock = Mock()
            console_mock.critical = Mock()
            storage = MysqlStorage(dsn, splitDSN(dsn), console_mock)
            storage.shutdown = Mock()
            when(storage).getTables().thenReturn([])
            when(storage).queryFromFile(ANY()).thenRaise(Exception())
            storage.connect()
            assert storage.shutdown.called, "expecting MysqlStorage.shutdown to be called"
            assert console_mock.critical.called, "expecting console_mock.critical to be called"
            self.assertIn("Missing MySQL database tables", console_mock.critical.call_args[0][0])

    def test_mysql_lost_connection(self):
        # GIVEN a fake pymysql: like the real one, a connection whose server went away looks open until a query fails
        class FakeCursor(object):
            description = [('id',)]
            lastrowid = 0

            def __init__(self, connection):
                self.connection = connection
                self.rows = []
                self.rowcount = 0

            def execute(self, query, bindata=None):
                if self.connection.gone:
                    self.connection.open = False
                    raise Exception(2013, 'Lost connection to MySQL server during query')
                executed.append(query)
                self.rows = [(7,)] if query == 'SELECT id FROM clients' else []
                self.rowcount = len(self.rows)

            def fetchone(self):
                return self.rows.pop(0) if self.rows else None

            def close(self):
                pass

        class FakeConnection(object):
            open = True

            def __init__(self, **kwargs):
                self.gone = always_gone[0]
                connections.append(self)

            def cursor(self):
                return FakeCursor(self)

            def close(self):
                self.open = False

        always_gone, connections, executed = [False], [], []
        dsn = "mysql://someuser:somepasswd@somehost/somedbname"
        with patch.dict('sys.modules', {'pymysql': Mock(connect=FakeConnection)}):
            storage = MysqlStorage(dsn, splitDSN(dsn), Mock())
            when(storage).getTables().thenReturn(B3_DEFAULT_TABLES)
            storage.connect()
            # WHEN the server closes the connection THEN a read is executed again on a new one
            connections[-1].gone = True
            self.assertEqual(7, storage.query('SELECT id FROM clients').getValue('id'))
            self.assertEqual(2, len(connections))
            # a write is not, but the next query works
            connections[-1].gone = True
            self.assertRaises(Exception, storage.query, 'DELETE FROM clients')
            self.assertEqual(2, len(connections))
            self.assertNotIn('DELETE FROM clients', executed)
            self.assertEqual(7, storage.query('SELECT id FROM clients').getValue('id'))
            self.assertEqual(3, len(connections))
            # a server which never answers is tried once more, not forever
            connections[-1].gone = always_gone[0] = True
            self.assertRaises(Exception, storage.query, 'SELECT id FROM clients')
            self.assertEqual(4, len(connections))

    @unittest.skipUnless(B3_SQL_FILE_AVAILABLE, "B3 SQL script not found @ %s" % b3.getAbsolutePath("@b3/sql/b3.sql"))
    def test_b3_sql_file_parsing(self):
        with open(b3.getAbsolutePath("@b3/sql/mysql/b3.sql"), 'r') as sql_file:
            statements = DatabaseStorage.getQueriesFromFile(sql_file)
            self.assertEqual(14, len(statements))

    @unittest.skipUnless(B3_DB_SQL_FILE_AVAILABLE, "B3 DB SQL script not found @ %s" % b3.getAbsolutePath("@b3/sql/b3-db.sql"))
    def test_b3_db_sql_file_parsing(self):
        with open(b3.getAbsolutePath("@b3/sql/mysql/b3-db.sql"), 'r') as sql_file:
            statements = DatabaseStorage.getQueriesFromFile(sql_file)
            self.assertEqual(2, len(statements))

    def test_no_empty_statement_after_the_last_semicolon(self):
        # live CoD1 test (2026-11-15): the chatlogger SQL file ends with ";\n\n", which gave an empty statement
        # that MySQL rejects ("Query was empty"), so the plugin did not start on a new database
        import io
        sql_file = io.StringIO("CREATE TABLE a (id INT);\n\nCREATE TABLE b (id INT);\n\n  \n")
        self.assertEqual(['CREATE TABLE a (id INT)', 'CREATE TABLE b (id INT)'],
                         DatabaseStorage.getQueriesFromFile(sql_file))

    def test_plugin_sql_files_have_no_empty_statement(self):
        import glob
        for path in glob.glob(b3.getAbsolutePath('@b3/plugins/*/sql/*/*.sql')):
            with open(path, 'r') as sql_file:
                statements = DatabaseStorage.getQueriesFromFile(sql_file)
            self.assertNotIn('', statements, path)
