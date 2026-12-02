#!/usr/bin/env bash
set -euo pipefail

umask 077
plan="$RUNNER_TEMP/prod.tfplan"
plan_log="$RUNNER_TEMP/prod-plan.log"
plan_json="$RUNNER_TEMP/prod-plan.json"
show_log="$RUNNER_TEMP/prod-show.log"
trap 'rm -f "$plan" "$plan_log" "$plan_json" "$show_log"' EXIT

if ! terraform plan -input=false -lock-timeout=5m -no-color \
  -out="$plan" >"$plan_log" 2>&1; then
  echo "::error::Terraform plan failed. Detailed output is withheld because it may contain secrets; diagnose in a private environment."
  exit 1
fi
if ! terraform show -json "$plan" >"$plan_json" 2>"$show_log"; then
  echo "::error::Unable to summarize the Terraform plan. Detailed output is withheld because it may contain secrets."
  exit 1
fi
jq -r '
  def changes($resources):
    [$resources[]? | select(.change.actions != ["no-op"]) |
      "\(.type): \(.change.actions | join(" -> "))"] |
    if length == 0 then "none" else .[] end;
  "Detected drift since the last state snapshot:",
  changes(.resource_drift),
  "Planned changes:",
  changes(.resource_changes)
' "$plan_json"
