import os
from unittest.mock import patch

from odoo.tests.common import TransactionCase

from ..hooks import run_bootstrap

PLATFORM = {"AWS_BUCKETNAME": "acme-prod", "AWS_ENDPOINT_URL": "https://r2.example",
            "AWS_REGION": "auto"}
OWN = {"OWN_S3_BUCKETNAME": "theirs/acme-prod", "OWN_S3_ENDPOINT_URL": "https://s3.example",
       "OWN_S3_REGION": "eu-west-1"}


class TestBootstrap(TransactionCase):

    def _run(self, **env):
        clean = {k: v for k, v in os.environ.items()
                 if not k.startswith(("AWS_", "OWN_S3_", "FS_DEFAULT_STORAGE"))}
        Attachment = type(self.env["ir.attachment"])
        # Moving a file reaches the bucket; these check only what is configured.
        with patch.dict(os.environ, {**clean, **env}, clear=True), \
                patch.object(Attachment, "_move_attachment_to_store", autospec=True) as move:
            run_bootstrap(self.env)
        self.moved = self.env["ir.attachment"].browse([call.args[0].id for call in move.call_args_list])
        return {s.code: s for s in self.env["fs.storage"].search([("code", "in", ("s3", "own"))])}

    def test_the_platform_bucket_alone_is_the_default(self):
        storages = self._run(**PLATFORM)

        self.assertEqual(list(storages), ["s3"])
        self.assertTrue(storages["s3"].use_as_default_for_attachments)
        self.assertEqual(storages["s3"].directory_path, "acme-prod")

    def test_switching_to_an_own_bucket_keeps_the_platform_one_readable(self):
        self._run(**PLATFORM)

        storages = self._run(**PLATFORM, **OWN, FS_DEFAULT_STORAGE="own")

        self.assertTrue(storages["own"].use_as_default_for_attachments)
        self.assertEqual(storages["own"].directory_path, "theirs/acme-prod")
        self.assertIn("$OWN_S3_ACCESS_KEY_ID", storages["own"].options)
        self.assertFalse(storages["s3"].use_as_default_for_attachments)
        self.assertEqual(storages["s3"].directory_path, "acme-prod")
        # Small images stay in Postgres only by the default storage's rules.
        self.assertTrue(storages["own"].force_db_for_default_attachment_rules)
        self.assertFalse(storages["s3"].force_db_for_default_attachment_rules)

    def test_switching_back_makes_the_platform_bucket_the_default_again(self):
        self._run(**PLATFORM, **OWN, FS_DEFAULT_STORAGE="own")

        storages = self._run(**PLATFORM, **OWN)

        self.assertTrue(storages["s3"].use_as_default_for_attachments)
        self.assertFalse(storages["own"].use_as_default_for_attachments)

    def test_a_storage_given_no_bucket_any_more_is_kept(self):
        self._run(**PLATFORM, **OWN, FS_DEFAULT_STORAGE="own")

        storages = self._run(**PLATFORM)

        self.assertIn("own", storages)
        self.assertTrue(storages["s3"].use_as_default_for_attachments)

    def test_a_default_without_a_bucket_falls_back_to_the_one_given(self):
        storages = self._run(**PLATFORM, FS_DEFAULT_STORAGE="own")

        self.assertTrue(storages["s3"].use_as_default_for_attachments)
        self.assertNotIn("own", storages)

    def test_only_files_on_local_disk_are_moved(self):
        local, in_s3, in_own = self.env["ir.attachment"].create(
            [{"name": n, "raw": b"x", "type": "binary"} for n in ("local", "s3", "own")])
        # Written straight to the column, as a file already in a bucket reads.
        self.env.cr.execute(
            "UPDATE ir_attachment SET store_fname = CASE id WHEN %s THEN 'ab/cdef' "
            "WHEN %s THEN 's3://acme-prod/ab/cdef' ELSE 'own://theirs/ab/cdef' END "
            "WHERE id IN %s", (local.id, in_s3.id, tuple((local | in_s3 | in_own).ids)))
        self.env["ir.attachment"].invalidate_model(["store_fname"])

        self._run(**PLATFORM, **OWN, FS_DEFAULT_STORAGE="own")

        self.assertIn(local, self.moved)
        self.assertNotIn(in_s3, self.moved)
        self.assertNotIn(in_own, self.moved)
