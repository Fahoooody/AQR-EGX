"""A small object-store interface: one private bucket in the cloud, a plain directory in tests.

Only five operations are needed — get, put, delete, stat, list — and only one of them is subtle: ``put`` can be made
conditional on the object's generation. That single precondition is what stops two executions from owning the state at
the same time, so it is part of the interface rather than an implementation detail.

The GCS implementation imports ``google.cloud.storage`` lazily. Nothing in this repository's own test suite or local
app needs it, and the local application must not grow a cloud dependency just because the job exists.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


class StoreConflict(RuntimeError):
    """A conditional write lost: the object existed (or its generation moved) when the caller expected otherwise."""


class StoreError(RuntimeError):
    """The store could not be reached or could not satisfy the request."""


@dataclass(frozen=True)
class ObjectInfo:
    name: str
    size: int
    generation: int | None = None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class RemoteStore:
    """What the job needs from durable storage. Names are relative and use forward slashes."""

    def get(self, name: str, dest: Path) -> ObjectInfo | None:
        raise NotImplementedError

    def put(self, src: Path, name: str, *, if_generation_match: int | None = None) -> ObjectInfo:
        raise NotImplementedError

    def delete(self, name: str, *, if_generation_match: int | None = None) -> None:
        raise NotImplementedError

    def stat(self, name: str) -> ObjectInfo | None:
        raise NotImplementedError

    def list(self, prefix: str = "") -> Iterator[ObjectInfo]:
        raise NotImplementedError

    # Convenience wrappers, implemented once in terms of the five operations above.
    def read_bytes(self, name: str) -> bytes | None:
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "object"
            if self.get(name, dest) is None:
                return None
            return dest.read_bytes()

    def read_json(self, name: str) -> dict | None:
        payload = self.read_bytes(name)
        if payload is None:
            return None
        return json.loads(payload.decode("utf-8"))

    def write_json(self, name: str, value: dict, *, if_generation_match: int | None = None) -> ObjectInfo:
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "object.json"
            src.write_text(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
            return self.put(src, name, if_generation_match=if_generation_match)


class LocalDirStore(RemoteStore):
    """A directory that behaves like the bucket. For tests, and for a dry run against a mounted folder.

    Generations are kept in a sidecar ``<name>.gen`` file. This is not a distributed lock and is not claimed to be one;
    it exists so the lease logic can be exercised without a cloud account.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise StoreError(f"object name escapes the store root: {name}")
        return path

    def _generation(self, path: Path) -> int:
        sidecar = path.with_name(path.name + ".gen")
        if not sidecar.is_file():
            return 1 if path.is_file() else 0
        try:
            return int(sidecar.read_text(encoding="utf-8").strip() or 0)
        except ValueError:
            return 0

    def get(self, name: str, dest: Path) -> ObjectInfo | None:
        path = self._path(name)
        if not path.is_file():
            return None
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        return ObjectInfo(name=name, size=path.stat().st_size, generation=self._generation(path))

    def put(self, src: Path, name: str, *, if_generation_match: int | None = None) -> ObjectInfo:
        path = self._path(name)
        current = self._generation(path)
        if if_generation_match is not None:
            # Generation 0 means "create only", exactly as in GCS: it asks that the object be absent, not that no
            # object of this name ever existed. Any other value must equal the generation now in the store.
            if if_generation_match == 0:
                if path.is_file():
                    raise StoreConflict(f"{name}: already exists (create-only precondition)")
            elif current != if_generation_match:
                raise StoreConflict(f"{name}: expected generation {if_generation_match}, found {current}")
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, path)
        generation = current + 1
        path.with_name(path.name + ".gen").write_text(str(generation), encoding="utf-8")
        return ObjectInfo(name=name, size=path.stat().st_size, generation=generation)

    def delete(self, name: str, *, if_generation_match: int | None = None) -> None:
        path = self._path(name)
        current = self._generation(path)
        if if_generation_match is not None and current != if_generation_match:
            raise StoreConflict(f"{name}: expected generation {if_generation_match}, found {current}")
        if path.is_file():
            path.unlink()
        # The generation counter is deliberately kept: a deleted name that comes back must not reuse a generation
        # number, or a stale holder could delete a newer object with what looks like its own generation. GCS behaves
        # this way, and the lease depends on it.

    def stat(self, name: str) -> ObjectInfo | None:
        path = self._path(name)
        if not path.is_file():
            return None
        return ObjectInfo(name=name, size=path.stat().st_size, generation=self._generation(path))

    def list(self, prefix: str = "") -> Iterator[ObjectInfo]:
        prefix = prefix.strip("/")
        for path in sorted(self.root.resolve().rglob("*")):
            if not path.is_file() or path.name.endswith(".gen"):
                continue
            name = path.relative_to(self.root.resolve()).as_posix()
            if prefix and not (name == prefix or name.startswith(prefix + "/")):
                continue
            yield ObjectInfo(name=name, size=path.stat().st_size, generation=self._generation(path))


