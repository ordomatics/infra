{
    "name": "Bus TCP Keepalive",
    "version": "20.0.1.2.0",
    "category": "Technical",
    "summary": "Adds TCP keepalives to the bus LISTEN/NOTIFY connection for Neon/cloud PostgreSQL",
    "description": """
Bus TCP Keepalive
=================

Neon (and other serverless PostgreSQL providers) silently drop idle connections
after ~5 minutes of inactivity. The bus dispatcher's LISTEN connection sits idle
between NOTIFY events, so the OS never detects the dead socket — ``select()``
just keeps timing out forever, and bus notifications stop arriving.

On Odoo 19 this module patches ``ImDispatch.loop()``. On Odoo 20 it patches
``BusDispatcher._listener_loop()`` to enable TCP keepalives on the
underlying socket so the kernel detects dead connections within ~30 seconds:

- ``keepalives = 1`` (enable)
- ``keepalives_idle = 30`` (seconds before first probe)
- ``keepalives_interval = 10`` (seconds between probes)
- ``keepalives_count = 3`` (failed probes before declaring dead)

When the dead connection is detected, psycopg2 raises ``InterfaceError`` or
``OperationalError``, the bus loop's ``run()`` method catches it, sleeps, and
reconnects — restoring LISTEN/NOTIFY delivery automatically.

Two environment variables:

- ``ODOO_BUS_DB_HOST``: the database host of the LISTEN connection alone
  (a direct endpoint, where everything else uses a pooler)
- ``ODOO_WEBSOCKET_PROCESS=0``: a prefork server starts no websocket process

Add to ``server_wide_modules`` in ``odoo.conf`` or via ``--load`` so the patch
applies at startup before the bus thread starts.
    """,
    "author": "Ordomatics",
    "license": "LGPL-3",
    "depends": ["base"],
    "installable": True,
    "auto_install": False,
    "post_load": "post_load",
}
