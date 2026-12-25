from odoo import models

from ..tools.sms_api import SmsApiOrdomatics, relay_settings


class ResCompany(models.Model):
    _inherit = "res.company"

    def _get_sms_api_class(self):
        self.ensure_one()
        # Another provider the company chose (Twilio, say) keeps its SMS.
        if relay_settings(self.env) and getattr(self, "sms_provider", "iap") in ("iap", False):
            return SmsApiOrdomatics
        return super()._get_sms_api_class()
