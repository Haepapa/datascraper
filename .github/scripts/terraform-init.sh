#!/usr/bin/env bash
# Initializes Terraform against the existing remote state.
set -euo pipefail

for name in TFSTATE_STORAGE_ACCOUNT TFSTATE_CONTAINER TFSTATE_KEY \
  TFSTATE_SUBSCRIPTION_ID TFSTATE_RESOURCE_GROUP; do
  if [[ -z "${!name:-}" ]]; then
    echo "::error::Set $name before planning."
    exit 1
  fi
done

# Never start from an empty state for already-managed resources.
az storage blob show --auth-mode login --only-show-errors \
  --account-name "$TFSTATE_STORAGE_ACCOUNT" \
  --container-name "$TFSTATE_CONTAINER" \
  --name "$TFSTATE_KEY" --output none

terraform init -input=false -lockfile=readonly \
  -backend-config="storage_account_name=$TFSTATE_STORAGE_ACCOUNT" \
  -backend-config="container_name=$TFSTATE_CONTAINER" \
  -backend-config="key=$TFSTATE_KEY" \
  -backend-config="subscription_id=$TFSTATE_SUBSCRIPTION_ID" \
  -backend-config="resource_group_name=$TFSTATE_RESOURCE_GROUP"
