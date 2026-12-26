"""Almacenamiento privado de XML/PDF. Acceso solo con URLs firmadas (TTL ≤ 10 min).

- s3: Cloudflare R2 / AWS S3 / MinIO (presigned URLs nativas).
- local: disco del servidor + URL firmada HMAC-SHA256 servida por /api/files (desarrollo).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import time
from pathlib import Path
from urllib.parse import urlencode

from ..config import settings


def _ttl() -> int:
    return min(settings.SIGNED_URL_TTL_SECONDS, 600)


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("Ruta inválida")
        return p

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(p.write_bytes, data)

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def signed_url(self, key: str, filename: str, api_base: str) -> str:
        exp = int(time.time()) + _ttl()
        sig = sign_local(key, exp, filename)
        return f"{api_base}{settings.API_PREFIX}/files?{urlencode({'key': key, 'exp': exp, 'name': filename, 'sig': sig})}"


def sign_local(key: str, exp: int, filename: str) -> str:
    msg = f"{key}|{exp}|{filename}".encode()
    return hmac.new(settings.JWT_SECRET.encode(), msg, hashlib.sha256).hexdigest()


def verify_local(key: str, exp: int, filename: str, sig: str) -> bool:
    if exp < time.time() or exp > time.time() + 600:
        return False
    return hmac.compare_digest(sign_local(key, exp, filename), sig)


class S3Storage:
    def __init__(self):
        import boto3
        from botocore.config import Config

        self.bucket = settings.S3_BUCKET

        def make(endpoint):
            return boto3.client(
                "s3", endpoint_url=endpoint, aws_access_key_id=settings.S3_ACCESS_KEY,
                aws_secret_access_key=settings.S3_SECRET_KEY, region_name=settings.S3_REGION,
                config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
            )

        self.client = make(settings.S3_ENDPOINT_URL)
        self.signer = make(settings.S3_PUBLIC_ENDPOINT_URL) if settings.S3_PUBLIC_ENDPOINT_URL else self.client

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(self.client.put_object, Bucket=self.bucket, Key=key, Body=data,
                                ContentType=content_type)

    async def get(self, key: str) -> bytes:
        obj = await asyncio.to_thread(self.client.get_object, Bucket=self.bucket, Key=key)
        return await asyncio.to_thread(obj["Body"].read)

    async def exists(self, key: str) -> bool:
        try:
            await asyncio.to_thread(self.client.head_object, Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    def signed_url(self, key: str, filename: str, api_base: str) -> str:
        return self.signer.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key,
                    "ResponseContentDisposition": f'attachment; filename="{filename}"'},
            ExpiresIn=_ttl(),
        )


_storage = None


def get_storage():
    global _storage
    if _storage is None:
        _storage = S3Storage() if settings.STORAGE_BACKEND == "s3" else LocalStorage(settings.LOCAL_STORAGE_DIR)
    return _storage
