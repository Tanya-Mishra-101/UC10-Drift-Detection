# Viva preparation

Answers are written so you can say them aloud in 30-60 seconds. Practise them in your own words and point
to the code or the evidence while you answer; that is what convinces an examiner you built and understand it.

---

## Part A: Core concepts

**1. What is Infrastructure as Code?**
Defining infrastructure in version-controlled files (here, CloudFormation YAML) instead of clicking in the
console. The same files produce the same environment every time, changes are reviewable in Git, and teardown
is one command. In UC10, all 8 stacks come from `cloudformation/` via `deploy.sh`, and `cleanup.sh` removes them.

**2. What is configuration drift?**
The difference between what the IaC says a resource should be and what it actually is, usually caused by
manual console changes or scripts outside CloudFormation. Example from the demo: adding an SSH rule to
`uc10-target-sg` by hand.

**3. How does CloudFormation detect drift?**
`DetectStackDrift` compares the **expected** properties (from the template and parameters) with the **actual**
properties read from each resource's API. Each resource is reported IN_SYNC, MODIFIED, DELETED or NOT_CHECKED,
with property-level differences (ADD / REMOVE / NOT_EQUAL). It only checks properties explicitly set in the
template, it only covers resources the stack created, and it runs on demand. `detect_drift.sh` triggers it, and
`generate_drift_report.py` turns the result into the expected-vs-actual table.

**4. CloudFormation drift vs AWS Config compliance?**
Drift asks "does this resource still match **its template**?" Config asks "does this resource meet **a policy**?"
Drift is on demand and limited to stack resources; Config is continuous and covers any recorded resource,
however it was created. My demo shows both on the same change: the console edit made the SG drifted **and**
NON_COMPLIANT, while the bucket-tag edit was drift but **not** a violation. After remediation the SG was IN_SYNC
and COMPLIANT again, and the bucket was still drifted.

**5. What is AWS Config?**
A service that records the configuration of AWS resources over time (configuration items), stores history and
snapshots in S3 through a delivery channel, and evaluates resources against rules. Components here: recorder
(SGs and S3 buckets only), delivery channel to the `uc10-config-…` bucket, two managed rules.

**6. What are managed Config rules?**
Rules written and maintained by AWS, referenced by an identifier: `INCOMING_SSH_DISABLED` for restricted-ssh
and `S3_BUCKET_PUBLIC_READ_PROHIBITED`. They are triggered by configuration changes and/or periodically. I
scoped them with a tag (`AutoRemediate=true`) so only the project's test resources are evaluated. Custom rules
(Lambda or Guard) are the alternative when no managed rule exists.

**7. What is EventBridge and how does event-driven architecture work?**
EventBridge is a serverless event bus. AWS services publish events (Config compliance changes, SSM status
changes); rules match events by pattern and send them to targets. Producers don't know about consumers, so
components are decoupled, nothing polls, and each part scales independently. My main rule matches only my two
rule names with `complianceType = NON_COMPLIANT`.

**8. What is AWS Lambda?**
Serverless compute: code runs in response to events, scales automatically, and you pay per request and
duration, with no servers to manage. The orchestrator (Python 3.12, boto3) validates, de-duplicates and starts
remediation; the notifier reports results.

**9. Why Systems Manager Automation instead of doing all remediation in Lambda?**
(a) Separation of duties: Lambda decides, the runbook acts under a separate, narrower role.
(b) Auditability: each run has step-level status, inputs, outputs and failure messages in SSM history.
(c) Reusability: operators can run the same runbook manually.
(d) Built-in verify step and status events.
(e) Change control: runbooks are versioned documents.
The trade-off is a little more complexity and latency.

**10. What is SNS?**
A managed pub/sub messaging service. Publishers send to a topic; subscribers (e-mail here) receive it. The topic
is KMS-encrypted, and the policy denies non-TLS publishing. E-mail subscriptions must be confirmed by the recipient.

**11. How do IAM roles work?**
A role is an identity with permissions but no long-term credentials. A trusted principal (a service such as
`lambda.amazonaws.com`, or a user) assumes it through STS and gets temporary credentials. The trust policy says
*who* can assume it; permission policies say *what* it can do. Every component here has its own role.

