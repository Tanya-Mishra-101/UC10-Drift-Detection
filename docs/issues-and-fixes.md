# Issues found during the live deployment, and their fixes

The offline checks (cfn-lint, 31 unit tests, shellcheck) passed before the first deployment, but three
defects only appeared against real AWS. Each one was found by reading the exact error, then fixed with the
smallest possible change and re-tested. None of them left the account in an unsafe state.

| # | Symptom | Root cause | Fix | How it was verified |
|---|---|---|---|---|
| 1 | `uc10-config` failed after about 12 min: *"Resource of type AWS::Config::ConfigurationRecorder with identifier uc10-recorder did not stabilize"*; the stack rolled back | The template made the **delivery channel wait for the recorder** (`DependsOn: ConfigRecorder`). CloudFormation's recorder handler tries to start recording, which needs a delivery channel, so each resource waited for the other until CloudFormation timed out | `cloudformation/config.yaml`: `DeliveryChannel` now depends only on `ConfigBucketPolicy`, so the recorder and channel are created in parallel, as in AWS's sample templates. The empty `ROLLBACK_COMPLETE` stack was deleted and the deployment re-run | All 8 stacks CREATE_COMPLETE; recorder `recording=True, lastStatus=SUCCESS` |
| 2 | The first remediation did not happen; Lambda logged `REMEDIATION_START_FAILED ... AccessDeniedException ... ssm:StartAutomationExecution on resource automation-execution/*` | `StartAutomationExecution` is authorised against **two** resources: the runbook (`automation-definition`) **and** the new execution (`automation-execution/*`). The policy allowed only the runbook | `cloudformation/iam.yaml`: added `automation-execution/*` to the orchestrator's `StartOnlyProjectRunbooks` statement. It is still least privilege, because the runbook ARN check limits it to `uc10-remediate-*`. Only `uc10-iam` was redeployed | Sweep returned `STARTED`; execution 574fc2b0 Success. The failure itself proved the failure handling: a "Remediation FAILED to start" e-mail, the `uc10-orchestrator-errors` alarm, and an ERROR log |
| 3 | The S3 demo refused to start: *"uc10-target-… is not empty (None objects)"* | `list-objects-v2 --query KeyCount` returns `None` instead of `0` for an empty bucket, because of AWS CLI v2's automatic pagination; the safety check treated that as "not empty" | `scripts/introduce_violation.sh`: count objects with `--max-items 1 --query 'length(Contents \|\| `[]`)'` | The demo ran; the safety check still blocks non-empty buckets |
| 4 | `preflight.sh` reported a false "access key found" | The scan also searched the installed AWS CLI (`aws/`) and `.venv`, whose documentation contains AWS's example keys (`AKIAIOSFODNN7EXAMPLE`) | `scripts/preflight.sh`: scan excludes `.git`, `.venv`, `aws`, `__pycache__`, `build`, `raw` | Preflight passes with the scan active (`evidence/logs/preflight-final.txt`) |

## Environment change
AWS CloudShell was replaced by **Ubuntu on WSL2** with AWS CLI v2, a Python virtual environment, and an
IAM Identity Center profile (`uc10-admin`). The scripts needed no changes: they rely only on the default
credential chain (`AWS_PROFILE`) and on standard tools.

## Lessons (useful for the viva)
- Static checks catch syntax and schema errors, not **service behaviour** (#1) or **authorisation details** (#2). Testing against real AWS is essential.
- The fail-safe design paid off: when #2 happened, nothing was changed silently, and the administrator was told in three ways.
- Fixes were scoped to one stack or script each, and redeployed with the same repeatable scripts (IaC).
