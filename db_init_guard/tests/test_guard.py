import uuid
from contextlib import closing
from unittest.mock import patch

import odoo
from odoo.http import router
from odoo.modules import db as modules_db
from odoo.tests.common import BaseCase, tagged

from .. import guard


@tagged('post_install', '-at_install')
class TestDbInitGuard(BaseCase):
    """Against a real throwaway database, since the marker lives in Postgres."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The test server does not load server-wide post_load hooks for
        # modules missing from its config.
        if modules_db.list_dbs.__name__ != 'guarded_list_dbs':
            guard.patch_database_listing()
        cls.name = 'guardtest_%s' % uuid.uuid4().hex[:8]
        cls._sql('CREATE DATABASE "%s"' % cls.name)

    @classmethod
    def tearDownClass(cls):
        # The guard's own check leaves pooled connections to it open.
        odoo.sql_db.close_db(cls.name)
        cls._sql('DROP DATABASE IF EXISTS "%s"' % cls.name)
        super().tearDownClass()

    @classmethod
    def _sql(cls, query):
        with closing(odoo.sql_db.db_connect('postgres').cursor()) as cr:
            cr._cnx.autocommit = True
            cr.execute(query)

    def setUp(self):
        super().setUp()
        # What a wildcard deployment routes by: the host's first label.
        self.startPatcher(patch.dict(odoo.tools.config.options, {'dbfilter': '^%d$'}))
        self._mark('NULL')
        guard._listed.clear()
        with closing(odoo.sql_db.db_connect(self.name).cursor()) as cr:
            cr._cnx.autocommit = True
            cr.execute('DROP TABLE IF EXISTS ir_module_module')
        guard._initialised.pop(self.name, None)

    def _host(self):
        # First label = database, which is what a %d dbfilter matches.
        return '%s.example.com' % self.name

    def _mark(self, value):
        self._sql('COMMENT ON DATABASE "%s" IS %s' % (self.name, value))
        guard._cache['at'] = float('-inf')

    def _initialise(self):
        # is_initialized looks for exactly this table.
        with closing(odoo.sql_db.db_connect(self.name).cursor()) as cr:
            cr._cnx.autocommit = True
            cr.execute('CREATE TABLE IF NOT EXISTS ir_module_module (id int)')
        guard._initialised.pop(self.name, None)

    def test_an_empty_database_is_hidden_until_it_has_a_schema(self):
        self.assertNotIn(self.name, modules_db.list_dbs(force=True))

        self._initialise()

        self.assertIn(self.name, modules_db.list_dbs(force=True))

    def test_a_marked_database_is_neither_listed_nor_routed(self):
        self._mark("'%s'" % guard.MARKER)

        self.assertNotIn(self.name, modules_db.list_dbs(force=True))
        self.assertEqual(router.db_filter([self.name], host=self._host()), [])

    def test_clearing_the_mark_brings_it_back(self):
        self._initialise()
        self._mark("'%s'" % guard.MARKER)
        self._mark('NULL')

        self.assertIn(self.name, modules_db.list_dbs(force=True))
        self.assertEqual(router.db_filter([self.name], host=self._host()), [self.name])

    def test_a_database_being_upgraded_is_hidden_too(self):
        self._initialise()
        self._mark("'odoo:upgrading'")

        self.assertNotIn(self.name, modules_db.list_dbs(force=True))

    def test_a_sync_mark_does_not_hide_it(self):
        # Out of sync or failed stays served: its errors are the owner's call.
        self._initialise()
        for mark in ("'odoo:synced:prod-abc'", "'odoo:upgrade-failed:prod-abc'"):
            self._mark(mark)
            self.assertIn(self.name, modules_db.list_dbs(force=True))

    def test_another_comment_does_not_hide_it(self):
        self._initialise()
        self._mark("'our demo'")

        self.assertIn(self.name, modules_db.list_dbs(force=True))

    def test_the_list_is_read_once_for_many_requests(self):
        reads = []

        def read(*, force=False):
            reads.append(1)
            return ['a', 'b']

        for _request in range(5):
            self.assertEqual(guard.listed_dbs(read), ['a', 'b'])
        self.assertEqual(len(reads), 1)

    def test_a_failed_read_is_not_remembered(self):
        self.assertEqual(guard.listed_dbs(lambda *, force=False: []), [])
        self.assertEqual(guard.listed_dbs(lambda *, force=False: ['a']), ['a'])

    def test_a_failing_read_is_tried_again(self):
        def fail(*, force=False):
            raise ValueError('down')

        with self.assertRaises(ValueError):
            guard.listed_dbs(fail)
        self.assertEqual(guard.listed_dbs(lambda *, force=False: ['a']), ['a'])
