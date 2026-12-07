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

    def test_the_administrators_phone_goes_with_the_request(self):
        self.env.ref('base.user_admin').partner_id.mobile = '+221771234567'
        self.env.ref('base.user_admin').partner_id.phone = False
        new_test_user(self.env, 'tom', groups='runtime_control.group_runtime_control')
        self.authenticate('tom', 'tom')
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch('odoo.addons.runtime_control.controllers.main.requests.post') as post:
            post.return_value.json.return_value = {'metered': True, 'remaining_seconds': 5}
            self.make_jsonrpc_request('/runtime_control/status', {})
        self.assertEqual(post.call_args.kwargs['json']['admin_phone'], '+221771234567')

    def test_the_sleeping_page_never_sends_the_form_again(self):
        new_test_user(self.env, 'kim', groups='runtime_control.group_runtime_control')
        self.authenticate('kim', 'kim')
        csrf = self.url_open('/runtime_control').text.split('csrf_token: "')[1].split('"')[0]
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch.object(RuntimeControl, '_central', return_value={'ok': True}):
            page = self.url_open('/runtime_control/sleep', data={'csrf_token': csrf}).text
        self.assertIn('Going to sleep', page)
        self.assertNotIn('reload()', page)
        self.assertIn('location.replace("/")', page)

    def test_recharging_names_no_provider_and_goes_to_the_platform_set(self):
        new_test_user(self.env, 'liz', groups='runtime_control.group_runtime_control')
        self.authenticate('liz', 'liz')
        env = {'RUNTIME_CONTROL_TOKEN': 'x', 'RUNTIME_CONTROL_BASE_URL': 'https://platform.example.test/'}
        with patch.dict('os.environ', env), \
                patch.object(RuntimeControl, '_central', return_value={'metered': True, 'remaining_seconds': 60}):
            page = self.url_open('/runtime_control').text
        self.assertNotIn('Wave', page)
        self.assertIn('href="https://platform.example.test/runtime/recharge?host=', page)
        # Deleting is the platform's to confirm: only a link, to its owner's typed-out delete.
        self.assertIn('href="https://platform.example.test/runtime/delete?host=', page)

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
