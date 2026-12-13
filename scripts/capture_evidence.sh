#!/usr/bin/env bash
# Collect evidence from AWS into a folder (account IDs masked):
#   stacks, Config recorder/rules/compliance, EventBridge rules and targets,
#   Lambda logs, SSM Automation runs + script logs, SNS subscriptions,
#   S3 remediation records, and the deployed SSM documents (exported to ssm/).
#
# Usage: ./scripts/capture_evidence.sh [output-dir] [minutes-of-logs]
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT_DIR" || exit 1
require_identity

OUT="${1:-evidence/logs/snapshot-$(ts)}"
MINUTES="${2:-60}"
mkdir -p "$OUT" ssm
START_MS=$(( ($(date +%s) - MINUTES * 60) * 1000 ))
save() { mask > "$OUT/$1"; echo "    $OUT/$1"; }

info "Saving evidence to $OUT (logs from the last $MINUTES minutes)"

aws cloudformation list-stacks \
  --query "StackSummaries[?starts_with(StackName,'${PROJECT}-') && StackStatus!='DELETE_COMPLETE'].[StackName,StackStatus,LastUpdatedTime||CreationTime]" \
  --output table | save 01-stacks.txt

aws configservice describe-configuration-recorders --output json | save 02-config-recorder.json
aws configservice describe-configuration-recorder-status --output json | save 02-config-recorder-status.json
aws configservice describe-delivery-channels --output json | save 02-config-delivery-channel.json
aws configservice describe-config-rules --config-rule-names "${PROJECT}-restricted-ssh" "${PROJECT}-s3-bucket-public-read-prohibited" \
  --output json | save 03-config-rules.json
python3 scripts/check_compliance.py --output "$OUT/04-compliance.md" --label "Snapshot $(date -u +%H:%M:%SZ)" >/dev/null \
  && echo "    $OUT/04-compliance.md"

for r in config-noncompliant config-compliance-restored ssm-automation-status retry-sweep; do
  { aws events describe-rule --name "${PROJECT}-$r" --output json
    aws events list-targets-by-rule --rule "${PROJECT}-$r" --output json; } 2>/dev/null
done | save 05-eventbridge-rules.json

for fn in remediation-orchestrator notifier; do
  aws logs filter-log-events --log-group-name "/aws/lambda/${PROJECT}-$fn" --start-time "$START_MS" \
    --query 'events[].[timestamp,message]' --output text 2>/dev/null \
    | python3 -c 'import sys,datetime as d
for l in sys.stdin:
    t,_,m=l.partition("\t")
    if t.isdigit(): print(d.datetime.fromtimestamp(int(t)/1000,d.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), m.rstrip())' \
    | save "06-lambda-$fn.log"
done

aws logs filter-log-events --log-group-name "/${PROJECT}/ssm-automation" --start-time "$START_MS" \
  --query 'events[].message' --output text 2>/dev/null | save 07-ssm-automation-script.log

for doc in "${PROJECT}-remediate-unrestricted-ssh" "${PROJECT}-remediate-public-s3"; do
  aws ssm describe-automation-executions --filters "Key=DocumentNamePrefix,Values=$doc" \
    --query 'AutomationExecutionMetadataList[:10].[AutomationExecutionId,AutomationExecutionStatus,ExecutionStartTime,ExecutionEndTime]' \
    --output table
done | save 08-ssm-executions.txt

aws sns list-subscriptions-by-topic --topic-arn "$(stack_output sns AlertsTopicArn)" \
  --query 'Subscriptions[].{Protocol:Protocol,Endpoint:Endpoint,Status:SubscriptionArn}' --output json \
  | jq '.[].Status |= (if startswith("arn:") then "Confirmed" else . end)' \
  | sed -E 's/"([^"@]{2})[^"@]*@/"\1***@/' | save 09-sns-subscriptions.json

EVB=$(stack_output foundation EvidenceBucketName)
mkdir -p "$OUT/10-remediation-records"
aws s3 cp "s3://$EVB/remediation-records/" "$OUT/10-remediation-records/" --recursive --only-show-errors || true
find "$OUT/10-remediation-records" -type f -name '*.json' -exec sh -c \
  'sed -E "s/([^0-9]|^)[0-9]{8}([0-9]{4})([^0-9]|$)/\1********\2\3/g" "$1" > "$1.tmp" && mv "$1.tmp" "$1"' _ {} \;
echo "    $OUT/10-remediation-records/"

aws cloudwatch describe-alarms --alarm-name-prefix "${PROJECT}-" \
  --query 'MetricAlarms[].[AlarmName,StateValue,StateUpdatedTimestamp]' --output table | save 11-alarms.txt

info "Exporting deployed SSM documents to ssm/"
aws ssm get-document --name "${PROJECT}-remediate-unrestricted-ssh" --document-format YAML \
  --query Content --output text > ssm/remediate_ssh.yaml
aws ssm get-document --name "${PROJECT}-remediate-public-s3" --document-format YAML \
  --query Content --output text > ssm/remediate_s3.yaml
ok "Evidence captured in $OUT"
