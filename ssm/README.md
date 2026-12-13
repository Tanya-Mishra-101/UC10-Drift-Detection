# Systems Manager Automation documents

The source of truth for both runbooks is `cloudformation/ssm.yaml`. Keeping one
copy avoids the two drifting apart, which would be ironic in a drift-detection project.

After deployment, `scripts/capture_evidence.sh` exports the versions **actually
running in AWS** to this folder:

| File | Document | Purpose |
|---|---|---|
| `remediate_ssh.yaml` | `uc10-remediate-unrestricted-ssh` | Remove only SSH (22) open to 0.0.0.0/0 or ::/0, verify, fail safely on wide rules |
| `remediate_s3.yaml` | `uc10-remediate-public-s3` | Enable all four Block Public Access settings on one tagged bucket, verify |

Until you run the capture script, these files do not exist.
