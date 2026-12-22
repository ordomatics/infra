"""
Monkey-patch the bus ImDispatch.loop() to enable TCP keepalives on the
LISTEN connection. This ensures Neon/serverless PG idle disconnects are
detected by the kernel within ~30s, triggering a reconnect in run().
"""
import logging
import os
import selectors
import json
from contextlib import closing

import psycopg2

import odoo

_logger = logging.getLogger(__name__)

# Configurable via env vars (seconds)
KEEPALIVE_IDLE = int(os.environ.get("BUS_KEEPALIVE_IDLE", "30"))
KEEPALIVE_INTERVAL = int(os.environ.get("BUS_KEEPALIVE_INTERVAL", "10"))
KEEPALIVE_COUNT = int(os.environ.get("BUS_KEEPALIVE_COUNT", "3"))


def _set_tcp_keepalive(conn):
    """Enable TCP keepalives on a psycopg2 connection's underlying socket."""
    import socket
    import sys

    if not hasattr(socket, "TCP_KEEPIDLE"):
        # macOS uses TCP_KEEPALIVE instead; skip on non-Linux
        _logger.warning("bus_keepalive: TCP_KEEPIDLE not available on %s, skipping", sys.platform)
        return

    sock = conn.fileno()
    if sock < 0:
        return
    raw_sock = socket.fromfd(sock, socket.AF_INET, socket.SOCK_STREAM)
    try:
        raw_sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        raw_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, KEEPALIVE_IDLE)
        raw_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, KEEPALIVE_INTERVAL)
        raw_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, KEEPALIVE_COUNT)
    finally:
        # fromfd() duplicates the fd; close the duplicate without affecting the original
        raw_sock.close()
    _logger.info(
        "Bus LISTEN connection: TCP keepalive enabled "
        "(idle=%ds, interval=%ds, count=%d)",
        KEEPALIVE_IDLE, KEEPALIVE_INTERVAL, KEEPALIVE_COUNT,
    )


def listen_connection():
    """The LISTEN's own connection. ODOO_BUS_DB_HOST is a direct endpoint: a
    pooler drops LISTEN, and everything else is better off on the pooler."""
    _db, info = odoo.sql_db.connection_info_for('postgres')
    host = os.environ.get("ODOO_BUS_DB_HOST")
    if host and 'dsn' not in info:
        info = dict(info, host=host)
        _logger.info("bus_keepalive: listening on the direct database host")
    conn = psycopg2.connect(**info)
    conn.set_session(autocommit=True)
    return conn


def patch_bus_keepalive():
    """Called via post_load hook at server startup."""
    from collections import defaultdict
    from odoo.addons.bus.bus_dispatcher import BusDispatcher, POLL_TIMEOUT, stop_event
    from odoo.addons.bus.models.bus import config
    from odoo.addons.bus.bus_dispatcher import tuplify
    from odoo.addons.bus.tools import orjson

    def listener_loop_with_keepalive(self):
        db_system = config["db_system"]
        _logger.info("Bus listener on %s (with TCP keepalive)", db_system)
        with odoo.sql_db.db_connect(db_system).cursor() as cr, selectors.DefaultSelector() as sel:
            cr.execute("listen imbus")
            cr.commit()
            conn = cr._cnx
            _set_tcp_keepalive(conn)
            sel.register(conn, selectors.EVENT_READ)
            while not stop_event.is_set():
                if not sel.select(POLL_TIMEOUT):
                    continue
                conn.poll()
                by_db = defaultdict(list)
                while conn.notifies:
                    try:
                        for channel in orjson.loads(conn.notifies.pop().payload):
                            channel = tuplify(channel)
                            hash(channel)
                            by_db[channel[0]].append(channel)
                    except (ValueError, LookupError, TypeError):
                        _logger.warning("Bus listener ignored malformed imbus payload")
                for dbname, channels in by_db.items():
                    with self._lock_for_db(dbname):
                        for channel in channels:
                            topic = self._topic_by_channel.get(channel)
                            if topic is None:
                                continue
                            if topic._state.name == "IDLE":
                                self._queue_topic(topic)
                            elif topic._state.name == "IN_FLIGHT":
                                topic._state = type(topic._state).DIRTY

    BusDispatcher._listener_loop = listener_loop_with_keepalive
    _logger.info("bus_keepalive: patched BusDispatcher._listener_loop with TCP keepalives")
