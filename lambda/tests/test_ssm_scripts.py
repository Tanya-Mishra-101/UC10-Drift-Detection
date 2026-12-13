"""Tests for the Python embedded in the SSM Automation runbooks
(cloudformation/ssm.yaml). Each script is extracted from the template and run
against a mocked boto3, so we test exactly the code that gets deployed."""
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

TEMPLATE = Path(__file__).resolve().parents[2] / "cloudformation" / "ssm.yaml"


class CfnLoader(yaml.SafeLoader):
    """Safe YAML loader that tolerates CloudFormation short-form tags (!Sub, !Ref ...)."""


CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def step_script(document_logical_id, step_name):
    template = yaml.load(TEMPLATE.read_text(), Loader=CfnLoader)
    steps = template["Resources"][document_logical_id]["Properties"]["Content"]["mainSteps"]
    script = next(s for s in steps if s["name"] == step_name)["inputs"]["Script"]
    namespace = {}
    exec(compile(script, f"{document_logical_id}.{step_name}", "exec"), namespace)  # noqa: S102
    return namespace


def rule(rule_id, proto="tcp", lo=22, hi=22, cidr="0.0.0.0/0", egress=False, v6=False):
    r = {"SecurityGroupRuleId": rule_id, "IpProtocol": proto, "FromPort": lo, "ToPort": hi, "IsEgress": egress}
    r["CidrIpv6" if v6 else "CidrIpv4"] = cidr
    return r


def fake_ec2(rules, tags=None):
    ec2 = MagicMock()
    ec2.describe_security_groups.return_value = {"SecurityGroups": [{
        "Tags": tags if tags is not None else [{"Key": "Project", "Value": "uc10"},
                                               {"Key": "AutoRemediate", "Value": "true"}]}]}
    ec2.get_paginator.return_value.paginate.return_value = [{"SecurityGroupRules": rules}]
    return ec2


def run(ns, ec2, payload):
    with patch.object(ns["boto3"], "client", return_value=ec2):
        return ns["handler"](payload, None)


# ------------------------------------------------------------ SSH runbook
def test_removes_only_open_ssh_and_keeps_other_rules():
    ns = step_script("RemediateUnrestrictedSshDocument", "RemoveSshIngress")
    ec2 = fake_ec2([
        rule("sgr-ssh4"),                                    # offending IPv4
        rule("sgr-ssh6", cidr="::/0", v6=True),              # offending IPv6
        rule("sgr-https", lo=443, hi=443, cidr="10.42.0.0/24"),  # unrelated - keep
        rule("sgr-ssh-internal", cidr="10.0.0.0/8"),         # SSH but restricted - keep
        rule("sgr-egress", egress=True),                     # egress - keep
    ])
    out = run(ns, ec2, {"GroupId": "sg-0123456789abcdef0", "ProjectTag": "uc10"})
    ec2.revoke_security_group_ingress.assert_called_once_with(
        GroupId="sg-0123456789abcdef0", SecurityGroupRuleIds=["sgr-ssh4", "sgr-ssh6"])
    assert out["removed_rule_ids"] == ["sgr-ssh4", "sgr-ssh6"]


def test_refuses_untagged_group():
    ns = step_script("RemediateUnrestrictedSshDocument", "RemoveSshIngress")
    ec2 = fake_ec2([rule("sgr-ssh4")], tags=[{"Key": "Project", "Value": "uc10"}])
    with pytest.raises(Exception, match="Refusing"):
        run(ns, ec2, {"GroupId": "sg-0123456789abcdef0", "ProjectTag": "uc10"})
    ec2.revoke_security_group_ingress.assert_not_called()


def test_wide_port_range_is_not_removed():
    ns = step_script("RemediateUnrestrictedSshDocument", "RemoveSshIngress")
    ec2 = fake_ec2([rule("sgr-wide", lo=0, hi=65535)])
    out = run(ns, ec2, {"GroupId": "sg-0123456789abcdef0", "ProjectTag": "uc10"})
    ec2.revoke_security_group_ingress.assert_not_called()
    assert out["removed_rule_ids"] == []


def test_verify_passes_when_clean():
    ns = step_script("RemediateUnrestrictedSshDocument", "VerifyNoOpenSsh")
    out = run(ns, fake_ec2([rule("sgr-https", lo=443, hi=443, cidr="10.42.0.0/24")]),
              {"GroupId": "sg-0123456789abcdef0"})
    assert out["result"].startswith("VERIFIED")


@pytest.mark.parametrize("bad_rule", [
    rule("sgr-wide", lo=0, hi=65535),
    rule("sgr-all", proto="-1", lo=-1, hi=-1),
    rule("sgr-ssh", cidr="::/0", v6=True),
])
def test_verify_fails_with_manual_review_when_ssh_still_exposed(bad_rule):
    ns = step_script("RemediateUnrestrictedSshDocument", "VerifyNoOpenSsh")
    with pytest.raises(Exception, match="ManualReviewRequired"):
        run(ns, fake_ec2([bad_rule]), {"GroupId": "sg-0123456789abcdef0"})


# ------------------------------------------------------------- S3 runbook
def fake_s3(tags, pab=None):
    s3 = MagicMock()
    s3.get_bucket_tagging.return_value = {"TagSet": tags}
    s3.get_public_access_block.return_value = {"PublicAccessBlockConfiguration": pab or {}}
    return s3


GOOD_TAGS = [{"Key": "Project", "Value": "uc10"}, {"Key": "AutoRemediate", "Value": "true"}]


def test_s3_applies_all_four_settings():
    ns = step_script("RemediatePublicS3Document", "ApplyBlockPublicAccess")
    s3 = fake_s3(GOOD_TAGS)
    run(ns, s3, {"BucketName": "uc10-target-123456789012-ap-south-1", "ProjectTag": "uc10"})
    cfg = s3.put_public_access_block.call_args.kwargs["PublicAccessBlockConfiguration"]
    assert cfg == {"BlockPublicAcls": True, "IgnorePublicAcls": True,
                   "BlockPublicPolicy": True, "RestrictPublicBuckets": True}


def test_s3_refuses_non_project_bucket():
    ns = step_script("RemediatePublicS3Document", "ApplyBlockPublicAccess")
    s3 = fake_s3(GOOD_TAGS)
    with pytest.raises(Exception, match="Refusing"):
        run(ns, s3, {"BucketName": "production-data", "ProjectTag": "uc10"})
    s3.put_public_access_block.assert_not_called()


def test_s3_verify_detects_partial_settings():
    ns = step_script("RemediatePublicS3Document", "VerifyBlockPublicAccess")
    s3 = fake_s3(GOOD_TAGS, pab={"BlockPublicAcls": True, "IgnorePublicAcls": True,
                                 "BlockPublicPolicy": False, "RestrictPublicBuckets": True})
    with pytest.raises(Exception, match="BlockPublicPolicy"):
        run(ns, s3, {"BucketName": "uc10-target-123456789012-ap-south-1"})
