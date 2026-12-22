{
    "name": "Host Aliases",
    "version": "18.0.1.0.0",
    "category": "Technical",
    "summary": "Routes a customer's own domain to the database its primary host serves",
    "description": """
Host Aliases
============

A ``%d`` dbfilter picks the database from the host's first label, so a
customer's own domain (odoo.example.com) matches none. ``ODOO_HOST_ALIASES``
maps such hosts to the primary host whose database they serve, as JSON:
``{"odoo.example.com": "example.ordomatics.com"}``. The proxy cannot do it:
Odoo in proxy mode reads the host from X-Forwarded-Host, which still names
the alias.

Add to ``server_wide_modules`` in ``odoo.conf``.
    """,
    "author": "Ordomatics",
    "license": "LGPL-3",
    "depends": ["base"],
    "installable": True,
    "auto_install": False,
    "post_load": "patch_db_filter",
}
