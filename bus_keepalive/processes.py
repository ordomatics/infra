"""Which websocket process an Odoo server runs, and where it listens."""
import logging
import os

import odoo
from odoo.service import server
from odoo.tools import config

_logger = logging.getLogger(__name__)


def use_bus_db_host():
    """LISTEN needs a direct endpoint: a pooler drops it. Only the websocket
    process changes host; the HTTP workers keep the pooled one."""
    host = os.environ.get("ODOO_BUS_DB_HOST")
    if odoo.evented and host:
        config["db_host"] = host
        _logger.info("bus_keepalive: websocket process uses the direct database host")


def skip_websocket_process():
    """For a pod that gets no websocket traffic (ODOO_WEBSOCKET_PROCESS=0)."""
    if os.environ.get("ODOO_WEBSOCKET_PROCESS", "1") != "0":
        return
    server.PreforkServer.long_polling_spawn = lambda self: None
    _logger.info("bus_keepalive: no websocket process in this pod")
