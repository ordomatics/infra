import re
from unittest.mock import patch

from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.runtime_control.controllers.main import RuntimeControl
from odoo.addons.runtime_control.models import runtime_platform


def _csrf_token(page):
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match, 'The runtime control page did not render a CSRF token.'
    return match.group(1)


@tagged('post_install', '-at_install')
class TestRuntimeControl(HttpCase):

    def test_administrator_is_in_the_group_and_another_user_is_not(self):
        group = 'runtime_control.group_runtime_control'
        self.assertTrue(self.env.ref('base.user_admin').has_group(group))
        self.assertFalse(new_test_user(self.env, 'ada').has_group(group))

    def test_the_clock_shows_time_only_on_an_app_that_is_charged(self):
        new_test_user(self.env, 'eve', password='eve-pass', groups='runtime_control.group_runtime_control')
        self.authenticate('eve', 'eve-pass')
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
        new_test_user(self.env, 'tom', password='tom-pass', groups='runtime_control.group_runtime_control')
        self.authenticate('tom', 'tom-pass')
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch('odoo.addons.runtime_control.models.runtime_platform.requests.post') as post:
            post.return_value.json.return_value = {'metered': True, 'remaining_seconds': 5}
            self.make_jsonrpc_request('/runtime_control/status', {})
        self.assertEqual(post.call_args.kwargs['json']['admin_phone'], '+221771234567')

    def test_the_sleeping_page_never_sends_the_form_again(self):
        new_test_user(self.env, 'kim', password='kim-pass', groups='runtime_control.group_runtime_control')
        self.authenticate('kim', 'kim-pass')
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch.object(RuntimeControl, '_central', return_value={'ok': True}):
            csrf = _csrf_token(self.url_open('/runtime_control').text)
            page = self.url_open('/runtime_control/sleep', data={'csrf_token': csrf}).text
        self.assertIn('Going to sleep', page)
        self.assertNotIn('reload()', page)
        self.assertIn('location.replace("/")', page)

    def test_recharging_names_no_provider_and_goes_to_the_platform_set(self):
        new_test_user(self.env, 'liz', password='liz-pass', groups='runtime_control.group_runtime_control')
        self.authenticate('liz', 'liz-pass')
        env = {'RUNTIME_CONTROL_TOKEN': 'x', 'RUNTIME_CONTROL_BASE_URL': 'https://platform.example.test/'}
        with patch.dict('os.environ', env), \
                patch.object(RuntimeControl, '_central', return_value={'metered': True, 'remaining_seconds': 60}):
            page = self.url_open('/runtime_control').text
        self.assertNotIn('Wave', page)
        self.assertIn('href="https://platform.example.test/runtime/recharge?host=', page)
        # Deleting is the platform's to confirm: only a link, to its owner's typed-out delete.
        self.assertIn('href="https://platform.example.test/runtime/delete?host=', page)

    def test_sleeping_while_the_platform_is_unreachable_says_so(self):
        new_test_user(self.env, 'bob', password='bob-pass', groups='runtime_control.group_runtime_control')
        self.authenticate('bob', 'bob-pass')
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch.object(RuntimeControl, '_central', return_value=None):
            page = self.url_open('/runtime_control')
            csrf = _csrf_token(page.text)
            response = self.url_open('/runtime_control/sleep', data={'csrf_token': csrf})
        self.assertEqual(response.status_code, 200)
        self.assertIn('could not be put to sleep', response.text)

    def _page(self, status):
        new_test_user(self.env, 'mo', password='mo-pass', groups='runtime_control.group_runtime_control')
        self.authenticate('mo', 'mo-pass')
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch.object(RuntimeControl, '_central', return_value=status):
            return self.url_open('/runtime_control').text

    def test_the_page_shows_the_time_left_and_its_price(self):
        page = self._page({'ok': True, 'metered': True, 'remaining_seconds': 2 * 86400 + 4 * 3600 + 5 * 60,
                           'hourly_rate': 60})
        self.assertIn('o_runtime_success', page)
        self.assertRegex(page, r'>2</span><span[^>]*>d<')
        self.assertIn('Per hour awake', page)
        self.assertIn('60 FCFA', page)
        self.assertIn('3 125 FCFA', page)
        self.assertIn('Add hours', page)
        self.assertIn('Sleep now', page)

    def test_little_time_left_reads_like_the_clock_and_drops_empty_units(self):
        page = self._page({'ok': True, 'metered': True, 'remaining_seconds': 25 * 60})
        self.assertIn('o_runtime_orange', page)
        self.assertNotRegex(page, r'>0</span><span[^>]*>d<')
        self.assertRegex(page, r'>25</span><span[^>]*>min<')

    def test_just_after_a_wake_it_says_the_time_is_coming(self):
        page = self._page({'ok': False, 'error': 'Not authorized.'})
        self.assertIn('Not available right now', page)
        self.assertIn('Add hours', page)

    def test_a_site_not_charged_by_the_hour_has_no_time_to_buy(self):
        page = self._page({'ok': True, 'metered': False, 'remaining_seconds': 0})
        self.assertIn('Unlimited', page)
        self.assertNotIn('Add hours', page)

    def test_a_failed_sleep_keeps_the_page_whole(self):
        new_test_user(self.env, 'ana', password='ana-pass', groups='runtime_control.group_runtime_control')
        self.authenticate('ana', 'ana-pass')
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch.object(RuntimeControl, '_central', return_value={'ok': True}):
            csrf = _csrf_token(self.url_open('/runtime_control').text)
        statuses = [{'ok': False, 'error': 'Busy.'}, {'ok': True, 'metered': True, 'remaining_seconds': 7200}]
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch.object(RuntimeControl, '_central', side_effect=statuses):
            response = self.url_open('/runtime_control/sleep', data={'csrf_token': csrf})
        self.assertIn('Busy.', response.text)
        self.assertIn('Add hours', response.text)

    def test_the_credits_card_shows_ai_and_lists_the_credits_to_come(self):
        page = self._page({'ok': True, 'metered': True, 'remaining_seconds': 3600, 'hourly_rate': 60,
                           'credits': {'ai': {'balance': 87.4, 'topup_url': 'https://platform.example.test/my/billing?space=7'}}})
        self.assertIn('Credits', page)
        self.assertIn('87 FCFA', page)
        self.assertIn('href="https://platform.example.test/my/billing?space=7"', page)
        for kind in ('whatsapp', 'telephony', 'sms'):
            self.assertIn('o_runtime_credit_%s o_runtime_credit_soon' % kind, page)
        self.assertEqual(page.count('Coming soon'), 3)

    def test_an_app_without_ai_from_us_shows_it_to_come_too(self):
        page = self._page({'ok': True, 'metered': True, 'remaining_seconds': 3600, 'credits': {}})
        self.assertEqual(page.count('Coming soon'), 4)


