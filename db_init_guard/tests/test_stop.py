import threading
import time
from unittest.mock import patch

from odoo.service import server
from odoo.tests.common import BaseCase, tagged

from .. import stop


@tagged('post_install', '-at_install')
class TestSafeStop(BaseCase):

    def _thread(self, seconds, **attributes):
        done = threading.Event()
        thread = threading.Thread(target=done.wait, args=(seconds,), daemon=True)
        for name, value in attributes.items():
            setattr(thread, name, value)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(done.set)
        return thread

    def _waited(self, *threads, timeout=5):
        started = time.monotonic()
        # Only ours: the test server has requests and cron threads of its own.
        with patch.object(stop.threading, 'enumerate', lambda: list(t for t in threads if t.is_alive())):
            stop.wait_for_running(timeout)
        return time.monotonic() - started

    def test_a_running_request_finishes(self):
        request = self._thread(0.5, type='http')
        self._waited(request)
        self.assertFalse(request.is_alive())

    def test_a_running_cron_job_finishes(self):
        cron = self._thread(0.5, type='cron', start_time=time.time())
        self._waited(cron)
        self.assertFalse(cron.is_alive())

    def test_it_waits_only_so_long(self):
        request = self._thread(10, type='http')
        with self.assertLogs(stop._logger, 'WARNING'):
            self.assertLess(self._waited(request, timeout=0.3), 2)
        self.assertTrue(request.is_alive())

    def test_idle_cron_threads_and_websockets_hold_nothing_up(self):
        self.assertLess(self._waited(
            self._thread(10, type='cron', start_time=None), self._thread(10, type='cron'),
            self._thread(10, type='websocket'), self._thread(10)), 0.3)

    def test_a_reload_does_not_wait(self):
        with patch.object(server, 'server_phoenix', True):
            self.assertLess(self._waited(self._thread(10, type='http')), 0.3)

    def test_only_where_asked_for(self):
        for value, registered in ((None, 0), ('', 0), ('0', 0), ('900', 1)):
            environ = {} if value is None else {'ODOO_STOP_TIMEOUT': value}
            with patch.dict(stop.os.environ, environ), \
                    patch.object(server.CommonServer, '_on_stop_funcs', []) as funcs:
                if value is None:
                    stop.os.environ.pop('ODOO_STOP_TIMEOUT', None)
                stop.wait_for_requests_on_stop()
                self.assertEqual(len(funcs), registered, value)
