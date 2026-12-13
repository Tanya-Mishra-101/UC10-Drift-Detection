#!/usr/bin/env python3
"""Wait for the SSM Automation run that remediates a given resource, then print
and save its details (status, step results, outputs, failure message).

Usage:
  python3 scripts/wait_for_remediation.py --document uc10-remediate-unrestricted-ssh \
      --parameter GroupId --resource sg-0abc... --since 2026-12-14T10:00:00Z \
      --save evidence/logs/run/ssm-execution.json
Exit code: 0 = Success, 3 = Failed/TimedOut/Cancelled, 2 = no run found in time.
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone

import boto3

TERMINAL = {"Success", "Failed", "TimedOut", "Cancelled", "CompletedWithFailure", "CompletedWithSuccess"}
ACCOUNT_RE = re.compile(r"(?<!\d)(\d{8})(\d{4})(?!\d)")


def mask(text):
    return ACCOUNT_RE.sub(r"********\2", text)


def find_run(ssm, document, parameter, resource, since):
    resp = ssm.describe_automation_executions(Filters=[{"Key": "DocumentNamePrefix", "Values": [document]}])
    runs = [m for m in resp.get("AutomationExecutionMetadataList", [])
            if m.get("ExecutionStartTime") and m["ExecutionStartTime"] >= since]
    runs.sort(key=lambda m: m["ExecutionStartTime"], reverse=True)
    for meta in runs:
        ex = ssm.get_automation_execution(AutomationExecutionId=meta["AutomationExecutionId"])["AutomationExecution"]
        if ex.get("Parameters", {}).get(parameter) == [resource]:
            return ex
    return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--document", required=True)
    p.add_argument("--parameter", required=True)
    p.add_argument("--resource", required=True)
    p.add_argument("--since", required=True, help="ISO-8601 UTC time the violation was introduced")
    p.add_argument("--timeout", type=int, default=1500)
    p.add_argument("--save")
    a = p.parse_args()

    ssm = boto3.client("ssm")
    since = datetime.fromisoformat(a.since.replace("Z", "+00:00"))
    deadline = time.time() + a.timeout
    run = None
    print(f"Waiting for {a.document} to run on {a.resource} ...", flush=True)
    while time.time() < deadline:
        run = find_run(ssm, a.document, a.parameter, a.resource, since)
        status = run["AutomationExecutionStatus"] if run else "NOT_STARTED_YET"
        print(f"  {datetime.now(timezone.utc).strftime('%H:%M:%S')}  {status}", flush=True)
        if run and status in TERMINAL:
            break
        time.sleep(15)
    else:
        print("TIMEOUT waiting for the remediation run", file=sys.stderr)
        sys.exit(2)

    print(f"\nExecution ID : {run['AutomationExecutionId']}")
    print(f"Status       : {run['AutomationExecutionStatus']}")
    for step in run.get("StepExecutions", []):
        line = f"  step {step['StepName']:<24} {step.get('StepStatus')}"
        if step.get("FailureMessage"):
            line += f"  -> {step['FailureMessage'][:300]}"
        print(line)
    for k, v in (run.get("Outputs") or {}).items():
        print(f"  output {k}: {v}")
    if run.get("FailureMessage"):
        print(f"Failure      : {run['FailureMessage'][:500]}")

    if a.save:
        with open(a.save, "w") as fh:
            fh.write(mask(json.dumps(run, indent=2, default=str)))
        print(f"Saved {a.save}")
    sys.exit(0 if run["AutomationExecutionStatus"] == "Success" else 3)


if __name__ == "__main__":
    main()
