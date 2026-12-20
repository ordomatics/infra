from . import controllers
from .guard import patch_database_listing
from .pool import patch_connection_pool
from .stop import wait_for_requests_on_stop


def post_load():
    patch_database_listing()
    patch_connection_pool()
    wait_for_requests_on_stop()


__all__ = ["post_load"]
