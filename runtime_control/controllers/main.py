import datetime
import logging
import os
import urllib.parse

import requests

from odoo import http
from odoo.exceptions import AccessDenied
from odoo.http import request
from odoo.tools.misc import format_datetime

_logger = logging.getLogger(__name__)


def _host():
    forwarded = request.httprequest.headers.get('X-Forwarded-Host', '')
    return (forwarded.split(',')[0] or request.httprequest.host).split(':')[0].strip().lower()


def _back_url():
    referrer = urllib.parse.urlsplit(request.httprequest.referrer or '')
    if (referrer.scheme in ('http', 'https')
            and referrer.netloc == request.httprequest.host
            and referrer.path != '/runtime_control'):
        return urllib.parse.urlunsplit(referrer)
    return '/odoo'


class RuntimeControl(http.Controller):
    def _allowed(self):
        return request.env.user.has_group('runtime_control.group_runtime_control')

    def _admin_phone(self):
        """Where the platform may alert about the balance."""
        admin = request.env.ref('base.user_admin', raise_if_not_found=False)
        partner = admin.sudo().partner_id if admin else None
        return partner and (partner.mobile or partner.phone) or False

    @staticmethod
    def _base():
        return os.environ.get('RUNTIME_CONTROL_BASE_URL', 'https://odoo.ordomatics.com').rstrip('/')

    def _central(self, path, host):
        token = os.environ.get('RUNTIME_CONTROL_TOKEN', '').strip()
        base = self._base()
        if not token:
            return None
        try:
            response = requests.post(
                f'{base}{path}', json={'host': host, 'admin_phone': self._admin_phone()},
                headers={'Authorization': f'Bearer {token}'}, timeout=10)
            return response.json()
        except (requests.RequestException, ValueError):
            _logger.exception('runtime_control: central request failed for %s', host)
            return None

    @http.route('/runtime_control/status', type='json', auth='user')
    def status(self):
        if not self._allowed():
            raise AccessDenied()
        status = self._central('/runtime/status', _host()) or {}
        metered = status.get('metered', False)
        return {'remaining_seconds': status.get('remaining_seconds') if metered else None,
                'metered': metered}

    @http.route('/runtime_control', type='http', auth='user', website=True)
    def page(self, **kwargs):
        if not self._allowed():
            raise AccessDenied()
        return request.render('runtime_control.page', self._page_values(_host()))

    def _page_values(self, host, error=None):
        configured = bool(os.environ.get('RUNTIME_CONTROL_TOKEN', '').strip())
        status = (self._central('/runtime/status', host) or {}) if configured else {}
        query = urllib.parse.urlencode({'host': host})
        remaining = status.get('remaining_seconds') if status.get('ok') and status.get('metered') else None
        return {
            'configured': configured,
            'host': host,
            'back_url': _back_url(),
            'error': error,
            # Right after a wake the platform may not answer yet: say so rather than show nothing.
            'status_known': bool(status.get('ok')),
            'metered': status.get('metered', False),
            'clock': _clock(remaining),
            'hourly_rate': status.get('hourly_rate'),
            'asleep_at': remaining and format_datetime(
                request.env, datetime.datetime.now() + datetime.timedelta(seconds=remaining),
                dt_format='d MMM, HH:mm'),
            'worth': remaining and status.get('hourly_rate') and int(remaining / 3600 * status['hourly_rate']),
            'site_url': 'https://%s' % host,
            # Whichever provider the platform takes payments with: it chooses, not the app.
            'recharge_url': '%s/runtime/recharge?%s' % (self._base(), query),
            # The platform checks who owns it and asks for the name typed out.
            'delete_url': '%s/runtime/delete?%s' % (self._base(), query),
            'credits': _credits(status.get('credits') if status.get('ok') else None),
        }

    @http.route('/runtime_control/sleep', type='http', auth='user', methods=['POST'],
                website=True)
    def sleep(self, **kwargs):
        if not self._allowed():
            raise AccessDenied()
        host = _host()
        if not os.environ.get('RUNTIME_CONTROL_TOKEN', '').strip():
            return request.render('runtime_control.page', self._page_values(
                host, request.env._('Runtime control is not configured for this deployment.')))
        payload = self._central('/runtime/sleep', host)
        if not payload or not payload.get('ok'):
            return request.render('runtime_control.page', self._page_values(
                host, (payload or {}).get('error') or request.env._('The servers could not be put to sleep.')))
        return request.render('runtime_control.sleeping', {'host': host})


# Paid apart from the time awake. The platform sends those that exist; the others are shown to come.
CREDIT_KINDS = (('ai', 'fa-magic'), ('whatsapp', 'fa-whatsapp'), ('telephony', 'fa-phone'), ('sms', 'fa-commenting-o'))


def _credits(sent):
    _ = request.env._
    labels = {'ai': _('AI'), 'whatsapp': _('WhatsApp'), 'telephony': _('Telephony'), 'sms': _('SMS')}
    rows = []
    for kind, icon in CREDIT_KINDS:
        credit = (sent or {}).get(kind) or {}
        rows.append({'kind': kind, 'icon': icon, 'label': labels[kind],
                     'live': 'balance' in credit, 'balance': credit.get('balance'),
                     'topup_url': credit.get('topup_url'), 'unknown': sent is None})
    return rows


# The navbar clock's thresholds (runtime_control.js), so both read alike.
CLOCK_TONES = ((10 * 60, 'danger'), (30 * 60, 'orange'), (60 * 60, 'warning'))


def _clock(seconds):
    if seconds is None:
        return None
    seconds = max(int(seconds), 0)
    parts = [(seconds // 86400, 'd'), ((seconds % 86400) // 3600, 'h'), ((seconds % 3600) // 60, 'min')]
    # Leading zeros say nothing: "3h 20min", not "0d 3h 20min".
    while len(parts) > 1 and not parts[0][0]:
        parts.pop(0)
    tone = next((tone for limit, tone in CLOCK_TONES if seconds < limit), 'success')
    _ = request.env._
    parts = [(value, {'d': _('d'), 'h': _('h'), 'min': _('min')}[unit]) for value, unit in parts]
    return {'seconds': seconds, 'parts': parts, 'tone': tone}
