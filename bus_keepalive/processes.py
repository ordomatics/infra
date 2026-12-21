"""Whether a prefork server runs a websocket process."""
import logging
import os

from odoo.service import server

_logger = logging.getLogger(__name__)


def skip_websocket_process():
    """For a pod that gets no websocket traffic (ODOO_WEBSOCKET_PROCESS=0)."""
    if os.environ.get("ODOO_WEBSOCKET_PROCESS", "1") != "0":
        return
    # Odoo 20 starts gevent workers through process_spawn.
    from odoo.tools import config
    config['gevent_workers'] = 0
    _logger.info("bus_keepalive: no websocket process in this pod")
