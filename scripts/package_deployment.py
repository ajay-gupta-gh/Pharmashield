"""Package the backend, built frontend, and local Databricks snapshot for hosting."""
from __future__ import annotations

import sys
import argparse
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import get_settings
from app.snapshot import SnapshotClient


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--without-snapshot", action="store_true", help="Build a code-only CI artifact; attach a protected snapshot during release")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "pharmashield-deployment.zip")
    parser.add_argument("--source-version", default="local-unversioned", help="Source commit recorded in the artifact manifest")
    parser.add_argument("--build-id", default="local")
    args = parser.parse_args()
    settings = get_settings()
    if not args.without_snapshot:
        snapshot = SnapshotClient(settings)
        if snapshot.error:
            raise SystemExit(snapshot.error)
    frontend = ROOT / "frontend" / "dist"
    if not (frontend / "index.html").is_file():
        raise SystemExit("Build the frontend before packaging.")
    destination = args.output.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(ROOT / "deployment" / "startup.py", "startup.py")
        archive.write(ROOT / "backend" / "requirements.txt", "requirements.txt")
        if not args.without_snapshot:
            archive.write(settings.snapshot_file, "snapshots/pharmashield.json")
        archive.writestr("build-info.json", json.dumps({"source_version": args.source_version, "build_id": args.build_id,
                                                      "includes_snapshot": not args.without_snapshot}))
        for path in sorted((ROOT / "backend" / "app").rglob("*.py")):
            archive.write(path, path.relative_to(ROOT).as_posix())
        # Only the reviewed, credential-free disease research assets are shipped.
        for name in ("idsp_outbreaks.json", "disease_medicines.json", "disease_model.json"):
            path = ROOT / "backend" / "app" / "data" / name
            if path.is_file():
                archive.write(path, path.relative_to(ROOT).as_posix())
        for path in sorted(frontend.rglob("*")):
            if path.is_file():
                if any(part.startswith(".") for part in path.relative_to(frontend).parts) or path.suffix.lower() in {".pem", ".key"}:
                    raise ValueError("Private or hidden files cannot be included in frontend deployment assets")
                archive.write(path, path.relative_to(ROOT).as_posix())
    print(f"Deployment package ready at {destination}")
    print("Code-only artifact; no snapshot or credentials included." if args.without_snapshot else "Includes the exported synthetic Databricks snapshot.")
    print("Configure dashboard authentication through hosting environment variables.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
