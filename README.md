# UC10: Drift Detection & Automated Compliance Remediation

An event-driven AWS system that **detects configuration drift and policy
violations caused by manual changes, fixes the supported violations
automatically and safely, and notifies the administrator at every stage**.
Everything is deployed with CloudFormation and run from repeatable scripts.

![Architecture](architecture/architecture-diagram.png)

---

## 1. Problem statement

Engineers often change AWS resources by hand in the console. Those changes
**drift** away from the infrastructure-as-code definition and can open security
holes, for example SSH open to the whole internet or a publicly readable S3
bucket. Nobody notices until something goes wrong.

## 2. Objectives

1. Provision all infrastructure as code (CloudFormation), with repeatable deployment and teardown.
2. Detect **drift** from the template (CloudFormation drift detection) and produce an expected-vs-actual report.
3. Continuously evaluate **compliance** (AWS Config managed rules `restricted-ssh` and `s3-bucket-public-read-prohibited`).
4. Route NON_COMPLIANT events (EventBridge) to an orchestrator (Lambda) that validates and de-duplicates them.
5. Remediate safely with audited runbooks (Systems Manager Automation) that touch only tagged test resources.
6. Notify the administrator (SNS) on detection, initiation, success, failure and Config-verified restoration.
7. Apply least privilege, encryption, TLS-only access, monitoring, cost control and full cleanup.

## 3. Services and their roles

| Service | Role in this project | Where |
|---|---|---|
| **CloudFormation** | Provisions all 8 stacks; drift detection on the target stack | `cloudformation/`, `scripts/deploy.sh`, `scripts/detect_drift.sh` |
| **AWS Config** | Recorder (SGs + S3 buckets), delivery channel, 2 managed rules scoped by tag | `cloudformation/config.yaml` |
| **EventBridge** | 4 rules: NON_COMPLIANT → orchestrator; SSM status → notifier; restored → notifier; scheduled retry sweep | `cloudformation/eventbridge.yaml` |
| **Lambda** | Orchestrator (parse, validate, dedupe, start runbook) and notifier (report outcome) | `lambda/`, `cloudformation/lambda.yaml` |
| **Systems Manager** | Two Automation runbooks with fix + verify steps, run under scoped roles | `cloudformation/ssm.yaml` |
| **SNS** | KMS-encrypted alert topic with e-mail subscription | `cloudformation/sns.yaml` |
| **S3** | Config history/snapshots, remediation records, Lambda artifacts, test bucket | `foundation.yaml`, `config.yaml`, `target.yaml` |
| **IAM** | 5 least-privilege roles, one per component | `cloudformation/iam.yaml` |
| Supporting | KMS (topic encryption), SQS (dead-letter queue), CloudWatch (logs, alarms), Budgets | `foundation.yaml`, `lambda.yaml` |

## 4. How it works

1. **Record:** AWS Config records every change to security groups and S3 buckets.
2. **Evaluate:** the managed rules evaluate resources tagged `AutoRemediate=true`; a violation becomes **NON_COMPLIANT**.
3. **Route:** EventBridge matches only *our two rules* with `complianceType = NON_COMPLIANT` and invokes the orchestrator (with retries and a dead-letter queue).
4. **Decide:** the orchestrator checks the rule, the resource type, the ID pattern and the **live** tags; skips duplicates (an S3 event marker and an in-progress run check); e-mails *detected*; starts the runbook; records the decision in S3; e-mails *initiated*.
5. **Fix:** the runbook re-checks the tags, applies the smallest fix (revoke only open SSH rules, or enable Block Public Access on that one bucket), then **verifies** in a separate step.
6. **Report:** SSM's final status triggers the notifier, which sends *succeeded* or *FAILED (manual review)*.
7. **Confirm:** Config re-evaluates to **COMPLIANT**, and the notifier e-mails *Compliance restored*. This is the independent proof.
8. **Retry:** a scheduled sweep re-processes anything still NON_COMPLIANT (for example after a failed run).

**Drift detection** runs separately and on demand. It answers "does the stack still match its template?",
whereas Config answers "does the resource meet the policy?". The demo shows both on the same change.

## 5. Repository layout

```
architecture/   architecture.md, architecture-diagram.png/.svg
cloudformation/ foundation, sns, iam, target, config, ssm, lambda, eventbridge (.yaml)
lambda/         remediation_handler.py, notification_handler.py, common.py, tests/ (31 unit tests)
scripts/        setup_cloudshell, preflight, validate, deploy, detect_drift, generate_drift_report,
                check_compliance, introduce_violation, run_demo, wait_for_remediation, sweep,
                capture_evidence, cleanup
parameters/     dev.env - the only place environment values live
reports/        drift-report.md, compliance-before/during/after.md (generated from live data)
evidence/       logs/ (generated), screenshots/ (yours), README.md (checklist)
ssm/            runbooks exported from AWS after deployment
docs/           runbook, system-design, implementation, testing, security, cost-estimation,
                viva-preparation, troubleshooting, assessment-checklist
```

