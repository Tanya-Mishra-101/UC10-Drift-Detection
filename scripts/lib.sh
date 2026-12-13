#!/usr/bin/env bash
# Shared helpers, sourced by the other scripts. Not meant to be run directly.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ENV_FILE:-$ROOT_DIR/parameters/dev.env}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: parameters file not found: $ENV_FILE" >&2
  exit 1
fi
# shellcheck source=/dev/null
source "$ENV_FILE"

export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION"
export AWS_PAGER=""   # never open a pager for CLI output

# ---------------------------------------------------------------- output
c_blue=$'\e[34m'; c_green=$'\e[32m'; c_yellow=$'\e[33m'; c_red=$'\e[31m'; c_off=$'\e[0m'
info()  { echo "${c_blue}==>${c_off} $*"; }
ok()    { echo "${c_green}[OK]${c_off} $*"; }
warn()  { echo "${c_yellow}[WARN]${c_off} $*" >&2; }
die()   { echo "${c_red}[ERROR]${c_off} $*" >&2; exit 1; }
ts()    { date -u +%Y%m%dT%H%M%SZ; }

# Replace 12-digit AWS account IDs with ********1234 in anything we save.
mask() { sed -E 's/([^0-9]|^)[0-9]{8}([0-9]{4})([^0-9]|$)/\1********\2\3/g'; }

# ---------------------------------------------------------------- identity
require_identity() {
  local id arn
  id=$(aws sts get-caller-identity --output json 2>/dev/null) \
    || die "Not signed in to AWS. In CloudShell, sign in to the console as tanya-admin first."
  arn=$(jq -r .Arn <<<"$id")
  ACCOUNT_ID=$(jq -r .Account <<<"$id")
  export ACCOUNT_ID
  if [[ "$arn" == *":root" ]]; then
    die "You are using the ROOT user. Sign out and sign in through the IAM Identity Center portal as tanya-admin."
  fi
}

# ---------------------------------------------------------------- stacks
stack_name() { echo "${PROJECT}-$1"; }

stack_output() {   # stack_output <short-stack-name> <OutputKey>
  aws cloudformation describe-stacks --stack-name "$(stack_name "$1")" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue | [0]" --output text
}

stack_exists() {
  aws cloudformation describe-stacks --stack-name "$(stack_name "$1")" >/dev/null 2>&1
}

target_sg()     { stack_output target TargetSecurityGroupId; }
target_bucket() { stack_output target TargetBucketName; }

# Refuse to touch anything that is not a tagged project test resource.
assert_sg_is_test_resource() {
  local sg=$1 tags
  tags=$(aws ec2 describe-security-groups --group-ids "$sg" --query 'SecurityGroups[0].Tags' --output json)
  [[ $(jq -r '.[] | select(.Key=="Project") | .Value' <<<"$tags") == "$PROJECT" ]] \
    && [[ $(jq -r '.[] | select(.Key=="AutoRemediate") | .Value' <<<"$tags") == "true" ]] \
    || die "Safety check failed: $sg is not tagged Project=$PROJECT and AutoRemediate=true"
}

assert_bucket_is_test_resource() {
  local b=$1 tags
  [[ "$b" == "${PROJECT}-target-"* ]] || die "Safety check failed: $b is not a ${PROJECT}-target-* bucket"
  tags=$(aws s3api get-bucket-tagging --bucket "$b" --query TagSet --output json)
  [[ $(jq -r '.[] | select(.Key=="AutoRemediate") | .Value' <<<"$tags") == "true" ]] \
    || die "Safety check failed: $b is not tagged AutoRemediate=true"
}

confirm() {   # confirm "question"  (skipped when ASSUME_YES=1)
  [[ "${ASSUME_YES:-0}" == "1" ]] && return 0
  read -r -p "$1 Type 'yes' to continue: " reply
  [[ "$reply" == "yes" ]] || die "Cancelled."
}
