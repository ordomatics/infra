# -*- coding: utf-8 -*-
"""
Redis-backed Odoo session store.

Patches ``odoo.http.Root.session_store`` at startup so every pod in a
multi-pod k8s deployment reads/writes sessions from the same Redis instance
instead of pod-local files.

Uses only Python stdlib (socket) — no redis-py required.
"""

import json
import logging
import os
import socket as _socket
import time

_logger = logging.getLogger(__name__)

_REDIS_HOST = os.environ.get("SESSION_REDIS_HOST", "redis")
_REDIS_PORT = int(os.environ.get("SESSION_REDIS_PORT", "6379"))
_SESSION_TTL = int(os.environ.get("SESSION_REDIS_TTL", str(7 * 24 * 3600)))
_KEY_PREFIX = "odoo_sess:"


# ---------------------------------------------------------------------------
# Minimal RESP protocol client
# ---------------------------------------------------------------------------

def _resp_encode(*args):
    parts = [a.encode() if isinstance(a, str) else a for a in args]
    buf = f"*{len(parts)}\r\n".encode()
    for p in parts:
        buf += f"${len(p)}\r\n".encode() + p + b"\r\n"
    return buf


def _read_reply(f):
    line = f.readline()
    if not line.endswith(b"\r\n"):
        raise ConnectionError("truncated Redis reply")
    kind, rest = line[:1], line[1:-2]
    if kind == b"+":
        return rest.decode()
    if kind == b"-":
        raise RuntimeError(f"Redis error: {rest.decode()}")
    if kind == b":":
        return int(rest)
    if kind == b"$":
        size = int(rest)
        return None if size == -1 else f.read(size + 2)[:-2]
    if kind == b"*":
        size = int(rest)
        return None if size == -1 else [_read_reply(f) for _ in range(size)]
    raise RuntimeError(f"Unknown Redis reply type {kind!r}")


def _command(*args):
    """Execute one Redis command via a fresh socket. Raises on failure."""
    conn = _socket.create_connection((_REDIS_HOST, _REDIS_PORT), timeout=3)
    try:
        conn.sendall(_resp_encode(*args))
        with conn.makefile("rb") as f:
            return _read_reply(f)
    finally:
        conn.close()


def _redis(*args):
    """Like _command, but a failure is logged and reads as None."""
    try:
        return _command(*args)
    except Exception as exc:
        _logger.warning("session_redis: Redis %s failed: %s", args[0], exc)
        return None


def _scan(pattern):
    """Every key matching pattern. Raises on failure: a partial listing must
    never pass for a complete one."""
    keys, cursor = [], b"0"
    while True:
        cursor, batch = _command("SCAN", cursor, "MATCH", pattern, "COUNT", "1000")
        keys.extend(batch)
        if cursor == b"0":
            return keys


# ---------------------------------------------------------------------------
# RedisSessionStore
# ---------------------------------------------------------------------------

