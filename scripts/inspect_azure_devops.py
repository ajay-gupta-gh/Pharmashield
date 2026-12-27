"""Inspect this project's Azure DevOps access without logging credentials."""
from __future__ import annotations

import json
import base64
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, HTTPRedirectHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
ORGANIZATION = "https://dev.azure.com/pharmashield"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def azure_json(arguments):
    result = subprocess.run(["az", *arguments, "--output", "json", "--only-show-errors"], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError("Azure CLI operation failed: " + arguments[0] + ". " + result.stderr.strip()[:500])
    return json.loads(result.stdout) if result.stdout.strip() else {}


class DevOpsClient:
    def __init__(self):
        self.token = azure_json(["account", "get-access-token", "--resource", "499b84ac-1321-427f-aa17-267ca6975798"])["accessToken"]

    def call(self, path, method="GET", data=None, binary=None):
        body = binary if binary is not None else json.dumps(data).encode() if data is not None else None
        # Match Azure DevOps CLI's short-lived AAD-token authentication scheme.
        authorization = "Basic " + base64.b64encode((":" + self.token).encode()).decode()
        headers = {"Authorization": authorization, "Accept": "application/json",
                   "X-TFS-FedAuthRedirect": "Suppress", "X-VSS-ForceMsaPassThrough": "true",
                   "Content-Type": "application/octet-stream" if binary is not None else "application/json"}
        try:
            with build_opener(NoRedirect).open(Request(ORGANIZATION + "/" + path.lstrip("/"), data=body, headers=headers, method=method), timeout=60) as response:
                payload = response.read()
                try:
                    return json.loads(payload) if payload else {}
                except json.JSONDecodeError:
                    raise RuntimeError("Azure DevOps returned a non-JSON response; check organization sign-in.") from None
        except HTTPError as error:
            # Suppress response bodies and headers; service endpoints can contain credentials.
            detail = ""
            try:
                detail = str(json.loads(error.read()).get("message", ""))
                detail = detail.replace(self.token, "[redacted]").replace(authorization, "[redacted]")[:250]
            except (ValueError, AttributeError):
                pass
            raise RuntimeError(f"Azure DevOps operation returned HTTP {error.code}: {method} {path.split('?')[0]}. {detail}") from None


def main():
    client = DevOpsClient()
    project = client.call("_apis/projects/PharmaShield?api-version=7.1")
    prefix = project["id"] + "/_apis/"
    connections = client.call(prefix + "serviceendpoint/endpoints?api-version=7.1")
    identity = client.call("_apis/connectionData?connectOptions=1")
    output = {"project": {key: project.get(key) for key in ("id", "name", "visibility")},
              "connections": [{key: row.get(key) for key in ("id", "name", "type")} for row in connections.get("value", [])],
              "identity_id": identity.get("authenticatedUser", {}).get("id")}
    for name, path in {
        "resource_usage": "_apis/distributedtask/resourceusage?api-version=7.1-preview.1",
        "check_types": prefix + "pipelines/checks/types?api-version=7.1-preview.1",
    }.items():
        try:
            result = client.call(path)
            output[name] = [{"id": row.get("id"), "name": row.get("name")} for row in result.get("value", [])] if name == "check_types" else result
        except RuntimeError as error:
            output[name] = {"error": str(error)}
    destination = ROOT / "local_evidence" / "azure-devops-inspection.json"
    destination.parent.mkdir(exist_ok=True, mode=0o700)
    destination.write_text(json.dumps(output, indent=2))
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
