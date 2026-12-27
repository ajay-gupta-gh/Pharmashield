"""Validate and compress the existing snapshot for Azure DevOps Secure Files."""
from __future__ import annotations

import gzip
from pathlib import Path

from prepare_release import ROOT, read_snapshot
from app.config import get_settings


def main() -> int:
    source = get_settings().snapshot_file
    data = read_snapshot(source)
    target = ROOT / "dist" / "pharmashield-snapshot.json.gz"
    target.parent.mkdir(exist_ok=True)
    # Deterministic gzip avoids incidental timestamps changing the protected file.
    target.write_bytes(gzip.compress(data, mtime=0))
    if target.stat().st_size > 10 * 1024 * 1024:
        target.unlink()
        raise SystemExit("Compressed snapshot exceeds the Azure DevOps Secure File limit")
    print(f"Secure file prepared at {target}; compressed bytes: {target.stat().st_size}")
    print("Upload only this snapshot archive to the protected Secure Files library. Never upload .env files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
