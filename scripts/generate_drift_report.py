#!/usr/bin/env python3
"""Turn raw CloudFormation drift-detection JSON into a readable Markdown report.

Input  : JSON written by detect_drift.sh
         {"stack": ..., "detection": <describe-stack-drift-detection-status>,
          "resourceDrifts": [<StackResourceDrift>, ...]}
Output : Markdown with a summary, one section per resource and an
         EXPECTED vs ACTUAL table for every property that differs.

Usage: python3 scripts/generate_drift_report.py <raw.json> <report.md>
"""
import json
import re
import sys
from datetime import datetime, timezone

ACCOUNT_RE = re.compile(r"(?<!\d)(\d{8})(\d{4})(?!\d)")


def mask(text):
    return ACCOUNT_RE.sub(r"********\2", str(text))


def cell(value, limit=120):
    """Make a value safe for a Markdown table cell."""
    if value is None or value == "":
        return "_(not set)_"
    text = value if isinstance(value, str) else json.dumps(value)
    text = mask(text).replace("|", "\\|").replace("\n", " ")
    return f"`{text[:limit]}{'...' if len(text) > limit else ''}`"


def pretty(raw):
    if not raw:
        return "{}"
    try:
        return mask(json.dumps(json.loads(raw), indent=2, sort_keys=True))
    except (TypeError, ValueError):
        return mask(raw)


ICON = {"IN_SYNC": "IN_SYNC", "MODIFIED": "**MODIFIED**", "DELETED": "**DELETED**", "NOT_CHECKED": "NOT_CHECKED"}


def build(data):
    det = data["detection"]
    drifts = sorted(data["resourceDrifts"], key=lambda d: (d["StackResourceDriftStatus"] == "IN_SYNC",
                                                          d["LogicalResourceId"]))
    out = [
        "# CloudFormation Drift Report",
        "",
        f"- **Stack:** `{data['stack']}`",
        f"- **Stack drift status:** **{det.get('StackDriftStatus', 'UNKNOWN')}**",
        f"- **Detection status:** {det.get('DetectionStatus')}",
        f"- **Drifted resources:** {det.get('DriftedStackResourceCount', 0)} of {len(drifts)} checked",
        f"- **Detection time (UTC):** {det.get('Timestamp', '')}",
        f"- **Report generated (UTC):** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Detection ID:** `{det.get('StackDriftDetectionId', '')}`",
        "",
        "> Generated automatically by `scripts/generate_drift_report.py` from the AWS API response "
        "saved in `evidence/raw/`. Account IDs are masked.",
        "",
        "## Summary",
        "",
        "| Logical ID | Resource type | Physical ID | Drift status | Differences |",
        "|---|---|---|---|---|",
    ]
    for d in drifts:
        out.append(f"| `{d['LogicalResourceId']}` | {d['ResourceType']} | {cell(d.get('PhysicalResourceId'), 60)} "
                   f"| {ICON.get(d['StackResourceDriftStatus'], d['StackResourceDriftStatus'])} "
                   f"| {len(d.get('PropertyDifferences', []))} |")

    drifted = [d for d in drifts if d["StackResourceDriftStatus"] != "IN_SYNC"]
    out += ["", "## Expected vs actual", ""]
    if not drifted:
        out.append("No drift: every checked resource matches its template definition.")
    for d in drifted:
        out += [
            f"### {d['LogicalResourceId']} ({d['ResourceType']}) - {d['StackResourceDriftStatus']}",
            "",
            "| Property path | Difference | Expected (template) | Actual (live) |",
            "|---|---|---|---|",
        ]
        for p in d.get("PropertyDifferences", []):
            out.append(f"| `{p['PropertyPath']}` | {p['DifferenceType']} "
                       f"| {cell(p.get('ExpectedValue'))} | {cell(p.get('ActualValue'))} |")
        out += [
            "",
            "<details><summary>Full expected and actual properties</summary>",
            "",
            "**Expected:**",
            "```json", pretty(d.get("ExpectedProperties")), "```",
            "**Actual:**",
            "```json", pretty(d.get("ActualProperties")), "```",
            "</details>",
            "",
        ]

    out += [
        "## How to read this report",
        "",
        "- **EXPECTED** is what the CloudFormation template says the property should be.",
        "- **ACTUAL** is what AWS reports right now.",
        "- **ADD / REMOVE / NOT_EQUAL**: a value was added outside CloudFormation, removed, or changed.",
        "- Drift detection only compares properties that are **explicitly set in the template**; "
        "it says nothing about whether the live value is *secure* - that is AWS Config's job.",
        "",
        "## CloudFormation drift vs AWS Config compliance",
        "",
        "| | CloudFormation drift detection | AWS Config rules |",
        "|---|---|---|",
        "| Question answered | Does the resource still match **its template**? | Does the resource meet **a policy**? |",
        "| Scope | Only resources created by the stack | Any recorded resource, regardless of how it was created |",
        "| Trigger | On demand (API/console/script) | Automatically on every recorded configuration change, or periodically |",
        "| Baseline | The template (intent) | The rule (e.g. no SSH from 0.0.0.0/0) |",
        "| Output | IN_SYNC / MODIFIED / DELETED per property | COMPLIANT / NON_COMPLIANT per resource |",
        "| Remediation | None built in (re-deploy the stack) | Can trigger remediation (here: EventBridge -> Lambda -> SSM) |",
        "",
    ]
    return "\n".join(out)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with open(sys.argv[1]) as fh:
        data = json.load(fh)
    with open(sys.argv[2], "w") as fh:
        fh.write(build(data))
    print(f"Wrote {sys.argv[2]}")


if __name__ == "__main__":
    main()
