import logging
import os
import secrets

_logger = logging.getLogger(__name__)


def run_bootstrap(env):
    """Names the main company from the deploy's company fields.

    Only over Odoo's stock "My Company" and an empty email, so a later change in
    Settings stands.
    """
    company = env.ref("base.main_company", raise_if_not_found=False)
    if not company:
        return
    vals = {}
    name = os.environ.get("DEFAULT_COMPANY_NAME", "").strip()
    if name and company.name == "My Company":
        vals["name"] = name
    email = os.environ.get("DEFAULT_COMPANY_EMAIL", "").strip()
    if email and not company.email:
        vals["email"] = email
    if vals:
        company.write(vals)
        _logger.info("company_identity: set main company %s", sorted(vals))
    _secure_admin(env, email)


def _secure_admin(env, email):
    """No database stays on Odoo's stock admin/admin: its admin gets a random
    password, and the deploy's email as login so it can reset it."""
    admin = env.ref("base.user_admin", raise_if_not_found=False)
    if not admin:
        return
    env.cr.execute("SELECT COALESCE(password, '') FROM res_users WHERE id = %s", [admin.id])
    stored = env.cr.fetchone()[0]
    if stored and admin._crypt_context().verify("admin", stored):
        admin.sudo().write({"password": secrets.token_urlsafe(32)})
        _logger.warning("company_identity: replaced the default admin password")
    if email and admin.login == "admin" and not env["res.users"].sudo().search_count(
        [("login", "=", email)]
    ):
        admin.sudo().write({"login": email})
        if not admin.partner_id.email:
            admin.partner_id.sudo().write({"email": email})
        _logger.info("company_identity: admin signs in with the deploy's email")
