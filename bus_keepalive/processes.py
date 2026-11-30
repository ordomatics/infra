"""Whether a prefork server runs a websocket process."""
import logging
import os

from odoo.service import server

_logger = logging.getLogger(__name__)


def skip_websocket_process():
    """For a pod that gets no websocket traffic (ODOO_WEBSOCKET_PROCESS=0)."""
    if os.environ.get("ODOO_WEBSOCKET_PROCESS", "1") != "0":
        return
    server.PreforkServer.long_polling_spawn = lambda self: None
    _logger.info("bus_keepalive: no websocket process in this pod")
