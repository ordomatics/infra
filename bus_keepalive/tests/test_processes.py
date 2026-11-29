from unittest.mock import patch

import odoo
from odoo.service import server
from odoo.tests import TransactionCase, tagged
from odoo.tools import config

from ..processes import skip_websocket_process, use_bus_db_host


@tagged("post_install", "-at_install")
class TestProcesses(TransactionCase):
    def _host(self, evented, env):
        with patch.dict(config.options, {"db_host": "pooled"}), \
                patch.object(odoo, "evented", evented), \
                patch.dict("os.environ", env):
            use_bus_db_host()
            return config["db_host"]

    def test_only_the_websocket_process_uses_the_direct_host(self):
        self.assertEqual(self._host(True, {"ODOO_BUS_DB_HOST": "direct"}), "direct")
        self.assertEqual(self._host(False, {"ODOO_BUS_DB_HOST": "direct"}), "pooled")

    def test_no_direct_host_keeps_the_configured_one(self):
        self.assertEqual(self._host(True, {"ODOO_BUS_DB_HOST": ""}), "pooled")

    def _spawns(self, value):
        original = server.PreforkServer.long_polling_spawn
        with patch.object(server.PreforkServer, "long_polling_spawn", original), \
                patch.dict("os.environ", {"ODOO_WEBSOCKET_PROCESS": value}):
            skip_websocket_process()
            return server.PreforkServer.long_polling_spawn is original

    def test_the_websocket_process_is_skipped_only_on_zero(self):
        self.assertFalse(self._spawns("0"))
        self.assertTrue(self._spawns("1"))
