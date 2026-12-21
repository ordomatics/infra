import logging
import os
import time

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)

# Asked on every page that shows the balance: one call a minute per host is plenty.
CREDITS_FOR = 60
_credits_cache = {}


class RuntimePlatform(models.AbstractModel):
    """What the Ordomatics platform says about the deployment serving this database."""

    _name = 'runtime_control.platform'
    _description = 'Ordomatics platform'

    @api.model
    def _base(self):
        return os.environ.get('RUNTIME_CONTROL_BASE_URL', 'https://odoo.ordomatics.com').rstrip('/')

    @api.model
    def _post(self, path, host, admin_phone=False):
        """The platform's answer, or None when it has no token or can't be reached."""
        token = os.environ.get('RUNTIME_CONTROL_TOKEN', '').strip()
        if not token:
            return None
        try:
            response = requests.post(
                f'{self._base()}{path}', json={'host': host, 'admin_phone': admin_phone},
                headers={'Authorization': f'Bearer {token}'}, timeout=10)
            return response.json()
        except (requests.RequestException, ValueError):
            _logger.exception('runtime_control: central request failed for %s', host)
            return None

    @api.model
    def _ai_credits(self, host):
        """{'balance', 'topup_url'} of the space at `host`, or None when unknown."""
        cached = _credits_cache.get(host)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        status = self._post('/runtime/status', host) or {}
        credits = (status.get('credits') or {}).get('ai') if status.get('ok') else None
        if credits is not None:
            # Unknown is not remembered: the next page asks again.
            _credits_cache[host] = (time.monotonic() + CREDITS_FOR, credits)
        return credits
