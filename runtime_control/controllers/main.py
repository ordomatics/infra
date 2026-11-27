import logging
import os

import requests

from odoo import http
from odoo.exceptions import AccessDenied
from odoo.http import request

_logger = logging.getLogger(__name__)


def _host():
    forwarded = request.httprequest.headers.get('X-Forwarded-Host', '')
    return (forwarded.split(',')[0] or request.httprequest.host).split(':')[0].strip().lower()


class RuntimeControl(http.Controller):
    @http.route('/runtime_control', type='http', auth='user', website=True)
    def page(self, **kwargs):
        if not request.env.user.has_group('base.group_system'):
            raise AccessDenied()
        return request.render('runtime_control.page', {
            'configured': bool(os.environ.get('RUNTIME_CONTROL_TOKEN', '').strip()),
            'host': _host(),
        })

    @http.route('/runtime_control/sleep', type='http', auth='user', methods=['POST'],
                website=True)
    def sleep(self, **kwargs):
        if not request.env.user.has_group('base.group_system'):
            raise AccessDenied()
        token = os.environ.get('RUNTIME_CONTROL_TOKEN', '').strip()
        if not token:
            return request.render('runtime_control.page', {
                'error': 'Runtime control is not configured for this deployment.',
                'host': _host(),
            })
        endpoint = os.environ.get(
            'RUNTIME_CONTROL_URL', 'https://odoo.ordomatics.com/runtime/sleep').strip()
        host = _host()
        try:
            response = requests.post(
                endpoint,
                json={'host': host},
                headers={'Authorization': f'Bearer {token}'},
                timeout=10,
            )
            payload = response.json()
        except (requests.RequestException, ValueError):
            _logger.exception('runtime_control: central sleep request failed for %s', host)
            payload = {'error': 'The central control service could not be reached.'}
            response = None
        if not response or response.status_code >= 300 or not payload.get('ok'):
            return request.render('runtime_control.page', {
                'error': payload.get('error', 'The servers could not be put to sleep.'),
                'host': host,
            })
        return request.render('runtime_control.sleeping', {'host': host})
