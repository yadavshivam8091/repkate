"""Object storage for external integration (browser-profile bundles). A swappable ``StoragePort`` (local / s3, by ``STORAGE_BACKEND``) with a thin"""

from __future__ import annotations

import asyncio
import os
import re
from contextlib import AbstractAsyncContextManager
from importlib import import_module
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseService
from repkate_backend.core.exceptions import AppError

if TYPE_CHECKING:
    from repkate_backend.core.config import Settings

_COMPONENT = re.compile(r"[A-Za-z0-9_-]+")


class StorageBackendError(AppError):
    """Raised when the underlying object store fails."""

    status_code = 502
    code = "storage_backend_error"


# ── StoragePort ───────────────────────────────────────────────────────────


@runtime_checkable
class StoragePort(Protocol):
    """Stores and retrieves opaque objects by key. Concrete backend chosen by
    ``STORAGE_BACKEND``; conformance enforced by mypy."""

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str:
        """Store ``data`` at ``key``; return the canonical object key."""
        ...

    async def get(self, key: str) -> bytes:
        """Fetch the object stored at ``key``."""
        ...

    async def presign(self, key: str, expires_sec: int) -> str:
        """Return a time-limited URL for direct download."""
        ...

    async def delete(self, key: str) -> bool:
        """Delete the object at ``key``."""
        ...


def _normalize_key(key: str) -> str:
    """Require a non-empty relative object key without traversal."""
    if not key or key.startswith("/") or "\\" in key:
        raise ValueError("Storage key must be a relative POSIX path")
    path = PurePosixPath(key)
    if any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError("Storage key contains an unsafe path component")
    return path.as_posix()


