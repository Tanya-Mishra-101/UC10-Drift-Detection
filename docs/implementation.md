# Implementation walkthrough

A guided tour of the code, in the order the system is built and runs. Read this before the viva.

## 1. Parameters: `parameters/dev.env`
The single source of environment values (project prefix, region, e-mail, tags, retention, budget).
Every script sources it, which is why deployments are consistent and repeatable. It holds no secrets.

## 2. CloudFormation templates (`cloudformation/`)

### `foundation.yaml`
- **KMS key** with rotation; its key policy lets IAM policies in the account use the key and lets
  CloudWatch alarms publish to the encrypted topic.
- **Artifacts bucket** (Lambda zip) and **evidence bucket** (remediation records): SSE-S3, Block Public
  Access, `BucketOwnerEnforced`, lifecycle expiry, TLS-only policy.
- **Budget** with two e-mail alerts.
- Exports used by the other stacks (`uc10-NotificationsKeyArn`, bucket names).

### `sns.yaml`
Topic encrypted with the KMS key, a topic policy (account principals, CloudWatch alarms, deny non-TLS)
and the e-mail subscription, which stays *PendingConfirmation* until you click the link.

### `iam.yaml`
Five roles; see `docs/security.md` for the permission table. Points to notice:
- `iam:PassRole` limited to the two SSM roles with `iam:PassedToService = ssm.amazonaws.com`.
- `ec2:RevokeSecurityGroupIngress` limited by `aws:ResourceTag/Project` and `aws:ResourceTag/AutoRemediate`.
- S3 remediation limited to `arn:aws:s3:::uc10-target-*`.
- SSM trust policies use `aws:SourceAccount` and `aws:SourceArn` (confused-deputy protection).

### `target.yaml`
The **only** resources the project changes on purpose: an isolated VPC (no subnets or IGW), a
security group whose baseline is "HTTPS from inside the VPC", and an empty private bucket. Both
carry `Project=uc10`, `AutoRemediate=true`. The bucket's `DriftDemo` tag exists to provide a harmless drift.

### `config.yaml`
- Delivery bucket with the standard Config bucket policy (`AWS:SourceAccount` condition).
- Recorder limited to `AWS::EC2::SecurityGroup` and `AWS::S3::Bucket` (`INCLUSION_BY_RESOURCE_TYPES`).
- Delivery channel with daily snapshots.
- Rules: `INCOMING_SSH_DISABLED` (restricted-ssh) and `S3_BUCKET_PUBLIC_READ_PROHIBITED`, both scoped by
  `TagKey=AutoRemediate`, `TagValue=true`.
- `deploy.sh` calls `StartConfigurationRecorder` and checks `recording=True`.

### `ssm.yaml`
Two Automation documents (`schemaVersion 0.3`, `assumeRole` parameter, `aws:executeScript` Python 3.11):
- **SSH:** `RemoveSshIngress` lists the group's rules with `DescribeSecurityGroupRules` and revokes the
  exact tcp/22 open rules **by rule ID** → `VerifyNoOpenSsh` re-reads and raises `ManualReviewRequired`
  if port 22 is still reachable from the internet (for example through a wide range).
- **S3:** `ApplyBlockPublicAccess` checks the name prefix and tags, then calls `PutPublicAccessBlock`
  with all four settings → `VerifyBlockPublicAccess` reads them back.
- `UpdateMethod: NewVersion` so updates create new document versions instead of replacing the document.
- Log group `/uc10/ssm-automation`; `deploy.sh` points the SSM script-log setting at it.

### `lambda.yaml`
Two functions from the same zip (different handlers), explicit log groups with retention, async
retry configuration (2 retries → SQS DLQ), and three alarms (errors × 2, DLQ not empty → SNS).
Environment variables pass names and ARNs only, never credentials.

### `eventbridge.yaml`
Four rules (see `architecture/architecture.md`), a retry policy and DLQ on each event target, and one
`AWS::Lambda::Permission` per rule (scoped with `SourceArn`). `RemediationState` is the kill switch.
Event pattern for the main rule:
```yaml
source: [aws.config]
detail-type: [Config Rules Compliance Change]
detail:
  messageType: [ComplianceChangeNotification]
  configRuleName: [uc10-restricted-ssh, uc10-s3-bucket-public-read-prohibited]
  newEvaluationResult:
    complianceType: [NON_COMPLIANT]
```

## 3. Lambda code (`lambda/`)

### `common.py`
Cached boto3 clients, JSON structured logging (`log("EVENT_NAME", key=value)`), the notification
formatter (fixed field order, account masked), `put_record` / `record_exists` for S3 records.

### `remediation_handler.py`
`lambda_handler` → `parse_config_event` → `process_finding`:
1. `check_eligibility`: known rule → NON_COMPLIANT → matching type → ID pattern → same account → **live tags**.
2. Duplicate checks: S3 event marker, then `find_active_execution`.
3. Notify *detected* → (dry run?) → `start_automation_execution` → write records → notify *initiated*.
4. On start failure: notify, log at ERROR, **re-raise** so Lambda retries and finally uses the DLQ.

`sweep()` pages through `GetComplianceDetailsByConfigRule(NON_COMPLIANT)` for both rules and runs each
result through the same `process_finding`, with an hourly event ID.

### `notification_handler.py`
- `aws.ssm` events: `GetAutomationExecution` → resource from parameters, outputs, first failure message →
  *succeeded* / *FAILED* / *FAILED - manual review required* → results record → SNS.
- `aws.config` restored events → *Compliance restored* → record → SNS.

### Tests (`lambda/tests/`)
`conftest.py` swaps every boto3 client for a `MagicMock`. `events/` holds **synthetic test fixtures**
(fake account `123456789012`). They are not evidence.

## 4. Scripts (`scripts/`)
| Script | Purpose |
|---|---|
| `lib.sh` | shared helpers: parameter loading, root check, stack outputs, safety assertions, account masking |
| `setup_cloudshell.sh` | install boto3/pyyaml/pytest/cfn-lint into `~/.local` |
| `preflight.sh` | read-only environment checks |
| `validate.sh` | cfn-lint, pytest, bash -n, validate-template |
| `deploy.sh` | package Lambda (content-hashed key), deploy stacks in order, start recorder, enable runbook logs, show status |
| `detect_drift.sh` + `generate_drift_report.py` | drift detection and Markdown report |
| `check_compliance.py` | compliance table/snapshot; `--wait-for` polling; `--reevaluate` |
| `introduce_violation.sh` | controlled violations and restore actions, with safety checks |
| `run_demo.sh` + `wait_for_remediation.py` | scripted end-to-end scenarios with evidence capture |
| `sweep.sh` | manual retry sweep |
| `capture_evidence.sh` | collect logs/records/config into a folder; export runbooks to `ssm/` |
| `cleanup.sh` | full teardown with leftover verification |
