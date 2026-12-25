{
    "name": "Ordomatics SMS Relay",
    "version": "18.0.1.0.0",
    "category": "Technical",
    "summary": "Sends Odoo's SMS through the Ordomatics platform, under the sender name the company registered",
    "author": "Ordomatics",
    "license": "LGPL-3",
    "depends": ["sms"],
    "external_dependencies": {"python": ["requests"]},
    "data": ["views/res_config_settings_views.xml"],
    "installable": True,
    "auto_install": False,
}
