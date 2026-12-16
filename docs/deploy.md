# Put Attestra on a server

Four containers: an HTTPS proxy (Caddy), the app, PostgreSQL and a daily backup. Everything users enter, uploaded files included, is in the database.

For AWS, use the [pipeline](aws.md): it sets up the server and releases each merge to `main`.

**Before you start:** use sample data and public documents only, unless the bank's IT team runs the server. See "Before real use" in the [README](../README.md), including the PyMuPDF licence.

## What you need

- A Linux server with Docker and its Compose plugin, at least 2 GB of memory, and ports 80 and 443 open.
- A domain name whose DNS `A` record points to the server.

## Install

```
git clone https://github.com/sumitverma77/attestra.git
cd attestra
sh deploy/init.sh attestra.example.com
docker compose up -d --build --wait
```

While the repository is private, the server needs access to clone it: add a read-only deploy key under the repository's **Settings > Deploy keys**.

`init.sh` writes `.env` with new secrets and prints the **setup code**. Open the address, enter the code and create the administrator. Nobody can do this without the code. Keep `.env` private and keep a copy somewhere safe.

The test accounts option gives every role the administrator's password. Use it for a demo only, and choose a strong password. For real use, add each person under **People**.

To try it on one computer first, use `sh deploy/init.sh localhost` and open https://localhost. The browser warns about the certificate, because it is a local one.

## Look after it

| Task | Command |
|---|---|
| See whether it runs | `docker compose ps` |
| Read the logs | `docker compose logs --tail 100 app` |
| Update | `docker compose exec backup sh /backup.sh`, then `git pull`, then `docker compose up -d --build --wait` |
| Back up now | `docker compose exec backup sh /backup.sh` |
| Stop, keeping the data | `docker compose down` |

Do not add `-v` to `docker compose down`: it deletes the database.

### Backups

One backup a day goes to `backups/`, and the last 14 days are kept. They hold everything, so protect them like the database. They are on the same server: **copy them to another place regularly**, or losing the server loses both.

To restore one, which replaces everything in the app now:

```
docker compose stop app
docker compose exec db dropdb -U attestra --force attestra
docker compose exec db createdb -U attestra attestra
docker compose exec backup pg_restore -d attestra /backups/attestra-YYYYMMDD-HHMMSS.dump
docker compose up -d --wait
```

## AI suggestions

Optional. Put your key after `ANTHROPIC_API_KEY=` in `.env` on the server, then run `docker compose up -d`. To use OpenAI instead, fill in `OPENAI_API_KEY=` and set `ATTESTRA_AI_PROVIDER=openai`. Only documents marked public can be sent.

## Other hosts

A host that runs a container from a `Dockerfile` also works. Give it `DATABASE_URL` (PostgreSQL) and `ATTESTRA_SETUP_CODE` (16 characters or more), run **one** instance, and let the host handle HTTPS and backups. Without a PostgreSQL address, data would be lost when the container is replaced. This route has not been tested.

## What is tested

On every pull request and merge, CI builds these containers, sets the app up over HTTPS, uploads a document, takes a backup, deletes the database, restores it, and restarts everything. A public domain certificate and a bank network are not covered.
