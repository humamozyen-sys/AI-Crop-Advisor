"""
Image storage abstraction.

STORAGE_BACKEND=local  →  files written to LOCAL_STORAGE_PATH, served as /images/*
STORAGE_BACKEND=s3     →  files written to S3 / MinIO bucket
"""

import asyncio
import logging
import os
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

import aiofiles

logger = logging.getLogger(__name__)

_MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
_MAX_FILE_BYTES = 8 * 1024 * 1024  # 8 MB hard limit


def _content_type(filename: str) -> str:
    return _MIME_MAP.get(Path(filename).suffix.lower(), "image/jpeg")


def _unique_key(original_filename: str) -> str:
    ext = Path(original_filename).suffix.lower()
    return f"{uuid.uuid4().hex}{ext}"


def validate_image(content: bytes, filename: str) -> None:
    """Raise ValueError for oversized or unrecognised file types."""
    if len(content) > _MAX_FILE_BYTES:
        raise ValueError(f"Image exceeds 8 MB limit: {filename}")

    # Magic-byte check for the four supported formats
    magic: dict[bytes, str] = {
        b"\xff\xd8\xff": "jpeg",
        b"\x89PNG": "png",
        b"RIFF": "webp",   # RIFF....WEBP
        b"GIF8": "gif",
    }
    for header in magic:
        if content[: len(header)] == header:
            return
    # WEBP has RIFF at 0 and WEBP at 8
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return
    raise ValueError(f"Unrecognised or unsupported image format: {filename}")


# ── Abstract base ─────────────────────────────────────────────────────────────

class StorageBackend(ABC):
    @abstractmethod
    async def save(self, content: bytes, original_filename: str) -> tuple[str, str]:
        """Persist *content* and return (storage_key, content_type)."""

    @abstractmethod
    async def public_url(self, storage_key: str) -> str:
        """Return a URL/path that can be used to retrieve the image."""


# ── Local filesystem ──────────────────────────────────────────────────────────

class LocalStorageBackend(StorageBackend):
    def __init__(self, base_path: str) -> None:
        self._base = Path(base_path)
        self._base.mkdir(parents=True, exist_ok=True)

    async def save(self, content: bytes, original_filename: str) -> tuple[str, str]:
        key = _unique_key(original_filename)
        dest = self._base / key
        async with aiofiles.open(dest, "wb") as fh:
            await fh.write(content)
        logger.debug("Saved image locally: %s (%d bytes)", key, len(content))
        return key, _content_type(original_filename)

    async def public_url(self, storage_key: str) -> str:
        return f"/images/{storage_key}"


# ── S3 / MinIO ────────────────────────────────────────────────────────────────

class S3StorageBackend(StorageBackend):
    def __init__(
        self,
        bucket: str,
        endpoint_url: str | None,
        access_key: str,
        secret_key: str,
        region: str,
    ) -> None:
        import boto3

        self._bucket = bucket
        self._endpoint = endpoint_url
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
        )
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except Exception:
            try:
                self._client.create_bucket(Bucket=self._bucket)
                logger.info("Created S3 bucket: %s", self._bucket)
            except Exception as exc:
                logger.warning("Could not create bucket %s: %s", self._bucket, exc)

    async def save(self, content: bytes, original_filename: str) -> tuple[str, str]:
        key = _unique_key(original_filename)
        ct = _content_type(original_filename)

        def _upload() -> None:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=content,
                ContentType=ct,
            )

        await asyncio.to_thread(_upload)
        logger.debug("Saved image to S3: %s (%d bytes)", key, len(content))
        return key, ct

    async def public_url(self, storage_key: str) -> str:
        if self._endpoint:
            # MinIO / custom endpoint — build a direct URL
            return f"{self._endpoint.rstrip('/')}/{self._bucket}/{storage_key}"
        # AWS S3
        return f"https://{self._bucket}.s3.amazonaws.com/{storage_key}"


# ── Factory ───────────────────────────────────────────────────────────────────

def get_storage_backend() -> StorageBackend:
    backend = os.getenv("STORAGE_BACKEND", "local").lower()

    if backend == "s3":
        return S3StorageBackend(
            bucket=os.getenv("S3_BUCKET", "crop-advisor-images"),
            endpoint_url=os.getenv("S3_ENDPOINT_URL"),
            access_key=os.getenv("S3_ACCESS_KEY", ""),
            secret_key=os.getenv("S3_SECRET_KEY", ""),
            region=os.getenv("S3_REGION", "us-east-1"),
        )

    return LocalStorageBackend(
        base_path=os.getenv("LOCAL_STORAGE_PATH", "./app/storage/images")
    )
