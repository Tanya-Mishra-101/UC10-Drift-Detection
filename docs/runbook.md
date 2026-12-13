# Runbook: what you do, step by step

Everything that can be automated is in `scripts/`. This page lists only what
**you** have to do: the sign-ins, a few clicks in the console, and running the
scripts. Budget about **3 hours** in total, most of it waiting for AWS Config.

| Part | What | Time |
|---|---|---|
| 0 | One-time account security setup (root MFA, admin login) | 20 min |
| 1 | Upload the project to CloudShell and deploy | 20 min |
| 2 | CloudFormation drift demo (includes 2 manual console edits) | 30 min |
| 3 | End-to-end remediation demos: SSH, failure + recovery, S3 | 60-75 min |
| 4 | Collect evidence and download it | 10 min |
| 5 | Put the project on GitHub | 15 min |
| 6 | Clean up | 15 min |

> **Screenshots:** whenever you see 📸, take a screenshot (Windows: `Win + Shift + S`)
> and save it to `evidence/screenshots/` using the file name given. The full list
> is in [`evidence/README.md`](../evidence/README.md).

---

## Part 0: One-time account setup (AWS Console, as root, for the last time)

### 0.1 Protect the root user
1. Sign in to <https://console.aws.amazon.com> as root.
2. Top-right account menu → **Security credentials**.
3. **Assign MFA device** → *Authenticator app* → scan the QR code with Google/Microsoft Authenticator → enter two codes.
4. On the same page, under **Access keys**: if any exist, **Delete** them.

### 0.2 Create your everyday admin login (IAM Identity Center)
1. Set the region selector (top right) to **Asia Pacific (Mumbai) ap-south-1**.
2. Search **IAM Identity Center** → **Enable** → **Enable with AWS Organizations**
   (free; click the verification e-mail if AWS sends one).
3. Dashboard → copy the **AWS access portal URL** (`https://d-xxxxxxxxxx.awsapps.com/start`). Bookmark it.
4. **Users → Add user**: username `tanya-admin`, your e-mail, first/last name → Next → Next → **Add user**.
5. Open the invitation e-mail → **Accept invitation** → set a password → register MFA.
6. **Permission sets → Create permission set → Predefined → AdministratorAccess** → Next →
   session duration **4 hours** → Next → **Create**.
7. **AWS accounts** → tick your account → **Assign users or groups** → Users → `tanya-admin` →
   Next → tick `AdministratorAccess` → Next → **Submit**.
8. **Sign out of root.** From now on always use the access portal URL.

✅ **Check:** open the portal URL, sign in as `tanya-admin`, and you see your account → `AdministratorAccess` → **Management console**.

---

## Part 1: Deploy (CloudShell)

### 1.1 Open CloudShell
1. Portal → your account → **AdministratorAccess → Management console**.
2. Region: **Asia Pacific (Mumbai)**.
3. Click the **CloudShell** icon (`>_`, top bar, next to the search box). Wait for the prompt.

> CloudShell is a free Linux terminal inside the console. It already has the AWS CLI
> and is signed in as *you*, with temporary credentials, so there are no keys to manage.
> Files in your home folder survive between sessions. An idle session times out after
> about 20-30 minutes; just reopen it and `cd UC10-Drift-Detection`.

### 1.2 Upload and unpack
1. CloudShell **Actions → Upload file** → choose `UC10-Drift-Detection.zip`.
2. Run:
```bash
unzip -q UC10-Drift-Detection.zip && cd UC10-Drift-Detection
bash scripts/setup_cloudshell.sh
source ~/.bashrc
```
Expected: the versions of `aws-cli/2.x`, Python 3, `cfn-lint`.

### 1.3 Set your e-mail address
Replace the address in this command with yours:
```bash
sed -i 's/CHANGE_ME@example.com/your.name@gmail.com/' parameters/dev.env
grep ADMIN_EMAIL parameters/dev.env
```

### 1.4 Preflight and validation
```bash
./scripts/preflight.sh | tee evidence/logs/preflight.txt
./scripts/validate.sh | tee evidence/logs/validate.txt
```
Expected: `0 failed` from preflight; validate ends with every template `[OK]`
and `31 passed` for the unit tests. 📸 `01-preflight.png`, `02-validate.png`

