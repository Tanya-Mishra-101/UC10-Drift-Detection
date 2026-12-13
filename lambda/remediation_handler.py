"""UC10 remediation orchestrator.

Triggered by:
  * EventBridge rule <project>-config-noncompliant  (AWS Config compliance change)
  * EventBridge rule <project>-retry-sweep           ({"action": "sweep"})

For each NON_COMPLIANT finding it:
  1. parses the event (rule, resource ID/type, compliance status),
  2. validates that the rule and resource are eligible for auto-remediation
     (known rule, matching type, resource ID pattern, live project tags),
  3. prevents duplicates (same event already processed, or a run already in
     progress for the same resource),
  4. notifies "NON_COMPLIANT detected",
  5. starts the matching SSM Automation runbook (unless DRY_RUN),
  6. records the decision in S3 and notifies "remediation initiated".

The final outcome (success/failure) is reported by notification_handler.py,
which reacts to the SSM status-change event - no polling needed here.
"""
import datetime as _dt
import re

from botocore.exceptions import ClientError

from common import client, env, log, mask_account, notify, put_record, record_exists, utc_now

ACTIVE_STATUSES = ["Pending", "InProgress", "Waiting"]
SG_ID = re.compile(r"^sg-[0-9a-f]{8,17}$")


def remediation_targets():
    """Map each project Config rule to the runbook that fixes it."""
    project = env("PROJECT")
    return {
        env("SSH_RULE_NAME"): {
            "resource_type": "AWS::EC2::SecurityGroup",
            "document": env("SSH_DOCUMENT"),
            "parameter": "GroupId",
            "role_arn": env("SSH_AUTOMATION_ROLE_ARN"),
            "id_ok": lambda rid: bool(SG_ID.match(rid)),
        },
        env("S3_RULE_NAME"): {
            "resource_type": "AWS::S3::Bucket",
            "document": env("S3_DOCUMENT"),
            "parameter": "BucketName",
            "role_arn": env("S3_AUTOMATION_ROLE_ARN"),
            "id_ok": lambda rid: rid.startswith(f"{project}-target-"),
        },
    }


# --------------------------------------------------------------------------
# 1. Parsing
# --------------------------------------------------------------------------
def parse_config_event(event):
    """Extract the fields we need from a 'Config Rules Compliance Change' event.
    Raises ValueError for anything that is not such an event."""
    if event.get("source") != "aws.config" or event.get("detail-type") != "Config Rules Compliance Change":
        raise ValueError(f"unexpected event source/type: {event.get('source')}/{event.get('detail-type')}")
    detail = event.get("detail") or {}
    new = detail.get("newEvaluationResult") or {}
    qualifier = (new.get("evaluationResultIdentifier") or {}).get("evaluationResultQualifier") or {}
    finding = {
        "rule_name": detail.get("configRuleName") or qualifier.get("configRuleName"),
        "resource_id": detail.get("resourceId") or qualifier.get("resourceId"),
        "resource_type": detail.get("resourceType") or qualifier.get("resourceType"),
        "compliance": new.get("complianceType"),
        "annotation": new.get("annotation"),
        "account": detail.get("awsAccountId") or event.get("account"),
        "region": detail.get("awsRegion") or event.get("region"),
        "recorded_at": new.get("resultRecordedTime"),
    }
    missing = [k for k in ("rule_name", "resource_id", "resource_type", "compliance") if not finding[k]]
    if missing:
        raise ValueError(f"event is missing fields: {missing}")
    return finding


# --------------------------------------------------------------------------
# 2. Eligibility
# --------------------------------------------------------------------------
def live_tags(resource_type, resource_id):
    """Read tags from the resource itself - never trust tags in the event."""
    if resource_type == "AWS::EC2::SecurityGroup":
        groups = client("ec2").describe_security_groups(GroupIds=[resource_id])["SecurityGroups"]
        return {t["Key"]: t["Value"] for t in groups[0].get("Tags", [])}
    if resource_type == "AWS::S3::Bucket":
        tag_set = client("s3").get_bucket_tagging(Bucket=resource_id)["TagSet"]
        return {t["Key"]: t["Value"] for t in tag_set}
    return {}


