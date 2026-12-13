"""Unit tests for the notifier (no AWS calls - clients are mocked)."""
import notification_handler as nh
from conftest import load_event


def execution(status, failure=None, outputs=None):
    return {"AutomationExecution": {
        "AutomationExecutionStatus": status,
        "Parameters": {"GroupId": ["sg-0123456789abcdef0"], "ProjectTag": ["uc10"]},
        "Outputs": outputs or {},
        "FailureMessage": failure,
        "StepExecutions": [],
    }}


def test_success_reports_verified_result(aws):
    aws["ssm"].get_automation_execution.return_value = execution("Success", outputs={
        "RemoveSshIngress.Summary": ["Removed 1 open SSH rule(s)"],
        "VerifyNoOpenSsh.Result": ["VERIFIED: no inbound rule exposes TCP 22"]})
    result = nh.lambda_handler(load_event("ssm_status_success.json"), None)

    assert result["execution_status"] == "Success"
    call = aws["sns"].publish.call_args.kwargs
    assert call["Subject"] == "[UC10] Remediation succeeded"
    assert "sg-0123456789abcdef0" in call["Message"]
    assert "VERIFIED" in call["Message"]
    assert "uc10-restricted-ssh" in call["Message"]


def test_manual_review_failure_is_flagged(aws):
    aws["ssm"].get_automation_execution.return_value = execution(
        "Failed", failure="Step fails ... ManualReviewRequired: port 22 is still reachable")
    nh.lambda_handler(load_event("ssm_status_failed.json"), None)
    call = aws["sns"].publish.call_args.kwargs
    assert call["Subject"] == "[UC10] Remediation FAILED - manual review required"
    assert "MANUAL ACTION REQUIRED" in call["Message"]


def test_failure_uses_step_message_when_no_top_level_message(aws):
    exec_ = execution("Failed")
    exec_["AutomationExecution"]["StepExecutions"] = [
        {"StepName": "RemoveSshIngress", "StepStatus": "Failed", "FailureMessage": "AccessDenied"}]
    aws["ssm"].get_automation_execution.return_value = exec_
    nh.lambda_handler(load_event("ssm_status_failed.json"), None)
    assert "RemoveSshIngress: AccessDenied" in aws["sns"].publish.call_args.kwargs["Message"]


def test_compliance_restored_message(aws):
    result = nh.lambda_handler(load_event("config_compliance_restored_ssh.json"), None)
    assert result["compliance"] == "COMPLIANT"
    call = aws["sns"].publish.call_args.kwargs
    assert call["Subject"] == "[UC10] Compliance restored"
    assert "NON_COMPLIANT -> COMPLIANT" in call["Message"]


def test_result_record_written(aws):
    aws["ssm"].get_automation_execution.return_value = execution("Success")
    nh.lambda_handler(load_event("ssm_status_success.json"), None)
    key = aws["s3"].put_object.call_args.kwargs["Key"]
    assert key == "remediation-records/results/a1b2c3d4-0000-1111-2222-333344445555.json"


def test_unknown_source_ignored(aws):
    assert nh.lambda_handler({"source": "aws.ec2"}, None)["status"] == "IGNORED"
    aws["sns"].publish.assert_not_called()
