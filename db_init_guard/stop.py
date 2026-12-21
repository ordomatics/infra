"""
Odoo's threaded server gives running requests one second in all when it stops,
then closes their database connections. A queue job is such a request: every
deploy would cut the running ones off, and queue_job records them as failed.

With ODOO_STOP_TIMEOUT set, a stopping server first waits that many seconds for
them, as a prefork server does. Kubernetes has to allow the pod longer than that.
"""
import logging
import os
import threading
import time

from odoo.service import server
import odoo

_logger = logging.getLogger(__name__)


def _running():
    """Requests being served, and cron threads with a job: an idle one has no
    start_time. Websockets have a type of their own and are not waited for."""
    return [
        thread for thread in threading.enumerate()
        if thread is not threading.current_thread() and (
            getattr(thread, "type", None) == "http"
            or getattr(thread, "type", None) == "cron" and getattr(thread, "start_time", None))
    ]


def wait_for_running(timeout):
    # Odoo 17 marks its reload path on the odoo module.
    if getattr(odoo, 'phoenix', False):
        return
    started = told = time.monotonic()
    running = _running()
    if running:
        _logger.info("Stopping: waiting up to %ss for %d running request(s)", timeout, len(running))
    while running and time.monotonic() - started < timeout:
        time.sleep(0.1)
        running = _running()
        if running and time.monotonic() - told > 30:
            told = time.monotonic()
            _logger.info("Stopping: still waiting for %d request(s)", len(running))
    if running:
        _logger.warning("Stopping with %d request(s) cut off after %ss", len(running), timeout)


def wait_for_requests_on_stop():
    timeout = int(os.environ.get("ODOO_STOP_TIMEOUT") or 0)
    if timeout <= 0:
        return
    # Runs once the server accepts nothing more and queue_job's runner was told to stop.
    server.CommonServer.on_stop(lambda: wait_for_running(timeout))
    _logger.info("db_init_guard: a stopping server waits up to %ss for running requests", timeout)
