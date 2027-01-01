"""Attach an authorized local/secure-file snapshot to a tested code artifact.

No cloud APIs or credentials are required. Production data is added only in the
release job and is never published as part of the code-only CI artifact.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import Settings
from app.snapshot import SnapshotClient

MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
MAX_CODE_BYTES = 64 * 1024 * 1024


def validate_snapshot(data: bytes) -> None:
    if len(data) > MAX_SNAPSHOT_BYTES:
        raise ValueError("Snapshot exceeds the 64 MiB release limit")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
        snapshot = SnapshotClient(Settings(data_mode_setting="snapshot", snapshot_path=str(temporary), databricks_catalog="pharmashield"))
        if snapshot.error:
            raise ValueError(snapshot.error)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def read_snapshot(path: Path) -> bytes:
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    with opener(path, "rb") as source:
        data = source.read(MAX_SNAPSHOT_BYTES + 1)
    validate_snapshot(data)
    return data


def allowed_code_entry(name: str) -> bool:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or any(part.startswith(".") for part in path.parts):
        return False
    return name in {"startup.py", "requirements.txt", "build-info.json",
                    "backend/app/data/idsp_outbreaks.json", "backend/app/data/disease_medicines.json", "backend/app/data/disease_model.json"} or (
        name.startswith("backend/app/") and path.suffix == ".py"
    ) or (name.startswith("frontend/dist/") and not name.endswith("/"))


def compose_release(code_package: Path, snapshot_archive: Path, destination: Path, expected_commit: str) -> None:
    if destination.resolve() == code_package.resolve():
        raise ValueError("Release output must differ from the code artifact")
    snapshot = read_snapshot(snapshot_archive)
    temporary = None
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(code_package) as code:
            names = code.namelist()
            if len(names) != len(set(names)) or not all(allowed_code_entry(name) for name in names):
                raise ValueError("Code artifact contains duplicate, unexpected, or unsafe paths")
            if not {"startup.py", "requirements.txt", "frontend/dist/index.html", "backend/app/main.py", "build-info.json"}.issubset(names):
                raise ValueError("Code artifact is incomplete")
            if sum(entry.file_size for entry in code.infolist()) > MAX_CODE_BYTES:
                raise ValueError("Code artifact exceeds the 64 MiB release limit")
            if any((entry.external_attr >> 16) & 0o170000 == 0o120000 for entry in code.infolist()):
                raise ValueError("Code artifact cannot contain symbolic links")
            manifest = json.loads(code.read("build-info.json"))
            if manifest.get("includes_snapshot") is not False or manifest.get("source_version") != expected_commit:
                raise ValueError("Code artifact must match this build's source commit and contain no snapshot")
            with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".zip", delete=False) as output:
                temporary = Path(output.name)
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as release:
                for name in names:
                    release.writestr(name, code.read(name))
                release.writestr("snapshots/pharmashield.json", snapshot)
        os.replace(temporary, destination)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code-package", required=True, type=Path)
    parser.add_argument("--snapshot-archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--expected-commit", required=True)
    args = parser.parse_args()
    compose_release(args.code_package, args.snapshot_archive, args.output, args.expected_commit)
    print("Validated release package prepared. Snapshot contents and credentials were not logged.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
