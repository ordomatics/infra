import base64
import logging

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)

URL_PARAM = "ordomatics_mail_relay.url"
TOKEN_PARAM = "ordomatics_mail_relay.token"


class RelayError(Exception):
    pass


class RelaySession:
    """Stands where an SMTP connection would: Odoo prepares the message as for
    any server, and this hands it to the platform, which sends it from its own
    address with the writer as Reply-To. No mail credentials sit in this database."""

    # No __dict__: nothing that serialises the session (an RPC answer, a log) carries the token.
    __slots__ = ("url", "token")
    from_filter = False
    smtp_from = None
    mail_server_name = "Ordomatics"

    def __init__(self, url, token):
        self.url, self.token = url, token

    def send_message(self, message, smtp_from, smtp_to_list):
        try:
            response = requests.post(self.url, timeout=30, json={
                "message": base64.b64encode(message.as_bytes()).decode(),
                "to": list(smtp_to_list),
            }, headers={"Authorization": "Bearer %s" % self.token})
        except requests.RequestException as error:
            raise RelayError("The Ordomatics mail relay could not be reached: %s" % error) from error
        if not response.ok:
            try:
                reason = response.json().get("error")
            except ValueError:
                reason = None
            raise RelayError(reason or "The Ordomatics mail relay answered %s." % response.status_code)
        return {}

    def quit(self):
        pass


class IrMailServer(models.Model):
    _inherit = "ir.mail_server"

    def _ordomatics_relay(self):
        """The relay, when the platform set one up and the owner added no server of their own."""
        params = self.env["ir.config_parameter"].sudo()
        url, token = params.get_param(URL_PARAM), params.get_param(TOKEN_PARAM)
        if not url or not token or self.sudo().search_count([]):
            return None
        return RelaySession(url, token)

    # It hands back a session holding the space's token: never over RPC.
    @api.private
    def connect(self, host=None, port=None, user=None, password=None, encryption=None,
                smtp_from=None, ssl_certificate=None, ssl_private_key=None, smtp_debug=False,
                mail_server_id=None, allow_archived=False):
        if not mail_server_id and not host:
            relay = self._ordomatics_relay()
            if relay:
                return relay
        return super().connect(
            host=host, port=port, user=user, password=password, encryption=encryption,
            smtp_from=smtp_from, ssl_certificate=ssl_certificate, ssl_private_key=ssl_private_key,
            smtp_debug=smtp_debug, mail_server_id=mail_server_id, allow_archived=allow_archived)
