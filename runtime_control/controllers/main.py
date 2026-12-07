import logging
import os
import urllib.parse

import requests

from odoo import http
from odoo.exceptions import AccessDenied
from odoo.http import request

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
        host = _host()
        status = self._central('/runtime/status', host) or {}
        return request.render('runtime_control.page', {
            'configured': bool(os.environ.get('RUNTIME_CONTROL_TOKEN', '').strip()),
            'host': host,
            'back_url': _back_url(),
            'remaining_seconds': status.get('remaining_seconds'),
            # Whichever provider the platform takes payments with: it chooses, not the app.
            'recharge_url': '%s/runtime/recharge?%s' % (self._base(), urllib.parse.urlencode({'host': host})),
            # The platform checks who owns it and asks for the name typed out.
            'delete_url': '%s/runtime/delete?%s' % (self._base(), urllib.parse.urlencode({'host': host})),
            'metered': status.get('metered', False),
            'status_error': status.get('error'),
        })

    @http.route('/runtime_control/sleep', type='http', auth='user', methods=['POST'],
                website=True)
    def sleep(self, **kwargs):
        if not self._allowed():
            raise AccessDenied()
        token = os.environ.get('RUNTIME_CONTROL_TOKEN', '').strip()
        if not token:
            return request.render('runtime_control.page', {
                'error': 'Runtime control is not configured for this deployment.',
                'host': _host(),
                'back_url': _back_url(),
            })
        host = _host()
        payload = self._central('/runtime/sleep', host)
        if not payload or not payload.get('ok'):
            return request.render('runtime_control.page', {
                'error': (payload or {}).get('error', 'The servers could not be put to sleep.'),
                'host': host,
                'back_url': _back_url(),
            })
        return request.render('runtime_control.sleeping', {'host': host})