class RedisSessionStore:
    """
    Drop-in replacement for ``odoo.http.FilesystemSessionStore`` backed by Redis.

    Implements the interface Odoo expects:
        get(sid, *, keep_sid=False), save(session), delete(session), new(),
        rotate(session, env, *, soft=False), generate_key(), is_valid_session_id(sid), vacuum(),
        get_missing_session_identifiers(ids), delete_from_identifiers(ids)
    """

    def __init__(self, session_class, renew_missing=True):
        self.session_class = session_class
        self.renew_missing = renew_missing
        # Delegate key generation and validation to Odoo 20 SessionStore
        # so we stay consistent with Odoo's key format.
        from odoo.http.session import SessionStore as _FS
        self._fs = _FS.__new__(_FS)

    # -- key helpers ---------------------------------------------------------

    def generate_key(self):
        return self._fs.generate_key()

    def is_valid_session_id(self, sid: str) -> bool:
        return self._fs.is_valid_session_id(sid)

    # -- CRUD ----------------------------------------------------------------

    def new(self):
        return self.session_class({}, self.generate_key(), True)

    def get(self, sid, *, keep_sid: bool = False):
        if not self.is_valid_session_id(sid):
            return self.new()
        raw = _redis("GET", _KEY_PREFIX + sid)
        if raw:
            try:
                return self.session_class(json.loads(raw), sid, False)
            except Exception as exc:
                _logger.warning("session_redis: decode error for %s: %s", sid, exc)
        # Session not found or corrupt — return a blank session with the same SID
        return self.session_class({}, sid, False) if keep_sid else self.new()

    def save(self, session):
        _redis("SET", _KEY_PREFIX + session.sid,
               json.dumps(dict(session)), "EX", str(_SESSION_TTL))

    def delete(self, session):
        _redis("DEL", _KEY_PREFIX + session.sid)

    def delete_old_sessions(self, session):
        """Finish Odoo's delayed cleanup after a soft session rotation."""
        if 'gc_previous_sessions' not in session:
            return
        from odoo.http.session import SESSION_DELETION_TIMER
        if session['create_time'] + SESSION_DELETION_TIMER < time.time():
            self.delete_from_identifiers([session.sid[:42]])
            del session['gc_previous_sessions']
            self.save(session)

    def rotate(self, session, env, *, soft: bool = False):
        """Called on login: assign new SID and recompute session token."""
        if soft:
            recent_session = self.get(session.sid)
            if 'next_sid' in recent_session:
                session.sid = recent_session['next_sid']
                return
            next_sid = session.sid[:42] + self.generate_key()[42:]
            session['next_sid'] = next_sid
            from odoo.http.session import SESSION_DELETION_TIMER
            session['deletion_time'] = time.time() + SESSION_DELETION_TIMER
            self.save(session)
            session['gc_previous_sessions'] = True
            session.sid = next_sid
            del session['deletion_time']
            del session['next_sid']
        else:
            self.delete(session)
            session.sid = self.generate_key()
        if session.uid and env:
            from odoo.service import security
            session.session_token = security.compute_session_token(session, env)
        session.should_rotate = False
        session['create_time'] = time.time()
        self.save(session)

    def refresh(self, sessions):
        """Reload sessions from Redis, follow rotations, and discard expired ones."""
        now = time.time()
        refreshed_by_sid = {}
        for session in sessions:
            sid = session.sid
            if sid in refreshed_by_sid:
                continue
            session = self.get(sid, keep_sid=True)
            while next_sid := session.get('next_sid'):
                session = self.get(next_sid, keep_sid=True)
            if session.is_new:
                continue
            self.delete_old_sessions(session)
            if session.get('deletion_time', float('inf')) > now:
                refreshed_by_sid[sid] = session
        return refreshed_by_sid

    def vacuum(self, max_lifetime=None):
        pass  # Redis TTL handles expiry — nothing to sweep

    # -- device log (res.device) --------------------------------------------
    # An identifier is the first 42 chars of a sid, as res.device.log stores it.

    def get_missing_session_identifiers(self, identifiers):
        """The identifiers with no live session. Nothing when Redis cannot be
        read: the caller revokes whatever this returns."""
        try:
            keys = _scan(_KEY_PREFIX + "*")
        except Exception as exc:
            _logger.warning("session_redis: cannot list sessions: %s", exc)
            return set()
        present = {k.decode()[len(_KEY_PREFIX):][:42] for k in keys}
        return set(identifiers) - present

    def delete_from_identifiers(self, identifiers):
        """Logs out a device: drops every session its identifier prefixes."""
        from odoo.http.session import _session_identifier_re
        for identifier in identifiers:
            # Also keeps glob characters out of the SCAN pattern.
            if not _session_identifier_re.match(identifier):
                continue
            keys = _scan(_KEY_PREFIX + identifier + "*")
            if keys:
                _command("DEL", *keys)


# ---------------------------------------------------------------------------
# post_load entry point
# ---------------------------------------------------------------------------

_store: RedisSessionStore | None = None


def patch_session_store():
    """
    Called via ``post_load`` in __manifest__.py.
    Replaces ``Application.session_store`` with a Redis-backed store.

    We must patch both the class descriptor AND clear any existing instance
    attribute, because Odoo's ``lazy_property`` caches the result on the
    instance on first access — if the original ``FilesystemSessionStore``
    was already cached, a class-level patch alone would be shadowed.
    """
    from odoo.http.session import Session
    from odoo.http.router import Application, root
    from functools import cached_property

    @cached_property
    def _get_store(self):
        store = RedisSessionStore(Session, renew_missing=True)
        _logger.info(
            "session_redis: session store → Redis (%s:%s, TTL %ds)",
            _REDIS_HOST, _REDIS_PORT, _SESSION_TTL,
        )
        return store

    _get_store.__set_name__(Application, "session_store")
    Application.session_store = _get_store
    # Clear any already-cached instance attribute so the new descriptor fires
    if root is not None:
        root.__dict__.pop("session_store", None)
    _logger.info("session_redis: Application.session_store patched")
