"""
Odoo's connection pool refuses a request the moment its last connection is
taken, and holds one lock across the network trips that reset or open a
connection. A server of one process and many threads then answers 500 when busy,
and serves no faster than one such trip at a time.

Here a request waits for a connection, and the trips happen outside the lock.
"""
import logging
import os
import threading
import time

import psycopg2
from psycopg2.pool import PoolError

_logger = logging.getLogger(__name__)

# Bounded: a request may hold one connection and wait for a second.
WAIT = float(os.environ.get("ODOO_DB_POOL_WAIT", "10"))


def _available(pool):
    return pool.__dict__.setdefault("_available", threading.Condition(pool._lock))


def _drop(pool, cnx):
    pool._connections[:] = [entry for entry in pool._connections if entry[0] is not cnx]
    if not cnx.closed:
        cnx.close()


def _reserve(pool, connection_info):
    """A pooled connection, marked used; True for the right to open one; None
    when there is neither. Called with the lock held."""
    from odoo.sql_db import MAX_IDLE_TIMEOUT

    now = time.time()
    for entry in list(pool._connections):
        cnx, used, last_used = entry
        if not used and not cnx.closed and now - last_used > MAX_IDLE_TIMEOUT:
            cnx.close()
        if cnx.closed:
            _drop(pool, cnx)
        elif getattr(cnx, "leaked", False):
            delattr(cnx, "leaked")
            entry[1] = False
            _logger.info("%r: Free leaked connection to %r", pool, cnx.dsn)

    for entry in pool._connections:
        if not entry[1] and pool._dsn_equals(entry[0].dsn, connection_info):
            entry[1] = True
            return entry[0]

    opening = pool.__dict__.setdefault("_opening", 0)
    if len(pool._connections) + opening >= pool._maxconn:
        idle = next((cnx for cnx, used, _last in pool._connections if not used), None)
        if idle is None:
            return None
        _drop(pool, idle)
    pool._opening = opening + 1
    return True


def borrow(pool, connection_info):
    from odoo.sql_db import PsycoConnection

    available = _available(pool)
    deadline = time.monotonic() + WAIT
    while True:
        with available:
            reserved = _reserve(pool, connection_info)
            while reserved is None:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise PoolError("The Connection Pool Is Full")
                available.wait(min(left, 1))
                reserved = _reserve(pool, connection_info)

        if reserved is not True:
            try:
                reserved.reset()
                return reserved
            except (psycopg2.OperationalError, psycopg2.InterfaceError):
                with available:
                    _drop(pool, reserved)
                    available.notify()
                continue

        cnx = None
        try:
            cnx = psycopg2.connect(connection_factory=PsycoConnection, **connection_info)
        except psycopg2.Error:
            _logger.info("Connection to the database failed")
            raise
        finally:
            with available:
                pool._opening -= 1
                if cnx is None:
                    available.notify()
                else:
                    pool._connections.append([cnx, True, 0])
        return cnx


def patch_connection_pool():
    from odoo.sql_db import ConnectionPool

    give_back = ConnectionPool.give_back

    def give_back_and_tell(self, connection, keep_in_pool=True):
        give_back(self, connection, keep_in_pool=keep_in_pool)
        available = _available(self)
        with available:
            available.notify()

    ConnectionPool.borrow = borrow
    ConnectionPool.give_back = give_back_and_tell
    _logger.info("db_init_guard: requests wait up to %gs for a database connection", WAIT)
