# Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `Not signed in to AWS` | CloudShell session expired, or you are not signed in | Reopen the console through the access portal, reopen CloudShell, `cd UC10-Drift-Detection` |
| `You are using the ROOT user` | signed in as root | Sign out; use the IAM Identity Center portal URL |
| `Set ADMIN_EMAIL in parameters/dev.env first` | placeholder e-mail | `sed -i 's/CHANGE_ME@example.com/you@x.com/' parameters/dev.env` |
| `/bin/bash^M: bad interpreter` | file saved with Windows line endings | `sed -i 's/\r$//' scripts/*.sh scripts/*.py` |
| `Permission denied` running a script | executable bit lost in the zip | `chmod +x scripts/*.sh scripts/*.py` |
| `cfn-lint: command not found` | tools not installed in this shell | `bash scripts/setup_cloudshell.sh && source ~/.bashrc` |
| Config stack fails: `MaxNumberOfConfigurationRecordersExceededException` / delivery channel exists | the account already has a Config recorder | `aws configservice describe-configuration-recorders` and send the output to your mentor; the design can reuse the existing recorder |
| Config stack fails: `InsufficientDeliveryPolicyException` | bucket policy not yet effective | `./scripts/deploy.sh config` again |
| `Export uc10-… cannot be deleted as it is in use` | deleting stacks in the wrong order | use `./scripts/cleanup.sh` (reverse order) |
| `No export named uc10-… found` | deploying a stack before its dependencies | `./scripts/deploy.sh all`, or deploy in order: foundation sns iam target config ssm lambda eventbridge |
| Stack stuck in `ROLLBACK_COMPLETE` | first creation failed | `aws cloudformation delete-stack --stack-name uc10-<name>`, wait, fix the cause, redeploy |
| No e-mails at all | subscription not confirmed | click the link in "AWS Notification - Subscription Confirmation" (check spam); then `./scripts/deploy.sh sns` |
| `check_compliance.py` shows no evaluations | Config still doing its first evaluation | wait 5-10 min; `python3 scripts/check_compliance.py --reevaluate` |
| Resource never becomes NON_COMPLIANT | rule scope tag missing, or the recorder is stopped | `aws configservice describe-configuration-recorder-status` (recording must be true); check the tags `AutoRemediate=true` |
| NON_COMPLIANT but nothing happens | kill switch DISABLED, or the event arrived while it was disabled | `./scripts/deploy.sh eventbridge --remediation enabled` then `./scripts/sweep.sh` |
| Orchestrator log `REMEDIATION_SKIPPED` | resource not tagged / outside scope (by design) | read the `reason` field in the log |
| Orchestrator log `DUPLICATE_EVENT` | that event was already processed (by design) | nothing to do; `sweep.sh` uses a new event ID each hour |
| SSM execution `Failed` with `ManualReviewRequired` | a wide port range opens 22 (by design) | `./scripts/introduce_violation.sh ssh-cleanup` |
| SSM execution `Failed` with `AccessDenied` | SG not tagged `Project=uc10` / `AutoRemediate=true` (IAM condition) | check the tags in the EC2 console; redeploy `target` |
| S3 demo: `Could not attach the policy` | account BPA change still propagating | wait one minute; rerun `./scripts/run_demo.sh s3` |
| S3 demo interrupted | account-level BPA left relaxed | `./scripts/introduce_violation.sh s3-restore` (cleanup.sh also does this) |
| `run_demo.sh` timeout | Config was slow | rerun the same scenario, or check status with `check_compliance.py` |
| CloudShell disconnected during a demo | about 20-30 min idle timeout | reopen; run the restore command for that scenario, then rerun the scenario |
| `cleanup.sh` fails deleting a bucket | objects added after emptying | rerun `./scripts/cleanup.sh` |
| `uc10-dlq-not-empty` alarm | an event failed all retries | `aws sqs receive-message --queue-url $(aws sqs get-queue-url --queue-name uc10-remediation-dlq --query QueueUrl --output text)` to inspect; fix the cause; `./scripts/sweep.sh` |

## Useful commands
```bash
# Live logs of the orchestrator
aws logs tail /aws/lambda/uc10-remediation-orchestrator --since 30m --follow
# Only the decisions
aws logs filter-log-events --log-group-name /aws/lambda/uc10-remediation-orchestrator \
  --filter-pattern '{ $.event = "REMEDIATION_*" }' --query 'events[].message' --output text
# Recent runbook executions
aws ssm describe-automation-executions --filters Key=DocumentNamePrefix,Values=uc10-remediate \
  --query 'AutomationExecutionMetadataList[:5].[AutomationExecutionId,DocumentName,AutomationExecutionStatus]' --output table
# Recorder status
aws configservice describe-configuration-recorder-status
```
