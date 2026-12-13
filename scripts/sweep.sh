#!/usr/bin/env bash
# Manually trigger the retry sweep: the orchestrator re-processes every project
# resource that AWS Config still reports as NON_COMPLIANT. (The same thing runs
# automatically on the schedule defined in eventbridge.yaml.)
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT_DIR" || exit 1
require_identity
mkdir -p build
info "Invoking ${PROJECT}-remediation-orchestrator with {\"action\":\"sweep\"}"
aws lambda invoke --function-name "${PROJECT}-remediation-orchestrator" \
  --cli-binary-format raw-in-base64-out --payload '{"action":"sweep"}' build/sweep-result.json >/dev/null
jq . build/sweep-result.json | mask
