# Azure DevOps delivery

Project: https://dev.azure.com/PharmaShield/PharmaShield

Pipeline: [PharmaShield-CI-CD](https://dev.azure.com/PharmaShield/PharmaShield/_build?definitionId=1).

For a release, open the pipeline, select **Run pipeline**, keep branch **main**, and enable **Deploy this tested main commit to production**. After Build succeeds, review the commit and approve the **pharmashield-production** environment check. Ordinary pushes and pull requests run CI automatically; they do not deploy.

The source repository stays at https://github.com/ajay-gupta-gh/Pharmashield. Azure Pipelines uses `azure-pipelines.yml` to test and package each main update and pull request. Production delivery is an explicit **Run pipeline** choice with `deployProduction=true`, restricted to main. The production environment also requires its owner's approval. CI builds do not receive production data or Azure credentials.

## Pipeline stages

**Build** installs Python 3.12 and Node 22, runs the backend regression suite, publishes JUnit results, builds and type-checks the frontend, and publishes a code-only ZIP artifact. `build-info.json` records the source commit and pipeline build ID. Environment files, credentials, and exported snapshots stay out of the artifact.

**Deploy** is omitted from normal CI/PR runs. When enabled for main, it downloads the tested code artifact and the protected snapshot, validates their formats and source commit, then deploys the resulting ZIP to the existing app through AzureCLI with workload identity federation. A final smoke check verifies `/healthz` and requires HTTP 401 for the dashboard and API without credentials. Existing dashboard credentials remain in App Service settings.

The pipeline creates no App Service plan, deployment slot, SQL warehouse, Databricks job, or other paid infrastructure. It does not run Terraform or alter the hosting tier.

## Protected resources

| Resource | Name |
| --- | --- |
| Azure Resource Manager connection | `pharmashield-azure-wif` |
| Production environment | `pharmashield-production` |
| Secure File | `pharmashield-snapshot.json.gz` |
| Existing App Service | `pharmashield-ajay-bc01b4` |
| Existing resource group | `pharmashield-web-rg` |

The deployment application registration has no client secret. Its service principal receives **Website Contributor on this web app only**. Federation issuer and subject come from the Azure DevOps service connection rather than hardcoded token claims. Only the intended pipeline is authorized to use the protected resources; access for all pipelines is disabled. Keep secret access disabled for fork pull requests.

The owner setup helper is idempotent and saves resource IDs in ignored `local_evidence/azure-devops-setup.json`:

```bash
npm run prepare:secure-snapshot
backend/.venv/bin/python scripts/setup_azure_devops.py --configure
backend/.venv/bin/python scripts/setup_azure_devops.py --authorize-pipeline PIPELINE_ID
```

The setup requires Azure CLI signed in as the authorized subscription/project owner and the Azure DevOps extension installed. It uses the CLI's short-lived Azure token and the Microsoft-account headers used by the official Azure DevOps SDK. Tokens are not logged or written into the repository.

## First connection and run

1. Connect GitHub through Azure DevOps **Pipelines → New pipeline → GitHub**, granting Azure Pipelines access to `ajay-gupta-gh/Pharmashield`.
2. Choose **Existing Azure Pipelines YAML file**, branch `main`, path `/azure-pipelines.yml`.
3. Save the pipeline and authorize that pipeline's protected resources. Do not enable resource access for all pipelines.
4. Check the organization's free Microsoft-hosted parallel-job entitlement before queuing a build. No paid capacity is provisioned by this repository. New organizations can require billing/subscription configuration for the free grant; inspect the portal before enabling builds.
5. Run CI with `deployProduction=false`. After it passes, run the main branch with `deployProduction=true` and review the production environment approval.

If GitHub authorization or the free agent entitlement requires browser interaction, complete those account steps in the portal. Do not share Azure passwords, GitHub tokens, or Databricks credentials in chat or pipeline YAML.

## Snapshot refresh

The Secure File is a compressed, validated copy of the saved synthetic Databricks export. It includes separately captured model/workflow/backtest evidence, preserves the original table export time, and contains no environment files. Secure Files are protected and limited to 10 MB per file; the current compressed snapshot is below 1 MB.

After an approved data refresh, regenerate the archive with `npm run prepare:secure-snapshot`. Azure DevOps Secure Files are immutable, so upload a versioned name and select it through `snapshotSecureFile`, or explicitly replace the old file in the protected library. Authorize only the release pipeline for the new file. Never start Databricks compute as part of normal application delivery.

## Roll back an application release

Select a previously successful pipeline run and rerun its Deploy stage with the intended protected snapshot. The release helper verifies the code artifact's recorded source commit. Application rollback does not change model registry aliases or replay historical Databricks workflows. F1 has no deployment slot in this setup; releases update the existing application and can briefly restart it.

## References

- [Build GitHub repositories with Azure Pipelines](https://learn.microsoft.com/en-us/azure/devops/pipelines/repos/github)
- [Azure Resource Manager workload identity service connections](https://learn.microsoft.com/en-us/azure/devops/pipelines/library/connect-to-azure)
- [Protected Secure Files](https://learn.microsoft.com/en-us/azure/devops/pipelines/library/secure-files)
- [Hosted parallel jobs and free grants](https://learn.microsoft.com/en-us/azure/devops/pipelines/licensing/concurrent-jobs)
