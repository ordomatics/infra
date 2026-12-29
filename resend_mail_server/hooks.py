import logging
import os

_logger = logging.getLogger(__name__)


def run_bootstrap(env):
    """Outgoing mail through Resend when the deployment carries a key.

    The sender is odoo.conf's email_from (RESEND_FROM_EMAIL): mail written from
    any other address goes out under it, since Resend only accepts its own domain.
    """
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    sender = os.environ.get("RESEND_FROM_EMAIL", "").strip()
    servers = env["ir.mail_server"].sudo().with_context(active_test=False)
    server = servers.search([("smtp_host", "=", "smtp.resend.com")], limit=1)
    if not api_key or not sender:
        # The key taken off the deployment: what an earlier start set up goes too, back to the default.
        if server.active:
            server.active = False
            _logger.info("resend_mail_server: no key, Resend archived")
        return

    vals = {
        "smtp_host": "smtp.resend.com",
        # Linode blocks 587 and 465 outbound; Resend also listens on 2587.
        "smtp_port": 2587,
        "smtp_encryption": "starttls",
        "smtp_authentication": "login",
        "smtp_user": "resend",
        "smtp_pass": api_key,
        "from_filter": sender,
        "active": True,
    }
    if server:
        server.write(vals)
    else:
        servers.create({"name": "Resend", **vals})
    _logger.info("resend_mail_server: sending as %s", sender)
