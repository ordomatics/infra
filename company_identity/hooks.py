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
    _secure_admin(env)


def _secure_admin(env):
    """A business space's admin signs in with its owner's email and gets its
    password by mail, so the stock one must not outlive that. A developer
    project's admin/admin is its owner's to change, from inside Odoo."""
    admin = env.ref("base.user_admin", raise_if_not_found=False)
    if not admin or "@" not in (admin.login or ""):
        return
    env.cr.execute("SELECT COALESCE(password, '') FROM res_users WHERE id = %s", [admin.id])
    stored = env.cr.fetchone()[0]
    if stored and admin._crypt_context().verify("admin", stored):
        admin.sudo().write({"password": secrets.token_urlsafe(32)})
        _logger.warning("company_identity: replaced the stock password of user %s", admin.id)
