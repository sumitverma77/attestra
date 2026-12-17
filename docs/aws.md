# AWS and the pipeline

Terraform describes the AWS setup (`infra/`), and GitHub Actions runs it. Nobody changes the server by hand.

**If your AWS login cannot create IAM roles** (as on the hackathon account), follow [aws-manual.md](aws-manual.md) instead.

| Event | What happens |
|---|---|
| Pull request | Tests, checks and the Terraform plan as a comment |
| Merge to `main` | The same tests, then Terraform applies changes, the container is built, stored and released |
| Merge that only changes docs or tests | Tests only |

Terraform works out what differs and changes only that. A release starts with a backup. If the new version is not healthy, the server goes back to the previous one and the pipeline fails. The pipeline refuses to delete or replace the server, its data disk or its files.

GitHub signs in to AWS with short-lived access (OIDC), so no AWS keys are stored. Pull requests get read-only access without backups and secrets; only `main` can change things.

## Set it up once

Use a separate AWS account for this if you can: whoever can push to `main` can change what runs there.

1. Sign in to the AWS console, choose the region at the top right, such as Asia Pacific (Mumbai), and open **CloudShell** (`>_`).
2. Choose **Actions > Upload file**, pick `infra/bootstrap.sh`, and run `bash bootstrap.sh`.
3. It prints two values. In GitHub, open **Settings > Secrets and variables > Actions > Variables** and add them: `AWS_ACCOUNT_ID` and `AWS_REGION`.
4. Optional variables: `ATTESTRA_ALERT_EMAIL` for alarms and the cost alert, `ATTESTRA_DOMAIN` for your own domain.
5. In GitHub, open **Actions > Pipeline > Run workflow**.

Until `AWS_ACCOUNT_ID` is set, the pipeline only runs the tests. The first release takes about 20 to 30 minutes. **AWS charges from then on.**

The run's summary shows the address. Get the setup code in AWS under **Systems Manager > Parameter Store > /attestra/setup-code**, open the address and create the administrator at once.

## What Terraform makes

One `t3.medium` Ubuntu server, an encrypted 50 GB data disk, a fixed address, a firewall with only ports 80 and 443 open, a container registry, a private bucket and, with an email address, alarms and a monthly cost alert at 80% of 60 USD. The alert does not stop charges.

Backups are made daily and before each release, copied to the bucket every hour and kept there for 35 days. To reach the server, use **EC2 > Connect > Session Manager**. To restore a backup, see [deploy.md](deploy.md); the app is in `/data/attestra`.

## Your own domain

Without one, the address ends in `sslip.io`, a public service that turns an IP into a name. That is for demos. For regular use, point the domain's DNS `A` record to the server IP in the run's summary, set `ATTESTRA_DOMAIN`, and run the pipeline.

## Undo a release

Revert the pull request and merge the revert. The old code goes out as a new release.

## Remove everything

**Actions > Remove from AWS > Run workflow**. A last snapshot of the data disk and the bucket with the backups are kept and cost a little; delete them in AWS when you no longer need them.

## Good to know

- GitHub does not enforce "pull requests only" on private repositories of free accounts. On a paid plan, protect `main` and require the pipeline's checks.
- Ubuntu installs security updates by itself. New base images do not replace the server.

## What is tested

Each run checks the Terraform files against a stand-in for AWS, and tests the server scripts on a fresh Ubuntu machine: first start, release, a broken release that goes back, backup copy and restart. **The AWS side, including sign-in, the registry and removal, has not been run on a real account yet.**