def check_eligibility(finding, own_account):
    """Return (eligible: bool, reason: str)."""
    targets = remediation_targets()
    target = targets.get(finding["rule_name"])
    if target is None:
        return False, f"rule {finding['rule_name']} is not managed by this project"
    if finding["compliance"] != "NON_COMPLIANT":
        return False, f"compliance is {finding['compliance']}, nothing to remediate"
    if finding["resource_type"] != target["resource_type"]:
        return False, f"resource type {finding['resource_type']} does not match rule (expected {target['resource_type']})"
    if not target["id_ok"](finding["resource_id"]):
        return False, f"resource ID {finding['resource_id']} is outside the project's naming scope"
    if own_account and finding.get("account") and finding["account"] != own_account:
        return False, "event belongs to a different AWS account"
    try:
        tags = live_tags(finding["resource_type"], finding["resource_id"])
    except ClientError as exc:
        return False, f"could not read resource tags ({exc.response['Error']['Code']}) - resource may have been deleted"
    project = env("PROJECT")
    if tags.get("Project") != project or tags.get("AutoRemediate") != "true":
        return False, f"resource is not tagged Project={project} and AutoRemediate=true"
    return True, "eligible"


# --------------------------------------------------------------------------
# 3. Duplicate prevention
# --------------------------------------------------------------------------
def find_active_execution(document, parameter, resource_id):
    """Return the ID of a Pending/InProgress/Waiting run of `document` for this resource, if any."""
    ssm = client("ssm")
    resp = ssm.describe_automation_executions(Filters=[
        {"Key": "DocumentNamePrefix", "Values": [document]},
        {"Key": "ExecutionStatus", "Values": ACTIVE_STATUSES},
    ])
    for meta in resp.get("AutomationExecutionMetadataList", []):
        exec_id = meta["AutomationExecutionId"]
        details = ssm.get_automation_execution(AutomationExecutionId=exec_id)["AutomationExecution"]
        if details.get("Parameters", {}).get(parameter) == [resource_id]:
            return exec_id
    return None


# --------------------------------------------------------------------------
# 4-6. Orchestration
# --------------------------------------------------------------------------
def base_fields(finding):
    return {
        "resource_id": finding["resource_id"],
        "resource_type": finding["resource_type"],
        "rule_name": finding["rule_name"],
        "account_region": f"{mask_account(finding.get('account'))} / {finding.get('region')}",
    }


