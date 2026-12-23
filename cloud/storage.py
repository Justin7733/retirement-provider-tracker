"""Keep the untouched government files in S3 (Amazon's file storage)."""
import hashlib, os

import boto3

PREFIX = "form5500/"


def save(bucket, path, name, year, client=None):
    """Upload one file unless the same content is already there. Returns 'uploaded' or 'unchanged'."""
    s3 = client or boto3.client("s3")
    key = f"{PREFIX}{int(year)}/{name}.zip"
    with open(path, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    found = s3.list_objects_v2(Bucket=bucket, Prefix=key).get("Contents", [])
    if any(o["Key"] == key for o in found):
        if s3.head_object(Bucket=bucket, Key=key)["Metadata"].get("sha256") == digest:
            return "unchanged"
    s3.upload_file(path, bucket, key, ExtraArgs={"ServerSideEncryption": "AES256", "Metadata": {"sha256": digest}})
    stored = s3.head_object(Bucket=bucket, Key=key)["ContentLength"]
    if stored != os.path.getsize(path):
        raise IOError(f"{key}: S3 has {stored} bytes, expected {os.path.getsize(path)}")
    return "uploaded"
