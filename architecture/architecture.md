# Architecture

![UC10 architecture](architecture-diagram.png)

(`architecture-diagram.svg` is the editable source; regenerate the PNG with
`rsvg-convert -w 1600 architecture-diagram.svg -o architecture-diagram.png`.)

## Components

| # | Component | Type | Key settings |
|---|---|---|---|
| 1 | `uc10-foundation` | stack | KMS key (rotation on), artifacts + evidence buckets (SSE, BPA, TLS-only), $5 budget |
| 2 | `uc10-sns` | stack | topic `uc10-compliance-alerts` (KMS), TLS-only policy, e-mail subscription |
| 3 | `uc10-iam` | stack | 5 roles: config-recorder, remediation-orchestrator, notifier, ssm-ssh-remediation, ssm-s3-remediation |
| 4 | `uc10-target` | stack | isolated VPC `10.42.0.0/24`, `uc10-target-sg` (HTTPS from the VPC only), empty bucket `uc10-target-<acct>-<region>` |
| 5 | `uc10-config` | stack | delivery bucket, recorder `uc10-recorder` (SG + S3 only), delivery channel (24 h snapshots), rules `uc10-restricted-ssh`, `uc10-s3-bucket-public-read-prohibited` |
| 6 | `uc10-ssm` | stack | runbooks `uc10-remediate-unrestricted-ssh`, `uc10-remediate-public-s3`, log group `/uc10/ssm-automation` |
| 7 | `uc10-lambda` | stack | `uc10-remediation-orchestrator`, `uc10-notifier` (Python 3.12, arm64), log groups (14 days), DLQ `uc10-remediation-dlq`, 3 alarms |
| 8 | `uc10-eventbridge` | stack | `uc10-config-noncompliant`, `uc10-config-compliance-restored`, `uc10-ssm-automation-status`, `uc10-retry-sweep` |

Deployment order (dependencies via CloudFormation exports):
`foundation → sns → iam → target → config → ssm → lambda → eventbridge`. Cleanup runs in reverse.

## Event flow (happy path)

```
Engineer adds SSH 0.0.0.0/0 to uc10-target-sg
  └─> AWS Config records the configuration item, evaluates uc10-restricted-ssh → NON_COMPLIANT
       └─> EventBridge "Config Rules Compliance Change" matches uc10-config-noncompliant
            └─> Lambda uc10-remediation-orchestrator
                 ├─ parse → eligibility (rule, type, sg-ID, live tags) → dedupe
                 ├─ SNS "NON_COMPLIANT resource detected"
                 ├─ ssm:StartAutomationExecution(uc10-remediate-unrestricted-ssh, GroupId, role)
                 ├─ S3 remediation-records/executions/<id>.json
                 └─ SNS "Remediation initiated"
                      └─> SSM runbook (role uc10-ssm-ssh-remediation-role)
                           ├─ RemoveSshIngress: revoke only tcp/22 from 0.0.0.0/0 or ::/0
                           └─ VerifyNoOpenSsh: re-read rules, fail if 22 still reachable
                                └─> EventBridge "EC2 Automation Execution Status-change" → uc10-ssm-automation-status
                                     └─> Lambda uc10-notifier → SNS "Remediation succeeded" + S3 results record
AWS Config re-evaluates → COMPLIANT
  └─> EventBridge uc10-config-compliance-restored (old=NON_COMPLIANT, new=COMPLIANT)
       └─> Lambda uc10-notifier → SNS "Compliance restored"
```

## Failure paths

| Failure | Behaviour |
|---|---|
| Runbook cannot fix safely (wide port range) | `VerifyNoOpenSsh` fails with `ManualReviewRequired` → "FAILED - manual review required" e-mail; resource stays NON_COMPLIANT |
| Runbook error (permissions, API) | execution Failed → "Remediation FAILED" e-mail; retry sweep tries again every 6 h |
| Orchestrator cannot start the runbook | "FAILED to start" e-mail; exception raised → Lambda retries ×2 → DLQ → `uc10-dlq-not-empty` + `uc10-orchestrator-errors` alarms |
| EventBridge cannot deliver | retried up to 8× for 1 h → DLQ → alarm |
| Event for an untagged or foreign resource | skipped, logged; "not auto-remediated" e-mail for our own rules |
| Duplicate event | S3 event marker or in-progress run detected → skipped, logged |

## Drift detection (separate, on demand)

`scripts/detect_drift.sh` → `DetectStackDrift` on `uc10-target` → poll →
`DescribeStackResourceDrifts` → `generate_drift_report.py` → `reports/drift-report.md`.
