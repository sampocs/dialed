# Deploying Dialed's sync API

The API runs on Railway as project `dialed`, environment `production`. Its one service (`api`), the volume that holds the
SQLite database, and the variables are declared in `.railway/railway.ts` (Railway Infrastructure as
Code). Everything about the deploy lives either there or in this file. The design is in
`docs/superpowers/specs/2026-12-17-accounts-sync-design.md`.

## What runs

- **Service `api`.** Built from `server/Dockerfile` (`rootDirectory: "server"`) off `main` of `sampocs/dialed`. Every
  push to `main` redeploys it once GitHub Actions CI (`.github/workflows/ci.yaml`: server tests, app jest and
  typecheck) passes on that commit (`checkSuites: true`). There are deliberately no watch patterns (Railway skipped PR
  merge commits with them in Chestnut). Railway waits for `/health` before a deploy goes live. Migrations in
  `server/dialed_api/migrations/` run at startup.
- **Volume `api-data`,** mounted at `/data`, holds the SQLite database `/data/dialed.db` (WAL mode). One replica only,
  since the database is a local file; a deploy stops the old container before the new one mounts the volume, so the
  API is down for a few seconds, which the app's outbox absorbs.
- **Variables:** `DATABASE_PATH=/data/dialed.db`, `APPLE_BUNDLE_ID=io.github.sampocs.dialed` (the audience checked on
  Apple identity tokens) and `PORT=8000`. There are no secrets. `ALLOW_DEV_LOGIN` is deliberately absent, so
  `/auth/dev` doesn't exist in production. Apple's signing keys are public and fetched at runtime.

## How a change ships

- **Server code:** merge to `main`. CI runs on the PR and again on `main`; Railway deploys when it goes green, and a
  red run deploys nothing.
- **Infrastructure:** edit `.railway/railway.ts`, then `railway config plan` and `railway config apply` from the repo
  root (`npm install` first, so the CLI can load the `railway` SDK; link once with
  `railway link --project dialed --environment production`). Railway doesn't read `.railway/` during deploys.
- **A deploy before the code is on `main`:** `railway up --service api --detach` from the repo root.
- **The app's server address** is `extra.apiUrl` in `app.json`. Debug builds can override it with
  `EXPO_PUBLIC_API_URL` (e.g. `http://localhost:8000` with `make server-dev`).
- **Release order: server first, then the phone build.** An app build whose server isn't there yet only fails to sync;
  it keeps queueing and catches up after the deploy.

## First-time setup

1. `npm install`, then `railway init --name dialed` (or create the empty project in the dashboard) and
   `railway link --project dialed --environment production`.
2. `railway config apply`.
3. `railway domain --service api` (targets port 8000). Put the URL in `app.json` `extra.apiUrl`.
4. Make sure Railway's GitHub app can see `sampocs/dialed` (GitHub → Settings → Applications → Railway → Configure),
   or pushes to `main` silently deploy nothing.

## Looking at the data

The image includes the `sqlite3` CLI:

```
railway ssh --service api -- sqlite3 -header -column /data/dialed.db "select id, email, created_at from users"
railway ssh --service api -- sqlite3 -header -column /data/dialed.db \
  "select course_name, total_score, differential, datetime(played_at / 1000, 'unixepoch') from rounds where not deleted order by played_at desc limit 20"
```

To pull a copy to the Mac and open it in any SQLite viewer:

```
railway ssh --service api -- sqlite3 /data/dialed.db ".backup /data/snapshot.db"
railway volume files   # or `railway volume browse`, to download /data/snapshot.db
```

## Importing rounds into an account

`server/scripts/import_rounds.py` adds rounds (a JSON list of the app's `Round` objects) to one account through the
same validation and `change_seq` path as a push, so the phone pulls them on its next sync. It skips ids the account
already has, so re-running is safe. The account must exist first: sign in once on the phone.

```
railway ssh --service api -- uv run --no-sync python scripts/import_rounds.py - --only-user --dry-run < rounds.json
railway ssh --service api -- uv run --no-sync python scripts/import_rounds.py - --only-user < rounds.json
```

## Backups

Railway can back up and restore the `api` service's volume (manual or scheduled) from the service's Backups tab. The
rounds also live on each signed-in phone.

## Cost

Well under a dollar a month on top of the Hobby plan's included usage: one small container and a tiny volume.
