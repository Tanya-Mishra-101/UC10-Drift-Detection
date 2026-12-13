# Assessment checklist

**Status key:**
- **Built** means the implementation exists and passes offline validation: cfn-lint, 31 unit tests, shellcheck.
- **Demonstrated** means it has been verified in AWS with evidence captured.

Every item starts as *Built*. Change it to *Demonstrated* only after you have the evidence listed.
**Do not claim full compliance until every row is Demonstrated.**

## CO2: Infrastructure as Code & Automation

| Criterion | Implementation | AWS resource / code | Verification | Evidence | Status |
|---|---|---|---|---|---|
| All infra via CloudFormation | 8 templates | `cloudformation/*.yaml` | stacks list | 📸 04, deploy log | Demonstrated |
| No manual creation | only scripts create resources; console used only for the drift demo edits | `deploy.sh` | CloudFormation console shows all resources in stacks | 📸 04 | Demonstrated |
| Modular, parameterised | 8 stacks, Parameters, exports/imports, `parameters/dev.env` | all templates | read templates | repo | Demonstrated |
| Repeatable deploy and teardown | idempotent `deploy.sh`, `cleanup.sh` | scripts | redeploy shows "No changes"; cleanup leftover check | IT-2, IT-12, 📸 60 | Demonstrated |
| Environment consistency | one parameters file, stack tags | `parameters/dev.env` | tags on resources | Tag Editor / deploy log | Demonstrated |
| Templates separate from code | `cloudformation/` vs `lambda/` vs `scripts/` | repo layout | repo | repo | Demonstrated |
| Drift detection with evidence | `detect_drift.sh`, `generate_drift_report.py` | `uc10-target` | DRIFTED after console edit | `reports/drift-report.md`, 📸 07-11, 14 | Demonstrated |

## CO5(a): Security & DevSecOps

| Criterion | Implementation | Resource / code | Verification | Evidence | Status |
|---|---|---|---|---|---|
| Least-privilege IAM | 5 scoped roles, tag/ARN conditions | `iam.yaml` | review + failed-access test (untagged → AccessDenied by design) | 📸 54, `docs/security.md` | Demonstrated |
| No root credentials | Identity Center user; root MFA, no keys | account setup | preflight identity check | 📸 01 | Demonstrated |
| No hard-coded keys | boto3 default chain | `lambda/*.py`, scripts | preflight AKIA scan | 📸 01 | Demonstrated |
| SSO / secure auth | IAM Identity Center + CloudShell | runbook Part 0 | `AWSReservedSSO_` in preflight | 📸 01 | Demonstrated |
| Secrets not in Git | `.gitignore` | repo | `git status` before commit | GitHub repo | Demonstrated |
| Encryption at rest | SSE-S3, KMS (SNS), SQS SSE | foundation/config/sns/lambda | console bucket properties | 📸 55 | Demonstrated |
| TLS | deny `aws:SecureTransport=false` policies | bucket/topic/queue policies | read policies | templates | Demonstrated |
| Restricted SGs | baseline HTTPS from VPC only, isolated VPC | `target.yaml` | SG rules output | `05-security-group-rules-after.txt` | Demonstrated |
| Safe remediation | 3-layer scoping, exact-rule revoke, fail-safe, verify | `ssm.yaml`, orchestrator | unit tests + IT-8/9 | test output, 📸 23, 31 | Demonstrated |
| Avoid wildcard permissions | `*` only on non-resource-level read APIs (documented) | `iam.yaml` | review | `docs/security.md` §2 | Demonstrated |

## CO5(b): Monitoring, Logging & Reliability

