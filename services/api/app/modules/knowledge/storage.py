"""P3-01: local object store. Keys are <tenant_id>/<sha256>; no user input forms a path."""

import hashlib
import os
import re
import uuid
from pathlib import Path

_KEY = re.compile(r"^[0-9a-f-]{36}/[0-9a-f]{64}$")


class ObjectStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "objects"

    def _path(self, key: str) -> Path:
        if not _KEY.fullmatch(key):
            raise ValueError("invalid object key")
        return self.root / key

    def put(self, tenant_id: uuid.UUID, data: bytes) -> tuple[str, str]:
        sha = hashlib.sha256(data).hexdigest()
        key = f"{tenant_id}/{sha}"
        path = self._path(key)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, path)  # atomic: readers never see a partial object
        return key, sha

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def path(self, key: str) -> Path:
        return self._path(key)

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
