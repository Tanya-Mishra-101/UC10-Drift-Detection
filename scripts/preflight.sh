#!/usr/bin/env bash
# UC10 preflight - verifies tools, identity, region and account readiness.
# READ-ONLY: makes no changes to your AWS account.
#   ./scripts/preflight.sh | tee evidence/logs/preflight.txt
set -uo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=/dev/null
source "$ROOT_DIR/parameters/dev.env"
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""

PASS=0; WARN=0; FAIL=0
ok()   { echo "  [PASS] $*"; PASS=$((PASS+1)); }
warn() { echo "  [WARN] $*"; WARN=$((WARN+1)); }
bad()  { echo "  [FAIL] $*"; FAIL=$((FAIL+1)); }
summary() {
  echo; echo "== Summary: $PASS passed, $WARN warnings, $FAIL failed =="
  if [[ $FAIL -eq 0 ]]; then echo "Ready to deploy."; else echo "Fix the FAIL items before deploying."; fi
}

echo "UC10 preflight - $(date -u +%Y-%m-%dT%H:%M:%SZ)"

echo; echo "== 1. Tools =="
for t in aws python3 git jq zip; do
  command -v "$t" >/dev/null 2>&1 && ok "$t found" || bad "$t not installed"
done
command -v cfn-lint >/dev/null 2>&1 && ok "cfn-lint found" || warn "cfn-lint missing - run ./scripts/setup_cloudshell.sh"
v=$(aws --version 2>&1); [[ "$v" == aws-cli/2.* ]] && ok "AWS CLI v2 (${v%% *})" || bad "AWS CLI v2 required: $v"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)' && ok "Python $(python3 -V | cut -d' ' -f2)" || bad "Python 3.9+ required"
python3 -c 'import boto3' 2>/dev/null && ok "boto3 importable" || bad "boto3 missing - run ./scripts/setup_cloudshell.sh"

echo; echo "== 2. Parameters and credential hygiene =="
[[ "$ADMIN_EMAIL" != "CHANGE_ME@example.com" && "$ADMIN_EMAIL" == *@*.* ]] \
  && ok "ADMIN_EMAIL set" || bad "Edit ADMIN_EMAIL in parameters/dev.env"
if [[ -n "${AWS_ACCESS_KEY_ID:-}" && -z "${AWS_CONTAINER_CREDENTIALS_FULL_URI:-}" ]]; then
  warn "Static access keys are set in environment variables - prefer console/SSO credentials"
else
  ok "No static access keys in environment variables"
fi
# Scan only the project's own files: installed tools (.venv, aws/) contain
# AWS's documentation example keys, which would be false positives.
if grep -rqsE 'AKIA[0-9A-Z]{16}' "$ROOT_DIR" \
     --exclude-dir=.git --exclude-dir=.venv --exclude-dir=aws \
     --exclude-dir=__pycache__ --exclude-dir=build --exclude-dir=raw; then
  bad "Something that looks like an AWS access key exists in the project files!"
else
  ok "No access keys found in the project files"
fi

echo; echo "== 3. Identity =="
if ! ID=$(aws sts get-caller-identity --output json 2>&1); then
  bad "Not authenticated: ${ID:0:200}"; summary; exit 1
fi
ARN=$(jq -r .Arn <<<"$ID"); ACCT=$(jq -r .Account <<<"$ID")
echo "  Account: ********${ACCT: -4}"
if [[ "$ARN" == *":root" ]]; then
  bad "Signed in as ROOT - sign in through the IAM Identity Center portal instead"
elif [[ "$ARN" == *"AWSReservedSSO_"* ]]; then
  ok "IAM Identity Center session ($(cut -d/ -f2 <<<"$ARN" | cut -d_ -f1-2))"
else
  warn "Not an Identity Center role: $(sed -E 's/[0-9]{12}/************/' <<<"$ARN")"
fi

echo; echo "== 4. Region =="
[[ "$(aws configure get region 2>/dev/null || echo "$AWS_REGION")" == "$REGION" || "$AWS_REGION" == "$REGION" ]] \
  && ok "Region $REGION" || bad "Region mismatch (expected $REGION)"

echo; echo "== 5. Service access (read-only calls) =="
check() {
  local name=$1; shift; local err
  if err=$("$@" 2>&1 >/dev/null); then ok "$name"; else bad "$name - ${err:0:160}"; fi
}
check "CloudFormation"  aws cloudformation list-stacks --max-items 1
check "AWS Config"      aws configservice describe-configuration-recorders
check "EventBridge"     aws events list-rules --limit 1
check "Lambda"          aws lambda list-functions --max-items 1
check "Systems Manager" aws ssm list-documents --max-results 1
check "SNS"             aws sns list-topics
check "S3"              aws s3api list-buckets --max-items 1
check "IAM"             aws iam get-account-summary
check "KMS"             aws kms list-aliases --limit 1
check "SQS"             aws sqs list-queues --max-results 1
check "CloudWatch Logs" aws logs describe-log-groups --limit 1

echo; echo "== 6. AWS Config readiness (one recorder per region) =="
REC=$(aws configservice describe-configuration-recorders --query 'ConfigurationRecorders[].name' --output text 2>/dev/null)
CH=$(aws configservice describe-delivery-channels --query 'DeliveryChannels[].name' --output text 2>/dev/null)
if [[ -z "$REC" && -z "$CH" ]]; then
  ok "No existing recorder or delivery channel"
elif [[ "$REC" == "${PROJECT}-recorder" ]]; then
  ok "Existing recorder is the project's own (${PROJECT}-recorder)"
else
  bad "A different Config recorder ('$REC') / channel ('$CH') already exists - config.yaml cannot create a second one"
fi

echo; echo "== 7. S3 account-level Block Public Access =="
if BPA=$(aws s3control get-public-access-block --account-id "$ACCT" --output json 2>/dev/null); then
  echo "  $(jq -c .PublicAccessBlockConfiguration <<<"$BPA")"
  ok "Account-level Block Public Access is configured"
else
  warn "Account-level Block Public Access not configured (the S3 demo restore step will enable it)"
fi

echo; echo "== 8. Existing ${PROJECT} stacks =="
aws cloudformation list-stacks --query "StackSummaries[?starts_with(StackName,'${PROJECT}-') && StackStatus!='DELETE_COMPLETE'].[StackName,StackStatus]" --output text | sed 's/^/  /'
ok "Stack listing complete"

summary
[[ $FAIL -eq 0 ]]
