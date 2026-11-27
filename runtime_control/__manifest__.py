{
    "name": "Runtime Control",
    "version": "1.0.0",
    "category": "Technical",
    "summary": "Control this Odoo deployment's runtime",
    "description": """
Runtime Control
===============

Provides administrators with a small, authenticated control surface for the
deployment that serves the current database. The central control plane owns
the operation; this module only requests it and shows the transition page.
    """,
    "author": "Ordomatics",
    "license": "LGPL-3",
    "depends": ["base", "web"],
    "data": ["security/runtime_control_security.xml", "views/runtime_control_templates.xml"],
    "installable": True,
    "auto_install": False,
}
