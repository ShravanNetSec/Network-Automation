"""Timestamped, checksummed config backups with retention.

Layout::

    <root>/<device>/<device>_<UTC timestamp>.cfg
    <root>/<device>/<device>_<UTC timestamp>.cfg.sha256

Every change run calls :meth:`BackupStore.save` *before* touching a device.
The rollback path calls :meth:`latest` and :meth:`verify`, so a corrupted or
truncated backup is never restored.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


class BackupIntegrityError(RuntimeError):
    pass


@dataclass(frozen=True)
class Backup:
    device: str
    path: Path
    sha256: str
    taken_at: datetime

    def read(self) -> str:
        return self.path.read_text(encoding="utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class BackupStore:
    def __init__(self, root: str | Path, keep: int = 30) -> None:
        if keep < 1:
            raise ValueError("keep must be >= 1")
        self.root = Path(root)
        self.keep = keep

    def _dir(self, device: str) -> Path:
        return self.root / _SAFE.sub("_", device)

    def save(self, device: str, config: str, now: datetime | None = None) -> Backup:
        if not config.strip():
            raise BackupIntegrityError(f"refusing to save an empty backup for {device}")
        ts = (now or datetime.now(UTC)).astimezone(UTC)
        d = self._dir(device)
        d.mkdir(parents=True, exist_ok=True)
        stem = f"{_SAFE.sub('_', device)}_{ts.strftime('%Y%m%dT%H%M%S%fZ')}"
        path = d / f"{stem}.cfg"
        data = config.encode("utf-8")
        path.write_bytes(data)
        digest = _sha256(data)
        Path(f"{path}.sha256").write_text(digest + "\n", encoding="utf-8")
        self._prune(device)
        return Backup(device, path, digest, ts)

    def list(self, device: str) -> list[Backup]:
        d = self._dir(device)
        if not d.exists():
            return []
        out = []
        for p in sorted(d.glob("*.cfg")):
            side = Path(f"{p}.sha256")
            digest = side.read_text(encoding="utf-8").strip() if side.exists() else ""
            ts_raw = p.stem.rsplit("_", 1)[-1]
            ts = datetime.strptime(ts_raw, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=UTC)
            out.append(Backup(device, p, digest, ts))
        return out

    def latest(self, device: str) -> Backup:
        backups = self.list(device)
        if not backups:
            raise FileNotFoundError(f"no backups for {device} under {self.root}")
        return backups[-1]

    def verify(self, backup: Backup) -> None:
        actual = _sha256(backup.path.read_bytes())
        if not backup.sha256 or actual != backup.sha256:
            raise BackupIntegrityError(f"checksum mismatch for {backup.path}")

    def _prune(self, device: str) -> None:
        backups = self.list(device)
        for old in backups[: max(0, len(backups) - self.keep)]:
            old.path.unlink(missing_ok=True)
            Path(f"{old.path}.sha256").unlink(missing_ok=True)
