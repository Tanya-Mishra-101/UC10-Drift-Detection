#!/usr/bin/env bash
# Remove EVERYTHING this project created, in reverse dependency order, after
# downloading the remediation records as evidence.
#
#   ./scripts/cleanup.sh          (asks for confirmation)
#   ASSUME_YES=1 ./scripts/cleanup.sh
#
# Not removed (free, account-level): IAM Identity Center, your admin user.
# The KMS key is scheduled for deletion after a 7-day waiting period (AWS minimum).
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT_DIR" || exit 1
require_identity

confirm "This deletes all ${PROJECT}-* stacks, buckets and logs in $REGION."
LOG="evidence/logs/cleanup-$(ts).log"
mkdir -p evidence/logs evidence/raw

empty_bucket() {
  local b=$1
  if aws s3api head-bucket --bucket "$b" 2>/dev/null; then
    info "Emptying s3://$b"
    aws s3 rm "s3://$b" --recursive --only-show-errors
  fi
}

delete_stack() {
  local short=$1 name; name=$(stack_name "$short")
  if stack_exists "$short"; then
    info "Deleting stack $name"
    aws cloudformation delete-stack --stack-name "$name"
    aws cloudformation wait stack-delete-complete --stack-name "$name" \
      || die "Deletion of $name failed - check its Events tab in the CloudFormation console, then re-run cleanup."
    ok "$name deleted"
  fi
}

{
  # 1. Keep the evidence
  if stack_exists foundation; then
    EVB=$(stack_output foundation EvidenceBucketName)
    info "Downloading remediation records to evidence/raw/s3-remediation-records/"
    aws s3 cp "s3://$EVB/remediation-records/" evidence/raw/s3-remediation-records/ --recursive --only-show-errors || true
  fi

  # 2. Put S3 public-access protection back (in case a demo was interrupted)
  info "Ensuring account-level S3 Block Public Access is fully enabled"
  aws s3control put-public-access-block --account-id "$ACCOUNT_ID" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

  # 3. Event routing first, so nothing fires during teardown
  delete_stack eventbridge
  delete_stack lambda

  # 4. SSM documents + account-level script-log setting
  delete_stack ssm
  aws ssm reset-service-setting --setting-id /ssm/automation/customer-script-log-destination >/dev/null 2>&1 || true
  aws ssm reset-service-setting --setting-id /ssm/automation/customer-script-log-group-name >/dev/null 2>&1 || true

  # 5. AWS Config: the recorder must be stopped before its delivery channel can be deleted
  if stack_exists config; then
    aws configservice stop-configuration-recorder --configuration-recorder-name "${PROJECT}-recorder" 2>/dev/null || true
    empty_bucket "$(stack_output config ConfigBucketName)"
    delete_stack config
  fi

  # 6. Test resources (remove any leftover demo rule first so the SG deletes cleanly)
  if stack_exists target; then
    empty_bucket "$(stack_output target TargetBucketName)"
    delete_stack target
  fi

  # 7. IAM, notifications, foundation
  delete_stack iam
  delete_stack sns
  if stack_exists foundation; then
    empty_bucket "$(stack_output foundation ArtifactsBucketName)"
    empty_bucket "$(stack_output foundation EvidenceBucketName)"
    delete_stack foundation
  fi

  # 8. Verify nothing is left behind
  info "Leftover check"
  LEFT_STACKS=$(aws cloudformation list-stacks \
    --query "StackSummaries[?starts_with(StackName,'${PROJECT}-') && StackStatus!='DELETE_COMPLETE'].StackName" --output text)
  LEFT_BUCKETS=$(aws s3api list-buckets --query "Buckets[?starts_with(Name,'${PROJECT}-')].Name" --output text)
  LEFT_LOGS=$(aws logs describe-log-groups --log-group-name-prefix "/aws/lambda/${PROJECT}-" --query 'logGroups[].logGroupName' --output text)
  LEFT_REC=$(aws configservice describe-configuration-recorders --query 'ConfigurationRecorders[].name' --output text)
  echo "  stacks : ${LEFT_STACKS:-none}"
  echo "  buckets: ${LEFT_BUCKETS:-none}"
  echo "  lambda log groups: ${LEFT_LOGS:-none}"
  echo "  config recorders : ${LEFT_REC:-none}"
  echo "  KMS key: scheduled for deletion (7-day AWS waiting period; no further action needed)"
  if [[ -z "$LEFT_STACKS$LEFT_BUCKETS$LEFT_LOGS$LEFT_REC" ]]; then
    ok "Cleanup complete - no ${PROJECT} resources remain."
  else
    warn "Some resources remain (listed above)."
  fi
} 2>&1 | tee >(mask > "$LOG")