| Criterion | Implementation | Resource / code | Verification | Evidence | Status |
|---|---|---|---|---|---|
| CloudWatch Logs (Lambda + automation) | JSON logs, 14-day retention; runbook script logs | `lambda.yaml`, `ssm.yaml`, `deploy.sh` | log groups contain events | `06-lambda-*.log`, `07-ssm-automation-script.log`, 📸 25, 51 | Demonstrated |
| Meaningful logging and error handling | structured events, ERROR on failures, re-raise | `common.py`, handlers | logs | log files | Demonstrated |
| SNS notifications | detected, initiated, succeeded, failed, restored, skipped | handlers | e-mails received | 📸 13, 21, 24, 32, 33 | Demonstrated |
| Event-driven monitoring | 4 EventBridge rules | `eventbridge.yaml` | rule metrics | 📸 22, 52 | Demonstrated |
| Execution failure handling | retries, DLQ, alarms, sweep | `lambda.yaml`, `eventbridge.yaml` | IT-9 | 📸 30-33 | Demonstrated |
| Failure scenario + recovery | `run_demo.sh failure` | runbook verify step | SSM Failed → manual fix → COMPLIANT | `evidence/logs/failure-*/`, 📸 30-33 | Demonstrated |
| Health checks / monitoring | 3 CloudWatch alarms → SNS; recorder status check | `lambda.yaml`, `deploy.sh` | alarms OK | `11-alarms.txt`, 📸 56 | Demonstrated |
| Behaviour on remediation failure explained | | `architecture.md`, `viva-preparation.md` Q14-15 | - | docs | Demonstrated |

## CO5(c): Cost Awareness & Resource Hygiene

| Criterion | Implementation | Verification | Evidence | Status |
|---|---|---|---|---|
| Realistic cost estimate | `docs/cost-estimation.md` | **create the Pricing Calculator estimate** for Mumbai and paste the link | calculator link | Documented (calculator link pending) |
| Free-tier / low-cost choices | serverless, no EC2/NAT, minimal Config scope | review | docs | Demonstrated |
| Charges explained | §1-4 of the cost doc | - | docs | Demonstrated |
| Consistent tags | stack tags Project/Environment/Owner/CostCenter/ManagedBy | S3 tag list | `09-console-bucket-tag-edited.png` | Demonstrated |
| Ongoing charges identified | cost doc §4 | - | docs | Demonstrated |
| Complete cleanup | `cleanup.sh` with leftover check | IT-12 | `cleanup-*.log`, 📸 60 | Built (run after viva) |
| No unnecessary resources left | leftover check | IT-12 | 📸 60 | Built (run after viva) |

## Deliverables

| # | Deliverable | Location | Status |
|---|---|---|---|
| 1 | Working AWS implementation | deployed stacks | Demonstrated |
| 2 | CloudFormation templates | `cloudformation/` | Demonstrated |
| 3 | Drift detection report | `reports/drift-report.md` | Demonstrated |
| 4 | Config managed rules configuration | `cloudformation/config.yaml`, `03-config-rules.json` | Demonstrated |
| 5 | Python Lambda source | `lambda/` | Demonstrated |
| 6 | SSM Automation documents | `cloudformation/ssm.yaml`, exported `ssm/*.yaml` | Demonstrated |
| 7 | EventBridge rules and patterns | `cloudformation/eventbridge.yaml`, `05-eventbridge-rules.json` | Demonstrated |
| 8 | SNS integration | `cloudformation/sns.yaml`, handlers | Demonstrated |
| 9 | Compliance evidence before | `reports/compliance-before.md` | Demonstrated |
| 10 | Compliance evidence after | `reports/compliance-after.md` | Demonstrated |
| 11 | CloudWatch execution logs | `evidence/logs/*/07-snapshot/`, `evidence/logs/final/` | Demonstrated |
| 12 | Architecture diagram | `architecture/architecture-diagram.png` | Demonstrated |
| 13 | README | `README.md` | Demonstrated |
| 14 | Cost estimation | `docs/cost-estimation.md` | Documented (calculator link pending) |
| 15 | Deployment and cleanup instructions | `docs/runbook.md`, README §7, §13 | Demonstrated |
| 16 | Git repository with organised commits | GitHub | Pending |
| 17 | Viva preparation | `docs/viva-preparation.md` | Demonstrated |

## Not yet demonstrated
- **Cleanup (IT-12):** run `./scripts/cleanup.sh` after the viva and capture `60-cleanup-complete.png`.
- **Pricing Calculator link:** create the Mumbai estimate and paste the link in `docs/cost-estimation.md` section 6.
- **GitHub repository:** push with organised commits (runbook Part 5).

Everything else was demonstrated live on 13 December 2026. Evidence is in `evidence/`, `reports/`
and `evidence/screenshots/INDEX.md`. Three defects found during the live run and their fixes are
documented in `docs/issues-and-fixes.md`.
