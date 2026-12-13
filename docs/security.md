# Security design (CO5(a))

## 1. Identity and credentials
| Control | Implementation | Verify |
|---|---|---|
| No root use | Root has MFA and no access keys; all work uses IAM Identity Center user `tanya-admin` | `preflight.sh` fails if the caller ARN ends in `:root` |
| Short-lived human credentials | Identity Center sessions expire after 4 h; CloudShell uses the console session | `aws sts get-caller-identity` shows `AWSReservedSSO_…` |
| No access keys in code or config | boto3 uses the **default credential provider chain**: Lambda execution role / CloudShell container credentials | `preflight.sh` scans the repo for `AKIA…` patterns; `grep -r aws_secret .` finds nothing |
| Secrets never committed | `.gitignore` excludes `.aws/`, `.env*`, keys, raw AWS output, build artifacts | `git status` before every commit |
| Human admin permissions | `AdministratorAccess` for the single deployer, MFA-protected and temporary. Least privilege is applied to the **workload** roles; a broad but short-lived deployer is standard in a single-person sandbox. In a team, deployment would go through a pipeline role. | Identity Center permission set |

## 2. Least-privilege workload roles (`cloudformation/iam.yaml`)

| Role | Trusted by | Can do | Cannot do |
|---|---|---|---|
| `uc10-config-recorder-role` | `config.amazonaws.com` (same account) | AWS-managed read-only `AWS_ConfigRole`; `PutObject` to its own bucket path | write any other bucket, change resources |
| `uc10-remediation-orchestrator-role` | `lambda.amazonaws.com` | start **only** `uc10-remediate-*` runbooks; pass **only** the two SSM roles, only to SSM; read SG tags / `uc10-target-*` bucket tags; publish to the project topic; write `remediation-records/*`; send to the project DLQ | modify any security group or bucket itself; start other documents; pass other roles |
| `uc10-notifier-role` | `lambda.amazonaws.com` | read automation executions; publish to the topic; write records | start or stop anything |
| `uc10-ssm-ssh-remediation-role` | `ssm.amazonaws.com` (`aws:SourceAccount` + `aws:SourceArn` = this account's automation executions) | `RevokeSecurityGroupIngress` **only where** `aws:ResourceTag/Project=uc10` **and** `aws:ResourceTag/AutoRemediate=true`; describe SGs; write runbook logs | authorise ingress, delete groups, touch untagged groups |
| `uc10-ssm-s3-remediation-role` | `ssm.amazonaws.com` (same conditions) | Put/Get Block Public Access and get tags **only** on `arn:aws:s3:::uc10-target-*` | change any other bucket, read objects, change policies |

### Wildcard (`"Resource": "*"`) justification
Only actions that **do not support resource-level permissions** use `*`:
`ssm:DescribeAutomationExecutions`, `ec2:DescribeSecurityGroups`, `ec2:DescribeSecurityGroupRules`,
`logs:DescribeLogGroups`. All are read-only. Every mutating action is scoped by ARN and/or tag condition.
KMS key policy `Resource: "*"` refers to *this key only* (that is how key policies work).

### Confused-deputy protection
Service trust policies and resource policies use `aws:SourceAccount` / `aws:SourceArn` so other accounts'
services cannot use these roles or write to these buckets.

## 3. Data protection
| Data | At rest | In transit |
|---|---|---|
| S3 buckets (config, evidence, artifacts, target) | SSE-S3 (AES-256), Block Public Access on, ACLs disabled (`BucketOwnerEnforced`) | bucket policies **deny** any request with `aws:SecureTransport=false` |
| SNS topic | customer-managed KMS key with automatic rotation | topic policy denies non-TLS publish |
| SQS DLQ | SQS-managed SSE | queue policy denies non-TLS |
| CloudWatch Logs | encrypted by CloudWatch by default; 14-day retention | TLS (AWS API) |
| All AWS API calls | n/a | HTTPS/TLS by default (CLI, boto3, console) |

Notifications and saved evidence mask the account ID (`********1234`), and the e-mail is partly masked in evidence.

## 4. Network
The target VPC has **no subnets, no internet gateway and no instances**. The security group's baseline
allows only HTTPS from inside the VPC. The deliberate violations therefore expose nothing reachable.

## 5. Safe remediation
- Opt-in by tag: only `Project=uc10` + `AutoRemediate=true` resources are evaluated and modified.
- Three checks: Config scope → Lambda live-tag check → runbook tag check (+ IAM condition).
- Minimal change: revoke only exact `tcp/22` rules from `0.0.0.0/0`/`::/0` by rule ID; preserve all others.
- Fail safe: wide or all-traffic rules are not removed automatically; a human is notified.
- Verify: separate verification step in every runbook, plus Config re-evaluation.
- No silent failure: every failure path produces a log entry at ERROR level, an e-mail, and (for unhandled errors) a CloudWatch alarm.
- Kill switch (`--remediation disabled`) and dry-run mode (`--dry-run true`).

## 6. Intentional violations: containment
- Only `introduce_violation.sh` creates violations, and it refuses to act on anything not tagged as a test resource.
- The S3 scenario requires typing `yes`, refuses non-empty buckets, saves the previous account-level setting,
  and the demo/cleanup scripts always restore **full** account-level Block Public Access.

## 7. Shift-left checks
`validate.sh` runs `cfn-lint` (schema and best practice), unit tests that execute the **deployed runbook
code** against mocked AWS, `bash -n`, and `aws cloudformation validate-template`.
Suggested extensions: `cfn-guard` policy rules, IAM Access Analyzer policy validation, `gitleaks` in CI.
