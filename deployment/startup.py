"""Production entry point for the snapshot-backed dashboard."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("PHARMASHIELD_DATA_MODE", "snapshot")
os.environ.setdefault("PHARMASHIELD_SNAPSHOT_PATH", str(ROOT / "snapshots" / "pharmashield.json"))
os.environ.setdefault("PHARMASHIELD_STATIC_DIR", str(ROOT / "frontend" / "dist"))
os.environ.setdefault("PHARMASHIELD_REQUIRE_AUTH", "true")

from app.main import app  # noqa: E402,F401
