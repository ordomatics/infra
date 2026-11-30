from .keepalive import patch_bus_keepalive
from .processes import skip_websocket_process


def post_load():
    skip_websocket_process()
    patch_bus_keepalive()


__all__ = ["post_load"]
