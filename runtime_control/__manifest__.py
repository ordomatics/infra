{
    "name": "Runtime Control",
    "version": "18.0.1.4.0",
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
    "assets": {
        "web.assets_backend": [
            "runtime_control/static/src/js/runtime_control.js",
            "runtime_control/static/src/xml/runtime_control.xml",
            "runtime_control/static/src/scss/runtime_control.scss",
        ],
        "web.assets_frontend": [
            "runtime_control/static/src/scss/runtime_control_page.scss",
        ],
    },
    "installable": True,
    "auto_install": False,
}
