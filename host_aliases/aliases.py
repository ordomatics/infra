import json
import logging
import os

_logger = logging.getLogger(__name__)


def host_aliases():
    raw = os.environ.get("ODOO_HOST_ALIASES") or "{}"
    try:
        aliases = json.loads(raw)
    except ValueError as exc:
        _logger.error("host_aliases: ODOO_HOST_ALIASES is not JSON: %s", exc)
        return {}
    return {host.lower(): target for host, target in aliases.items()}


def _request_host():
    from odoo.http import request
    if not request:
        return None
    return request.httprequest.environ.get("HTTP_HOST", "")


def patch_db_filter():
    import sys
    from odoo.http import router

    aliases = host_aliases()
    if not aliases:
        return
    db_filter = router.db_filter

    def aliased_db_filter(dbs, host=None):
        if host is None:
            host = _request_host()
        if host is not None:
            host = aliases.get(host.partition(":")[0].lower(), host)
        return db_filter(dbs, host)

    router.db_filter = aliased_db_filter
    for module in tuple(sys.modules.values()):
        if module and getattr(module, 'db_filter', None) is db_filter:
            module.db_filter = aliased_db_filter
    _logger.info("host_aliases: %s", ", ".join("%s -> %s" % item for item in aliases.items()))
