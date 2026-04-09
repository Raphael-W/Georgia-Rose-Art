import os
import sys
import io
import tarfile
import logging
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv
import boto3
from botocore.config import Config


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

INSTANCE_DIR = BASE_DIR / "instance"
KEEP_BACKUPS = 7  # number of old backups to retain in the bucket

EXCLUDED_SUFFIXES = {".webp"}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [backup_to_r2] %(levelname)s %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _is_excluded(path: Path) -> bool:
    name = path.name
    return any(name.endswith(suffix) for suffix in EXCLUDED_SUFFIXES)


def build_archive() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tar:
        for item in INSTANCE_DIR.rglob("*"):
            if item.is_file() and not _is_excluded(item):
                arcname = item.relative_to(BASE_DIR)
                tar.add(item, arcname=str(arcname))
    return buf.getvalue()


def get_r2_client():
    account_id = os.environ["R2_ACCOUNT_ID"]
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4"),
        region_name="auto",
    )


def list_backups(client, bucket: str) -> list[str]:
    """Return backup object keys sorted oldest-first."""
    paginator = client.get_paginator("list_objects_v2")
    keys = []
    for page in paginator.paginate(Bucket=bucket, Prefix="backup_"):
        for obj in page.get("Contents", []):
            keys.append(obj["Key"])
    return sorted(keys)


def prune_old_backups(client, bucket: str, keep: int) -> None:
    keys = list_backups(client, bucket)
    to_delete = keys[: max(0, len(keys) - keep)]
    for key in to_delete:
        client.delete_object(Bucket=bucket, Key=key)
        log.info("Deleted old backup: %s", key)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    bucket = os.environ["R2_BUCKET_NAME"]
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
    object_key = f"backup_{timestamp}.tar.gz"

    log.info("Building archive from %s (excluding derived .webp thumbnails)…", INSTANCE_DIR)
    data = build_archive()
    size_mb = len(data) / 1024 / 1024
    log.info("Archive size: %.1f MB", size_mb)

    client = get_r2_client()

    log.info("Uploading %s to bucket '%s'…", object_key, bucket)
    client.put_object(
        Bucket=bucket,
        Key=object_key,
        Body=data,
        ContentType="application/gzip",
    )
    log.info("Upload complete.")

    prune_old_backups(client, bucket, keep=KEEP_BACKUPS)
    log.info("Done. Kept %d most recent backups.", KEEP_BACKUPS)


if __name__ == "__main__":
    missing = [
        k
        for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME")
        if not os.getenv(k)
    ]
    if missing:
        log.error("Missing required environment variables: %s", ", ".join(missing))
        sys.exit(1)

    main()
