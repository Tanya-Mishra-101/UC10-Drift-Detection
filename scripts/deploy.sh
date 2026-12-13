#!/usr/bin/env bash
# Deploy the UC10 stacks in dependency order. Safe to re-run (idempotent):
# unchanged stacks are skipped, changed stacks are updated via change sets.
#
# Usage:
#   ./scripts/deploy.sh                          # everything
#   ./scripts/deploy.sh target                   # one stack
#   ./scripts/deploy.sh all --remediation disabled   # deploy with the kill switch off
#   ./scripts/deploy.sh eventbridge --remediation enabled
#   ./scripts/deploy.sh lambda --dry-run true
#
# Stacks: foundation sns iam target config ssm lambda eventbridge
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT_DIR" || exit 1

WHAT="${1:-all}"; shift || true
REMEDIATION_STATE=""
DRY_RUN="false"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --remediation) REMEDIATION_STATE=$(tr '[:lower:]' '[:upper:]' <<<"$2"); shift 2 ;;
    --dry-run)     DRY_RUN="$2"; shift 2 ;;
    *) die "Unknown option $1" ;;
  esac
done

require_identity
[[ "$ADMIN_EMAIL" != "CHANGE_ME@example.com" ]] || die "Set ADMIN_EMAIL in parameters/dev.env first."
mkdir -p build evidence/logs

# Keep the current kill-switch value unless one was given explicitly.
if [[ -z "$REMEDIATION_STATE" ]]; then
  REMEDIATION_STATE=$(stack_output eventbridge RemediationState 2>/dev/null || true)
  [[ "$REMEDIATION_STATE" == "ENABLED" || "$REMEDIATION_STATE" == "DISABLED" ]] || REMEDIATION_STATE="ENABLED"
fi

deploy_stack() {   # deploy_stack <short-name> [Param=Value ...]
  local short=$1; shift
  local name; name=$(stack_name "$short")
  # Project is tagged inside target.yaml itself (IAM conditions depend on it),
  # so it is not repeated as a stack-level tag there.
  local tags=(Environment="$ENVIRONMENT" Owner="$OWNER" CostCenter="$COST_CENTER" ManagedBy=CloudFormation)
  [[ "$short" != "target" ]] && tags+=(Project="$PROJECT")

  info "Deploying stack $name"
  aws cloudformation deploy \
    --stack-name "$name" \
    --template-file "cloudformation/$short.yaml" \
    --parameter-overrides Project="$PROJECT" "$@" \
    --capabilities CAPABILITY_NAMED_IAM \
    --tags "${tags[@]}" \
    --no-fail-on-empty-changeset \
    || { aws cloudformation describe-stack-events --stack-name "$name" --max-items 15 \
           --query "StackEvents[?contains(ResourceStatus,'FAILED')].[LogicalResourceId,ResourceStatusReason]" \
           --output table >&2; die "Stack $name failed - see the reasons above"; }
  ok "$name is up to date"
}

start_recorder() {
  local rec="${PROJECT}-recorder"
  aws configservice start-configuration-recorder --configuration-recorder-name "$rec"
  local recording
  recording=$(aws configservice describe-configuration-recorder-status \
    --configuration-recorder-names "$rec" --query 'ConfigurationRecordersStatus[0].recording' --output text)
  [[ "$recording" == "True" ]] && ok "Config recorder $rec is recording" || die "Recorder $rec is not recording"
}

enable_automation_script_logs() {
  # Account-level SSM setting: send aws:executeScript output to CloudWatch Logs.
  local group="/${PROJECT}/ssm-automation"
  if aws ssm update-service-setting --setting-id /ssm/automation/customer-script-log-destination --setting-value CloudWatch \
     && aws ssm update-service-setting --setting-id /ssm/automation/customer-script-log-group-name --setting-value "$group"; then
    ok "SSM Automation script output -> CloudWatch Logs group $group"
  else
    warn "Could not enable SSM script logging (runbooks still work; outputs remain visible in the SSM console)"
  fi
}

package_lambda() {
  local bucket hash key
  bucket=$(stack_output foundation ArtifactsBucketName)
  rm -f build/lambda.zip
  (cd lambda && zip -q -X ../build/lambda.zip common.py remediation_handler.py notification_handler.py)
  hash=$(cat lambda/common.py lambda/remediation_handler.py lambda/notification_handler.py | sha256sum | cut -c1-12)
  key="lambda/${PROJECT}-lambda-${hash}.zip"
  aws s3 cp build/lambda.zip "s3://${bucket}/${key}" --only-show-errors
  ok "Lambda code uploaded (s3://${bucket}/${key})" >&2
  echo "$key"
}

run() {
  case "$1" in
    foundation)  deploy_stack foundation Environment="$ENVIRONMENT" AdminEmail="$ADMIN_EMAIL" \
                   MonthlyBudgetUSD="$MONTHLY_BUDGET_USD" RecordRetentionDays="$RECORD_RETENTION_DAYS" ;;
    sns)         deploy_stack sns AdminEmail="$ADMIN_EMAIL" ;;
    iam)         deploy_stack iam ;;
    target)      deploy_stack target ;;
    config)      deploy_stack config RecordRetentionDays="$RECORD_RETENTION_DAYS"; start_recorder ;;
    ssm)         deploy_stack ssm LogRetentionDays="$LOG_RETENTION_DAYS"; enable_automation_script_logs ;;
    lambda)      local key; key=$(package_lambda)
                 deploy_stack lambda Environment="$ENVIRONMENT" CodeS3Key="$key" DryRun="$DRY_RUN" \
                   LogRetentionDays="$LOG_RETENTION_DAYS" ;;
    eventbridge) deploy_stack eventbridge RemediationState="$REMEDIATION_STATE"
                 ok "Automatic remediation is $REMEDIATION_STATE" ;;
    *) die "Unknown stack '$1'" ;;
  esac
}

ORDER=(foundation sns iam target config ssm lambda eventbridge)
LOG="evidence/logs/deploy-$(ts).log"
{
  echo "UC10 deployment $(date -u) - region $REGION - account ********${ACCOUNT_ID: -4}"
  if [[ "$WHAT" == "all" ]]; then
    for s in "${ORDER[@]}"; do run "$s"; done
  else
    run "$WHAT"
  fi

  info "Stack status"
  aws cloudformation list-stacks \
    --query "StackSummaries[?starts_with(StackName,'${PROJECT}-') && StackStatus!='DELETE_COMPLETE'].[StackName,StackStatus,LastUpdatedTime||CreationTime]" \
    --output table
  if stack_exists sns; then
    info "SNS subscription status (must be confirmed from the e-mail AWS sent you)"
    aws sns list-subscriptions-by-topic --topic-arn "$(stack_output sns AlertsTopicArn)" \
      --query 'Subscriptions[].[Protocol,SubscriptionArn]' --output text \
      | sed -E 's/arn:aws:sns:[^ ]+/CONFIRMED/'
  fi
} 2>&1 | tee >(mask > "$LOG")
ok "Deployment log saved to $LOG"