**12. What is least privilege?**
Granting only the permissions needed for the task, on the narrowest resources, under conditions where possible.
Example: the SSH runbook role can only call `RevokeSecurityGroupIngress`, and only on SGs tagged
`Project=uc10` and `AutoRemediate=true`. The orchestrator cannot modify any SG itself.

**13. How does boto3 authenticate without hard-coded keys?**
Through the **default credential provider chain**: environment variables, then shared config/SSO, then container
credentials, then instance metadata. In Lambda, the service injects temporary credentials for the execution role.
In CloudShell, the console session provides container credentials. With SSO, the CLI caches a short-lived token.
Nothing is stored in the code.

**14. What happens when Lambda fails?**
EventBridge invokes Lambda asynchronously. If the function throws, Lambda retries twice, and then the event goes
to the SQS dead-letter queue (on-failure destination). If EventBridge can't deliver at all, it retries for up to
1 hour, then uses the same DLQ. The `uc10-orchestrator-errors` and `uc10-dlq-not-empty` alarms e-mail the
administrator. The orchestrator also sends a "FAILED to start" e-mail before re-raising.

**15. What happens if Systems Manager remediation fails?**
The execution ends Failed or TimedOut → EventBridge status event → notifier e-mails "Remediation FAILED" with the
failing step's message, or "manual review required" when the runbook deliberately refused. The resource stays
NON_COMPLIANT, and the scheduled sweep retries it. I demonstrated this with a TCP 0-65535 rule: the runbook
refused to remove it, the alert arrived, and a manual fix brought Config back to COMPLIANT.

**16. How is duplicate event processing handled?**
Delivery is at-least-once, so (a) the orchestrator writes an S3 marker per EventBridge event ID and skips repeats;
(b) it checks for a Pending/InProgress/Waiting run of the same runbook on the same resource; (c) the sweep uses
one event ID per resource per hour; (d) the runbooks are idempotent, so re-running them changes nothing.

**17. How does the system scale?**
Everything is managed and serverless: Config evaluates as changes arrive, EventBridge and Lambda scale per event,
and SSM runs executions concurrently. For more rules, add a Config rule, a runbook and a mapping entry. For many
accounts, use Organizations with Config aggregators/organization rules, cross-account event buses, multi-account
SSM Automation and StackSets.

**18. What are the cost implications?**
About $1-3 a month while deployed: the KMS key ($1/month) plus Config configuration items ($0.003) and evaluations
($0.001) at demo volume. Lambda, SNS e-mail, EventBridge service events and SQS are within free allowances. Cost
controls: a recording scope of two types, tag-scoped rules, no always-on compute, log retention, a budget alert,
and full cleanup.

**19. What are the limitations of automated remediation?**
It can fight legitimate changes, which is why there is a tag opt-in, a kill switch and dry-run mode. A wrong fix
can cause outages, so it fails safe on wide rules. It fixes the resource but not the template that may have caused
it. It isn't instant (Config latency). Only known violation types are covered. It still needs a human process for
exceptions. And the remediation code itself is privileged, so it needs strict IAM and testing.

---

## Part B: Questions about my design

**Why separate stacks instead of one nested `main.yaml`?** Nested stacks need packaging to S3 and are harder
to debug; separate stacks deploy and roll back independently, and exports enforce dependencies.

**Why tag-based scoping?** It is an explicit opt-in. Only resources tagged `AutoRemediate=true` are evaluated
and can be modified; the IAM condition enforces it even if code has a bug.

**Why re-read tags in Lambda instead of trusting the event?** Events can be stale or forged in a test; the live
API is the source of truth. It's defence in depth.

**Why custom runbooks?** The AWS-managed one removes RDP as well as SSH and doesn't preserve unrelated rules
precisely; mine revokes by rule ID.

**How do you know the fix really worked?** Three ways: the runbook's verification step, the resource state
captured by `run_demo.sh`, and AWS Config independently reporting COMPLIANT, which triggers the
"Compliance restored" e-mail.

**What's the kill switch for?** To demonstrate drift without the pipeline fixing it first, and operationally to
pause remediation during an incident or planned change. It's a CloudFormation parameter, so even that change is IaC.

