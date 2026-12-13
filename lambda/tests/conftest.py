"""Test setup: puts lambda/ on the path, sets the environment variables the
functions expect, and replaces every boto3 client with a MagicMock so the
tests never call AWS."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

LAMBDA_DIR = Path(__file__).resolve().parents[1]
EVENTS_DIR = Path(__file__).resolve().parent / "events"
sys.path.insert(0, str(LAMBDA_DIR))

os.environ.update({
    "AWS_DEFAULT_REGION": "ap-south-1",
    "PROJECT": "uc10",
    "DRY_RUN": "false",
    "SNS_TOPIC_ARN": "arn:aws:sns:ap-south-1:123456789012:uc10-compliance-alerts",
    "EVIDENCE_BUCKET": "uc10-evidence-123456789012-ap-south-1",
    "SSH_RULE_NAME": "uc10-restricted-ssh",
    "S3_RULE_NAME": "uc10-s3-bucket-public-read-prohibited",
    "SSH_DOCUMENT": "uc10-remediate-unrestricted-ssh",
    "S3_DOCUMENT": "uc10-remediate-public-s3",
    "SSH_AUTOMATION_ROLE_ARN": "arn:aws:iam::123456789012:role/uc10-ssm-ssh-remediation-role",
    "S3_AUTOMATION_ROLE_ARN": "arn:aws:iam::123456789012:role/uc10-ssm-s3-remediation-role",
})

import common  # noqa: E402


def load_event(name):
    return json.loads((EVENTS_DIR / name).read_text())


@pytest.fixture
def aws(monkeypatch):
    """Dictionary of mocked clients keyed by service name."""
    clients = {name: MagicMock(name=name) for name in ("sns", "s3", "ssm", "ec2", "config")}
    clients["sns"].publish.return_value = {"MessageId": "msg-1"}
    monkeypatch.setattr(common, "client", lambda service: clients[service])
    for mod in ("remediation_handler", "notification_handler"):
        if mod in sys.modules:
            monkeypatch.setattr(sys.modules[mod], "client", lambda service: clients[service])
    return clients


@pytest.fixture
def context():
    return SimpleNamespace(
        invoked_function_arn="arn:aws:lambda:ap-south-1:123456789012:function:uc10-remediation-orchestrator")


def tagged(project="uc10", auto="true"):
    return [{"Key": "Project", "Value": project}, {"Key": "AutoRemediate", "Value": auto}]