**Change from the suggested structure:** independent stacks deployed in order by `deploy.sh`
replace a nested `main.yaml`. Nested stacks need an S3 packaging step and are harder to debug;
separate stacks deploy, update and roll back independently. A dedicated `target.yaml` isolates
the deliberately modified test resources. See `docs/system-design.md`.

## 6. Prerequisites

- An AWS account and an **IAM Identity Center** admin user (not root). Setup: `docs/runbook.md`, Part 0.
- **AWS CloudShell** in **ap-south-1 (Mumbai)**. It already has AWS CLI v2, Python 3, git, zip and jq; no local install needed.
- An e-mail address for alerts.

## 7. Deployment

```bash
unzip -q UC10-Drift-Detection.zip && cd UC10-Drift-Detection
bash scripts/setup_cloudshell.sh && source ~/.bashrc
sed -i 's/CHANGE_ME@example.com/you@example.com/' parameters/dev.env
./scripts/preflight.sh
./scripts/validate.sh
./scripts/deploy.sh all            # about 10 minutes; then confirm the SNS e-mail
```
Kill switch: `./scripts/deploy.sh eventbridge --remediation disabled|enabled`.
Dry run (alert but do not fix): `./scripts/deploy.sh lambda --dry-run true`.

## 8. Testing and demonstration

| Command | Demonstrates |
|---|---|
| `./scripts/validate.sh` | cfn-lint, 31 unit tests (Lambda + runbook code), validate-template |
| `./scripts/detect_drift.sh` | drift report, expected vs actual (after a manual console edit) |
| `./scripts/run_demo.sh ssh` | full flow: COMPLIANT → violation → NON_COMPLIANT → Lambda → SSM → COMPLIANT |
| `./scripts/run_demo.sh failure` | runbook refuses an unsafe fix → FAILED alert → manual recovery → COMPLIANT |
| `./scripts/run_demo.sh s3` | public bucket → Block Public Access applied → COMPLIANT |
| `./scripts/sweep.sh` | retry of resources still NON_COMPLIANT |

Full step-by-step instructions, with screenshot points: **[docs/runbook.md](docs/runbook.md)**.
Test design and expected results: [docs/testing.md](docs/testing.md).

## 9. Expected output

- E-mails in this order: **NON_COMPLIANT resource detected → Remediation initiated → Remediation succeeded → Compliance restored**
  (for the failure scenario: **Remediation FAILED - manual review required**).
- `reports/drift-report.md`: `DRIFTED`, with an expected-vs-actual table for `TargetSecurityGroup` and `TargetBucket`.
- `reports/compliance-before.md` COMPLIANT, `compliance-during.md` NON_COMPLIANT, `compliance-after.md` COMPLIANT.
- `evidence/logs/<scenario>-<time>/04-ssm-execution.json`: both runbook steps `Success`.

## 10. Evidence

| Evidence | Location |
|---|---|
| Drift report | [reports/drift-report.md](reports/drift-report.md) |
| Compliance before / after | [reports/compliance-before.md](reports/compliance-before.md), [reports/compliance-after.md](reports/compliance-after.md) |
| Logs, SSM executions, Lambda logs, records | `evidence/logs/` |
| Screenshots | `evidence/screenshots/` (checklist in [evidence/README.md](evidence/README.md)) |

> All reports and evidence are generated from live AWS data by the scripts. Until you run them, the
> report files contain only a "not generated yet" note.

## 11. Security

No root use; IAM Identity Center with MFA and 4-hour sessions; no access keys anywhere (boto3 default
credential chain); one least-privilege role per component; SSM roles can only modify **tagged** SGs and
`uc10-target-*` buckets; SSE on all buckets; KMS on SNS; TLS-only bucket, topic and queue policies; an
isolated VPC with no internet path; remediation re-validates tags three times (Config scope, Lambda, runbook).
Details: [docs/security.md](docs/security.md).

## 12. Cost

About **$1-3 per month while deployed**: mainly the KMS key ($1/month, prorated) and AWS Config
configuration items and evaluations (cents at demo volume). Lambda, SNS e-mail, EventBridge, SQS
and CloudWatch Logs stay within free allowances at this scale. A $5 budget alert is deployed.
Details and the Pricing Calculator method: [docs/cost-estimation.md](docs/cost-estimation.md).

## 13. Cleanup

```bash
./scripts/cleanup.sh
```
Downloads the remediation records, restores S3 Block Public Access, stops the recorder, empties the buckets,
deletes all stacks in reverse order, resets the SSM setting and verifies that nothing is left. The KMS key
enters AWS's mandatory 7-day deletion window, during which it is not billed.

## 14. Further reading

[System design & trade-offs](docs/system-design.md) ·
[Implementation walkthrough](docs/implementation.md) ·
[Viva preparation](docs/viva-preparation.md) ·
[Troubleshooting](docs/troubleshooting.md) ·
[Issues found and fixed](docs/issues-and-fixes.md) ·
[Assessment checklist](docs/assessment-checklist.md)