If preflight shows **FAIL** for "A different Config recorder already exists", stop
and send me the output (the account already has AWS Config set up).

### 1.5 Deploy everything, with auto-remediation OFF for now
```bash
./scripts/deploy.sh all --remediation disabled
```
This takes about **8-12 minutes**. Expected ending: a table of 8 stacks, all
`CREATE_COMPLETE`, and `Automatic remediation is DISABLED`.
📸 `03-deploy-complete.png`, plus the CloudFormation console Stacks list: 📸 `04-cfn-stacks.png`

### 1.6 Confirm the e-mail subscription (important)
AWS sends **"AWS Notification - Subscription Confirmation"** to your inbox
(check spam). Click **Confirm subscription**. Without this you get no alerts.
📸 `05-sns-confirmed.png` (the confirmation page)

Check:
```bash
aws sns list-subscriptions-by-topic --topic-arn "$(aws cloudformation describe-stacks --stack-name uc10-sns --query 'Stacks[0].Outputs[0].OutputValue' --output text)" --query 'Subscriptions[].SubscriptionArn' --output text
```
It should print an ARN, not `PendingConfirmation`.

### 1.7 Wait for AWS Config's first evaluation (about 5-10 minutes)
```bash
python3 scripts/check_compliance.py
```
Repeat until both target resources show **COMPLIANT**. If it stays empty after
10 minutes, run `python3 scripts/check_compliance.py --reevaluate`.
📸 Config console → **Rules**: both `uc10-*` rules Compliant → `06-config-rules-compliant.png`

---

## Part 2: CloudFormation drift demo

Remediation is still **OFF**, so your manual change stays in place while you inspect it.

### 2.1 Baseline: no drift
```bash
./scripts/detect_drift.sh target drift-baseline
```
Expected: `Stack drift status: IN_SYNC`. 📸 `07-drift-baseline.png`

### 2.2 Make the manual console changes (this is the "drift")
**Change A: security group (security-relevant drift)**
1. Console → **EC2 → Security Groups** → select `uc10-target-sg`.
2. **Inbound rules → Edit inbound rules → Add rule**: Type **SSH**, Source **Anywhere-IPv4** → **Save rules**.
3. 📸 `08-console-sg-ssh-added.png`

**Change B: bucket tag (harmless drift)**
1. Console → **S3** → bucket `uc10-target-…` → **Properties → Tags → Edit**.
2. Change `DriftDemo` from `baseline` to `edited-in-console` → **Save changes**.
3. 📸 `09-console-bucket-tag-edited.png`

### 2.3 Detect the drift and generate the report
```bash
./scripts/detect_drift.sh
```
Expected: `Stack drift status: DRIFTED (drifted resources: 2)`. The report is in
`reports/drift-report.md`; open it with `cat reports/drift-report.md`.
Also: CloudFormation console → stack **uc10-target → Stack actions → View drift results**
→ select `TargetSecurityGroup` → **View drift details**.
📸 `10-drift-results-console.png`, `11-drift-details-sg.png`

### 2.4 AWS Config sees the security problem too (but nothing fixes it yet)
Wait about 3-5 minutes, then:
```bash
python3 scripts/check_compliance.py
```
Expected: the security group is **NON_COMPLIANT**; the bucket is still COMPLIANT,
because a tag change is drift but **not** a policy violation.
📸 Config console → `uc10-restricted-ssh` → `12-config-sg-noncompliant.png`

### 2.5 Switch remediation ON and let the pipeline fix the existing finding
```bash
./scripts/deploy.sh eventbridge --remediation enabled
./scripts/sweep.sh
```
Expected: `"status": "STARTED"` for the security group. Within about a minute you get
e-mails: *NON_COMPLIANT resource detected* → *Remediation initiated* → *Remediation succeeded*,
and a few minutes later *Compliance restored*. 📸 the e-mails → `13-emails-sweep-remediation.png`

> Why the sweep? Config only emits an event when compliance **changes**. The SG
> became NON_COMPLIANT while remediation was off, so no new event will arrive.
> The sweep (which also runs every 6 hours automatically) catches exactly this case.

### 2.6 Drift after remediation
```bash
./scripts/detect_drift.sh target drift-after-remediation
```
Expected: the **security group is IN_SYNC again** (the runbook removed the SSH rule,
which matches the template), but the **bucket is still MODIFIED** (tag). This one
result shows the difference between the two mechanisms. 📸 `14-drift-after-remediation.png`

