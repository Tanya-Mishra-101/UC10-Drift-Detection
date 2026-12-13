"""UC10 notifier.

Triggered by:
  * EventBridge rule <project>-ssm-automation-status
      final status (Success / Failed / TimedOut / Cancelled) of a remediation runbook
  * EventBridge rule <project>-config-compliance-restored
      AWS Config moved a resource from NON_COMPLIANT back to COMPLIANT

Success from SSM means "the runbook's own verification step passed".
COMPLIANT from Config is the independent confirmation that closes the loop.
"""
from botocore.exceptions import ClientError

from common import client, env, log, mask_account, notify, put_record, utc_now

RESOURCE_PARAMETERS = {"GroupId": "AWS::EC2::SecurityGroup", "BucketName": "AWS::S3::Bucket"}


def rule_for_document(document):
    project = env("PROJECT")
    if "ssh" in document:
        return f"{project}-restricted-ssh"
    if "s3" in document:
        return f"{project}-s3-bucket-public-read-prohibited"
    return "unknown"


def first_failure(execution):
    """The most useful failure text: top-level message, else first failed step's."""
    if execution.get("FailureMessage"):
        return execution["FailureMessage"]
    for step in execution.get("StepExecutions", []):
        if step.get("StepStatus") in ("Failed", "TimedOut", "Cancelled") and step.get("FailureMessage"):
            return f"{step.get('StepName')}: {step['FailureMessage']}"
    return "No failure message returned by Systems Manager."


def handle_automation_status(event):
    detail = event.get("detail", {})
    execution_id = detail.get("ExecutionId")
    status = detail.get("Status")
    document = detail.get("Definition", "")
    log("AUTOMATION_STATUS_RECEIVED", execution_id=execution_id, status=status, document=document)

    try:
        execution = client("ssm").get_automation_execution(
            AutomationExecutionId=execution_id)["AutomationExecution"]
    except ClientError as exc:
        log("EXECUTION_LOOKUP_FAILED", level="error", execution_id=execution_id,
            error=exc.response["Error"]["Code"])
        execution = {}

    params = execution.get("Parameters", {})
    resource_id, resource_type = "unknown", "unknown"
    for name, rtype in RESOURCE_PARAMETERS.items():
        if params.get(name):
            resource_id, resource_type = params[name][0], rtype

    outputs = execution.get("Outputs", {})
    flat_outputs = {k: (v[0] if isinstance(v, list) and len(v) == 1 else v) for k, v in outputs.items()}

    fields = {
        "resource_id": resource_id,
        "resource_type": resource_type,
        "rule_name": rule_for_document(document),
        "execution_id": execution_id,
        "account_region": f"{mask_account(event.get('account'))} / {event.get('region')}",
    }

    if status == "Success":
        verify = next((v for k, v in flat_outputs.items() if k.startswith("Verify")), "")
        summary = next((v for k, v in flat_outputs.items() if k.endswith(".Summary")), "")
        fields.update(
            stage="REMEDIATION SUCCEEDED",
            detection_status="NON_COMPLIANT -> awaiting AWS Config re-evaluation",
            remediation_status="SUCCEEDED (runbook verification passed)",
            details=" ".join(x for x in (summary, verify) if x) or "Runbook completed successfully.",
            next_action="A final 'Compliance restored' message follows when AWS Config reports COMPLIANT.",
        )
        subject = "Remediation succeeded"
    else:
        failure = first_failure(execution)
        manual = "ManualReviewRequired" in failure or "Refusing" in failure
        fields.update(
            stage="REMEDIATION FAILED",
            detection_status="NON_COMPLIANT (unchanged)",
            remediation_status=f"FAILED ({status})",
            details=failure,
            next_action=("MANUAL ACTION REQUIRED - automatic remediation deliberately stopped. "
                         "Fix the resource by hand; Config will report COMPLIANT afterwards."
                         if manual else
                         "The retry sweep will try again; check the SSM execution and CloudWatch logs."),
        )
        subject = "Remediation FAILED - manual review required" if manual else f"Remediation FAILED ({status})"

    put_record(f"results/{execution_id}.json", {
        "received_at": utc_now(), "status": status, "document": document,
        "fields": fields, "outputs": flat_outputs,
    })
    notify(subject, fields)
    log("AUTOMATION_RESULT_REPORTED", execution_id=execution_id, status=status, resource_id=resource_id)
    return {"status": "REPORTED", "execution_status": status, "execution_id": execution_id}


def handle_compliance_restored(event):
    detail = event.get("detail", {})
    new = detail.get("newEvaluationResult", {})
    old = detail.get("oldEvaluationResult", {})
    fields = {
        "stage": "COMPLIANCE RESTORED",
        "resource_id": detail.get("resourceId"),
        "resource_type": detail.get("resourceType"),
        "rule_name": detail.get("configRuleName"),
        "detection_status": f"{old.get('complianceType')} -> {new.get('complianceType')} (verified by AWS Config)",
        "remediation_status": "VERIFIED",
        "details": f"AWS Config recorded COMPLIANT at {new.get('resultRecordedTime')}.",
        "account_region": f"{mask_account(detail.get('awsAccountId'))} / {detail.get('awsRegion')}",
    }
    log("COMPLIANCE_RESTORED", resource_id=fields["resource_id"], rule=fields["rule_name"])
    put_record(f"restored/{fields['resource_id']}-{utc_now()}.json", {"event_id": event.get("id"), "fields": fields})
    notify("Compliance restored", fields)
    return {"status": "REPORTED", "compliance": new.get("complianceType")}


def lambda_handler(event, context):
    source = event.get("source")
    log("INVOCATION", event_id=event.get("id"), source=source, detail_type=event.get("detail-type"))
    if source == "aws.ssm":
        return handle_automation_status(event)
    if source == "aws.config":
        return handle_compliance_restored(event)
    log("EVENT_IGNORED", level="warning", source=source)
    return {"status": "IGNORED"}
