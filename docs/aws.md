# Put Attestra on AWS with one command

You need an AWS account and the file `attestra.zip`. Nothing is installed on your computer, and you create no keys.

1. Sign in at https://console.aws.amazon.com and choose the region at the top right, such as **Asia Pacific (Mumbai)**.
2. Open **CloudShell** (the `>_` icon in the top bar).
3. Choose **Actions > Upload file** and pick `attestra.zip`.
4. Paste this, with your own email address:

```
unzip -qo attestra.zip && bash attestra/deploy/aws.sh --email you@example.com
```

It takes 10 to 20 minutes and prints the address and the **setup code**. Open the address at once, enter the code and create the administrator. If the window closes, run the same command again.

To make the zip yourself: `git archive --format=zip --prefix=attestra/ -o attestra.zip HEAD`.

## What it makes

One `t3.medium` server with Ubuntu, a separate encrypted 50 GB data disk, a fixed address, a firewall, a private S3 bucket, server alarms and a monthly cost alert at 80% of 60 USD. **AWS charges for these from the moment they exist.** The alert only sends an email; it does not stop the charges.

- Only ports 80 and 443 are open. To reach the server, use **EC2 > Connect > Session Manager**.
- New backups are copied to the bucket every hour and kept there for 35 days.
- The database, its password and the recent backups are on the data disk.

## Your own domain

The free address ends in `sslip.io`, a public service that turns an IP into a name. Use it for demos. For regular use, point the DNS `A` record of your domain to the server's IP, then run:

```
bash attestra/deploy/aws.sh --domain attestra.example.com
```

## Update

Upload the new zip and run the command from step 4 again. It makes a backup first.

## Remove it

Delete the stack called `attestra` under **CloudFormation**. This stops the server for good. A snapshot of the data disk and the bucket are kept and still cost a little; delete them under **EC2 > Snapshots** and **S3** when you no longer need the data.

## If it fails

The command prints the reason and the last lines of the log, and AWS removes the server again. The full log is in the bucket, under `logs/`.

## What is tested

CI checks the template, and runs the real server installation, an update, a backup copy and a restart on a fresh Ubuntu machine. AWS itself is replaced by a stand-in there, so the AWS part has not been run on a real account.