# ── Adapters ──────────────────────────────────────────────────────────────


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _read(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


class LocalStorageAdapter:
    """StoragePort backed by the local filesystem. Dev/test default."""

    def __init__(self, root_path: str) -> None:
        self._root = os.path.abspath(root_path)

    def _full_path(self, key: str) -> str:
        return os.path.join(self._root, _normalize_key(key))

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str:
        path = self._full_path(key)
        await asyncio.to_thread(_write, path, data)
        return _normalize_key(key)

    async def get(self, key: str) -> bytes:
        path = self._full_path(key)
        try:
            return await asyncio.to_thread(_read, path)
        except FileNotFoundError as exc:
            raise StorageBackendError(f"Object not found: {key}") from exc

    async def presign(self, key: str, expires_sec: int) -> str:
        return f"file://{self._full_path(key)}"

    async def delete(self, key: str) -> bool:
        path = self._full_path(key)
        try:
            await asyncio.to_thread(os.remove, path)
            return True
        except FileNotFoundError:
            return False


class _S3Client(Protocol):
    async def put_object(self, **kwargs: Any) -> object: ...
    async def get_object(self, **kwargs: Any) -> dict[str, Any]: ...
    async def delete_object(self, **kwargs: Any) -> object: ...
    async def generate_presigned_url(
        self, ClientMethod: str, Params: dict[str, str], ExpiresIn: int
    ) -> str: ...


class _S3Session(Protocol):
    def client(
        self, service_name: str, **kwargs: Any
    ) -> AbstractAsyncContextManager[_S3Client]: ...


class S3StorageAdapter:
    """StoragePort backed by Amazon S3 or MinIO. ``aioboto3`` imported lazily."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None = None,
        region_name: str = "us-east-1",
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        force_path_style: bool = True,
        session: _S3Session | None = None,
    ) -> None:
        if not bucket:
            raise ValueError("STORAGE_S3_BUCKET is required for S3 storage")
        self._bucket = bucket
        self._endpoint_url = endpoint_url
        self._region_name = region_name
        self._access_key_id = access_key_id
        self._secret_access_key = secret_access_key
        self._force_path_style = force_path_style
        self._session = session

    @property
    def _client_kwargs(self) -> dict[str, Any]:
        config = None
        if self._force_path_style:
            try:
                config_module = import_module("botocore.config")
            except ImportError as exc:  # pragma: no cover - provider extra missing.
                raise StorageBackendError("S3 storage requires the 's3' extra") from exc
            config = config_module.Config(s3={"addressing_style": "path"})
        return {
            "endpoint_url": self._endpoint_url,
            "region_name": self._region_name,
            "aws_access_key_id": self._access_key_id,
            "aws_secret_access_key": self._secret_access_key,
            "config": config,
        }

    def _session_or_import(self) -> _S3Session:
        if self._session is not None:
            return self._session
        try:
            import aioboto3
        except ImportError as exc:  # pragma: no cover - provider extra missing.
            raise StorageBackendError("S3 storage requires installing the 's3' extra") from exc
        self._session = aioboto3.Session()
        return self._session

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str:
        normalized_key = _normalize_key(key)
        kwargs: dict[str, Any] = {"Bucket": self._bucket, "Key": normalized_key, "Body": data}
        if content_type is not None:
            kwargs["ContentType"] = content_type
        async with self._session_or_import().client("s3", **self._client_kwargs) as client:
            await client.put_object(**kwargs)
        return normalized_key

    async def get(self, key: str) -> bytes:
        normalized_key = _normalize_key(key)
        try:
            async with self._session_or_import().client("s3", **self._client_kwargs) as client:
                response = await client.get_object(Bucket=self._bucket, Key=normalized_key)
                data = await response["Body"].read()
        except Exception as exc:
            raise StorageBackendError(f"Object not found: {normalized_key}") from exc
        if not isinstance(data, bytes):
            raise StorageBackendError(f"S3 object body was not bytes: {normalized_key}")
        return data

    async def presign(self, key: str, expires_sec: int) -> str:
        normalized_key = _normalize_key(key)
        async with self._session_or_import().client("s3", **self._client_kwargs) as client:
            url = await client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self._bucket, "Key": normalized_key},
                ExpiresIn=expires_sec,
            )
        if not isinstance(url, str):
            raise StorageBackendError("S3 presign did not return a URL")
        return url

    async def delete(self, key: str) -> bool:
        normalized_key = _normalize_key(key)
        async with self._session_or_import().client("s3", **self._client_kwargs) as client:
            await client.delete_object(Bucket=self._bucket, Key=normalized_key)
        return True


def build_storage(settings: Settings) -> StoragePort:
    """Build the storage adapter selected by ``settings.storage_backend``."""
    if settings.storage_backend == "s3":
        return S3StorageAdapter(
            bucket=settings.storage_s3_bucket,
            endpoint_url=settings.storage_s3_endpoint_url,
            region_name=settings.storage_s3_region,
            access_key_id=settings.storage_s3_access_key_id,
            secret_access_key=settings.storage_s3_secret_access_key,
            force_path_style=settings.storage_s3_force_path_style,
        )
    return LocalStorageAdapter(settings.storage_local_path)


# ── ObjectStore ───────────────────────────────────────────────────────────


class ObjectStore(BaseService):
    """Opaque blob storage over a swappable ``StoragePort``.

    Guided-login persists the **encrypted browser-profile bundle** here. Just
    ``store_opaque_object`` (write, returns a key) + ``get_opaque_object`` (read).
    """

    def __init__(self, storage: StoragePort) -> None:
        self._storage = storage

    async def store_opaque_object(
        self,
        *,
        namespace: str,
        data: bytes,
        filename: str,
        content_type: str | None = None,
    ) -> str:
        ns = self._safe_component(namespace)
        name = self._safe_filename(filename)
        key = f"{ns}/{new_id('artifact')}/{name}"
        return await self._storage.put(key, data, content_type)

    async def get_opaque_object(self, storage_key: str) -> bytes:
        return await self._storage.get(storage_key)

    @staticmethod
    def _safe_component(value: str) -> str:
        if not value or _COMPONENT.fullmatch(value) is None:
            raise StorageBackendError(f"invalid storage namespace: {value!r}")
        return value

    @staticmethod
    def _safe_filename(value: str) -> str:
        if not value or value in {".", ".."} or "/" in value or "\\" in value:
            raise StorageBackendError("filename must not contain path components")
        return value


def build_object_store(settings: Settings) -> ObjectStore:
    """Build the ObjectStore over the configured storage backend."""
    return ObjectStore(build_storage(settings))