Put the tag back (console → bucket → Tags → `DriftDemo` = `baseline`), or leave it.

---

## Part 3: End-to-end remediation demos

Each command runs one complete scenario and **pauses at every screenshot point**.
Press Enter after taking each screenshot. Everything is saved to
`evidence/logs/<scenario>-<time>/`.

### 3.1 SSH: the main demo (about 15-25 minutes)
```bash
./scripts/run_demo.sh ssh
```
Flow: COMPLIANT → adds SSH 0.0.0.0/0 → waits for NON_COMPLIANT → waits for the SSM
run → shows the SG rules (SSH gone, HTTPS rule kept) → waits for COMPLIANT → saves logs.
This also writes `reports/compliance-before.md`, `compliance-during.md` and `compliance-after.md`.
📸 at each pause: `20-ssh-…` to `24-ssh-…` (see evidence/README.md)

### 3.2 Failure and recovery (about 15-25 minutes)
```bash
./scripts/run_demo.sh failure
```
Flow: adds TCP 0-65535 from 0.0.0.0/0 → NON_COMPLIANT → the runbook **refuses** to
remove a wide rule automatically and **fails** with `ManualReviewRequired` → you get
*Remediation FAILED - manual review required* → the script plays the engineer and
removes the rule → COMPLIANT → *Compliance restored*.
📸 `30-…` to `33-…`

### 3.3 Public S3 bucket (about 15-25 minutes)
```bash
./scripts/run_demo.sh s3
```
It asks you to type `yes`, because it **temporarily** relaxes account-level S3
Block Public Access. The bucket is empty, and the script restores full protection at the end.
📸 `40-…` to `43-…`

If any demo stops with an error or a timeout, run `./scripts/introduce_violation.sh ssh-cleanup`
(or `s3-restore` for the S3 demo), then send me the last 30 lines of output.

---

## Part 4: Final evidence and download

```bash
./scripts/capture_evidence.sh evidence/logs/final 300
cd ~ && zip -qr uc10-with-evidence.zip UC10-Drift-Detection -x '*/build/*' && cd UC10-Drift-Detection
```
CloudShell **Actions → Download file** → path `uc10-with-evidence.zip`.
On your PC, unzip it and move your screenshots into `evidence/screenshots/`.

Also take these console screenshots (📸 `50-…` to `56-…` in evidence/README.md):
Lambda monitoring tab, CloudWatch log group, EventBridge rules list, SSM Automation
executions list, IAM roles list, S3 buckets list, CloudWatch alarms.

---

## Part 5: GitHub (from your Windows PC, no command line needed)

1. Create a **private** repository on github.com named `UC10-Drift-Detection` (no README).
2. Install **GitHub Desktop** → sign in → **File → Add local repository** → choose the unzipped
   `UC10-Drift-Detection` folder → it offers to *create a repository* → yes.
3. Make several small commits (tick only the files for each one), for example:
   1. `.gitignore`, `.gitattributes`, `parameters/` → "Project skeleton and parameters"
   2. `cloudformation/` → "CloudFormation templates for all stacks"
   3. `lambda/` → "Remediation orchestrator and notifier Lambdas with unit tests"
   4. `scripts/` → "Deployment, drift, compliance, demo and cleanup scripts"
   5. `architecture/`, `docs/`, `README.md` → "Architecture and documentation"
   6. `reports/`, `evidence/`, `ssm/` → "Drift report, compliance evidence and exported runbooks"
4. **Publish repository** (keep it private if your course requires).

`evidence/raw/` and `build/` are git-ignored on purpose (raw AWS output contains unmasked account IDs).
Before publishing, check nothing sensitive is staged: GitHub Desktop shows every file in the commit.

---

## Part 6: Clean up (do not skip)

While deployed, the project costs roughly $1-3 a month (mostly the KMS key and
AWS Config). When you have your evidence, or right after the viva:
```bash
cd ~/UC10-Drift-Detection
./scripts/cleanup.sh
```
Type `yes`. Expected end: `Cleanup complete - no uc10 resources remain.`
📸 `60-cleanup-complete.png`

Need to demo live again later? `./scripts/deploy.sh all` rebuilds everything in about 10 minutes.
That repeatability is itself part of the CO2 marks.
