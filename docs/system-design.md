# System design

## 1. Requirements

**Functional**
- F1 Provision all resources with CloudFormation; repeatable deploy and teardown.
- F2 Detect drift of a deployed stack and report expected vs actual values.
- F3 Record configuration and evaluate `restricted-ssh` and `s3-bucket-public-read-prohibited`.
- F4 Route NON_COMPLIANT evaluations of those rules, and only those, to remediation.
- F5 Remediate: remove only unrestricted SSH ingress; apply S3 Block Public Access to the affected project bucket.
- F6 Notify on detection, initiation, success, failure (with resource, type, rule, statuses, execution details).
- F7 Demonstrate before and after states, including one failure and recovery.

**Non-functional**
- Security: least privilege, no long-lived credentials, encryption at rest, TLS, never touch non-project resources.
- Reliability: retries, dead-letter queue, failure alerts, retry of failed remediations, independent verification.
- Cost: free-tier or low-cost services, minimal recording scope, budget alert, complete cleanup.
- Operability: structured logs, evidence capture, one parameters file, idempotent scripts.

## 2. Why each service was chosen

| Need | Choice | Alternatives considered and why not |
|---|---|---|
| Infrastructure as code with native drift detection | **CloudFormation** | Terraform: also detects drift (`plan`), but the brief requires CloudFormation, and its drift detection is a native API usable as evidence. |
| Continuous, change-triggered policy evaluation | **AWS Config managed rules** | Custom Lambda checks on a schedule would reinvent Config, miss changes between runs, and keep no configuration history. |
| Decoupled event routing with filtering | **EventBridge** | Config → SNS → Lambda works but cannot filter on rule name and compliance type as precisely, and has no built-in DLQ per rule. |
| Decision logic (eligibility, dedupe, notifications) | **Lambda** | Doing it inside the runbook is possible, but Python in Lambda is easier to unit-test and keeps the runbooks small and auditable. |
| Executing changes | **SSM Automation** | Lambda could call `RevokeSecurityGroupIngress` directly; see 3.1. |
| Human notification | **SNS** | SES requires domain/e-mail verification and sandbox exit; SNS e-mail is simpler and free at this volume. |
| Evidence and history | **S3** | Required by Config's delivery channel; also cheap, durable storage for JSON records. DynamoDB would also suit the idempotency markers, but S3 avoids an extra service. |
| Access control | **IAM roles** | No alternative: every AWS service integration uses roles. |

## 3. Key design decisions and trade-offs

### 3.1 Systems Manager Automation instead of fixing everything in Lambda
- **Separation of duties:** the orchestrator *decides*, and the runbook *acts* under a different, narrower role.
  A bug in the orchestrator cannot modify resources the runbook role is not allowed to touch.
- **Auditability:** every run is a named, versioned document with step-level status, inputs, outputs and
  failure messages, visible in the SSM console and kept as history.
- **Reusability:** an operator can run the same runbook by hand (console or CLI) with the same safety checks.
- **Built-in verification step** with clear Success/Failed semantics, emitted as EventBridge events.
- *Trade-off:* more moving parts and a few seconds of extra latency; executeScript steps cost a fraction of a cent.

### 3.2 EventBridge → Lambda → SSM instead of Config's built-in remediation
AWS Config can attach an SSM document directly (`AWS::Config::RemediationConfiguration`). That would be
simpler, but it gives no custom eligibility checks, no deduplication logic, and only basic notifications.
The brief explicitly asks for EventBridge and Lambda orchestration. Config's native remediation is a
valid production alternative, which is a good viva point.

### 3.3 Custom runbooks instead of AWS-managed ones
`AWS-DisablePublicAccessForSecurityGroup` removes **both** SSH (22) and RDP (3389) from any source, which
breaks "remove only the offending rule and preserve unrelated rules". The custom runbook revokes by
**security group rule ID** only those rules that are exactly TCP 22 from `0.0.0.0/0` or `::/0`.

### 3.4 Wide rules are not auto-fixed (fail safe)
If 0.0.0.0/0 is allowed on, say, TCP 0-65535 or all traffic, revoking it would also remove non-SSH
access, which could cause an outage. The runbook removes what it safely can, then the verification step
**fails with `ManualReviewRequired`** and the notifier asks a human to decide. Automated remediation
should never be more destructive than the problem it fixes.

### 3.5 Three independent scope checks
1. Config rules are scoped to `AutoRemediate=true` (only tagged resources are evaluated).
2. The orchestrator re-reads the **live** tags and checks the type and ID pattern (events are not trusted).
3. The runbook re-checks the tags, and its IAM role is **technically** limited (tag condition for SGs, ARN prefix for buckets).

### 3.6 Separate stacks, not nested stacks
Separate stacks are easier to deploy incrementally, debug and redeploy (for example, flipping the kill
switch only touches `uc10-eventbridge`). Dependencies use exports/imports, which also prevent deleting
a stack that others depend on. *Trade-off:* the order is enforced by `deploy.sh`/`cleanup.sh`, not by a parent stack.

### 3.7 Centralised IAM with deterministic names
All roles live in `iam.yaml` for one-place security review. They reference resources by naming
convention (e.g. `uc10-target-*`, `/aws/lambda/uc10-notifier`), avoiding circular dependencies.
*Trade-off:* names must stay consistent; `cfn-lint` and the deployment would fail loudly otherwise.

### 3.8 Minimal Config recording scope
Recording only `AWS::EC2::SecurityGroup` and `AWS::S3::Bucket` (no global resources) keeps
configuration-item charges to cents. *Trade-off:* Config history for other types is not collected.

### 3.9 Independent verification
SSM "Success" means the runbook's own check passed. The "Compliance restored" alert is only sent when
**AWS Config** itself moves the resource back to COMPLIANT, so the system never claims success on its own word.

## 4. Duplicate handling
- EventBridge and Lambda deliver **at least once**, so duplicates are possible.
- The orchestrator writes `remediation-records/events/<event-id>.json` after starting a run and skips any event whose marker exists.
- Before starting, it lists Pending/InProgress/Waiting runs of the same runbook and skips if one targets the same resource.
- The sweep uses an hourly event ID per resource, so one resource is retried at most once per hour.
- The runbooks are idempotent: revoking an already-removed rule, or enabling already-enabled BPA, changes nothing.

## 5. Scaling
- Config, EventBridge, Lambda and SSM are managed and scale automatically; there are no servers.
- Lambda concurrency scales per event; SSM Automation allows many concurrent executions per account.
- More rules: add a rule to `config.yaml`, a runbook to `ssm.yaml` and an entry in `remediation_targets()`.
- Many accounts: AWS Organizations + Config aggregators / organization rules, EventBridge cross-account
  event buses, and SSM Automation multi-account execution, or CloudFormation StackSets for deployment.

## 6. Limitations
- Detection is near-real-time, not instant: Config evaluation usually takes minutes.
- Only two violation types are remediated; everything else is reported, not fixed.
- Auto-remediation can fight legitimate changes; the tag opt-in and the kill switch mitigate this,
  but a change process (approved change requests) is still needed in real organisations.
- Remediation fixes the **resource**, not the **template**: if the template itself is insecure, the
  next deployment re-introduces the problem. Shift-left checks (cfn-lint, cfn-guard) should catch that.
- The S3 demo needs account-level Block Public Access relaxed briefly; in a real organisation that
  setting would be enforced by a Service Control Policy and the scenario would be tested in a sandbox account.
- CloudFormation drift detection is on demand and covers only properties declared in the template.
