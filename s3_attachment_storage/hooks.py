import json
import logging
import os

_logger = logging.getLogger(__name__)

# Odoo finds a file through the code its store_fname starts with (s3://...),
# so a code keeps naming the same bucket for good: s3 is the one a deployment
# started on, own the customer's bucket it switched to later.
STORAGES = {
    "s3": {"name": "DigitalOcean Spaces", "env": "AWS"},
    "own": {"name": "Own bucket", "env": "OWN_S3"},
}
DEFAULT_FORCE_DB_RULES = '{"image/": 51200, "application/javascript": 0, "text/css": 0}'


def _configured(code):
    """The storage's bucket and option template from the pod's env, or None."""
    prefix = STORAGES[code]["env"]
    bucket = os.environ.get(f"{prefix}_BUCKETNAME", "").strip()
    if not bucket:
        return None
    # Referenced, never written: fs_storage substitutes them from the env.
    options = {
        "key": f"${prefix}_ACCESS_KEY_ID",
        "secret": f"${prefix}_SECRET_ACCESS_KEY",
        "client_kwargs": {
            "endpoint_url": f"${prefix}_ENDPOINT_URL",
            "region_name": f"${prefix}_REGION",
        },
    }
    return bucket, json.dumps(options)


def _with_env_defaults(Storage, vals):
    """Up to 19.0 server_environment backs each of these fields with an
    x_<field>_env_default shadow, and writing only the plain field doesn't
    reliably persist; 20.0 dropped server_environment."""
    shadows = {
        f"x_{field}_env_default": value for field, value in vals.items()
        if f"x_{field}_env_default" in Storage._fields
    }
    return {**vals, **shadows}


def run_bootstrap(env):
    """Routes attachments to object storage: one fs.storage per bucket the pod
    is given, the one FS_DEFAULT_STORAGE names (s3 unless set) taking new files.
    A storage given no bucket any more is left as it is, so its files stay
    readable."""
    if env.get("fs.storage") is None:
        return
    Storage = env["fs.storage"].sudo()

    configured = {code: _configured(code) for code in STORAGES}
    configured = {code: found for code, found in configured.items() if found}
    if not configured:
        _logger.info("s3_attachment_storage: no bucket set — skipping")
        return

    default = os.environ.get("FS_DEFAULT_STORAGE", "").strip() or "s3"
    if default not in configured:
        default = next(iter(configured))
    # Deployments override which mimetypes stay in Postgres; the default keeps
    # small images and web assets out of S3 so page loads don't round-trip.
    force_db_rules = os.environ.get("FS_FORCE_DB_RULES", "").strip() or DEFAULT_FORCE_DB_RULES

    # fs_attachment allows one default at a time, and the old one may be a
    # storage no longer given a bucket. Not stored up to 19.0, so not searchable.
    Storage.search([("code", "!=", default)]).filtered("use_as_default_for_attachments").write(
        _with_env_defaults(Storage, {"use_as_default_for_attachments": False,
                                     "force_db_for_default_attachment_rules": False}))
    for code in sorted(configured, key=lambda c: c == default):
        bucket, options = configured[code]
        is_default = code == default
        vals = _with_env_defaults(Storage, {
            "protocol": "s3",
            "directory_path": bucket,
            "optimizes_directory_path": True,
            "eval_options_from_env": True,
            "options": options,
            "use_as_default_for_attachments": is_default,
            "force_db_for_default_attachment_rules": force_db_rules if is_default else False,
        })
        storage = Storage.search([("code", "=", code)], limit=1)
        if storage:
            storage.write(vals)
        else:
            Storage.create({"name": STORAGES[code]["name"], "code": code, **vals})
        _logger.info("s3_attachment_storage: %s storage on %s%s",
                     code, bucket, " (default)" if is_default else "")

    # Some attachments (e.g. menu icons, language flags) are written by
    # Odoo's own XML data loader through a path that bypasses fs_attachment's
    # create() override, landing on local disk even with S3 active. Move
    # just those, into the default storage. Deliberately narrower than
    # ir.attachment.force_storage(): that also sweeps up db_datas-stored
    # attachments (small images/JS/CSS, intentionally kept in Postgres per
    # force_db_for_default_attachment_rules), and would move files already
    # in another bucket.
    Attachment = env["ir.attachment"].sudo()
    stray = Attachment.search([
        ("store_fname", "!=", False),
        ("store_fname", "not like", "%://%"),
        # ir.attachment's own _search() silently adds res_field=False to
        # any domain that doesn't mention res_field — without this, field
        # attachments (menu icons, language flags: exactly what needs
        # catching here) would be excluded.
        "|", ("res_field", "=", False), ("res_field", "!=", False),
    ])
    for att in stray:
        att._move_attachment_to_store()


def post_init_hook(env):
    run_bootstrap(env)
