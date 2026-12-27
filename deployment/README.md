# Hosted snapshot dashboard

Build an Azure App Service upload package from the project root.

```bash
npm run package:deployment
```

The result is `dist/pharmashield-deployment.zip`. It contains the built React frontend, FastAPI backend, Python requirements, and the exported synthetic Databricks snapshot. The package is excluded from Git.

Use a Linux Python App Service runtime and configure these application settings through Azure before uploading the package.

| Setting | Value |
| --- | --- |
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | `true` |
| `PHARMASHIELD_DATA_MODE` | `snapshot` |
| `PHARMASHIELD_REQUIRE_AUTH` | `true` |
| `PHARMASHIELD_WEB_USERNAME` | Chosen dashboard username |
| `PHARMASHIELD_WEB_PASSWORD` | A generated dashboard password stored as a hosting secret |

Configure the startup command.

```bash
python -m uvicorn startup:app --host 0.0.0.0 --port 8000
```

The production entry point supplies the snapshot and static asset paths. Authentication protects the frontend, assets, APIs, and Swagger documentation. `/healthz` provides a minimal process-health response for the hosting service. Enable HTTPS-only access before sharing the app URL.

Cloud hosting requires an authenticated hosting account and the user's approval for resource costs. The deployment uses a saved snapshot and requires no Databricks credentials. Refreshing the exported data remains a separate approved operation.

The deployment helper requests a free Linux F1 App Service plan and web app in the selected region. Availability depends on the subscription's quota.

```bash
backend/.venv/bin/python scripts/deploy_azure.py
```

Azure CLI must be installed and signed in with the student subscription owner. The helper selects the single enabled student subscription, writes the dashboard credentials to the ignored `.env.production` file, enables HTTPS-only access, uploads the package, and verifies authenticated snapshot responses. Credentials travel to Azure through a private temporary settings file.

If the free tier is unavailable and the user approves paid hosting, use `--sku B1 --allow-paid`. Basic B1 hosting incurs charges while the plan exists.

After publication, verify an unauthenticated dashboard request receives HTTP 401 and a signed-in request can load the dashboard and `/api/health` with `mode=snapshot` and `snapshot_loaded=true`. This first deployment uses one dashboard login. Individual team identities can be added through a subsequent authentication integration.

Azure DevOps CI and controlled production delivery are defined in [`azure-pipelines.yml`](../azure-pipelines.yml). See [Azure DevOps setup, protected snapshots, and release steps](../docs/azure-devops.md). CI publishes code only; the release job attaches the protected snapshot and deploys to this existing app without creating infrastructure or running Databricks compute.
