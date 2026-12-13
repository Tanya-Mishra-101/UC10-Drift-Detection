# Cost estimation (CO5(c))

> Unit prices below were taken from the AWS pricing pages in December 2026, where they are shown for
> **US East (N. Virginia)**. Mumbai (ap-south-1) prices can differ slightly. Before submission,
> re-create this estimate in the **AWS Pricing Calculator** (<https://calculator.aws>) with region
> *Asia Pacific (Mumbai)* using the usage assumptions in section 2, save the estimate, and paste its
> share link at the bottom of this file. Do not copy numbers you have not checked.

## 1. Unit prices used

| Service | Price dimension | Unit price | Source |
|---|---|---|---|
| AWS Config | configuration item recorded (continuous recording) | $0.003 each | aws.amazon.com/config/pricing |
| AWS Config | rule evaluation (first 100,000 / month) | $0.001 each | aws.amazon.com/config/pricing |
| SSM Automation | step | $0.002 per step | aws.amazon.com/systems-manager/pricing |
| SSM Automation | `aws:executeScript` duration | $0.00003 per second | aws.amazon.com/systems-manager/pricing |
| AWS KMS | customer-managed key | $1 / month, prorated hourly; **not charged while scheduled for deletion** | aws.amazon.com/kms/pricing |
| AWS KMS | requests | 20,000 / month free | aws.amazon.com/kms/pricing |
| AWS Budgets | cost budget with e-mail alerts | free (no budget actions used) | aws.amazon.com/aws-cost-management/aws-budgets/pricing |
| Lambda | requests / compute | covered by the monthly free allowance at this volume | aws.amazon.com/lambda/pricing |
| SNS | e-mail notifications | first 1,000 per month free | aws.amazon.com/sns/pricing |
| EventBridge | events from AWS services on the default bus | no charge | aws.amazon.com/eventbridge/pricing |
| SQS, CloudWatch Logs, S3 | requests / storage | kilobytes to megabytes; within free allowances or fractions of a cent | respective pricing pages |
| CloudShell, IAM, IAM Identity Center, Organizations, CloudFormation (AWS resource types) | n/a | no charge | |

## 2. Usage assumptions (one month deployed, demo-level activity)

| Item | Assumption | Reasoning |
|---|---|---|
| Configuration items | 200 | Recording only SGs and S3 buckets in one region: ~4-8 resources, each demo creates a few changes; plus re-recording during deploy/cleanup |
| Rule evaluations | 300 | Tag-scoped rules evaluate only the 2 target resources on each change, plus daily periodic evaluation of the S3 rule |
| SSM executions | 10 runs × 2 steps | demos + sweep retries |
| executeScript duration | 20 steps × 5 s | each script step takes a few seconds |
| KMS key | 1 key × full month | the largest fixed cost |
| Lambda | < 200 invocations, < 1 s each | well inside the free allowance |
| SNS e-mails | < 100 | well inside 1,000 free |
| Logs / S3 data | < 50 MB | |

## 3. Estimate

| Line | Calculation | Monthly cost (USD) |
|---|---|---|
| Config items | 200 × $0.003 | 0.60 |
| Config evaluations | 300 × $0.001 | 0.30 |
| SSM steps | 20 × $0.002 | 0.04 |
| SSM script duration | 100 s × $0.00003 | 0.003 |
| KMS key | 1 × $1 | 1.00 |
| S3, SQS, CloudWatch Logs, Lambda, SNS, EventBridge | within free allowances / negligible | ≈ 0.05 |
| **Total** | | **≈ $2.00 / month** (expect $1-3) |

If the project is deployed only for a few days around the demo and viva, the cost is cents,
because the KMS charge is prorated hourly and Config charges only for changes.

## 4. What incurs ongoing charges

| Resource | Charges while idle? | How cleanup removes it |
|---|---|---|
| KMS customer-managed key | **yes**, ~$1/month | deleted with `uc10-foundation`; enters 7-day pending deletion (not billed) |
| AWS Config recorder | only per recorded change (+ periodic S3 evaluation) | recorder stopped, then the `uc10-config` stack is deleted |
| S3 buckets | storage only (tiny), lifecycle rules expire old objects | emptied and deleted |
| CloudWatch log groups | storage only; 14-day retention | deleted with stacks |
| Lambda, EventBridge, SNS, SQS, SSM documents | no idle cost | deleted with stacks |

No EC2 instances, NAT gateways, load balancers or databases are used, so nothing costs per hour except the KMS key.

## 5. Cost-control measures in the design
- Config records **only two resource types**, with no global resources.
- Rules are **tag-scoped**, so only the project's test resources are evaluated.
- No compute running 24/7: everything is event-driven and serverless.
- Log retention of 14 days; S3 lifecycle expiry of 30-90 days.
- `uc10-<env>-monthly` budget: e-mail at 80% of actual and 100% of forecast spend ($5 by default).
- Consistent cost-allocation tags on every stack: `Project`, `Environment`, `Owner`, `CostCenter`, `ManagedBy`.
  (Optional: activate them in *Billing → Cost allocation tags* to filter Cost Explorer by project.)
- `cleanup.sh` removes everything and prints a leftover check.

## 6. Pricing Calculator link

_Paste your saved AWS Pricing Calculator estimate link here after creating it (region: Asia Pacific (Mumbai))._
