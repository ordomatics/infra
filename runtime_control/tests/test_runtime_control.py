from unittest.mock import patch

from odoo.tests.common import HttpCase, new_test_user, tagged

from odoo.addons.runtime_control.controllers.main import RuntimeControl


@tagged('post_install', '-at_install')
class TestRuntimeControl(HttpCase):

    def test_administrator_is_in_the_group_and_another_user_is_not(self):
        group = 'runtime_control.group_runtime_control'
        self.assertTrue(self.env.ref('base.user_admin').has_group(group))
        self.assertFalse(new_test_user(self.env, 'ada').has_group(group))

    def test_the_clock_shows_time_only_on_an_app_that_is_charged(self):
        new_test_user(self.env, 'eve', groups='runtime_control.group_runtime_control')
        self.authenticate('eve', 'eve')
        for central, expected in (
                ({'metered': True, 'remaining_seconds': 900}, (900, True)),
                ({'metered': False, 'remaining_seconds': 0}, (None, False)),
                (None, (None, False))):
            with patch.object(RuntimeControl, '_central', return_value=central):
                result = self.make_jsonrpc_request('/runtime_control/status', {})
            self.assertEqual((result['remaining_seconds'], result['metered']), expected)

    def test_sleeping_while_the_platform_is_unreachable_says_so(self):
        new_test_user(self.env, 'bob', groups='runtime_control.group_runtime_control')
        self.authenticate('bob', 'bob')
        page = self.url_open('/runtime_control')
        csrf = page.text.split('csrf_token: "')[1].split('"')[0]
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch.object(RuntimeControl, '_central', return_value=None):
            response = self.url_open('/runtime_control/sleep', data={'csrf_token': csrf})
        self.assertEqual(response.status_code, 200)
        self.assertIn('could not be put to sleep', response.text)
