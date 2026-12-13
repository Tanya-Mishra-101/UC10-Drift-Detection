#!/usr/bin/env bash
# Validate everything before deploying:
#   1. cfn-lint     - CloudFormation schema/best-practice checks (offline)
#   2. pytest       - Lambda and SSM-runbook unit tests (offline, AWS mocked)
#   3. validate-template - AWS's own syntax check (needs credentials)
# Usage: ./scripts/validate.sh [--offline]
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT_DIR" || exit 1

info "cfn-lint"
if command -v cfn-lint >/dev/null; then
  cfn-lint cloudformation/*.yaml --regions "$REGION" && ok "cfn-lint: no errors or warnings"
else
  die "cfn-lint not installed - run ./scripts/setup_cloudshell.sh"
fi

info "Unit tests"
python3 -m pytest lambda/tests -q && ok "All unit tests passed"

info "Shell script syntax"
for f in scripts/*.sh; do bash -n "$f"; done && ok "All shell scripts parse"

if [[ "${1:-}" == "--offline" ]]; then
  ok "Offline validation complete"; exit 0
fi

require_identity
info "aws cloudformation validate-template"
for t in cloudformation/*.yaml; do
  aws cloudformation validate-template --template-body "file://$t" >/dev/null && ok "$t"
done
