# Screenshot index

| File | Shows |
|---|---|
| `04-cfn-stacks-1.png` | CloudFormation console: 8 uc10 stacks CREATE_COMPLETE |
| `04-cfn-stacks-2.png` | CloudFormation console: remaining stacks (iam, sns, foundation) |
| `06-config-initial-compliant-cli.png` | check_compliance.py: both target resources COMPLIANT after deployment |
| `07-drift-baseline.png` | detect_drift.sh baseline: IN_SYNC, 0 drifted resources |
| `08-console-sg-ssh-added.png` | EC2 console: manual SSH 0.0.0.0/0 rule added next to HTTPS 443 (drift + violation) |
| `09-console-bucket-tag-edited.png` | S3 console: DriftDemo tag changed to edited-in-console (harmless drift) |
| `10-drift-results-console.png` | CloudFormation drift results: stack DRIFTED, bucket and SG MODIFIED, VPC IN_SYNC |
| `11-drift-details-sg-1.png` | Drift details for the SG: expected vs actual ingress (SSH rule added) |
| `11-drift-details-sg-2.png` | Drift details continued: tags expected vs actual |
| `12-config-sg-noncompliant.png` | Config rule uc10-restricted-ssh: SG Noncompliant (remediation disabled) |
| `13-emails-sweep-remediation-1.png` | Inbox: NON_COMPLIANT detected, Remediation FAILED to start (IAM bug) and the CloudWatch ALARM e-mail |
| `13-emails-sweep-remediation-2.png` | Inbox after the IAM fix: detected, initiated, succeeded |
| `23a-sweep-ssm-execution-success.png` | SSM execution 574fc2b0: Success, RemoveSshIngress + VerifyNoOpenSsh both Success |
| `14-drift-after-remediation.png` | detect_drift after remediation: SG IN_SYNC, bucket still MODIFIED |
| `20-ssh-before-compliant-1.png` | run_demo ssh step 1: baseline COMPLIANT (terminal) |
| `20-ssh-before-compliant-2.png` | Config rules: both Compliant before the SSH demo |
| `21-ssh-noncompliant-and-emails-1.png` | Config rules: uc10-restricted-ssh 1 noncompliant resource |
| `21-ssh-noncompliant-and-emails-2.png` | Inbox: NON_COMPLIANT detected + Remediation initiated (automatic trigger) |
| `23-ssh-ssm-execution-success-1.png` | SSM executions: SSH runbook runs Success |
| `23-ssh-ssm-execution-success-2.png` | Inbox: Remediation succeeded |
| `24-ssh-after-compliant-and-email-1.png` | Config rules: both Compliant after remediation |
| `24-ssh-after-compliant-and-email-2.png` | Inbox: Compliance restored |
| `30-failure-before-compliant.png` | Config rules: Compliant before the failure scenario |
| `30-failure-noncompliant-1.png` | Config rules: uc10-restricted-ssh noncompliant (wide 0-65535 rule) |
| `30-failure-noncompliant-2.png` | E-mail: DETECTED for the wide rule |
| `31-failure-ssm-failed.png` | SSM execution c29dbea5: Failed (runbook refused unsafe fix) |
| `32-failure-email.png` | E-mail: REMEDIATION FAILED - ManualReviewRequired, manual action required |
| `33-failure-recovered-1.png` | Config rules: Compliant after manual recovery |
| `33-failure-recovered-2.png` | E-mail: COMPLIANCE RESTORED (verified by AWS Config) |
| `40-s3-before.png` | Config rules: both Compliant before the S3 scenario |
| `41-s3-noncompliant-1.png` | Config rules: s3-bucket-public-read-prohibited 1 noncompliant resource |
| `41-s3-noncompliant-2.png` | E-mail: REMEDIATION INITIATED for the public bucket |
| `42-s3-ssm-success-1.png` | SSM S3 runbook: ApplyBlockPublicAccess + VerifyBlockPublicAccess Success |
| `42-s3-ssm-success-2.png` | E-mail: REMEDIATION SUCCEEDED, all four Block Public Access settings verified |
| `43-s3-after-1.png` | E-mail: COMPLIANCE RESTORED for the bucket |
| `43-s3-after-2.png` | Config rules: both Compliant after the S3 scenario |
| `50-lambda-monitoring-1.png` | Lambda orchestrator Monitor tab: invocations, duration, errors |
| `50-lambda-monitoring-2.png` | Lambda orchestrator: recent and failed invocations (the AccessDenied run) |
| `51-cloudwatch-log-groups.png` | CloudWatch log groups: notifier, orchestrator, ssm-automation, 2-week retention |
| `52-eventbridge-rules.png` | EventBridge event pattern rules: 3 uc10 rules Enabled |
| `52b-eventbridge-scheduled-rule.png` | EventBridge scheduled rules: uc10-retry-sweep Enabled |
| `53-ssm-executions.png` | SSM Automation executions: 3 Success + 1 Failed (failure scenario) |
| `54b-iam-tag-condition.png` | IAM SSH remediation role: tag Condition Project=uc10, AutoRemediate=true |
| `55-s3-buckets.png` | S3: the 4 uc10 buckets |
| `56-cloudwatch-alarms.png` | CloudWatch alarms: 3 uc10 alarms, all OK |
