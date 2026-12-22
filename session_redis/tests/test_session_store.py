from odoo.http import Session
from odoo.tests.common import BaseCase, tagged

from ..session_store import RedisSessionStore, _redis


@tagged('post_install', '-at_install')
class TestRedisSessionStore(BaseCase):
    """Exercise the session store against the real Redis."""

    def setUp(self):
        super().setUp()
        if _redis("PING") != "PONG":
            self.skipTest("no Redis reachable")
        self.store = RedisSessionStore(Session)
        self.sessions = []

    def tearDown(self):
        for session in self.sessions:
            self.store.delete(session)
        super().tearDown()

    def _session(self):
        session = self.store.new()
        session['uid'] = 2
        self.store.save(session)
        self.sessions.append(session)
        return session
