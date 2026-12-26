"""The secret store (SPEC 8.1, section 3, decision 0018): keys that people give the app, such as
an outside AI provider's API key. Never in the database, logs or browser.

One file per secret, under a folder only the API can open: <root>/<shop id>/<reference>, mode
0600. The database keeps only the reference, a random name. Values are never logged, and errors
name no value. The whole store is part of the encrypted backup (M5).
"""

import os
import re
import secrets
from pathlib import Path
from uuid import UUID

from app.core.config import get_settings

_REF = re.compile(r"^[A-Za-z0-9_-]{20,64}$")


class SecretStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, org_id: UUID, ref: str) -> Path | None:
        if not _REF.fullmatch(ref):
            return None
        return self.root / str(org_id) / ref

    def put(self, org_id: UUID, value: str) -> str:
        """Stores a value and returns its new reference."""
        folder = self.root / str(org_id)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        ref = secrets.token_urlsafe(24)
        path = folder / ref
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(value)
        return ref

    def read(self, org_id: UUID, ref: str | None) -> str | None:
        path = self._path(org_id, ref or "")
        if path is None or not path.is_file():
            return None
        return path.read_text(encoding="utf-8")

    def delete(self, org_id: UUID, ref: str | None) -> None:
        path = self._path(org_id, ref or "")
        if path is not None:
            path.unlink(missing_ok=True)


def secret_store() -> SecretStore:
    return SecretStore(Path(get_settings().secret_dir))
