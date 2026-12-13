# CloudFormation Drift Report

- **Stack:** `uc10-target`
- **Stack drift status:** **DRIFTED**
- **Detection status:** DETECTION_COMPLETE
- **Drifted resources:** 1 of 3 checked
- **Detection time (UTC):** 2026-12-13T18:54:32.825000+00:00
- **Report generated (UTC):** 2026-12-13 18:54:40
- **Detection ID:** `a2420690-f726-11f1-86a1-06ffffa71449`

> Generated automatically by `scripts/generate_drift_report.py` from the AWS API response saved in `evidence/raw/`. Account IDs are masked.

## Summary

| Logical ID | Resource type | Physical ID | Drift status | Differences |
|---|---|---|---|---|
| `TargetBucket` | AWS::S3::Bucket | `uc10-target-********0967-ap-south-1` | **MODIFIED** | 1 |
| `TargetSecurityGroup` | AWS::EC2::SecurityGroup | `sg-0de84f071118d8592` | IN_SYNC | 0 |
| `TargetVpc` | AWS::EC2::VPC | `vpc-09af8ec9e97354b20` | IN_SYNC | 0 |

## Expected vs actual

### TargetBucket (AWS::S3::Bucket) - MODIFIED

| Property path | Difference | Expected (template) | Actual (live) |
|---|---|---|---|
| `/Tags/3/Value` | NOT_EQUAL | `baseline` | `edited-in-console` |

<details><summary>Full expected and actual properties</summary>

**Expected:**
```json
{
  "BucketEncryption": {
    "ServerSideEncryptionConfiguration": [
      {
        "ServerSideEncryptionByDefault": {
          "SSEAlgorithm": "AES256"
        }
      }
    ]
  },
  "BucketName": "uc10-target-********0967-ap-south-1",
  "OwnershipControls": {
    "Rules": [
      {
        "ObjectOwnership": "BucketOwnerEnforced"
      }
    ]
  },
  "PublicAccessBlockConfiguration": {
    "BlockPublicAcls": true,
    "BlockPublicPolicy": true,
    "IgnorePublicAcls": true,
    "RestrictPublicBuckets": true
  },
  "Tags": [
    {
      "Key": "Project",
      "Value": "uc10"
    },
    {
      "Key": "AutoRemediate",
      "Value": "true"
    },
    {
      "Key": "Purpose",
      "Value": "compliance-test-resource"
    },
    {
      "Key": "DriftDemo",
      "Value": "baseline"
    },
    {
      "Key": "Owner",
      "Value": "tanya.mishra"
    },
    {
      "Key": "ManagedBy",
      "Value": "CloudFormation"
    },
    {
      "Key": "CostCenter",
      "Value": "university-uc10"
    },
    {
      "Key": "Environment",
      "Value": "dev"
    }
  ]
}
```
**Actual:**
```json
{
  "BucketEncryption": {
    "ServerSideEncryptionConfiguration": [
      {
        "ServerSideEncryptionByDefault": {
          "SSEAlgorithm": "AES256"
        }
      }
    ]
  },
  "BucketName": "uc10-target-********0967-ap-south-1",
  "OwnershipControls": {
    "Rules": [
      {
        "ObjectOwnership": "BucketOwnerEnforced"
      }
    ]
  },
  "PublicAccessBlockConfiguration": {
    "BlockPublicAcls": true,
    "BlockPublicPolicy": true,
    "IgnorePublicAcls": true,
    "RestrictPublicBuckets": true
  },
  "Tags": [
    {
      "Key": "AutoRemediate",
      "Value": "true"
    },
    {
      "Key": "Project",
      "Value": "uc10"
    },
    {
      "Key": "Owner",
      "Value": "tanya.mishra"
    },
    {
      "Key": "ManagedBy",
      "Value": "CloudFormation"
    },
    {
      "Key": "CostCenter",
      "Value": "university-uc10"
    },
    {
      "Key": "Environment",
      "Value": "dev"
    },
    {
      "Key": "Purpose",
      "Value": "compliance-test-resource"
    },
    {
      "Key": "DriftDemo",
      "Value": "edited-in-console"
    }
  ]
}
```
</details>

## How to read this report

- **EXPECTED** is what the CloudFormation template says the property should be.
- **ACTUAL** is what AWS reports right now.
- **ADD / REMOVE / NOT_EQUAL**: a value was added outside CloudFormation, removed, or changed.
- Drift detection only compares properties that are **explicitly set in the template**; it says nothing about whether the live value is *secure* - that is AWS Config's job.

## CloudFormation drift vs AWS Config compliance

| | CloudFormation drift detection | AWS Config rules |
|---|---|---|
| Question answered | Does the resource still match **its template**? | Does the resource meet **a policy**? |
| Scope | Only resources created by the stack | Any recorded resource, regardless of how it was created |
| Trigger | On demand (API/console/script) | Automatically on every recorded configuration change, or periodically |
| Baseline | The template (intent) | The rule (e.g. no SSH from 0.0.0.0/0) |
| Output | IN_SYNC / MODIFIED / DELETED per property | COMPLIANT / NON_COMPLIANT per resource |
| Remediation | None built in (re-deploy the stack) | Can trigger remediation (here: EventBridge -> Lambda -> SSM) |
