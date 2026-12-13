"""Shared helpers for the UC10 Lambda functions.

Security note: no credentials appear anywhere in this code. boto3 obtains
temporary credentials from the Lambda execution role through the default
credential provider chain (environment set up by the Lambda service).
"""
import datetime as _dt
import json
import logging
import os
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError

LOGGER = logging.getLogger()
LOGGER.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


# --------------------------------------------------------------------------
# Configuration and clients
# --------------------------------------------------------------------------
def env(name, default=None):
    """Read a required (or defaulted) environment variable."""
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"Missing required environment variable {name}")
    return value


@lru_cache(maxsize=None)
def client(service):
    """One cached boto3 client per service (re-used across warm invocations)."""
    return boto3.client(service)


def utc_now():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def mask_account(account_id):
    """Show only the last four digits of an account ID in notifications/logs."""
    if not account_id:
        return "unknown"
    return "********" + str(account_id)[-4:]


# --------------------------------------------------------------------------
# Structured logging - one JSON object per line, easy to search in
# CloudWatch Logs Insights, e.g.  filter event = "REMEDIATION_STARTED"
# --------------------------------------------------------------------------
def log(event, level="info", **fields):
    payload = {"event": event, **fields}
    getattr(LOGGER, level)(json.dumps(payload, default=str))


# --------------------------------------------------------------------------
# Notifications
# --------------------------------------------------------------------------
FIELD_ORDER = [
    ("stage", "Stage"),
    ("resource_id", "Resource ID"),
    ("resource_type", "Resource type"),
    ("rule_name", "Violated rule"),
    ("detection_status", "Detection status"),
    ("remediation_status", "Remediation status"),
    ("execution_id", "SSM execution ID"),
    ("details", "Details"),
    ("next_action", "Next action"),
    ("time", "Time (UTC)"),
    ("account_region", "Account / region"),
]


def format_message(fields):
    width = max(len(label) for _, label in FIELD_ORDER)
    lines = ["UC10 Drift Detection & Compliance Remediation", "=" * 46]
    for key, label in FIELD_ORDER:
        if fields.get(key):
            lines.append(f"{label.ljust(width)} : {fields[key]}")
    lines.append("")
    lines.append("This message was generated automatically by the UC10 pipeline.")
    return "\n".join(lines)


def notify(subject, fields):
    """Publish an alert. A notification failure is logged as an ERROR but does
    not stop remediation - fixing the security issue matters more than the
    e-mail about it. The failure is still visible in CloudWatch Logs."""
    fields = {"time": utc_now(), **fields}
    subject = f"[UC10] {subject}"[:100]
    try:
        resp = client("sns").publish(
            TopicArn=env("SNS_TOPIC_ARN"),
            Subject=subject,
            Message=format_message(fields),
        )
        log("NOTIFICATION_SENT", subject=subject, message_id=resp.get("MessageId"))
        return resp.get("MessageId")
    except ClientError as exc:
        log("NOTIFICATION_FAILED", level="error", subject=subject,
            error=exc.response["Error"]["Code"], message=str(exc))
        return None


# --------------------------------------------------------------------------
# Evidence records in S3
# --------------------------------------------------------------------------
RECORD_PREFIX = "remediation-records"


def put_record(key, body):
    full_key = f"{RECORD_PREFIX}/{key}"
    client("s3").put_object(
        Bucket=env("EVIDENCE_BUCKET"),
        Key=full_key,
        Body=json.dumps(body, indent=2, default=str).encode("utf-8"),
        ContentType="application/json",
        ServerSideEncryption="AES256",
    )
    log("RECORD_WRITTEN", key=full_key)
    return full_key


def record_exists(key):
    try:
        client("s3").head_object(Bucket=env("EVIDENCE_BUCKET"), Key=f"{RECORD_PREFIX}/{key}")
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return False
        raise
