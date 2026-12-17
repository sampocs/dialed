# Accounts, server state and offline-first sync

Dialed adds Sign in with Apple and keeps each user's rounds in SQLite on Railway, so a new phone gets its history
back. Signed out, the app behaves exactly as today (rounds on the device only). Signing in uploads the device's rounds
and turns on sync. The design is Chestnut's sync (`sampocs/chestnet-v2`, `docs/superpowers/specs/2026-12-05-sync-design.md`)
with one record type, on the same SQLite-on-a-volume setup. (It was first built on Postgres; Sam chose SQLite
because there is one user, deploys are rare, and it saves a second container.)

## Goals and non-goals

- **Goals:** works offline (every change applies locally at once and is queued); several devices per user; stays
  signed in until sign-out or account deletion; never duplicates or loses a round; restoring old rounds is a server-side
  import into the user's account.
- **Non-goals:** syncing the in-progress round (it stays on the device until completed), syncing the player name,
  other login providers, real-time push, sharing between users.

## Data model

### Server (SQLite)

| Table | Columns | Key |
|---|---|---|
| `users` | `id` (uuid text), `apple_sub` unique, `email` null, `created_at`, `last_seq` default 0 | `id` |
| `sessions` | `key_hash` (sha256 hex), `user_id`, `created_at`, `revoked_at` null | `key_hash` |
| `rounds` | `user_id`, `id` (client id), `played_at` (ms epoch), `course_mode` (`Indoor`/`Outdoor`), `hole_count` (9/18), `course_name`, `total_score`, `differential`, `round` JSON text (the app's whole `Round`), `deleted` 0/1, `change_seq` | `(user_id, id)` |
| `applied_entries` | `user_id`, `entry_id` | `(user_id, entry_id)` |

- Every child table references `users(id) ON DELETE CASCADE`. Index `(user_id, change_seq)` on `rounds`.
- **`change_seq`:** `UPDATE users SET last_seq = last_seq + 1 ... RETURNING` inside the push's transaction. Every
  read and write goes through one shared connection behind a lock, in `BEGIN IMMEDIATE` transactions, so a pull never
  sees a push half-applied and a lower seq can never commit after a higher one is visible.
- **Migrations:** numbered `.sql` files in `server/dialed_api/migrations/`, applied in order at startup and tracked in
  `PRAGMA user_version`, each in its own transaction with its version bump.

### Device (AsyncStorage)

- `@dialed:rounds` keeps its current shape (so existing data loads unchanged).
- New `@dialed:account` (`{ userId, email } | null`) and `@dialed:sync` (`{ outbox, position, lastError, lastSyncedAt, notice }`).
- The three are written together with `multiSet` after each change, so the outbox never lags the rounds it describes.
- The session key lives in `expo-secure-store` under `dialed.sessionKey`.

`Change` is `{ kind: 'upsert_round', round: Round }` or `{ kind: 'delete_round', id }`. Each change is a whole-record
write; the server records each entry id it handled, so a replayed entry is a no-op.

## Recording changes

Rounds move into a small store (a ref plus a reducer, as in Chestnut) with actions `ADD_ROUND`, `REPLACE_ROUND`,
`DELETE_ROUND` and the sync actions (`LOAD`, `APPLY_PULL`, `REMOVE_OUTBOX`, `SET_SYNC_STATUS`, `SIGN_IN`, `ENQUEUE`,
`SIGN_OUT_CLEAR`, `DROP_SESSION`). While signed in, each local mutation diffs rounds by id (deep JSON equality) into
upserts and deletes appended to the outbox in the same state. `AppContext` keeps the play state (current round, game
state, edit state, player) in React state as today; its `completeRound`, `saveRoundEdit`, `editRound` and `deleteRound`
dispatch to the store.

## Sync protocol

All endpoints except `/health` and `/auth/*` need `Authorization: Bearer <sessionKey>`.

- **`POST /sync/push`** `{ entries }` (≤100, oldest first), applied in order in one transaction. Each entry is validated:
  - `upsert_round`: `id` 1–100 chars; `date` an integer ms timestamp; `courseName` 1–100 chars; `completed` true;
    `course.courseMode` in {Indoor, Outdoor}; `course.holeCount` in {9, 18}; `course.holes` an array of `holeCount`
    holes, each with `number` 1–18, `par` 1–4, `distance` ≥ 0, and `score` absent, null or an integer 1–20;
    `totalScore` and `differential` integers; the payload at most 20 KB.
  - `delete_round`: `id` valid. Deleting an unknown id is a no-op.
  - An upsert of a deleted row un-deletes it. Invalid entries are rejected and recorded, never block the queue.
  - Response `{ results: [{ id, status: 'applied' | 'rejected', reason? }] }`.
- **`GET /sync/pull?since=N`** → `{ rounds: [{ id, deleted, round | null }], position, more }`, at most 500 rows in
  `change_seq` order; `position` is the last seq returned, or N.

### Device sync run (ported from Chestnut's engine)

Push the outbox in batches of 100 (a network error or 5xx keeps the outbox and sets `offline`; a 401 drops the
session), then pull pages until `more` is false, then set `lastSyncedAt`. `APPLY_PULL` skips any round with an unsent
outbox entry, removes deleted rounds, and replaces or appends live ones; rounds stay sorted by `date` as the screens
already sort them. Runs are serialised by Chestnut's scheduler and triggered at launch, on foreground, on reconnect,
1s after the outbox grows, and after sign-in.

## Auth

Identical to Chestnut: `POST /auth/apple { identityToken, email? }` verifies the token against Apple's JWKS (issuer
`https://appleid.apple.com`, audience `APPLE_BUNDLE_ID` = `io.github.sampocs.dialed`), finds or creates the user by
`sub`, and returns `{ sessionKey, userId, email }`. Sessions never expire; `POST /auth/logout` revokes one;
`DELETE /account` removes the user and everything they own. `POST /auth/dev { name }` exists only with
`ALLOW_DEV_LOGIN=1` (never on Railway); debug builds show a "Dev sign in" button.

