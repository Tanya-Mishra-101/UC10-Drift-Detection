#!/usr/bin/env bash
# Introduce or undo a CONTROLLED compliance violation on the project's test
# resources ONLY. Every action first verifies the target is tagged
# Project=<project> and AutoRemediate=true; anything else is refused.
#
# Usage:
#   ./scripts/introduce_violation.sh ssh          # SSH 22 open to 0.0.0.0/0 (auto-fixable)
#   ./scripts/introduce_violation.sh ssh-wide     # TCP 0-65535 open to 0.0.0.0/0 (failure scenario)
#   ./scripts/introduce_violation.sh ssh-cleanup  # manual recovery: remove any 0.0.0.0/0 ingress
#   ./scripts/introduce_violation.sh s3           # make the EMPTY test bucket publicly readable
#   ./scripts/introduce_violation.sh s3-restore   # restore bucket + account Block Public Access
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT_DIR" || exit 1
require_identity
mkdir -p evidence/raw

ACTION="${1:-}"

tls_only_policy() {
  local b=$1
  cat <<EOF
{"Version":"2012-10-17","Statement":[
 {"Sid":"DenyInsecureTransport","Effect":"Deny","Principal":"*","Action":"s3:*",
  "Resource":["arn:aws:s3:::$b","arn:aws:s3:::$b/*"],"Condition":{"Bool":{"aws:SecureTransport":"false"}}}]}
EOF
}

public_read_policy() {
  local b=$1
  cat <<EOF
{"Version":"2012-10-17","Statement":[
 {"Sid":"DenyInsecureTransport","Effect":"Deny","Principal":"*","Action":"s3:*",
  "Resource":["arn:aws:s3:::$b","arn:aws:s3:::$b/*"],"Condition":{"Bool":{"aws:SecureTransport":"false"}}},
 {"Sid":"UC10ControlledViolationPublicRead","Effect":"Allow","Principal":"*","Action":"s3:GetObject",
  "Resource":"arn:aws:s3:::$b/*"}]}
EOF
}

case "$ACTION" in
  ssh)
    SG=$(target_sg); assert_sg_is_test_resource "$SG"
    info "Adding inbound SSH (22) from 0.0.0.0/0 to $SG"
    aws ec2 authorize-security-group-ingress --group-id "$SG" --ip-permissions \
      'IpProtocol=tcp,FromPort=22,ToPort=22,IpRanges=[{CidrIp=0.0.0.0/0,Description="UC10 controlled violation"}]' \
      --query 'SecurityGroupRules[].SecurityGroupRuleId' --output text
    ok "Violation introduced at $(date -u +%H:%M:%SZ). AWS Config usually notices within a few minutes."
    ;;

  ssh-wide)
    SG=$(target_sg); assert_sg_is_test_resource "$SG"
    info "Adding inbound TCP 0-65535 from 0.0.0.0/0 to $SG (deliberately NOT auto-fixable)"
    aws ec2 authorize-security-group-ingress --group-id "$SG" --ip-permissions \
      'IpProtocol=tcp,FromPort=0,ToPort=65535,IpRanges=[{CidrIp=0.0.0.0/0,Description="UC10 failure scenario"}]' \
      --query 'SecurityGroupRules[].SecurityGroupRuleId' --output text
    ok "Wide rule added. Expected: Config NON_COMPLIANT -> runbook refuses -> FAILED/manual-review alert."
    ;;

  ssh-cleanup)
    SG=$(target_sg); assert_sg_is_test_resource "$SG"
    IDS=$(aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$SG" \
      --query "SecurityGroupRules[?IsEgress==\`false\` && (CidrIpv4=='0.0.0.0/0' || CidrIpv6=='::/0')].SecurityGroupRuleId" \
      --output text)
    if [[ -z "$IDS" || "$IDS" == "None" ]]; then
      ok "No internet-facing ingress rules on $SG"
    else
      info "Manual recovery: revoking $IDS on $SG"
      # shellcheck disable=SC2086
      aws ec2 revoke-security-group-ingress --group-id "$SG" --security-group-rule-ids $IDS >/dev/null
      ok "Removed. Config should report COMPLIANT within a few minutes."
    fi
    ;;

  s3)
    B=$(target_bucket); assert_bucket_is_test_resource "$B"
    COUNT=$(aws s3api list-objects-v2 --bucket "$B" --max-items 1 --query 'length(Contents || `[]`)' --output text)
    [[ "$COUNT" == "0" ]] || die "Refusing: $B is not empty ($COUNT objects). The demo bucket must be empty."
    cat <<EOF

${c_yellow}This temporarily relaxes ACCOUNT-LEVEL S3 Block Public Access (policy settings
only) so that the EMPTY bucket $B can be made publicly readable.
While relaxed, other buckets in this account could ALSO be made public by a policy
change. Run './scripts/introduce_violation.sh s3-restore' when the demo is done
(run_demo.sh does this automatically).${c_off}
EOF
    confirm "Proceed?"
    aws s3control get-public-access-block --account-id "$ACCOUNT_ID" --output json \
      > evidence/raw/account-bpa-before-s3-demo.json 2>/dev/null || echo '{}' > evidence/raw/account-bpa-before-s3-demo.json

    info "Account-level BPA: keep ACL blocks, relax policy blocks"
    aws s3control put-public-access-block --account-id "$ACCOUNT_ID" --public-access-block-configuration \
      BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=false,RestrictPublicBuckets=false
    info "Bucket-level BPA on $B: relax policy blocks"
    aws s3api put-public-access-block --bucket "$B" --public-access-block-configuration \
      BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=false,RestrictPublicBuckets=false

    info "Attaching a public-read bucket policy (retrying while the BPA change propagates)"
    for i in $(seq 1 12); do
      if aws s3api put-bucket-policy --bucket "$B" --policy "$(public_read_policy "$B")" 2>/dev/null; then
        ok "Public-read policy attached at $(date -u +%H:%M:%SZ)"; break
      fi
      [[ $i == 12 ]] && die "Could not attach the policy - Block Public Access change has not propagated yet; re-run in a minute."
      sleep 10
    done
    ;;

  s3-restore)
    B=$(target_bucket); assert_bucket_is_test_resource "$B"
    info "Restoring TLS-only bucket policy on $B"
    aws s3api put-public-access-block --bucket "$B" --public-access-block-configuration \
      BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
    aws s3api put-bucket-policy --bucket "$B" --policy "$(tls_only_policy "$B")"
    info "Enabling ALL account-level Block Public Access settings"
    aws s3control put-public-access-block --account-id "$ACCOUNT_ID" --public-access-block-configuration \
      BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
    ok "Bucket and account Block Public Access fully enabled"
    ;;

  *)
    sed -n '2,13p' "$0"; exit 1 ;;
esac
