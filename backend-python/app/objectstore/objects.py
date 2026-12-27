import io
from datetime import datetime

from minio import Minio

from app.core.errors import fail, require
from app.core.settings import TOKEN
from app.core.values import public, sha, uid
from app.store.mysql import db

BUCKET = "xzxg-shop-assets"


def store():
    return Minio(
        "127.0.0.1:19000",
        access_key="xzxglocal",
        secret_key=sha("s3-" + TOKEN),
        secure=False,
        region="us-east-1",
    )


def save_file(aid, name, mime, raw):
    client = store()
    key = uid("file")
    obj = "uploads/" + aid + "/" + key
    if not client.bucket_exists(BUCKET):
        client.make_bucket(BUCKET)
    client.put_object(BUCKET, obj, io.BytesIO(raw), len(raw), content_type=mime)
    fields = dict(
        file_id=key,
        account_id=aid,
        object_key=obj,
        url="/api/v1/files/" + key,
        mime_type=mime,
        size_bytes=len(raw),
        content_hash=sha(raw),
        storage_provider="minio",
        source_url="",
        created_at=datetime.now(),
    )
    with db() as d:
        d.insert("stored_files", **fields)
    return public(fields)


def file_bytes(a, key, obj=False):
    with db() as d:
        f = require(
            d.one(
                "select * from stored_files where "
                + ("object_key" if obj else "file_id")
                + "=%s",
                key,
            )
        )
    if a["role"] != "admin" and f["account_id"] != a["account_id"]:
        fail("forbidden", "无权读取文件", 403)
    stream = store().get_object(BUCKET, f["object_key"])
    try:
        return stream.read(), f["mime_type"]
    finally:
        stream.close()
        stream.release_conn()