**First sign-in on a device:** the server wins. Pull everything first, then upload only local rounds whose id the
server never returned (live or deleted), then a normal run. A failed first pull undoes the sign-in.

**Sign out:** one last push; if changes remain, confirm "N changes haven't synced and will be lost"; then logout and
clear the device to empty signed-out data. **401:** keep the local rounds, clear the account and outbox, show "You
were signed out. Sign in to sync again."

## UI

A `person-circle-outline` button (testID `account-button`) in the Rounds screen header opens an account sheet:

- Signed out: "Back up and sync", one line of copy, Apple's sign-in button, and in `__DEV__` a "Dev sign in" button.
- Signed in: "Signed in with Apple" with the email (or "Hidden email"), a Sync row (`✓ Up to date · 5 min ago`,
  `N changes waiting · offline`, `Syncing…`), "Sign out" and a red "Delete account" with a confirm step.

## Restoring old rounds

`server/scripts/import_rounds.py <file.json> --user-email/--user-id` applies `upsert_round` changes through the same
validation and `change_seq` path as a push, so every signed-in device pulls them on its next sync. Imported rounds carry
`imported: true` in their JSON. When only totals are known, each hole gets its par and distance from the course and
no score, and the stats that need per-hole scores skip rounds without them.

## Server layout and deploy

- `server/`: uv project, Python 3.13, FastAPI, uvicorn, the standard library's `sqlite3` (WAL mode), PyJWT[crypto], httpx.
  `dialed_api/{app,config,db,auth,sync,account,models}.py`, `migrations/0001_init.sql`, tests in `server/tests/`
  each on a fresh SQLite file.
- `server/Dockerfile`; Railway project `dialed` declared in `.railway/railway.ts`: one `api` service (root `server`,
  healthcheck `/health`, volume `api-data` at `/data`, `DATABASE_PATH=/data/dialed.db`, `APPLE_BUNDLE_ID`,
  `PORT=8000`). Every push to `main` redeploys once GitHub Actions CI passes. `docs/deploy.md` covers the rest.
- App: `expo-apple-authentication`, `expo-secure-store`, `expo-network`, `expo-crypto`, `expo-constants` (SDK 52
  versions); `ios.usesAppleSignIn` and the `com.apple.developer.applesignin` entitlement; `extra.apiUrl` in `app.json`,
  overridden in debug by `EXPO_PUBLIC_API_URL`.

## Testing

- **pytest:** idempotent replay, `change_seq` paging, un-delete, validation, user isolation, logout and
  account deletion, Apple verification against a local RSA key, dev login off by default, the import script.
- **jest:** `recordChanges`, `applyPull`, the engine with an in-memory fake server (replay after a lost response,
  offline, 401, first-sign-in merge, sign-out with unsent changes) and a seeded two-device property test.
- **Maestro:** the existing flows still pass signed out; a sync flow signs in with dev login against a local server,
  completes a round and sees "Up to date".

## Build plan

1. **Server** — `server/` package, migrations, tests, Dockerfile, `.railway/railway.ts`, `docs/deploy.md`, Makefile
   targets `server-dev` / `server-test`. Depends on: none.
2. **App sync** — `src/sync/*` (types, recordChanges, applyPull, mergeOnSignIn, engine, transport, session, apiUrl,
   syncController, useSync, syncStatus), the rounds store in `AppContext`, storage keys, jest setup and tests.
   Depends on: the wire shapes above.
3. **App UI and native** — account sheet and header button, Apple sign-in entitlement, new native modules in the
   committed `ios/` project (pods), `app.json` `extra.apiUrl`, a Maestro sync flow. Depends on: 2.
