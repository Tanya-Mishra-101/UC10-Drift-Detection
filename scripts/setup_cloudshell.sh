#!/usr/bin/env bash
# One-time tool setup for AWS CloudShell (or any Linux shell with the AWS CLI v2).
# CloudShell already has the AWS CLI, Python 3, git, zip and jq. This adds the
# Python packages used by the tests and scripts, plus cfn-lint.
# Installs into ~/.local, which persists between CloudShell sessions.
set -euo pipefail

echo "==> Installing Python packages into ~/.local (boto3, pyyaml, pytest, cfn-lint)"
python3 -m pip install --user --quiet --upgrade boto3 pyyaml pytest cfn-lint

if ! grep -q 'HOME/.local/bin' ~/.bashrc 2>/dev/null; then
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
fi
export PATH="$HOME/.local/bin:$PATH"

chmod +x "$(dirname "$0")"/*.sh "$(dirname "$0")"/*.py

echo "==> Versions"
aws --version
python3 --version
cfn-lint --version
echo
echo "Done. Next: edit parameters/dev.env (ADMIN_EMAIL), then run ./scripts/preflight.sh"
