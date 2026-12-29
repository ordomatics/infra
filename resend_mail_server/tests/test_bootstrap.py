from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

from ..hooks import run_bootstrap

KEY = {"RESEND_API_KEY": "re_test", "RESEND_FROM_EMAIL": "Acme <noreply@acme.test>"}


@tagged("post_install", "-at_install")
class TestBootstrap(TransactionCase):
    def _resend(self):
        return self.env["ir.mail_server"].with_context(active_test=False).search(
            [("smtp_host", "=", "smtp.resend.com")])

    def test_a_key_sets_up_resend(self):
        with patch.dict("os.environ", KEY):
            run_bootstrap(self.env)
        self.assertTrue(self._resend().active)
        self.assertEqual(self._resend().from_filter, KEY["RESEND_FROM_EMAIL"])

    def test_the_key_taken_off_archives_resend(self):
        with patch.dict("os.environ", KEY):
            run_bootstrap(self.env)
        with patch.dict("os.environ", {"RESEND_API_KEY": "", "RESEND_FROM_EMAIL": ""}):
            run_bootstrap(self.env)
        self.assertEqual(len(self._resend()), 1)
        self.assertFalse(self._resend().active)

    def test_without_a_key_another_server_is_left_alone(self):
        own = self.env["ir.mail_server"].create({"name": "Own", "smtp_host": "smtp.acme.test"})
        with patch.dict("os.environ", {"RESEND_API_KEY": "", "RESEND_FROM_EMAIL": ""}):
            run_bootstrap(self.env)
        self.assertTrue(own.active)
        self.assertFalse(self._resend())
