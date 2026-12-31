"""PostgreSQL owns originals. A private S3-compatible cache serves validated derivatives."""

from functools import lru_cache
from hashlib import sha256
import logging
from django.conf import settings
from django.db import transaction


class DatabaseStore:
    @staticmethod
    def put(t, h, raw, preview):
        from .core import db

        db(
            "INSERT INTO blob(t,hash,bytes,preview) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            t,
            h,
            raw,
            preview,
        )


class PreviewStore:
    bucket = "studio-private-previews"

    def __init__(self):
        import boto3
        from botocore.config import Config

        self.client = boto3.client(
            "s3",
            endpoint_url="http://127.0.0.1:19090",
            region_name="us-east-1",
            aws_access_key_id="studio",
            aws_secret_access_key=settings.ENV.get(
                "STORAGE_PASSWORD", settings.ENV["DB_PASSWORD"]
            ),
            config=Config(
                connect_timeout=2,
                read_timeout=3,
                retries={"max_attempts": 1},
                proxies={},
                s3={"addressing_style": "path"},
            ),
        )

    def ensure(self):
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except self.client.exceptions.ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                raise
            self.client.create_bucket(Bucket=self.bucket)

    @staticmethod
    def path(row):
        return f"{row['t']}/{row['b']}/{row['hash']}/{row['preview_hash']}.png"

    def put(self, row):
        self.client.put_object(
            Bucket=self.bucket,
            Key=self.path(row),
            Body=row["preview"],
            ContentType="image/png",
        )

    def get(self, row):
        body = self.client.get_object(Bucket=self.bucket, Key=self.path(row))["Body"]
        try:
            data = body.read(len(row["preview"]) + 1)
        finally:
            body.close()
        if sha256(data).hexdigest() != row["preview_hash"]:
            raise ValueError("preview digest mismatch")
        return data


@lru_cache
def cache():
    store = PreviewStore()
    store.ensure()
    return store


def drain_previews(t, b):
    """Retry idempotent cache deletes after commit, including after worker restart."""
    from .core import db, scope

    if settings.ENV.get("PREVIEW_STORE") != "s3":
        return
    with transaction.atomic():
        scope(t, b)
        rows = db(
            """SELECT * FROM preview_purge WHERE due<=now()
            ORDER BY due LIMIT 8 FOR UPDATE SKIP LOCKED"""
        )
        for row in rows:
            key = (t, b, row["hash"], row["preview_hash"])
            try:
                store = cache()
                store.client.delete_object(Bucket=store.bucket, Key=store.path(row))
            except Exception:
                logging.warning("Preview purge pending")
                db(
                    """UPDATE preview_purge SET attempts=attempts+1,
                    due=now()+interval '30 seconds'*power(2,least(attempts,7))
                    WHERE (t,b,hash,preview_hash)=(%s,%s,%s,%s)""",
                    *key,
                )
                break
            db(
                "DELETE FROM preview_purge WHERE (t,b,hash,preview_hash)=(%s,%s,%s,%s)",
                *key,
            )


def preview(row):
    # The caller must have checked current ownership, quarantine and rights.
    # Populate only after commit, so temporary private imports never enter S3.
    if settings.ENV.get("PREVIEW_STORE", "postgres") != "s3":
        return row["preview"]
    try:
        return cache().get(row)
    except Exception:

        def populate():
            try:
                cache().put(row)
            except Exception:
                logging.warning("Preview cache unavailable")

        transaction.on_commit(populate)
        return row["preview"]
