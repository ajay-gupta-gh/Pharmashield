"""Deploy the prepared snapshot app to Azure App Service after hosting approval."""
from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


def azure(*arguments: str):
    command = ["az", *arguments, "--only-show-errors"]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Azure CLI operation failed")
    return json.loads(result.stdout) if result.stdout.strip() else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-paid", action="store_true", help="Confirm approval of a Basic B1 hosting plan")
    parser.add_argument("--sku", choices=["F1", "B1"], default="F1")
    parser.add_argument("--location", default="eastasia")
    args = parser.parse_args()
    if args.sku == "B1" and not args.allow_paid:
        parser.error("Basic B1 hosting requires approval. Pass --allow-paid after approval.")
    if not shutil.which("az"):
        raise SystemExit("Install Azure CLI and complete az login before deployment.")
    package = ROOT / "dist" / "pharmashield-deployment.zip"
    if not package.is_file():
        raise SystemExit("Run npm run package:deployment first.")
    accounts = azure("account", "list", "--output", "json")
    students = [account for account in accounts if account.get("state") == "Enabled" and "student" in account.get("name", "").lower()]
    if len(students) != 1:
        raise SystemExit("Sign in with the Azure student subscription owner. Exactly one enabled student subscription must be available.")
    azure("account", "set", "--subscription", students[0]["id"], "--output", "none")
    print("Using subscription:", students[0]["name"], flush=True)

    credentials_file = ROOT / ".env.production"
    if not credentials_file.exists():
        with os.fdopen(os.open(credentials_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
            output.write("AZURE_WEBAPP_NAME=pharmashield-ajay-" + secrets.token_hex(3) + "\n")
            output.write("AZURE_RESOURCE_GROUP=pharmashield-web-rg\n")
            output.write("PHARMASHIELD_WEB_USERNAME=team\n")
            output.write("PHARMASHIELD_WEB_PASSWORD=" + secrets.token_urlsafe(32) + "\n")
    credentials = dotenv_values(credentials_file)
    name = credentials["AZURE_WEBAPP_NAME"]
    group = credentials["AZURE_RESOURCE_GROUP"]
    if not all(credentials.get(key) for key in ["AZURE_WEBAPP_NAME", "AZURE_RESOURCE_GROUP", "PHARMASHIELD_WEB_USERNAME", "PHARMASHIELD_WEB_PASSWORD"]):
        raise SystemExit("The local .env.production file has incomplete deployment settings.")
    print("Preparing Azure hosting in", args.location, flush=True)
    print("Requested hosting tier:", args.sku, flush=True)
    azure("group", "create", "--name", group, "--location", args.location, "--output", "none")
    azure("appservice", "plan", "create", "--name", name + "-plan", "--resource-group", group,
          "--location", args.location, "--is-linux", "--sku", args.sku, "--output", "none")
    azure("webapp", "create", "--resource-group", group, "--plan", name + "-plan", "--name", name,
          "--runtime", "PYTHON:3.12", "--output", "none")
    azure("webapp", "update", "--resource-group", group, "--name", name, "--https-only", "true", "--output", "none")

    settings = {
        "SCM_DO_BUILD_DURING_DEPLOYMENT": "true",
        "PHARMASHIELD_DATA_MODE": "snapshot",
        "PHARMASHIELD_REQUIRE_AUTH": "true",
        "PHARMASHIELD_WEB_USERNAME": credentials["PHARMASHIELD_WEB_USERNAME"],
        "PHARMASHIELD_WEB_PASSWORD": credentials["PHARMASHIELD_WEB_PASSWORD"],
    }
    settings_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as output:
            json.dump(settings, output)
            settings_path = Path(output.name)
        azure("webapp", "config", "appsettings", "set", "--resource-group", group, "--name", name,
              "--settings", "@" + str(settings_path), "--output", "none")
    finally:
        if settings_path:
            settings_path.unlink(missing_ok=True)
    azure("webapp", "config", "set", "--resource-group", group, "--name", name,
          "--startup-file", "python -m uvicorn startup:app --host 0.0.0.0 --port 8000", "--output", "none")
    print("Uploading the package and installing Python dependencies.", flush=True)
    azure("webapp", "deploy", "--resource-group", group, "--name", name, "--src-path", str(package),
          "--type", "zip", "--timeout", "1200000", "--output", "none")
    details = azure("webapp", "show", "--resource-group", group, "--name", name, "--output", "json")
    url = "https://" + details["defaultHostName"]
    login = credentials["PHARMASHIELD_WEB_USERNAME"] + ":" + credentials["PHARMASHIELD_WEB_PASSWORD"]
    header = "Basic " + base64.b64encode(login.encode()).decode()
    for attempt in range(60):
        try:
            request = urllib.request.Request(url + "/api/health", headers={"Authorization": header})
            with urllib.request.urlopen(request, timeout=20) as response:
                health = json.load(response)
            if health.get("mode") == "snapshot" and health.get("snapshot_loaded") is True:
                break
        except (urllib.error.URLError, TimeoutError, ValueError):
            pass
        if attempt % 6 == 0:
            print("Waiting for the hosted app to become healthy.", flush=True)
        time.sleep(10)
    else:
        raise RuntimeError("Deployment completed, but hosted health verification timed out. Inspect Azure App Service logs.")
    try:
        urllib.request.urlopen(url, timeout=20)
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise
    else:
        raise RuntimeError("Hosted dashboard did not require authentication.")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": header}), timeout=20) as response:
        if b'id="root"' not in response.read():
            raise RuntimeError("Hosted frontend verification failed.")
    print("Deployment verified:", url, flush=True)
    print("Dashboard login is saved privately in .env.production.", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        message = str(exc)
        credentials_file = ROOT / ".env.production"
        if credentials_file.exists():
            password = dotenv_values(credentials_file).get("PHARMASHIELD_WEB_PASSWORD")
            if password:
                message = message.replace(password, "[REDACTED]")
        print("Deployment stopped:", message, file=sys.stderr)
        raise SystemExit(1)
