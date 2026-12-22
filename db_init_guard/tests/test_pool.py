import threading
import time
from unittest.mock import patch

import odoo
from odoo.sql_db import ConnectionPool
from odoo.tests.common import BaseCase, tagged
from psycopg2.pool import PoolError

from .. import pool as guard_pool


@tagged('post_install', '-at_install')
class TestConnectionPool(BaseCase):
    """Against real connections: what is patched is how they are handed out."""

    def setUp(self):
        super().setUp()
        self.odoo = ConnectionPool.borrow, ConnectionPool.give_back
        self.addCleanup(setattr, ConnectionPool, 'borrow', self.odoo[0])
        self.addCleanup(setattr, ConnectionPool, 'give_back', self.odoo[1])
        # Server-wide, it is patched already; the test server may not be.
        if ConnectionPool.borrow is not guard_pool.borrow:
            guard_pool.patch_connection_pool()
        self.assertIs(ConnectionPool.borrow, guard_pool.borrow, "Odoo's pool changed: review pool.py")
        _name, self.info = odoo.sql_db.connection_info_for('postgres')
        self.pool = ConnectionPool(2)
        self.addCleanup(self.pool.close_all)

    def test_a_request_waits_for_a_connection_rather_than_failing(self):
        first, _second = self.pool.borrow(self.info), self.pool.borrow(self.info)
        timer = threading.Timer(0.3, self.pool.give_back, (first,))
        timer.start()
        self.addCleanup(timer.join)

        self.assertIs(self.pool.borrow(self.info), first)

    def test_a_borrowed_connection_can_return_itself_to_the_pool(self):
        cnx = self.pool.borrow(self.info)

        cnx.give_back()

        self.assertIn(cnx, self.pool._free_connections)
        self.assertNotIn(cnx, self.pool._used_connections)

    def test_it_waits_only_so_long(self):
        self.pool.borrow(self.info)
        self.pool.borrow(self.info)
        started = time.monotonic()

        with patch.object(guard_pool, 'WAIT', 0.3), self.assertRaises(PoolError):
            self.pool.borrow(self.info)
        self.assertLess(time.monotonic() - started, 2)

    def test_resetting_one_connection_holds_nobody_else_up(self):
        self.pool.give_back(self.pool.borrow(self.info))
        resetting, proceed = threading.Event(), threading.Event()

        def slow_reset(_cnx):
            resetting.set()
            proceed.wait(5)

        with patch.object(odoo.sql_db.PsycoConnection, 'reset', slow_reset, create=True):
            thread = threading.Thread(target=self.pool.borrow, args=(self.info,))
            thread.start()
            self.assertTrue(resetting.wait(5))
            started = time.monotonic()
            self.pool.borrow(self.info)
            self.assertLess(time.monotonic() - started, 2)
            proceed.set()
            thread.join()

    def test_a_dead_connection_is_replaced(self):
        dead = self.pool.borrow(self.info)
        with dead.cursor() as cr:
            cr.execute('SELECT pg_backend_pid()')
            pid = cr.fetchone()[0]
        self.pool.give_back(dead)
        killer = self.pool.borrow(dict(self.info, application_name='killer'))
        with killer.cursor() as cr:
            cr.execute('SELECT pg_terminate_backend(%s)', (pid,))

        replaced = self.pool.borrow(self.info)

        self.assertIsNot(replaced, dead)
        with replaced.cursor() as cr:
            cr.execute('SELECT 1')

    def test_a_failed_connection_gives_its_place_back(self):
        for _attempt in range(3):
            with self.assertRaises(Exception):
                self.pool.borrow(dict(self.info, database='no_such_database', dbname='no_such_database'))

        self.assertTrue(self.pool.borrow(self.info) and self.pool.borrow(self.info))

    def test_never_more_than_its_maximum(self):
        peak, held, lock = [0], [0], threading.Lock()

        def use():
            for _turn in range(20):
                cnx = self.pool.borrow(self.info)
                with lock:
                    held[0] += 1
                    peak[0] = max(peak[0], held[0])
                time.sleep(0.001)
                with lock:
                    held[0] -= 1
                self.pool.give_back(cnx)

        threads = [threading.Thread(target=use) for _thread in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(peak[0], 2)
        self.assertLessEqual(len(self.pool._free_connections) + len(self.pool._used_connections), 2)

    def test_a_pool_we_do_not_know_is_left_as_odoo_wrote_it(self):
        ConnectionPool.borrow = own = lambda self, info: None

        with patch.object(guard_pool, 'odoo_pool_hash', return_value='other'), \
                self.assertLogs(guard_pool._logger, 'WARNING'):
            guard_pool.patch_connection_pool()

        self.assertIs(ConnectionPool.borrow, own)

    def test_it_can_be_turned_off(self):
        ConnectionPool.borrow = own = lambda self, info: None

        with patch.dict('os.environ', ODOO_DB_POOL_PATCH='0'):
            guard_pool.patch_connection_pool()

        self.assertIs(ConnectionPool.borrow, own)

    def test_a_long_wait_is_logged(self):
        first, _second = self.pool.borrow(self.info), self.pool.borrow(self.info)
        timer = threading.Timer(0.3, self.pool.give_back, (first,))
        timer.start()
        self.addCleanup(timer.join)

        with patch.object(guard_pool, 'SLOW', 0.1), self.assertLogs(guard_pool._logger, 'WARNING'):
            self.pool.borrow(self.info)
