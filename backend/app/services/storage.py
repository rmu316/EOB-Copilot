"""Storage abstraction: local filesystem (dev) vs S3-compatible (prod).

Why abstract this? Every modern PaaS (Fly, Render, Railway, Cloud Run,
App Runner) has an ephemeral filesystem. Uploaded EOBs that we later
need during the async pipeline must live on durable storage.

This module exposes a single `Storage` interface with two backends:

  * `LocalStorage`  — writes under `settings.uploads_dir`. Fine for
    development and for single-node self-hosted setups with a mounted
    volume.
  * `S3Storage`     — works with AWS S3, Cloudflare R2, GCS (HMAC),
    MinIO, etc. Uses boto3 under the hood; sync calls are wrapped
    with `asyncio.to_thread` to stay cooperative in the event loop.

Callers persist the returned `StoredObject.key` on the `Job` row and
later use `storage.get_bytes(key)` to fetch the file in the worker.
"""
from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass
class StoredObject:
    key: str
    size: int
    content_type: str


class Storage(ABC):
    @abstractmethod
    async def put_bytes(
        self, key: str, data: bytes, content_type: str
    ) -> StoredObject: ...

    @abstractmethod
    async def get_bytes(self, key: str) -> bytes: ...

    @abstractmethod
    async def delete(self, key: str) -> None: ...


class LocalStorage(Storage):
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        # Prevent path traversal: reject keys with '..' segments.
        if ".." in Path(key).parts:
            raise ValueError(f"Invalid storage key: {key!r}")
        p = self.root / key
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    async def put_bytes(
        self, key: str, data: bytes, content_type: str
    ) -> StoredObject:
        path = self._path(key)
        await asyncio.to_thread(path.write_bytes, data)
        return StoredObject(key=key, size=len(data), content_type=content_type)

    async def get_bytes(self, key: str) -> bytes:
        path = self._path(key)
        return await asyncio.to_thread(path.read_bytes)

    async def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            await asyncio.to_thread(path.unlink)


class S3Storage(Storage):
    """S3-compatible storage via boto3.

    Works transparently with AWS S3, Cloudflare R2, MinIO, GCS (HMAC),
    Backblaze B2, etc. — any S3-compatible endpoint.
    """

    def __init__(
        self,
        bucket: str,
        region: str,
        endpoint_url: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
    ) -> None:
        import boto3  # imported lazily so local-only deploys don't need it

        self.bucket = bucket
        self._client = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint_url or None,
            aws_access_key_id=access_key or None,
            aws_secret_access_key=secret_key or None,
        )

    async def put_bytes(
        self, key: str, data: bytes, content_type: str
    ) -> StoredObject:
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )
        return StoredObject(key=key, size=len(data), content_type=content_type)

    async def get_bytes(self, key: str) -> bytes:
        resp = await asyncio.to_thread(
            self._client.get_object, Bucket=self.bucket, Key=key
        )
        body = resp["Body"]
        return await asyncio.to_thread(body.read)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(
            self._client.delete_object, Bucket=self.bucket, Key=key
        )


_storage_singleton: Storage | None = None


def get_storage() -> Storage:
    """Pick a backend based on `STORAGE_BACKEND`."""
    global _storage_singleton
    if _storage_singleton is not None:
        return _storage_singleton

    settings = get_settings()
    backend = (settings.storage_backend or "local").lower()
    if backend == "s3":
        if not settings.s3_bucket:
            raise RuntimeError("STORAGE_BACKEND=s3 but S3_BUCKET is not set")
        _storage_singleton = S3Storage(
            bucket=settings.s3_bucket,
            region=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url or None,
            access_key=settings.s3_access_key_id or None,
            secret_key=settings.s3_secret_access_key or None,
        )
        log.info("Storage backend: S3 bucket=%s", settings.s3_bucket)
    else:
        _storage_singleton = LocalStorage(settings.uploads_dir)
        log.info("Storage backend: local at %s", settings.uploads_dir)
    return _storage_singleton