**Why a retry sweep?** Config only emits events when compliance *changes*. A failed remediation leaves the
resource NON_COMPLIANT forever with no new event; the sweep closes that gap.

**Why a customer-managed KMS key for SNS?** CloudWatch alarms can't publish to a topic encrypted with the
AWS-managed `aws/sns` key, because its key policy can't be edited. A customer-managed key lets the key policy allow it.

**Why does the S3 demo relax account-level Block Public Access?** With account-level BPA on, no bucket can be
public, so the violation cannot occur. It's relaxed only for the policy settings, only briefly, only with an empty
bucket, and is restored automatically. In a company this setting would be enforced by an SCP.

**Isn't AdministratorAccess for your user against least privilege?** It's a single-person sandbox with MFA and
4-hour sessions. Least privilege is enforced on the workload roles that run unattended. In a team, deployments
would go through a CI/CD role with a scoped policy.

---

## Part C: SAA-C03-aligned questions with model answers

1. **A company must be alerted when any security group allows SSH from anywhere and fix it automatically. Most
   operationally efficient?** An AWS Config managed rule `restricted-ssh` with automatic remediation via an SSM
   Automation document (directly, or EventBridge + Lambda when custom logic is needed). Not: a cron Lambda scanning
   all SGs.
2. **Detect that a CloudFormation-managed resource was changed manually?** Run CloudFormation drift detection on
   the stack (`DetectStackDrift`); for continuous detection, schedule it or use the Config managed rule
   `cloudformation-stack-drift-detection-check`.
3. **Prevent (rather than detect) public S3 buckets across an organisation?** Enable S3 Block Public Access at the
   account level and enforce it with an SCP that denies `s3:PutAccountPublicAccessBlock`; use Config for detection
   as a second layer.
4. **Lambda must call AWS APIs securely. Where should credentials come from?** An IAM execution role. Never
   environment-variable keys or keys in code.
5. **Lambda invoked asynchronously keeps failing. How to keep failed events?** Configure an on-failure destination
   or DLQ (SQS/SNS) with retry settings; alarm on queue depth.
6. **Route only specific events to a target?** An EventBridge rule with an event pattern filtering on `source`,
   `detail-type` and `detail` fields.
7. **Grant a service access to a role without letting other accounts misuse it?** Trust policy for the service
   principal with `aws:SourceAccount` / `aws:SourceArn` conditions (confused-deputy prevention).
8. **Restrict an IAM policy to resources with a specific tag?** A `Condition` with `aws:ResourceTag/<key>` (ABAC).
9. **Encrypt SNS messages at rest and allow CloudWatch alarms to publish?** SSE with a customer-managed KMS key
   whose key policy allows `cloudwatch.amazonaws.com` `kms:Decrypt` / `kms:GenerateDataKey*`.
10. **Enforce HTTPS for S3 access?** A bucket policy that denies all actions when `aws:SecureTransport` is `false`.
11. **Reduce AWS Config cost?** Record only the needed resource types, use periodic recording for slow-changing
    resources, scope rules, and avoid recording global resources in every region.
12. **Central view of compliance across accounts and regions?** An AWS Config aggregator (and/or Security Hub).
13. **Run an operational fix across many instances or accounts with approval and audit?** SSM Automation
    (multi-account/multi-region, approval steps, execution history).
14. **Human users need AWS access without long-lived keys?** IAM Identity Center (SSO) with temporary credentials and MFA.
15. **Make infrastructure deployments repeatable across environments?** Parameterised CloudFormation templates,
    with per-environment parameter files and StackSets for multiple accounts/regions.

---

## Part D: Demo talking order (5 minutes)
1. Architecture diagram: one sentence per service (60 s).
2. Show `uc10-target-sg` COMPLIANT, then the drift report (expected vs actual) (60 s).
3. Run or show `run_demo.sh ssh` evidence: NON_COMPLIANT → Lambda log `REMEDIATION_STARTED` → SSM two steps
   Success → SG rules (HTTPS kept) → COMPLIANT → 4 e-mails (90 s).
4. Failure scenario: SSM Failed with ManualReviewRequired → e-mail → recovery (45 s).
5. Security: the IAM tag condition in `iam.yaml`, no keys, encryption (30 s).
6. Cost (~$2/month) and `cleanup.sh` (15 s).