def process_finding(finding, event_id, own_account):
    log("FINDING_RECEIVED", event_id=event_id, **{k: finding[k] for k in
        ("rule_name", "resource_id", "resource_type", "compliance")})

    eligible, reason = check_eligibility(finding, own_account)
    if not eligible:
        log("REMEDIATION_SKIPPED", event_id=event_id, reason=reason, resource_id=finding["resource_id"])
        # Only tell the administrator about NON_COMPLIANT resources of our own rules.
        if finding["compliance"] == "NON_COMPLIANT" and finding["rule_name"] in remediation_targets():
            notify("NON_COMPLIANT - not auto-remediated", {
                **base_fields(finding), "stage": "DETECTED / SKIPPED",
                "detection_status": "NON_COMPLIANT", "remediation_status": "SKIPPED",
                "details": reason, "next_action": "Review the resource manually.",
            })
        return {"status": "SKIPPED", "reason": reason}

    marker = f"events/{event_id}.json"
    if record_exists(marker):
        log("DUPLICATE_EVENT", event_id=event_id, resource_id=finding["resource_id"])
        return {"status": "DUPLICATE", "reason": "event already processed"}

    target = remediation_targets()[finding["rule_name"]]
    active = find_active_execution(target["document"], target["parameter"], finding["resource_id"])
    if active:
        log("DUPLICATE_IN_PROGRESS", event_id=event_id, execution_id=active, resource_id=finding["resource_id"])
        return {"status": "DUPLICATE", "reason": f"remediation already in progress ({active})", "execution_id": active}

    notify("NON_COMPLIANT resource detected", {
        **base_fields(finding), "stage": "DETECTED",
        "detection_status": "NON_COMPLIANT", "remediation_status": "PENDING",
        "details": finding.get("annotation") or "AWS Config evaluated the resource as NON_COMPLIANT.",
    })

    record = {
        "event_id": event_id, "processed_at": utc_now(), "finding": finding,
        "document": target["document"], "dry_run": env("DRY_RUN", "false") == "true",
    }

    if record["dry_run"]:
        record["status"] = "DRY_RUN"
        put_record(marker, record)
        log("REMEDIATION_DRY_RUN", event_id=event_id, resource_id=finding["resource_id"])
        notify("Remediation NOT started (dry run)", {
            **base_fields(finding), "stage": "INITIATION SKIPPED",
            "detection_status": "NON_COMPLIANT", "remediation_status": "DRY_RUN",
            "details": f"DRY_RUN=true - would have started {target['document']}.",
        })
        return {"status": "DRY_RUN"}

    try:
        resp = client("ssm").start_automation_execution(
            DocumentName=target["document"],
            Parameters={
                target["parameter"]: [finding["resource_id"]],
                "ProjectTag": [env("PROJECT")],
                "AutomationAssumeRole": [target["role_arn"]],
            },
        )
    except ClientError as exc:
        error = f"{exc.response['Error']['Code']}: {exc.response['Error'].get('Message', '')}"
        log("REMEDIATION_START_FAILED", level="error", event_id=event_id,
            resource_id=finding["resource_id"], error=error)
        notify("Remediation FAILED to start", {
            **base_fields(finding), "stage": "FAILED",
            "detection_status": "NON_COMPLIANT", "remediation_status": "FAILED_TO_START",
            "details": error,
            "next_action": "Lambda will retry automatically; if it keeps failing the event goes to the DLQ.",
        })
        raise  # let Lambda retry, then route to the DLQ (and trip the error alarm)

    execution_id = resp["AutomationExecutionId"]
    record.update(status="STARTED", execution_id=execution_id)
    put_record(f"executions/{execution_id}.json", record)
    put_record(marker, record)
    log("REMEDIATION_STARTED", event_id=event_id, execution_id=execution_id,
        document=target["document"], resource_id=finding["resource_id"])
    notify("Remediation initiated", {
        **base_fields(finding), "stage": "REMEDIATION INITIATED",
        "detection_status": "NON_COMPLIANT", "remediation_status": "IN_PROGRESS",
        "execution_id": execution_id,
        "details": f"Started SSM Automation runbook {target['document']}.",
    })
    return {"status": "STARTED", "execution_id": execution_id}


def sweep(own_account, region):
    """Retry resources that are still NON_COMPLIANT (e.g. after a failed run)."""
    hour = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H")
    results = []
    for rule_name, target in remediation_targets().items():
        token = None
        while True:
            kwargs = {"ConfigRuleName": rule_name, "ComplianceTypes": ["NON_COMPLIANT"]}
            if token:
                kwargs["NextToken"] = token
            resp = client("config").get_compliance_details_by_config_rule(**kwargs)
            for res in resp.get("EvaluationResults", []):
                q = res["EvaluationResultIdentifier"]["EvaluationResultQualifier"]
                finding = {
                    "rule_name": rule_name, "resource_id": q["ResourceId"],
                    "resource_type": q["ResourceType"], "compliance": "NON_COMPLIANT",
                    "annotation": res.get("Annotation"), "account": own_account, "region": region,
                    "recorded_at": res.get("ResultRecordedTime"),
                }
                event_id = f"sweep-{rule_name}-{q['ResourceId']}-{hour}"
                results.append({"resource_id": q["ResourceId"], **process_finding(finding, event_id, own_account)})
            token = resp.get("NextToken")
            if not token:
                break
    log("SWEEP_COMPLETE", count=len(results), results=results)
    return {"status": "SWEEP_COMPLETE", "results": results}


def lambda_handler(event, context):
    arn_parts = getattr(context, "invoked_function_arn", "").split(":")
    own_account = arn_parts[4] if len(arn_parts) > 4 else None
    region = arn_parts[3] if len(arn_parts) > 3 else None
    log("INVOCATION", event_id=event.get("id"), detail_type=event.get("detail-type"),
        action=event.get("action"))

    if event.get("action") == "sweep":
        return sweep(own_account, region)

    try:
        finding = parse_config_event(event)
    except ValueError as exc:
        log("EVENT_IGNORED", level="warning", reason=str(exc), event_id=event.get("id"))
        return {"status": "IGNORED", "reason": str(exc)}

    return process_finding(finding, event.get("id") or f"manual-{utc_now()}", own_account)
