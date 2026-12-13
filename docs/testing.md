# Testing

Testing happens at three levels: **static** (before deploying), **unit** (logic, AWS mocked)
and **integration/end-to-end** (real AWS, real evidence).

## 1. Static validation (`./scripts/validate.sh`)

| Check | Tool | Pass criterion |
|---|---|---|
| Template schema, resource types, properties, best practice | `cfn-lint` (region ap-south-1) | no errors or warnings |
| Template syntax accepted by AWS | `aws cloudformation validate-template` | every template OK |
| Shell scripts parse | `bash -n` (also checked with `shellcheck -x -S warning` during development) | no errors |
| No credentials in the repository | `preflight.sh` regex scan for `AKIA…` | none found |

## 2. Unit tests (`python3 -m pytest lambda/tests -v`, 31 tests)

AWS is replaced by mocks, so the tests are free, fast and repeatable. The runbook tests extract the
Python **directly from `cloudformation/ssm.yaml`**, so they test exactly the code that gets deployed.

| Area | Tests | What they prove |
|---|---|---|
| Event parsing | `test_parse_extracts_required_fields`, `test_unrelated_event_is_ignored` | rule, resource ID/type and compliance are extracted; foreign events are ignored |
| Happy path | `test_ssh_finding_starts_ssh_runbook`, `test_s3_finding_starts_s3_runbook` | the correct runbook, parameter and role are used; detected + initiated alerts sent; record written |
| Notification content | `test_notification_contains_required_fields` | resource ID, type, rule, detection status, remediation status, execution ID present; account ID masked |
| Safety | `test_untagged_resource_is_never_remediated`, `test_bucket_outside_project_prefix_is_skipped`, `test_unknown_rule_is_skipped_silently`, `test_mismatched_resource_type_is_skipped`, `test_deleted_resource_is_skipped` | nothing outside the project scope is ever passed to SSM |
| Duplicates | `test_same_event_twice_is_processed_once`, `test_run_already_in_progress_is_not_restarted` | duplicate events and concurrent runs do not start a second remediation |
| Failure handling | `test_start_failure_notifies_and_raises_for_retry`, `test_dry_run_does_not_start` | start failures alert and re-raise (Lambda retry → DLQ → alarm); dry run changes nothing |
| Retry sweep | `test_sweep_retries_noncompliant_resources` | still-NON_COMPLIANT resources are re-processed |
| Notifier | 6 tests | success / manual-review failure / step failure messages, restored message, result record, unknown source |
| SSH runbook | 7 tests | removes only open tcp/22 (IPv4 + IPv6), keeps HTTPS, internal SSH and egress; refuses untagged SGs; leaves wide rules; verification fails with ManualReviewRequired for wide, all-traffic or IPv6 exposure |
| S3 runbook | 3 tests | applies all four settings; refuses non-project buckets; verification detects partial settings |

## 3. Integration and end-to-end tests (real AWS)

| ID | Scenario | How | Expected result | Evidence |
|---|---|---|---|---|
| IT-1 | Deployment | `deploy.sh all` | 8 stacks CREATE/UPDATE_COMPLETE; recorder recording | `evidence/logs/deploy-*.log`, 📸 03-04 |
| IT-2 | Idempotent re-deploy | run `deploy.sh all` again | "No changes to deploy" for every stack | deploy log |
| IT-3 | Initial compliance | `check_compliance.py` | both target resources COMPLIANT | 📸 06 |
| IT-4 | Drift detection | console edit SG + bucket tag → `detect_drift.sh` | DRIFTED; SG `SecurityGroupIngress` ADD; bucket `Tags` NOT_EQUAL | `reports/drift-report.md`, 📸 10-11 |
| IT-5 | Kill switch | remediation DISABLED while the SG is NON_COMPLIANT | no SSM run started | Config NON_COMPLIANT, no "initiated" e-mail, 📸 12 |
| IT-6 | Retry sweep | enable remediation → `sweep.sh` | SG remediated; 4 e-mails | 📸 13 |
| IT-7 | Drift vs compliance | `detect_drift.sh` after IT-6 | SG IN_SYNC, bucket still MODIFIED | 📸 14 |
| IT-8 | SSH end-to-end | `run_demo.sh ssh` | NON_COMPLIANT → SSM Success (2 steps) → only SSH removed (HTTPS kept) → COMPLIANT; 4 e-mails | `evidence/logs/ssh-*/`, `reports/compliance-*.md`, 📸 20-25 |
| IT-9 | Failure + recovery | `run_demo.sh failure` | SSM Failed at VerifyNoOpenSsh (`ManualReviewRequired`) → FAILED e-mail → manual fix → COMPLIANT → restored e-mail | `evidence/logs/failure-*/`, 📸 30-33 |
| IT-10 | S3 end-to-end | `run_demo.sh s3` | NON_COMPLIANT → SSM Success → all 4 BPA settings true → COMPLIANT; account BPA restored | `evidence/logs/s3-*/`, 📸 40-43 |
| IT-11 | Health monitoring | `uc10-*` alarms | all OK after the demos (no unhandled errors, empty DLQ) | `11-alarms.txt`, 📸 56 |
| IT-12 | Cleanup | `cleanup.sh` | leftover check reports none | `evidence/logs/cleanup-*.log`, 📸 60 |

