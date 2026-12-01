import odoo
from odoo import http
from odoo.addons.web.controllers.database import Database
from odoo.http import request

# Reloads "/", not itself: on the site that takes this address over, this path
# is the selector again. Not a 503, which the ingress answers in our place.
PAGE = """<!doctype html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="refresh" content="15;url=/">
  <title>Pas encore de site · No site yet</title>
  <style>
    body { margin: 0; min-height: 100vh; display: grid; place-items: center;
           font-family: system-ui, sans-serif; background: #f6f6f8; color: #222; }
    main { max-width: 32rem; padding: 2rem; text-align: center; }
    h1 { font-size: 1.4rem; margin: 0 0 .5rem; }
    p { margin: .25rem 0; color: #555; }
    @media (prefers-color-scheme: dark) { body { background: #16161a; color: #eee; } p { color: #aaa; } }
  </style>
</head>
<body>
  <main>
    <h1>Pas encore de site ici</h1>
    <p>Si vous venez de le créer, il se prépare : cette page se recharge toute seule.</p>
    <p lang="en">No site here yet. If you just created it, it is being prepared: this page reloads by itself.</p>
  </main>
</body>
</html>
"""


class DatabaseSelector(Database):
    @http.route()
    def selector(self, **kw):
        # With the list off there is nothing to choose: a name nothing serves.
        if odoo.tools.config['list_db'] or request.db:
            return super().selector(**kw)
        return request.make_response(PAGE, headers=[
            ('Content-Type', 'text/html; charset=utf-8'), ('Cache-Control', 'no-store'),
            ('X-Robots-Tag', 'noindex')], status=404)
