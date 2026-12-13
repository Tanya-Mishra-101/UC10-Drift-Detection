#!/usr/bin/env bash
# Run CloudFormation drift detection on a stack and produce a Markdown report
# comparing EXPECTED (template) and ACTUAL (live) property values.
#
# Usage: ./scripts/detect_drift.sh [short-stack-name] [report-name]
#   ./scripts/detect_drift.sh                 -> uc10-target, reports/drift-report.md
#   ./scripts/detect_drift.sh target drift-after-remediation
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT_DIR" || exit 1

SHORT="${1:-target}"
REPORT_NAME="${2:-drift-report}"
STACK=$(stack_name "$SHORT")
STAMP=$(ts)
RAW="evidence/raw/drift-${SHORT}-${STAMP}.json"
mkdir -p evidence/raw evidence/logs reports

require_identity
stack_exists "$SHORT" || die "Stack $STACK does not exist"

info "Starting drift detection on $STACK"
DETECTION_ID=$(aws cloudformation detect-stack-drift --stack-name "$STACK" --query StackDriftDetectionId --output text)
echo "    detection id: $DETECTION_ID"

for _ in $(seq 1 60); do
  STATUS_JSON=$(aws cloudformation describe-stack-drift-detection-status --stack-drift-detection-id "$DETECTION_ID")
  DET=$(jq -r .DetectionStatus <<<"$STATUS_JSON")
  [[ "$DET" != "DETECTION_IN_PROGRESS" ]] && break
  sleep 5
done
[[ "$DET" == "DETECTION_COMPLETE" ]] || warn "Detection finished with status $DET: $(jq -r '.DetectionStatusReason // ""' <<<"$STATUS_JSON")"

info "Collecting resource drift details"
DRIFTS=$(aws cloudformation describe-stack-resource-drifts --stack-name "$STACK" --output json)

jq -n --argjson status "$STATUS_JSON" --argjson drifts "$DRIFTS" --arg stack "$STACK" \
  '{stack: $stack, detection: $status, resourceDrifts: $drifts.StackResourceDrifts}' > "$RAW"

python3 scripts/generate_drift_report.py "$RAW" "reports/${REPORT_NAME}.md"
cp "reports/${REPORT_NAME}.md" "evidence/logs/${REPORT_NAME}-${STAMP}.md"

echo
ok "Stack drift status: $(jq -r .StackDriftStatus <<<"$STATUS_JSON")  (drifted resources: $(jq -r '.DriftedStackResourceCount // 0' <<<"$STATUS_JSON"))"
ok "Report: reports/${REPORT_NAME}.md   Raw JSON: $RAW"