class GcsStore(RemoteStore):
    """A private Cloud Storage bucket, addressed with an optional prefix.

    Credentials come from the runtime (the job's service account). No key file is read, and no credential is ever
    written into the repository or the container image.
    """

    def __init__(self, bucket: str, prefix: str = ""):
        try:
            from google.cloud import storage            # noqa: PLC0415  (deliberately optional at import time)
        except ImportError as exc:                       # pragma: no cover - the cloud image installs it
            raise StoreError("google-cloud-storage is not installed in this runtime") from exc
        self._client = storage.Client()
        self._bucket = self._client.bucket(bucket)
        self.bucket_name = bucket
        self.prefix = prefix.strip("/")

    def _name(self, name: str) -> str:
        name = name.lstrip("/")
        return f"{self.prefix}/{name}" if self.prefix else name

    def _blob(self, name: str):
        return self._bucket.blob(self._name(name))

    def get(self, name: str, dest: Path) -> ObjectInfo | None:
        from google.api_core.exceptions import NotFound
        blob = self._blob(name)
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        try:
            blob.download_to_filename(str(dest))
        except NotFound:
            return None
        return ObjectInfo(name=name, size=Path(dest).stat().st_size, generation=blob.generation)

    def put(self, src: Path, name: str, *, if_generation_match: int | None = None) -> ObjectInfo:
        from google.api_core.exceptions import PreconditionFailed
        blob = self._blob(name)
        try:
            blob.upload_from_filename(str(src), if_generation_match=if_generation_match)
        except PreconditionFailed as exc:
            raise StoreConflict(f"{name}: precondition failed (generation {if_generation_match})") from exc
        return ObjectInfo(name=name, size=Path(src).stat().st_size, generation=blob.generation)

    def delete(self, name: str, *, if_generation_match: int | None = None) -> None:
        from google.api_core.exceptions import NotFound, PreconditionFailed
        blob = self._blob(name)
        try:
            blob.delete(if_generation_match=if_generation_match)
        except NotFound:
            return
        except PreconditionFailed as exc:
            raise StoreConflict(f"{name}: precondition failed (generation {if_generation_match})") from exc

    def stat(self, name: str) -> ObjectInfo | None:
        from google.api_core.exceptions import NotFound
        blob = self._blob(name)
        try:
            blob.reload()
        except NotFound:
            return None
        return ObjectInfo(name=name, size=int(blob.size or 0), generation=blob.generation)

    def list(self, prefix: str = "") -> Iterator[ObjectInfo]:
        full = self._name(prefix) if prefix else (self.prefix or None)
        for blob in self._client.list_blobs(self._bucket, prefix=full):
            name = blob.name[len(self.prefix) + 1:] if self.prefix and blob.name.startswith(self.prefix + "/") else blob.name
            yield ObjectInfo(name=name, size=int(blob.size or 0), generation=blob.generation)


def store_from_env(env: dict[str, str]) -> RemoteStore:
    """``AQR_STATE_BUCKET`` (and optional ``AQR_STATE_PREFIX``) select GCS; ``AQR_STATE_DIR`` selects a directory."""
    directory = env.get("AQR_STATE_DIR")
    if directory:
        return LocalDirStore(Path(directory))
    bucket = env.get("AQR_STATE_BUCKET")
    if not bucket:
        raise StoreError("no durable state configured: set AQR_STATE_BUCKET (or AQR_STATE_DIR for a dry run)")
    return GcsStore(bucket, env.get("AQR_STATE_PREFIX", ""))
