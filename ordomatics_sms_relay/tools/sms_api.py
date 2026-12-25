import requests

from odoo import _
from odoo.addons.sms.tools.sms_api import SmsApiBase

URL_PARAM = "ordomatics_sms_relay.url"
TOKEN_PARAM = "ordomatics_sms_relay.token"


def relay_settings(env):
    """The platform's SMS address and this database's token, when the platform set them up."""
    params = env["ir.config_parameter"].sudo()
    url, token = params.get_param(URL_PARAM), params.get_param(TOKEN_PARAM)
    return (url.rstrip("/"), token) if url and token else None


def relay_call(env, method, path, payload=None, timeout=30):
    url, token = relay_settings(env)
    return requests.request(method, "%s/%s" % (url, path), json=payload, timeout=timeout,
                            headers={"Authorization": "Bearer %s" % token})


class SmsApiOrdomatics(SmsApiBase):
    """Odoo's SMS, carried by the platform: it sends them under the sender name approved there,
    and answers in the states Odoo already knows. No SMS credentials sit in this database."""

    PROVIDER_TO_SMS_FAILURE_TYPE = SmsApiBase.PROVIDER_TO_SMS_FAILURE_TYPE | {
        "insufficient_credit": "sms_credit",
        "unregistered": "sms_acc",
        "country_not_supported": "sms_country_not_supported",
        "incompatible_content": "sms_server",
    }

    def _send_sms_batch(self, messages, delivery_reports_url=False):
        # Any failure here marks the batch as a server error; a resend reuses each SMS's uuid,
        # which the platform answers with what it already did, never a second copy.
        response = relay_call(self.env, "POST", "relay", {"messages": messages})
        response.raise_for_status()
        return response.json()

    def _get_sms_api_error_messages(self):
        return dict(super()._get_sms_api_error_messages(), **{
            "unregistered": _("Your SMS sender name is not approved yet: see Settings → SMS."),
            "insufficient_credit": _("No SMS credits left, or today's SMS limit is reached: top up on Ordomatics."),
            "country_not_supported": _("SMS can only be sent to Senegalese numbers (+221) for now."),
            "wrong_number_format": _("The number you're trying to reach is not correctly formatted."),
            "incompatible_content": _("This message is too long: at most 10 SMS parts."),
        })
