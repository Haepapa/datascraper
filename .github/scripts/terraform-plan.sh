#!/usr/bin/env bash
# Runs a Terraform plan and prints only resource types and actions.
# TF_PLAN_FILE: keep the saved plan at this path (otherwise it is deleted).
# TF_PLAN_LOCK: set to "false" to plan without taking the state lock.
set -euo pipefail

umask 077
plan="${TF_PLAN_FILE:-$RUNNER_TEMP/prod.tfplan}"
plan_log="$RUNNER_TEMP/prod-plan.log"
plan_json="$RUNNER_TEMP/prod-plan.json"
show_log="$RUNNER_TEMP/prod-show.log"
cleanup=("$plan_log" "$plan_json" "$show_log")
[[ -z "${TF_PLAN_FILE:-}" ]] && cleanup+=("$plan")
trap 'rm -f "${cleanup[@]}"' EXIT

if ! terraform plan -input=false -lock="${TF_PLAN_LOCK:-true}" \
  -lock-timeout=5m -no-color -out="$plan" >"$plan_log" 2>&1; then
  rm -f "$plan"
  echo "::error::Terraform plan failed. Detailed output is withheld because it may contain secrets; diagnose in a private environment."
  exit 1
fi
if ! terraform show -json "$plan" >"$plan_json" 2>"$show_log"; then
  rm -f "$plan"
  echo "::error::Unable to summarize the Terraform plan. Detailed output is withheld because it may contain secrets."
  exit 1
fi
summary=$(jq -r '
  def changes($resources):
    [$resources[]? | select(.change.actions != ["no-op"]) |
      "\(.type): \(.change.actions | join(" -> "))"] |
    if length == 0 then "none" else .[] end;
  "Detected drift since the last state snapshot:",
  changes(.resource_drift),
  "Planned changes:",
  changes(.resource_changes)
' "$plan_json")
has_changes=$(jq -r '
  [.resource_changes[]? | select(.change.actions != ["no-op"])] |
  length > 0
' "$plan_json")

echo "$summary"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  echo "changes=$has_changes" >>"$GITHUB_OUTPUT"
fi
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
  printf '### Terraform plan\n\n```text\n%s\n```\n' "$summary" >>"$GITHUB_STEP_SUMMARY"
fi
