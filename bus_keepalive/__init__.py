from .keepalive import patch_bus_keepalive
from .processes import skip_websocket_process, use_bus_db_host


def post_load():
    use_bus_db_host()
    skip_websocket_process()
    patch_bus_keepalive()


__all__ = ["post_load"]
