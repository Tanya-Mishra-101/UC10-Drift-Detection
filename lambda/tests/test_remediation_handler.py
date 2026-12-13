"""Unit tests for the remediation orchestrator (no AWS calls - clients are mocked)."""
from botocore.exceptions import ClientError
import pytest

import remediation_handler as rh
from conftest import load_event, tagged


def not_found():
    return ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject")


def arrange_happy_path(aws, tags=None):
    aws["ec2"].describe_security_groups.return_value = {"SecurityGroups": [{"Tags": tags or tagged()}]}
    aws["s3"].get_bucket_tagging.return_value = {"TagSet": tags or tagged()}
    aws["s3"].head_object.side_effect = not_found()
    aws["ssm"].describe_automation_executions.return_value = {"AutomationExecutionMetadataList": []}
    aws["ssm"].start_automation_execution.return_value = {"AutomationExecutionId": "exec-123"}


def published_subjects(aws):
    return [c.kwargs["Subject"] for c in aws["sns"].publish.call_args_list]


# ---------------------------------------------------------------- parsing
def test_parse_extracts_required_fields():
    finding = rh.parse_config_event(load_event("config_noncompliant_ssh.json"))
    assert finding["rule_name"] == "uc10-restricted-ssh"
    assert finding["resource_id"] == "sg-0123456789abcdef0"
    assert finding["resource_type"] == "AWS::EC2::SecurityGroup"
    assert finding["compliance"] == "NON_COMPLIANT"


def test_unrelated_event_is_ignored(aws, context):
    result = rh.lambda_handler({"source": "aws.ec2", "detail-type": "Something"}, context)
    assert result["status"] == "IGNORED"
    aws["ssm"].start_automation_execution.assert_not_called()


# ---------------------------------------------------------- happy paths
def test_ssh_finding_starts_ssh_runbook(aws, context):
    arrange_happy_path(aws)
    result = rh.lambda_handler(load_event("config_noncompliant_ssh.json"), context)

    assert result == {"status": "STARTED", "execution_id": "exec-123"}
    kwargs = aws["ssm"].start_automation_execution.call_args.kwargs
    assert kwargs["DocumentName"] == "uc10-remediate-unrestricted-ssh"
    assert kwargs["Parameters"]["GroupId"] == ["sg-0123456789abcdef0"]
    assert kwargs["Parameters"]["AutomationAssumeRole"][0].endswith("uc10-ssm-ssh-remediation-role")
    assert published_subjects(aws) == ["[UC10] NON_COMPLIANT resource detected", "[UC10] Remediation initiated"]
    keys = [c.kwargs["Key"] for c in aws["s3"].put_object.call_args_list]
    assert "remediation-records/executions/exec-123.json" in keys


def test_s3_finding_starts_s3_runbook(aws, context):
    arrange_happy_path(aws)
    result = rh.lambda_handler(load_event("config_noncompliant_s3.json"), context)
    assert result["status"] == "STARTED"
    kwargs = aws["ssm"].start_automation_execution.call_args.kwargs
    assert kwargs["DocumentName"] == "uc10-remediate-public-s3"
    assert kwargs["Parameters"]["BucketName"] == ["uc10-target-123456789012-ap-south-1"]


def test_notification_contains_required_fields(aws, context):
    arrange_happy_path(aws)
    rh.lambda_handler(load_event("config_noncompliant_ssh.json"), context)
    message = aws["sns"].publish.call_args_list[-1].kwargs["Message"]
    for expected in ("Resource ID", "Resource type", "Violated rule", "Detection status",
                     "Remediation status", "SSM execution ID", "exec-123"):
        assert expected in message
    assert "123456789012" not in message  # account ID is masked


# -------------------------------------------------------- safety checks
def test_untagged_resource_is_never_remediated(aws, context):
    arrange_happy_path(aws, tags=[{"Key": "Project", "Value": "something-else"}])
    result = rh.lambda_handler(load_event("config_noncompliant_ssh.json"), context)
    assert result["status"] == "SKIPPED"
    aws["ssm"].start_automation_execution.assert_not_called()
    assert published_subjects(aws) == ["[UC10] NON_COMPLIANT - not auto-remediated"]