@tagged('post_install', '-at_install')
class TestPlatformCredits(TransactionCase):
    """ORD-144: the space's AI credits, for the editor's balance."""

    def setUp(self):
        super().setUp()
        runtime_platform._credits_cache.clear()
        self.addCleanup(runtime_platform._credits_cache.clear)
        self.Platform = self.env['runtime_control.platform']

    def _asked(self, answer):
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': 'x'}), \
                patch.object(type(self.Platform), '_post', return_value=answer) as post:
            return self.Platform._ai_credits('space.example.test'), post

    def test_the_space_credits_come_from_the_platform_and_are_kept_a_minute(self):
        ai = {'balance': 42.5, 'topup_url': 'https://platform.example.test/my/billing?space=7'}
        self.assertEqual(self._asked({'ok': True, 'credits': {'ai': ai}})[0], ai)
        credits, post = self._asked({'ok': True, 'credits': {}})
        self.assertEqual(credits, ai)
        post.assert_not_called()

    def test_an_unknown_balance_is_none_and_asked_again(self):
        for answer in (None, {'ok': False}, {'ok': True, 'credits': {}}):
            self.assertIsNone(self._asked(answer)[0])
        self.assertTrue(self._asked(None)[1].called)

    def test_no_token_asks_nothing(self):
        with patch.dict('os.environ', {'RUNTIME_CONTROL_TOKEN': ''}), \
                patch('odoo.addons.runtime_control.models.runtime_platform.requests.post') as post:
            self.assertIsNone(self.Platform._ai_credits('space.example.test'))
        post.assert_not_called()
