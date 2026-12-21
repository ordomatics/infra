import json
import os
from unittest.mock import patch

import odoo
from odoo.http import router
from odoo.tests.common import BaseCase, tagged

from .. import aliases


@tagged('post_install', '-at_install')
class TestHostAliases(BaseCase):

    def setUp(self):
        super().setUp()
        # What an unpinned deployment routes by: the host's first label.
        self.startPatcher(patch.dict(odoo.tools.config.options, {'dbfilter': '^%d$'}))
        self.startPatcher(patch.object(router, 'db_filter', router.db_filter))

    def _alias(self, mapping):
        with patch.dict(os.environ, {'ODOO_HOST_ALIASES': json.dumps(mapping)}):
            aliases.patch_db_filter()

    def test_an_alias_routes_to_its_primary_hosts_database(self):
        self._alias({'odoo.acme.pro': 'acme.ordomatics.com'})

        self.assertEqual(router.db_filter(['acme', 'supabase'], host='odoo.acme.pro'), ['acme'])

    def test_the_port_and_case_of_the_alias_do_not_matter(self):
        self._alias({'odoo.acme.pro': 'acme.ordomatics.com'})

        self.assertEqual(router.db_filter(['acme'], host='Odoo.Acme.pro:443'), ['acme'])

    def test_other_hosts_route_as_before(self):
        self._alias({'odoo.acme.pro': 'acme.ordomatics.com'})

        self.assertEqual(router.db_filter(['acme', 'supabase'], host='supabase.acme.ordomatics.com'),
                         ['supabase'])

    def test_no_aliases_leaves_db_filter_alone(self):
        before = router.db_filter
        with patch.dict(os.environ, {'ODOO_HOST_ALIASES': ''}):
            aliases.patch_db_filter()

        self.assertIs(router.db_filter, before)

    def test_unreadable_aliases_leave_db_filter_alone(self):
        before = router.db_filter
        with patch.dict(os.environ, {'ODOO_HOST_ALIASES': 'not json'}), \
                self.assertLogs(aliases.__name__, 'ERROR'):
            aliases.patch_db_filter()

        self.assertIs(router.db_filter, before)
