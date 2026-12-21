import logging
import threading
import time
from contextlib import closing

_logger = logging.getLogger(__name__)

# Set and cleared by the platform's init and upgrade jobs (COMMENT ON
# DATABASE). Other marks on a database, odoo:synced:<tag> and
# odoo:upgrade-failed:<tag>, only record its sync state and hide nothing.
MARKER = "odoo:initialising"
MARKERS = (MARKER, "odoo:upgrading")
_TTL = 5.0
# Longer for a yes: an initialised database stays so, except when deleted and
# recreated under the same name, which this still catches within a minute.
_INITIALISED_TTL = 60.0
_cache = {"at": float("-inf"), "names": frozenset()}
_initialised = {}
_listed = {}
_listing = threading.Lock()


def initialising_dbs():
    """Databases marked as mid-initialisation. Cached briefly: db_filter runs
    on every request. A failed read keeps the last answer rather than hiding
    or exposing everything."""
    now = time.monotonic()
    if now - _cache["at"] < _TTL:
        return _cache["names"]
    if _cache["at"] != float("-inf"):
        _cache["at"] = now  # one request reads; the others keep the last answer
    import odoo
    try:
        with closing(odoo.sql_db.db_connect("postgres").cursor()) as cr:
            cr.execute(
                "SELECT datname FROM pg_database "
                "WHERE shobj_description(oid, 'pg_database') = ANY(%s)", (list(MARKERS),))
            names = frozenset(name for (name,) in cr.fetchall())
    except Exception as exc:
        _logger.warning("db_init_guard: cannot read database markers: %s", exc)
        names = _cache["names"]
    _cache.update(at=now, names=names)
    return names


def _is_initialised(name):
    import odoo
    try:
        with closing(odoo.sql_db.db_connect(name).cursor()) as cr:
            return odoo.modules.db.is_initialized(cr)
    except Exception as exc:
        # Unreachable is not "empty": hiding it would take a live database
        # offline on a network blip.
        _logger.warning("db_init_guard: cannot inspect %s: %s", name, exc)
        return True


def uninitialised_dbs(names):
    """Of these, the ones with no Odoo schema yet. Between a database being
    created and its init job starting, it is empty but routable, and Odoo
    answers 500 for it."""
    now = time.monotonic()
    empty = set()
    for name in names:
        at, ready = _initialised.get(name, (float("-inf"), False))
        if now - at >= (_INITIALISED_TTL if ready else _TTL):
            if ready:
                _initialised[name] = (now, ready)
            ready = _is_initialised(name)
            _initialised[name] = (now, ready)
        if not ready:
            empty.add(name)
    return empty


def hidden_dbs(names):
    marked = initialising_dbs()
    return marked | uninitialised_dbs([name for name in names if name not in marked])


def listed_dbs(list_dbs):
    """The server's databases, read once per _TTL: a request without a session
    (a bot, a health check) lists them every time, through a connection of its
    own. One request reads; the others take the last answer."""
    def fresh():
        return _listed and time.monotonic() - _listed["at"] < _TTL

    if fresh():
        return list(_listed["names"])
    if _listing.acquire(blocking=not _listed):
        try:
            if not fresh():
                names = list_dbs(force=True)
                if not names:
                    return names  # a failed read, as often as none at all
                _listed.update(at=time.monotonic(), names=tuple(names))
        finally:
            _listing.release()
    return list(_listed["names"])


def patch_database_listing():
    import sys
    import odoo
    from odoo.http import router
    from odoo.modules import db as modules_db

    list_dbs = modules_db.list_dbs
    db_filter = router.db_filter

    def guarded_list_dbs(*, force=False):
        if not odoo.tools.config["list_db"] and not force:
            return list_dbs(force=force)  # refuses
        names = listed_dbs(list_dbs)
        hidden = hidden_dbs(names)
        return [name for name in names if name not in hidden]

    def guarded_db_filter(dbs, host=None):
        hidden = hidden_dbs(dbs)
        return db_filter([name for name in dbs if name not in hidden], host)

    modules_db.list_dbs = guarded_list_dbs
    router.db_filter = guarded_db_filter
    for module in tuple(sys.modules.values()):
        if module and getattr(module, 'db_filter', None) is db_filter:
            module.db_filter = guarded_db_filter
    _logger.info("db_init_guard: databases marked %s or not yet initialised are hidden",
                 " or ".join(MARKERS))
