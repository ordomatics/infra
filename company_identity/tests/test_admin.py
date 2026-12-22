from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

from ..hooks import run_bootstrap


@tagged("post_install", "-at_install")
class TestAdmin(TransactionCase):
    def setUp(self):
        super().setUp()
        self.admin = self.env.ref("base.user_admin")
        self.admin.write({"login": "admin", "password": "admin"})
        self.admin.partner_id.email = False

    def _stored(self):
        self.env.flush_all()
        self.env.cr.execute("SELECT password FROM res_users WHERE id = %s", [self.admin.id])
        return self.env.cr.fetchone()[0]

    def _bootstrap(self, email=""):
        with patch.dict("os.environ", {"DEFAULT_COMPANY_EMAIL": email}):
            run_bootstrap(self.env)

    def test_the_stock_password_is_replaced(self):
        self._bootstrap()

        self.assertFalse(self.admin._crypt_context().verify("admin", self._stored()))

    def test_a_password_someone_chose_stands(self):
        self.admin.password = "chosen-by-the-owner"
        before = self._stored()

        self._bootstrap()

        self.assertEqual(self._stored(), before)

    def test_the_admin_signs_in_with_the_deploys_email(self):
        self._bootstrap("owner@acme.test")

        self.assertEqual(self.admin.login, "owner@acme.test")
        self.assertEqual(self.admin.partner_id.email, "owner@acme.test")

    def test_a_login_someone_chose_stands(self):
        self.admin.login = "boss@acme.test"

        self._bootstrap("owner@acme.test")

        self.assertEqual(self.admin.login, "boss@acme.test")

    def test_an_email_another_user_has_is_not_taken(self):
        self.env["res.users"].create({"name": "Owner", "login": "owner@acme.test"})

        self._bootstrap("owner@acme.test")

        self.assertEqual(self.admin.login, "admin")
