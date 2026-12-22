from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

from ..hooks import run_bootstrap


@tagged("post_install", "-at_install")
class TestAdmin(TransactionCase):
    def setUp(self):
        super().setUp()
        self.admin = self.env.ref("base.user_admin")
        self.admin.write({"login": "admin", "password": "admin"})

    def _stored(self):
        self.env.flush_all()
        self.env.cr.execute("SELECT password FROM res_users WHERE id = %s", [self.admin.id])
        return self.env.cr.fetchone()[0]

    def _bootstrap(self):
        with patch.dict("os.environ", {"DEFAULT_COMPANY_EMAIL": "owner@acme.test"}):
            run_bootstrap(self.env)

    def test_a_developer_projects_admin_keeps_admin_admin(self):
        self._bootstrap()

        self.assertEqual(self.admin.login, "admin")
        self.assertTrue(self.admin._crypt_context().verify("admin", self._stored()))

    def test_a_space_admin_does_not_keep_the_stock_password(self):
        self.admin.login = "owner@acme.test"

        self._bootstrap()

        self.assertFalse(self.admin._crypt_context().verify("admin", self._stored()))

    def test_a_password_the_space_owner_chose_stands(self):
        self.admin.write({"login": "owner@acme.test", "password": "chosen-by-the-owner"})
        before = self._stored()

        self._bootstrap()

        self.assertEqual(self._stored(), before)
