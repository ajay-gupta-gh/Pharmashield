"""Configure this project's protected pipeline resources without client secrets.

Creates no App Service plans, warehouses, storage accounts, or paid agent capacity.
The deployment identity receives Website Contributor only on the existing web app.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from inspect_azure_devops import ROOT, DevOpsClient, azure_json

PROJECT = "PharmaShield"
CONNECTION = "pharmashield-azure-wif"
ENVIRONMENT = "pharmashield-production"
APP_DISPLAY_NAME = "PharmaShield-AzureDevOps-Deploy"
ROLE_ID = "de139f84-1756-47ae-9be6-808fbbe84772"
STATE = ROOT / "local_evidence" / "azure-devops-setup.json"


def save(data):
    STATE.parent.mkdir(exist_ok=True, mode=0o700)
    STATE.write_text(json.dumps(data, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configure", action="store_true", help="Create the authorized project's identity and protected resources")
    parser.add_argument("--authorize-pipeline", type=int, help="Authorize only this pipeline for the configured resources")
    args = parser.parse_args()
    if not args.configure and not args.authorize_pipeline:
        parser.error("Choose --configure or --authorize-pipeline after reviewing azure-pipelines.yml")
    client = DevOpsClient()
    project = client.call("_apis/projects/PharmaShield?api-version=7.1")
    if project.get("visibility") != "private":
        raise RuntimeError("Protected snapshot resources require the private PharmaShield project")
    prefix = project["id"] + "/_apis/"
    state = json.loads(STATE.read_text()) if STATE.exists() else {"project_id": project["id"]}
    if args.configure:
        subscription = azure_json(["account", "show"])
        app = azure_json(["webapp", "show", "--resource-group", "pharmashield-web-rg", "--name", "pharmashield-ajay-bc01b4"])
        scope = app["id"]
        applications = azure_json(["ad", "app", "list", "--filter", "displayName eq '" + APP_DISPLAY_NAME + "'"])
        if len(applications) > 1:
            raise RuntimeError("Multiple matching deployment app registrations exist; choose one explicitly")
        application = applications[0] if applications else azure_json(["ad", "app", "create", "--display-name", APP_DISPLAY_NAME,
                                                                      "--sign-in-audience", "AzureADMyOrg"])
        state.update(application_id=application["appId"], application_object_id=application["id"], scope=scope)
        save(state)
        principals = azure_json(["ad", "sp", "list", "--filter", "appId eq '" + application["appId"] + "'"])
        principal = principals[0] if principals else azure_json(["ad", "sp", "create", "--id", application["appId"]])
        state["principal_id"] = principal["id"]
        save(state)
        assignments = azure_json(["role", "assignment", "list", "--scope", scope])
        if not any(row.get("principalId") == principal["id"] and row.get("roleDefinitionId", "").endswith(ROLE_ID) for row in assignments):
            azure_json(["role", "assignment", "create", "--assignee-object-id", principal["id"], "--assignee-principal-type", "ServicePrincipal",
                        "--role", ROLE_ID, "--scope", scope])
        connections = client.call(prefix + "serviceendpoint/endpoints?api-version=7.1").get("value", [])
        endpoint = next((row for row in connections if row.get("name") == CONNECTION), None)
        if not endpoint:
            endpoint = client.call("_apis/serviceendpoint/endpoints?api-version=7.1", "POST", {
                "name": CONNECTION, "type": "azurerm", "url": "https://management.azure.com/", "isReady": False,
                "authorization": {"scheme": "WorkloadIdentityFederation", "parameters": {
                    "tenantid": subscription["tenantId"], "serviceprincipalid": application["appId"]}},
                "data": {"subscriptionId": subscription["id"], "subscriptionName": subscription["name"], "environment": "AzureCloud",
                         "scopeLevel": "Subscription", "creationMode": "Manual"},
                "serviceEndpointProjectReferences": [{"projectReference": {"id": project["id"], "name": PROJECT}, "name": CONNECTION}],
            })
        if endpoint.get("authorization", {}).get("scheme") != "WorkloadIdentityFederation":
            raise RuntimeError("The named connection must use workload identity federation")
        parameters = endpoint["authorization"]["parameters"]
        issuer = parameters.get("workloadIdentityFederationIssuer")
        subject = parameters.get("workloadIdentityFederationSubject")
        state["service_connection_id"] = endpoint["id"]
        save(state)
        if not issuer or not subject:
            raise RuntimeError("Azure DevOps did not provide federation issuer/subject; inspect the draft connection")
        federation = {"name": "azure-devops-pharmashield", "issuer": issuer, "subject": subject, "audiences": ["api://AzureADTokenExchange"]}
        existing = azure_json(["ad", "app", "federated-credential", "list", "--id", application["id"]])
        named = next((row for row in existing if row.get("name") == federation["name"]), None)
        if named and (named.get("issuer") != issuer or named.get("subject") != subject):
            raise RuntimeError("Existing federation differs; refusing to replace another connection's trust")
        if not named:
            with tempfile.TemporaryDirectory() as temporary:
                file = Path(temporary) / "federation.json"
                file.write_text(json.dumps(federation))
                azure_json(["ad", "app", "federated-credential", "create", "--id", application["id"], "--parameters", str(file)])
        endpoint["isReady"] = True
        client.call("_apis/serviceendpoint/endpoints/" + endpoint["id"] + "?api-version=7.1", "PUT", endpoint)
        environments = client.call(prefix + "distributedtask/environments?api-version=7.1").get("value", [])
        environment = next((row for row in environments if row.get("name") == ENVIRONMENT), None)
        if not environment:
            environment = client.call(prefix + "distributedtask/environments?api-version=7.1", "POST", {
                "name": ENVIRONMENT, "description": "Production delivery to the existing F1 Free snapshot dashboard"})
        state["environment_id"] = environment["id"]
        identity = client.call("_apis/connectionData?connectOptions=1")["authenticatedUser"]["id"]
        query = urlencode({"resourceType": "environment", "resourceId": environment["id"], "$expand": "settings", "api-version": "7.1-preview.1"})
        checks = client.call(prefix + "pipelines/checks/configurations?" + query).get("value", [])
        if not any(row.get("type", {}).get("name") == "Approval" for row in checks):
            approval = client.call(prefix + "pipelines/checks/configurations?api-version=7.1-preview.1", "POST", {
                "type": {"id": "8c6f20a7-a545-4486-9777-f762fafe0d4d", "name": "Approval"},
                "resource": {"type": "environment", "id": str(environment["id"]), "name": ENVIRONMENT},
                "timeout": 1440, "settings": {"approvers": [{"id": identity}], "executionOrder": "anyOrder", "minRequiredApprovers": 1,
                    "requesterCannotBeApprover": False, "instructions": "Review the tested main commit and approve deployment to the existing free app."}})
            state["approval_check_id"] = approval["id"]
        snapshot_path = ROOT / "dist" / "pharmashield-snapshot.json.gz"
        snapshot_bytes = snapshot_path.read_bytes()
        files = client.call(prefix + "distributedtask/securefiles?api-version=7.1-preview.1").get("value", [])
        secure_file = next((row for row in files if row.get("name") == snapshot_path.name), None)
        if not secure_file:
            secure_file = client.call(prefix + "distributedtask/securefiles?" + urlencode({"name": snapshot_path.name, "api-version": "7.1-preview.1"}),
                                      "POST", binary=snapshot_bytes)
            state["snapshot_sha256"] = hashlib.sha256(snapshot_bytes).hexdigest()
        state["secure_file_id"] = secure_file["id"]
        save(state)
        # Explicitly avoid organization-wide access to production resources.
        for kind, key in (("endpoint", "service_connection_id"), ("environment", "environment_id"), ("securefile", "secure_file_id")):
            client.call(prefix + f"pipelines/pipelinepermissions/{kind}/{state[key]}?api-version=7.1-preview.1", "PATCH", {"allPipelines": {"authorized": False}})
    if args.authorize_pipeline:
        for kind, key in (("endpoint", "service_connection_id"), ("environment", "environment_id"), ("securefile", "secure_file_id")):
            client.call(prefix + f"pipelines/pipelinepermissions/{kind}/{state[key]}?api-version=7.1-preview.1", "PATCH", {
                "allPipelines": {"authorized": False}, "pipelines": [{"id": args.authorize_pipeline, "authorized": True}]})
        state["pipeline_id"] = args.authorize_pipeline
        save(state)
    print(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