def test_bucket_outside_project_prefix_is_skipped(aws, context):
    arrange_happy_path(aws)
    event = load_event("config_noncompliant_s3.json")
    event["detail"]["resourceId"] = "someone-elses-bucket"
    result = rh.lambda_handler(event, context)
    assert result["status"] == "SKIPPED"
    aws["ssm"].start_automation_execution.assert_not_called()


def test_unknown_rule_is_skipped_silently(aws, context):
    arrange_happy_path(aws)
    event = load_event("config_noncompliant_ssh.json")
    event["detail"]["configRuleName"] = "some-other-rule"
    result = rh.lambda_handler(event, context)
    assert result["status"] == "SKIPPED"
    aws["sns"].publish.assert_not_called()


def test_mismatched_resource_type_is_skipped(aws, context):
    arrange_happy_path(aws)
    event = load_event("config_noncompliant_ssh.json")
    event["detail"]["resourceType"] = "AWS::S3::Bucket"
    assert rh.lambda_handler(event, context)["status"] == "SKIPPED"


def test_deleted_resource_is_skipped(aws, context):
    arrange_happy_path(aws)
    aws["ec2"].describe_security_groups.side_effect = ClientError(
        {"Error": {"Code": "InvalidGroup.NotFound", "Message": "gone"}}, "DescribeSecurityGroups")
    result = rh.lambda_handler(load_event("config_noncompliant_ssh.json"), context)
    assert result["status"] == "SKIPPED"
    assert "InvalidGroup.NotFound" in result["reason"]


# ---------------------------------------------------- duplicate handling
def test_same_event_twice_is_processed_once(aws, context):
    arrange_happy_path(aws)
    aws["s3"].head_object.side_effect = None  # marker already exists
    result = rh.lambda_handler(load_event("config_noncompliant_ssh.json"), context)
    assert result["status"] == "DUPLICATE"
    aws["ssm"].start_automation_execution.assert_not_called()


def test_run_already_in_progress_is_not_restarted(aws, context):
    arrange_happy_path(aws)
    aws["ssm"].describe_automation_executions.return_value = {
        "AutomationExecutionMetadataList": [{"AutomationExecutionId": "exec-running"}]}
    aws["ssm"].get_automation_execution.return_value = {
        "AutomationExecution": {"Parameters": {"GroupId": ["sg-0123456789abcdef0"]}}}
    result = rh.lambda_handler(load_event("config_noncompliant_ssh.json"), context)
    assert result["status"] == "DUPLICATE"
    assert result["execution_id"] == "exec-running"
    aws["ssm"].start_automation_execution.assert_not_called()


# ------------------------------------------------------ failure handling
def test_start_failure_notifies_and_raises_for_retry(aws, context):
    arrange_happy_path(aws)
    aws["ssm"].start_automation_execution.side_effect = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "denied"}}, "StartAutomationExecution")
    with pytest.raises(ClientError):
        rh.lambda_handler(load_event("config_noncompliant_ssh.json"), context)
    assert "[UC10] Remediation FAILED to start" in published_subjects(aws)


def test_dry_run_does_not_start(aws, context, monkeypatch):
    arrange_happy_path(aws)
    monkeypatch.setenv("DRY_RUN", "true")
    result = rh.lambda_handler(load_event("config_noncompliant_ssh.json"), context)
    assert result["status"] == "DRY_RUN"
    aws["ssm"].start_automation_execution.assert_not_called()


# ---------------------------------------------------------------- sweep
def test_sweep_retries_noncompliant_resources(aws, context):
    arrange_happy_path(aws)

    def compliance(ConfigRuleName, ComplianceTypes, **_):
        if ConfigRuleName == "uc10-restricted-ssh":
            return {"EvaluationResults": [{"EvaluationResultIdentifier": {"EvaluationResultQualifier": {
                "ConfigRuleName": ConfigRuleName, "ResourceType": "AWS::EC2::SecurityGroup",
                "ResourceId": "sg-0123456789abcdef0"}}}]}
        return {"EvaluationResults": []}

    aws["config"].get_compliance_details_by_config_rule.side_effect = compliance
    result = rh.lambda_handler({"action": "sweep"}, context)
    assert result["status"] == "SWEEP_COMPLETE"
    assert result["results"][0]["status"] == "STARTED"
