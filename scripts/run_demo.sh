#!/usr/bin/env bash
# End-to-end demonstration with automatic evidence capture.
#
#   ./scripts/run_demo.sh ssh       SSH violation -> detect -> remediate -> verify
#   ./scripts/run_demo.sh s3        public-bucket violation -> ... (asks for confirmation)
#   ./scripts/run_demo.sh failure   un-fixable wide rule -> runbook refuses -> FAILED alert
#                                   -> manual recovery -> COMPLIANT
#
# Everything is saved under evidence/logs/<scenario>-<timestamp>/ and the
# before/after compliance snapshots go to reports/. Expect 10-25 minutes per
# scenario: AWS Config evaluation is the slow part.
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT_DIR" || exit 1
require_identity

SCENARIO="${1:-}"
[[ "$SCENARIO" =~ ^(ssh|s3|failure)$ ]] || { sed -n '2,11p' "$0"; exit 1; }
STAMP=$(ts)
OUT="evidence/logs/${SCENARIO}-${STAMP}"
mkdir -p "$OUT"
exec > >(tee >(mask > "$OUT/00-demo-console.log")) 2>&1

SSH_RULE="${PROJECT}-restricted-ssh"
S3_RULE="${PROJECT}-s3-bucket-public-read-prohibited"
[[ "$(stack_output eventbridge RemediationState)" == "ENABLED" ]] \
  || die "Automatic remediation is DISABLED. Run: ./scripts/deploy.sh eventbridge --remediation enabled"

pause_for_screenshot() {
  echo
  echo "${c_yellow}>>> SCREENSHOT: $1${c_off}"
  [[ "${ASSUME_YES:-0}" == "1" ]] || read -r -p "    Press Enter when done... " _
}

case "$SCENARIO" in
  ssh|failure) RULE=$SSH_RULE; RES=$(target_sg); DOC="${PROJECT}-remediate-unrestricted-ssh"; PARAM=GroupId ;;
  s3)          RULE=$S3_RULE;  RES=$(target_bucket); DOC="${PROJECT}-remediate-public-s3"; PARAM=BucketName ;;
esac

info "Scenario '$SCENARIO' on $RES (rule $RULE) - evidence folder $OUT"

# ---------------------------------------------------------------- 1. BEFORE
info "Step 1/7  Baseline compliance (expect COMPLIANT)"
python3 scripts/check_compliance.py --rule "$RULE" --resource "$RES" --wait-for COMPLIANT --timeout 900 \
  --output "$OUT/01-compliance-before.md" --label "Before ${SCENARIO} violation"
[[ "$SCENARIO" == "ssh" ]] && cp "$OUT/01-compliance-before.md" reports/compliance-before.md
pause_for_screenshot "AWS Config console > Rules > $RULE showing the resource COMPLIANT"

# ---------------------------------------------------------------- 2. VIOLATE
info "Step 2/7  Introducing the controlled violation"
SINCE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
case "$SCENARIO" in
  ssh)     ./scripts/introduce_violation.sh ssh ;;
  failure) ./scripts/introduce_violation.sh ssh-wide ;;
  s3)      ./scripts/introduce_violation.sh s3 ;;
esac

# ---------------------------------------------------------------- 3. DETECT
info "Step 3/7  Waiting for AWS Config to report NON_COMPLIANT"
python3 scripts/check_compliance.py --rule "$RULE" --resource "$RES" --wait-for NON_COMPLIANT --timeout 1500 \
  --output "$OUT/03-compliance-noncompliant.md" --label "After ${SCENARIO} violation (detected)"
[[ "$SCENARIO" == "ssh" ]] && cp "$OUT/03-compliance-noncompliant.md" reports/compliance-during.md
pause_for_screenshot "Config rule $RULE showing NON_COMPLIANT, and the 'NON_COMPLIANT resource detected' + 'Remediation initiated' e-mails"

# ---------------------------------------------------------------- 4. REMEDIATE
info "Step 4/7  Waiting for the SSM Automation run (triggered via EventBridge -> Lambda)"
set +e
python3 scripts/wait_for_remediation.py --document "$DOC" --parameter "$PARAM" --resource "$RES" \
  --since "$SINCE" --save "$OUT/04-ssm-execution.json"
RUN_RC=$?
set -e
if [[ "$SCENARIO" == "failure" ]]; then
  [[ $RUN_RC -eq 3 ]] && ok "Runbook FAILED as designed (ManualReviewRequired)" \
                     || warn "Expected the runbook to fail; exit code was $RUN_RC"
  pause_for_screenshot "SSM > Automation > the FAILED execution (step VerifyNoOpenSsh) and the 'Remediation FAILED - manual review required' e-mail"
  info "Recovery: an engineer removes the wide rule by hand"
  ./scripts/introduce_violation.sh ssh-cleanup
else
  [[ $RUN_RC -eq 0 ]] || die "Remediation did not succeed (exit $RUN_RC) - see $OUT/04-ssm-execution.json"
  pause_for_screenshot "SSM > Automation > the SUCCESS execution with both steps, and the 'Remediation succeeded' e-mail"
fi

# ---------------------------------------------------------------- 5. VERIFY
info "Step 5/7  Verifying the resource itself"
case "$SCENARIO" in
  ssh|failure)
    aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$RES" \
      --query 'SecurityGroupRules[].{Rule:SecurityGroupRuleId,Egress:IsEgress,Proto:IpProtocol,From:FromPort,To:ToPort,CIDR:CidrIpv4||CidrIpv6}' \
      --output table | tee "$OUT/05-security-group-rules-after.txt"
    ;;
  s3)
    aws s3api get-public-access-block --bucket "$RES" --output json | tee "$OUT/05-bucket-bpa-after.json"
    aws s3api get-bucket-policy-status --bucket "$RES" --output json | tee "$OUT/05-bucket-policy-status-after.json"
    ;;
esac

# ---------------------------------------------------------------- 6. CONFIG AGAIN
info "Step 6/7  Waiting for AWS Config to report COMPLIANT again"
python3 scripts/check_compliance.py --rule "$RULE" --resource "$RES" --wait-for COMPLIANT --timeout 1500 \
  --output "$OUT/06-compliance-after.md" --label "After ${SCENARIO} remediation"
[[ "$SCENARIO" == "ssh" ]] && cp "$OUT/06-compliance-after.md" reports/compliance-after.md
pause_for_screenshot "Config rule $RULE COMPLIANT again, and the 'Compliance restored' e-mail"

[[ "$SCENARIO" == "s3" ]] && { info "Restoring account-level Block Public Access"; ASSUME_YES=1 ./scripts/introduce_violation.sh s3-restore; }

# ---------------------------------------------------------------- 7. EVIDENCE
info "Step 7/7  Capturing logs and records"
./scripts/capture_evidence.sh "$OUT/07-snapshot" 90
ok "Scenario '$SCENARIO' complete. Evidence: $OUT"