### Optional extra tests (only if you have time)
- **Dry run:** `./scripts/deploy.sh lambda --dry-run true`, introduce the SSH violation, and check the
  "Remediation NOT started (dry run)" e-mail; then `./scripts/deploy.sh lambda --dry-run false` and `./scripts/sweep.sh`.
- **Duplicate (live):** while a remediation is running, run `./scripts/sweep.sh`; the orchestrator log shows `DUPLICATE_IN_PROGRESS`.

## 4. Results (live run, 13 December 2026, account ********0967, ap-south-1)

| ID | Result | Evidence | Notes |
|---|---|---|---|
| IT-1 | Pass (after fix #1) | `04-cfn-stacks-1/2.png`, `evidence/logs/deploy-*.log` | First attempt: `uc10-config` rolled back (see `docs/issues-and-fixes.md` #1); after the fix all 8 stacks CREATE_COMPLETE |
| IT-2 | Pass | `evidence/logs/deploy-*.log` (second `deploy.sh all` run) | Existing stacks reported no changes; only missing stacks were created. Verify with `grep -l "No changes" evidence/logs/deploy-*.log` |
| IT-3 | Pass | `06-config-initial-compliant-cli.png` | SG and bucket COMPLIANT |
| IT-4 | Pass | `reports/drift-baseline.md`, `reports/drift-report.md`, `07`, `10`, `11-*.png` | Baseline IN_SYNC; after console edits DRIFTED - SG and bucket MODIFIED, VPC IN_SYNC |
| IT-5 | Pass | `12-config-sg-noncompliant.png` | SG NON_COMPLIANT; no remediation while DISABLED |
| IT-6 | Pass (after fix #2) | `13-emails-sweep-remediation-1/2.png`, `23a-sweep-ssm-execution-success.png` | First sweep: AccessDenied -> "FAILED to start" e-mail + alarm (failure handling worked). After the IAM fix: execution 574fc2b0 Success, both steps |
| IT-7 | Pass | `reports/drift-after-remediation.md`, `14-drift-after-remediation.png` | SG back to IN_SYNC, bucket still MODIFIED |
| IT-8 | Pass | `evidence/logs/ssh-20261213T185906Z/`, `reports/compliance-*.md`, `20`-`24-*.png` | Automatic EventBridge trigger; only SSH removed, HTTPS kept; 4 e-mails |
| IT-9 | Pass | `evidence/logs/failure-20261213T190820Z/`, `30`-`33-*.png` | Execution c29dbea5 Failed with ManualReviewRequired; manual fix -> COMPLIANT -> restored e-mail |
| IT-10 | Pass (after fix #3) | `evidence/logs/s3-20261213T192107Z/`, `40`-`43-*.png` | Execution 47d14df8 Success; all 4 BPA settings verified; account-level BPA fully enabled afterwards |
| IT-11 | Pass | `56-cloudwatch-alarms.png`, `13-emails-sweep-remediation-1.png` | `uc10-orchestrator-errors` fired on the AccessDenied error and returned to OK |
| IT-12 | Pending | - | Run `./scripts/cleanup.sh` after the viva |

Unit tests and static checks: `evidence/logs/validate-final.txt` - cfn-lint clean, 31/31 tests passed, all scripts parse, all 8 templates validated by AWS.
