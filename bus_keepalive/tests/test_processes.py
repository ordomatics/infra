from unittest.mock import patch

from odoo.service import server
from odoo.tests import TransactionCase, tagged
from odoo.tools import config

from ..keepalive import listen_connection
from ..processes import skip_websocket_process


@tagged("post_install", "-at_install")
class TestProcesses(TransactionCase):
    def _listens_on(self, env):
        with patch.dict(config.options, {"db_host": "pooled"}), \
                patch.dict("os.environ", env), \
                patch("odoo.addons.bus_keepalive.keepalive.psycopg2.connect") as connect:
            listen_connection()
            self.assertEqual(config["db_host"], "pooled")
        return connect.call_args.kwargs

    def test_only_the_listen_uses_the_direct_host(self):
        info = self._listens_on({"ODOO_BUS_DB_HOST": "direct"})
        self.assertEqual(info["host"], "direct")
        self.assertEqual(info["database"], "postgres")

    def test_no_direct_host_listens_on_the_configured_one(self):
        self.assertEqual(self._listens_on({"ODOO_BUS_DB_HOST": ""})["host"], "pooled")

    def _spawns(self, value):
        original = server.PreforkServer.long_polling_spawn
        with patch.object(server.PreforkServer, "long_polling_spawn", original), \
                patch.dict("os.environ", {"ODOO_WEBSOCKET_PROCESS": value}):
            skip_websocket_process()
            return server.PreforkServer.long_polling_spawn is original

    def test_the_websocket_process_is_skipped_only_on_zero(self):
        self.assertFalse(self._spawns("0"))
        self.assertTrue(self._spawns("1"))
