# Infrastructure

Terraform manages the Function App and its supporting resources. Application
code is deployed separately by GitHub Actions.

## Authentication and state

The `prod` GitHub environment uses OpenID Connect federation with the Azure
service principal. It does not need a client secret or a `.tfvars` file.
Configure its federated credential for
`repo:Haepapa/datascraper:environment:prod` and restrict the environment to the
`prod` branch.

The environment uses these GitHub variables:

| Variable | Purpose |
| --- | --- |
| `AZURE_CLIENT_ID` | Application/client ID of the service principal |
| `AZURE_TENANT_ID` | Microsoft Entra tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Subscription containing the application resources |
| `TFSTATE_STORAGE_ACCOUNT` | Storage account containing the existing state |
| `TFSTATE_CONTAINER` | Blob container containing the existing state |
| `TFSTATE_KEY` | Exact state blob name or path |
| `TFSTATE_SUBSCRIPTION_ID` | Subscription containing the state storage account |
| `TFSTATE_RESOURCE_GROUP` | Resource group of the state storage account |

The principal needs permissions to manage the application resources and
`Storage Blob Data Contributor` on the state container. The state account can
be in a different subscription in the same tenant. For a standard Blob endpoint,
the backend also needs the state account's subscription ID and resource group
to discover its storage endpoint.

The `prod` environment's branch restriction and approval settings govern which
workflows can use the principal's Azure permissions. Protect the `prod` branch,
consider required environment reviewers, and grant the principal only the
Azure roles needed for deployment. In particular, avoid subscription-wide
role-management permissions unless they are explicitly required.

## GitHub workflows

Pull requests targeting `prod` validate Terraform without Azure credentials.
Changes to `infrastructure/` on `prod` run a Terraform plan against the existing
remote state; the plan workflow can also be started manually once the workflow
exists on the repository's default branch. It checks that the configured state
blob exists before initializing Terraform and supplies the state account's
subscription and resource group separately from the application subscription.
It never runs `terraform apply`.

This repository is public, and Terraform state and plans can contain secrets.
The workflow does not publish the raw plan or diagnostics; it reports only
resource types and actions, separating detected drift from proposed changes.
A private, full plan review is still required before applying changes. If
planning fails, run it privately to inspect the diagnostics.

The provider lock file must include checksums for GitHub's Linux x64 runner
and your development platform. For example, after updating providers on Apple
Silicon:

```bash
terraform -chdir=infrastructure providers lock \
  -platform=linux_amd64 -platform=darwin_arm64
```

The application workflow ignores Terraform-related files, `.gitignore`, and
its own workflow file. Other `prod` pushes still build and deploy the app.
Review its authentication and branch protections before enabling deployment.

On Linux Consumption, the current deployment action uses a one-year SAS URL for
the application package while `AzureWebJobsStorage` is a connection string.
Redeploying renews that URL but does not prevent it expiring again. A durable
solution requires managed-identity access to the package and corresponding
deployment changes; do not remove the storage connection string until the app
has been updated to use identity-based storage access.

The Function App's `app_settings` are managed by the deployment process and
Azure Functions platform as well as Terraform. Terraform therefore ignores
changes to that map so an infrastructure apply does not remove package URLs or
other platform-managed settings. Storage and Application Insights settings
that have dedicated Terraform properties remain configured through those
properties.

## Local Terraform

If you used the previous setup, record the existing state location and move the
ignored `infrastructure/backend.tf` out of the working directory before
initializing. It can contain credentials and would conflict with the backend
now declared in `provider.tf`. The old `.tfvars` file is no longer needed for
authentication; keep both files private until the replacement setup is verified.

For a local plan, sign in with Azure CLI and use an account with permissions on
the application resources. For Microsoft Entra access to state, the account
also needs `Storage Blob Data Contributor` on the state container. Azure's
Owner role alone does not grant Blob data access through Microsoft Entra ID.
Alternatively, Terraform can look up the storage account key if your account
has permission to list keys on that account. Use the existing state location;
never start with a new state blob for already-managed resources.

```bash
az login
export ARM_SUBSCRIPTION_ID="<application subscription ID>"
export ARM_USE_AZUREAD=false

az storage blob show --auth-mode key \
  --account-name "<state storage account>" \
  --container-name "<state container>" \
  --name "<existing state blob>" --output none

terraform -chdir=infrastructure init -reconfigure \
  -backend-config="subscription_id=<state subscription ID>" \
  -backend-config="resource_group_name=<state storage account resource group>" \
  -backend-config="storage_account_name=<state storage account>" \
  -backend-config="container_name=<state container>" \
  -backend-config="key=<existing state blob>" \
  -backend-config="use_azuread_auth=false"
terraform -chdir=infrastructure plan
```

For Microsoft Entra authentication instead, set `ARM_USE_AZUREAD=true`, use
`--auth-mode login` for the blob check, and pass
`-backend-config="use_azuread_auth=true"` to `terraform init`.

Local plans and state may contain sensitive data. Do not commit or share them.
