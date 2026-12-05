# Infrastructure

Terraform manages the Function App and its supporting resources. Application
code is deployed separately by GitHub Actions.

## Terraform workflow

`.github/workflows/terraform-plan.yml` runs when a change touches
`infrastructure/` or the Terraform workflow files.

```mermaid
flowchart LR
    PR[PR into prod<br/>every commit] --> V[validate]
    V -->|branch in this repo| P1[plan<br/>read-only]
    V -->|fork| X[stop: no Azure access]
    M[merge to prod] --> V2[validate] --> P2[plan<br/>save plan privately]
    P2 -->|changes| G{{approval<br/>terraform-apply}}
    P2 -->|no changes| D[done]
    G -->|approved| A[apply saved plan]
    G -->|rejected| D
```

- **Validate**: format, `terraform validate`, and script tests. No Azure access.
- **PR plan**: runs on each new commit; newer commits cancel older runs. Uses a
  read-only identity and does not lock state.
- **Merge plan**: saves the plan to a private blob container, never as a
  GitHub artifact.
- **Apply**: waits for a `terraform-apply` reviewer, then applies exactly the
  saved plan. Terraform rejects it if state changed after planning. The blob is
  deleted afterwards.

The repo is public and plans and state can contain secrets, so the logs show
only resource types and actions. If a plan or apply fails, diagnose it
privately.

### Merge sequence

```mermaid
sequenceDiagram
    participant GH as GitHub Actions
    participant Az as Azure
    participant You as Reviewer
    GH->>Az: plan (prod identity)
    GH->>Az: upload plan to TFPLAN_CONTAINER
    GH-->>You: summary + approval request
    You->>GH: approve
    GH->>Az: download, verify SHA-256, apply
    GH->>Az: delete plan blob
```

## Setup

No secrets are needed. Each GitHub environment signs in with OIDC, which
requires a federated credential on its Azure identity with subject
`repo:Haepapa/datascraper:environment:<name>`.

| Environment | Identity | Protection |
| --- | --- | --- |
| `terraform-pr` | Read-only plan identity | None (PR refs need it) |
| `prod` | Deployment principal | Only the `prod` branch; no reviewers |
| `terraform-apply` | Deployment principal | Only the `prod` branch; required reviewers; prevent self-review |

Each environment needs these variables:

| Variable | Purpose |
| --- | --- |
| `AZURE_CLIENT_ID` | Client ID of that environment's identity |
| `AZURE_TENANT_ID` | Microsoft Entra tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Subscription containing the application resources |
| `TFSTATE_STORAGE_ACCOUNT` | Storage account containing the existing state |
| `TFSTATE_CONTAINER` | Blob container containing the existing state |
| `TFSTATE_KEY` | Exact state blob name or path |
| `TFSTATE_SUBSCRIPTION_ID` | Subscription containing the state storage account |
| `TFSTATE_RESOURCE_GROUP` | Resource group of the state storage account |
| `TFPLAN_CONTAINER` | `prod` and `terraform-apply` only: private container for saved plans |
| `FUNCTION_AUTH_CLIENT_ID` | Entra app registration client ID used for sign-in |
| `FUNCTION_AUTH_ALLOWED_IDENTITY` | Entra object ID of the one user allowed to sign in |

### Function App sign-in

App Service Authentication requires Microsoft Entra sign-in for every HTTP
request and allows only the configured identity. Create a single-tenant app
registration with the redirect URI
`https://datascraper-fa.azurewebsites.net/.auth/login/aad/callback`. Store its
client ID and the user's Entra object ID as the two variables above in
`terraform-pr`, `prod`, and `terraform-apply`. Add the app registration's client
secret in the Function App's Azure application settings as
`MICROSOFT_PROVIDER_AUTHENTICATION_SECRET`; do not put the secret in Terraform
variables or GitHub variables.

The blob write endpoint ignores caller-supplied paths and only writes
`data/urls.json`. App Service Authentication protects it and the UI behind
Microsoft sign-in.

Azure roles:

- **Plan identity**: `Reader` on the app resource group and state storage
  account, plus `Microsoft.Storage/storageAccounts/listKeys/action` and
  `Microsoft.Web/sites/config/list/action` on the app resource group (the
  provider reads these during refresh), and `Storage Blob Data Reader` on the
  state container.
- **Deployment principal**: manages the app resource group, with
  `Storage Blob Data Contributor` on the state and plan containers. Avoid
  subscription-wide or role-management permissions.
- **Plan container**: no public access, with a lifecycle rule deleting blobs
  after 1 day (covers rejected applies). Enable versioning and soft delete on
  the state account.

Repository settings:

- Ruleset on `prod`: require a PR, an approval, and the `validate` check; block
  force pushes and deletion.
- Actions: require approval for workflows from outside contributors; default
  `GITHUB_TOKEN` to read-only.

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
other platform-managed settings. The Entra authentication configuration is
managed separately through Terraform's `auth_settings_v2` block.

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
