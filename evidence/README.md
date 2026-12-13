# Evidence

All evidence in this folder must come from a real run in your AWS account.
Nothing here is fabricated. If an item is missing, the assessment checklist
marks it as *not yet demonstrated*.

| Folder | Contents | Produced by |
|---|---|---|
| `logs/` | preflight, validation, deployment and cleanup logs; one folder per demo scenario | the scripts (account IDs masked) |
| `logs/<scenario>-<time>/` | before/during/after compliance, SSM execution JSON, SG rules or bucket settings, Lambda logs, runbook logs, EventBridge rules, SNS subscription, S3 remediation records | `run_demo.sh` + `capture_evidence.sh` |
| `screenshots/` | console screenshots and e-mails (list below) | you |
| `raw/` | unmasked raw AWS output (**git-ignored**, never commit) | scripts |

## Screenshot checklist

Save the screenshots with these names so the README and checklist links work.
Blur or crop your e-mail address and the account ID if you publish the repo.

| File | What to capture | Proves |
|---|---|---|
| `01-preflight.png` | preflight summary `0 failed` | CO5(a) no root, environment |
| `02-validate.png` | cfn-lint clean + 31 tests passed | CO2 template validity, testing |
| `03-deploy-complete.png` | deploy.sh stack table | CO2 repeatable IaC deployment |
| `04-cfn-stacks.png` | CloudFormation console, 8 `uc10-*` stacks | CO2 |
| `05-sns-confirmed.png` | "Subscription confirmed" page | SNS |
| `06-config-rules-compliant.png` | Config → Rules, both COMPLIANT | Config initial state |
| `07-drift-baseline.png` | detect_drift output IN_SYNC | drift baseline |
| `08-console-sg-ssh-added.png` | EC2 inbound rules with SSH 0.0.0.0/0 | manual console drift |
| `09-console-bucket-tag-edited.png` | S3 tag DriftDemo edited | manual console drift |
| `10-drift-results-console.png` | CloudFormation → View drift results (DRIFTED) | drift detection |
| `11-drift-details-sg.png` | drift details: expected vs actual | drift report |
| `12-config-sg-noncompliant.png` | Config rule with SG NON_COMPLIANT | Config detection |
| `13-emails-sweep-remediation.png` | detected / initiated / succeeded / restored e-mails | SNS, sweep |
| `14-drift-after-remediation.png` | SG IN_SYNC, bucket MODIFIED | drift vs compliance |
| `20-ssh-before-compliant.png` | Config: SG COMPLIANT | before state |
| `21-ssh-noncompliant-and-emails.png` | Config NON_COMPLIANT + first two e-mails | detection + notification |
| `22-ssh-eventbridge-rule.png` | EventBridge → `uc10-config-noncompliant` → Monitoring (invocations) | EventBridge routing |
| `23-ssh-ssm-execution-success.png` | SSM → Automation → execution, both steps Success | SSM remediation |
| `24-ssh-after-compliant-and-email.png` | Config COMPLIANT + "Compliance restored" e-mail | after state |
| `25-ssh-lambda-logs.png` | CloudWatch → `/aws/lambda/uc10-remediation-orchestrator` showing `REMEDIATION_STARTED` | Lambda logs |
| `30-failure-noncompliant.png` | Config NON_COMPLIANT (wide rule) | failure scenario |
| `31-failure-ssm-failed.png` | SSM execution Failed at `VerifyNoOpenSsh` with ManualReviewRequired | failure handling |
| `32-failure-email.png` | "Remediation FAILED - manual review required" e-mail | failure notification |
| `33-failure-recovered.png` | Config COMPLIANT + "Compliance restored" e-mail | recovery |
| `40-s3-before.png` | bucket COMPLIANT | S3 before |
| `41-s3-noncompliant.png` | rule NON_COMPLIANT + e-mails | S3 detection |
| `42-s3-ssm-success.png` | SSM `uc10-remediate-public-s3` Success | S3 remediation |
| `43-s3-after.png` | bucket Permissions tab: Block all public access **On**; Config COMPLIANT | S3 after |
| `50-lambda-monitoring.png` | Lambda → orchestrator → Monitor tab | monitoring |
| `51-cloudwatch-log-groups.png` | log groups with 14-day retention | logging |
| `52-eventbridge-rules.png` | 4 `uc10-*` rules | event routing |
| `53-ssm-executions.png` | Automation executions list | runbook history |
| `54-iam-roles.png` | 5 `uc10-*` roles; open one to show its policy | least privilege |
| `55-s3-buckets.png` | 4 `uc10-*` buckets | S3 usage |
| `56-cloudwatch-alarms.png` | 3 `uc10-*` alarms, OK state | health monitoring |
| `60-cleanup-complete.png` | cleanup.sh leftover check: none | resource hygiene |
