from unittest.mock import patch

import odoo
from odoo.http import router
from odoo.tests.common import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestSelector(HttpCase):

    def _selector(self, list_db):
        # No cookie, and no database matches the name asked for.
        self.opener.cookies.clear()
        with patch.dict(odoo.tools.config.options, {'list_db': list_db}), \
                patch.object(router, 'db_filter', return_value=[]), patch.object(router, 'db_list', return_value=[]):
            return self.opener.get(self.base_url() + '/web/database/selector', timeout=20)

    def test_a_name_nothing_serves_says_there_is_no_site_yet(self):
        response = self._selector(False)
        self.assertEqual(response.status_code, 404)
        self.assertIn('No site here yet', response.text)
        self.assertIn('url=/"', response.text)

    def test_the_selector_stays_where_databases_may_be_listed(self):
        self.assertNotIn('No site here yet', self._selector(True).text)
