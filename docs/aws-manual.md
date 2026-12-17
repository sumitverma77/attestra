# Put Attestra on AWS by hand (hackathon account)

Use this when the AWS login cannot create IAM roles, so the [pipeline](aws.md) cannot run. This is the case for the hackathon's **TeamDeveloper** role: the organisers allow creating an EC2 server by hand, but not IAM roles or GitHub sign-in.

You end up with one server that runs the app all day, at an `https://…sslip.io` address. It keeps running after your AWS sign-in or keys expire. Expired keys only stop *you* from changing things in AWS; they do not stop the server.

Time: about 30 minutes. Cost: about 1 USD a day for a `t3.medium` server.

**Who can do this:** anyone on the team with the AWS portal login and admin access to the GitHub repository (for the deploy key in step 7). Nothing here needs a laptop terminal: everything is in the browser.

**Never** paste AWS keys, the OpenAI key, the setup code or passwords into chat, email, GitHub or the code.

---

## Part A: Create the server

1. Open the AWS access portal and sign in. Under the team account, click **TeamDeveloper**. The AWS console opens.
2. At the top right, set the region to **Asia Pacific (Mumbai)** (`ap-south-1`).
3. In the search bar at the top, type **EC2** and open it. Click **Launch instance**.
4. Fill in the form:

   | Field | Value |
   |---|---|
   | Name | `attestra` |
   | Application and OS Images | **Ubuntu**, then **Ubuntu Server 24.04 LTS** (64-bit x86) |
   | Instance type | **t3.medium** |
   | Key pair | **Proceed without a key pair** (we connect from the browser) |
   | Network settings | Tick **Allow SSH traffic from Anywhere**, **Allow HTTPS traffic from the internet**, **Allow HTTP traffic from the internet** |
   | Configure storage | Change `8` to **30** GiB (gp3) |

5. Open **Advanced details**, scroll to the bottom, and paste this into **User data**. It installs Docker and Git when the server first starts:

   ```
   #!/bin/bash
   apt-get update
   apt-get install -y docker.io docker-compose-v2 git
   usermod -aG docker ubuntu
   ```

6. Click **Launch instance**, then **View all instances**. Wait until **Instance state** is *Running* and **Status check** shows *2/2 checks passed* (about 3 to 5 minutes).
7. Click the instance and copy its **Public IPv4 address**, for example `13.233.10.20`. Write down the same address with dashes too: `13-233-10-20`. You need it below.

## Part B: Let the server read the private repository

The repository is private, so the server gets its own read-only key (a "deploy key"). It can read this one repository and nothing else.

1. Select the instance, click **Connect**, open the **EC2 Instance Connect** tab, keep user name `ubuntu`, and click **Connect**. A black terminal opens in the browser.
2. Wait a minute if Docker is still installing, then check it is ready. This must print a version, not "command not found":

   ```
   docker --version
   ```

3. Make the key and show its public half:

   ```
   ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 && cat ~/.ssh/id_ed25519.pub
   ```

   Copy the whole line it prints. It starts with `ssh-ed25519`. This part is safe to share; the private half stays on the server.

4. In GitHub, open the repository, then **Settings > Deploy keys > Add deploy key**. Title: `aws server`. Paste the line into **Key**. **Leave "Allow write access" unticked.** Click **Add key**.

## Part C: Install and start the app

Back in the browser terminal, run these one at a time.

1. Get the code. If it asks *Are you sure you want to continue connecting*, type `yes` and press Enter:

   ```
   git clone git@github.com:sumitverma77/attestra.git
   ```

2. Write the settings file. Use **your** address with dashes from Part A, step 7:

   ```
   cd ~/attestra && sh deploy/init.sh 13-233-10-20.sslip.io
   ```

   It prints a **setup code**. Copy it somewhere private now: you need it once, in Part D.

3. Build and start everything. The first time takes 5 to 10 minutes:

   ```
   sudo docker compose up -d --build --wait
   ```

   When it finishes, this should list four services (`proxy`, `app`, `db`, `backup`), all running:

   ```
   sudo docker compose ps
   ```

## Part D: Open the app and create the administrator

1. In your browser open `https://13-233-10-20.sslip.io` (your address with dashes). The first visit can take a minute while the HTTPS certificate is issued.
2. Enter the **setup code** and create the administrator with a strong password.
3. For the demo, tick **test accounts**: it creates maker, checker, compliance and viewer users with the administrator's password. Keep that password private.
4. Sign in, click **Create sample appraisal**, and check the pages work. The [user guide](guide.md) shows each page.

## Part E: Turn on AI (optional)

The app works without AI. To let it suggest facts and draft note text with OpenAI:

1. In the browser terminal:

   ```
   nano ~/attestra/.env
   ```

2. Paste the OpenAI key after `OPENAI_API_KEY=` and type `openai` after `ATTESTRA_AI_PROVIDER=`. **Do not change any other line**: the database only opens with the password in this file.
3. Save with **Ctrl+O**, then **Enter**, and exit with **Ctrl+X**.
4. Restart so the app reads it:

   ```
   cd ~/attestra && sudo docker compose up -d
   ```

## Everyday tasks

Connect first: EC2 > instance > **Connect** > **EC2 Instance Connect** > **Connect**. Then:

| Task | Command |
|---|---|
| Release the latest code from `main` | `cd ~/attestra && sudo docker compose exec backup sh /backup.sh && git pull && sudo docker compose up -d --build --wait` |
| Is it running? | `cd ~/attestra && sudo docker compose ps` |
| Show the last errors | `cd ~/attestra && sudo docker compose logs --tail 100 app` |
| Back up now | `cd ~/attestra && sudo docker compose exec backup sh /backup.sh` |

Backups are made daily into `~/attestra/backups/`, on the same server. To restore one, see [deploy.md](deploy.md).

## Rules that keep it working

- **Do not "Stop" the instance.** Without a fixed address, a stopped server gets a new IP and the `sslip.io` address no longer matches. "Reboot" is fine.
- **Do not delete or edit other lines in `~/attestra/.env`.** Keep a private copy of it.
- **Never run `docker compose down -v`.** The `-v` deletes the database.
- Use the sample company and public documents only. The bank's policy rules and figures stay off this server unless the bank's IT team approves it.

## If something goes wrong

| What you see | What to do |
|---|---|
| `docker: command not found` | The user data script has not finished. Wait two minutes and try again. If it still fails, run the four lines of Part A step 5 yourself with `sudo` in front of each. |
| `permission denied` with docker | Put `sudo` in front of the command. |
| `Permission denied (publickey)` on `git clone` | The deploy key is missing or wrong. Repeat Part B steps 3 and 4. |
| `.env already exists` | Settings were already written. Do not delete the file; carry on with Part C step 3. |
| The site does not open | Check the instance's security group allows ports 80 and 443 from anywhere, and that you used the dashed address. Run `sudo docker compose logs --tail 50 proxy`. |
| Lost the setup code | `grep SETUP_CODE ~/attestra/.env` (only needed before the administrator exists). |
| EC2 Instance Connect fails | Check the security group allows SSH (port 22). Wait for *2/2 checks passed*. |

## When the hackathon ends

EC2 > select the instance > **Instance state > Terminate**. This deletes the server and everything on it, so copy any backups you want to keep first.
