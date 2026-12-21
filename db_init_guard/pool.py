"""
Odoo's connection pool refuses a request the moment its last connection is
taken, and holds one lock across the network trips that reset or open a
connection. A server of one process and many threads then answers 500 when busy,
and serves no faster than one such trip at a time.

Here a request waits for a connection, and the trips happen outside the lock.
"""
import hashlib
import inspect
import logging
import os
import threading
import time

import psycopg2
from psycopg2.pool import PoolError

_logger = logging.getLogger(__name__)

# Bounded: a request may hold one connection and wait for a second.
WAIT = float(os.environ.get("ODOO_DB_POOL_WAIT", "10"))
SLOW = 1.0

# The Odoo code these replace. Anything else is left as Odoo wrote it.
KNOWN = frozenset({"15bc91ecdb928872"})


def _available(pool):
    return pool.__dict__.setdefault("_available", threading.Condition(pool._lock))


def _drop(pool, cnx):
    pool._connections[:] = [entry for entry in pool._connections if entry is not cnx]
    if not cnx.closed:
        cnx.close()


def _reserve(pool, connection_info):
    """A pooled connection, marked used; True for the right to open one; None
    when there is neither. Called with the lock held."""
    from odoo.sql_db import MAX_IDLE_TIMEOUT

    now = time.time()
    for cnx in list(pool._connections):
        if not cnx._pool_in_use and not cnx.closed and now - cnx._pool_last_used > MAX_IDLE_TIMEOUT:
            cnx.close()
        if cnx.closed:
            _drop(pool, cnx)
        elif getattr(cnx, "leaked", False):
            delattr(cnx, "leaked")
            cnx._pool_in_use = False
            _logger.info("%r: Free leaked connection to %r", pool, cnx.dsn)

    for cnx in pool._connections:
        if not cnx._pool_in_use and pool._dsn_equals(cnx.dsn, connection_info):
            cnx._pool_in_use = True
            return cnx

    opening = pool.__dict__.setdefault("_opening", 0)
    if len(pool._connections) + opening >= pool._maxconn:
        idle = next((cnx for cnx in pool._connections if not cnx._pool_in_use), None)
        if idle is None:
            return None
        _drop(pool, idle)
    pool._opening = opening + 1
    return True


def borrow(pool, connection_info):
    from odoo.sql_db import PsycoConnection

    available = _available(pool)
    started = time.monotonic()
    deadline = started + WAIT
    while True:
        with available:
            reserved = _reserve(pool, connection_info)
            while reserved is None:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise PoolError("The Connection Pool Is Full")
                available.wait(min(left, 1))
                reserved = _reserve(pool, connection_info)
        waited = time.monotonic() - started
        if waited > SLOW:
            _logger.warning("Waited %.1fs for a database connection: all %d are in use",
                            waited, pool._maxconn)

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
                    if cnx is not None:
                        cnx._pool_in_use = True
                        cnx._pool_last_used = 0
                        pool._connections.append(cnx)
        return cnx


def odoo_pool_hash():
    from odoo.sql_db import ConnectionPool

    source = "".join(inspect.getsource(inspect.unwrap(method)) for method in (
        ConnectionPool.__init__, ConnectionPool.borrow, ConnectionPool.give_back))
    return hashlib.sha256(source.encode()).hexdigest()[:16]


def patch_connection_pool():
    from odoo.sql_db import ConnectionPool

    if os.environ.get("ODOO_DB_POOL_PATCH", "1") == "0":
        _logger.info("db_init_guard: Odoo's own connection pool, as ODOO_DB_POOL_PATCH asks")
        return
    found = odoo_pool_hash()
    if found not in KNOWN:
        _logger.warning("db_init_guard: Odoo's connection pool changed (%s): keeping Odoo's own. "
                        "A busy server will refuse requests until pool.py is reviewed.", found)
        return

    give_back = ConnectionPool.give_back

    def give_back_and_tell(self, connection, keep_in_pool=True):
        give_back(self, connection, keep_in_pool=keep_in_pool)
        available = _available(self)
        with available:
            available.notify()

    ConnectionPool.borrow = borrow
    ConnectionPool.give_back = give_back_and_tell
    _logger.info("db_init_guard: requests wait up to %gs for a database connection", WAIT)
