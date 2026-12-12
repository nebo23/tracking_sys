# Connect with the owner's real accounts (D-121)
Status: prepared on 2026-11-29 under D-121 (recorded as D-110 on `codex/local-live-accounts`) and brought to `main` by unit L0 under D-120, with the backup command and the check mode. It is for the owner's own Instagram professional account and YouTube channel on the owner's workstation, not for customer accounts. Each later Spec 021 provider unit adds its own live-check guide on top of this one (D-120).

This is development mode with the live adapters switched on, not production. The settings refuse `TRACKING_ENVIRONMENT=production` until specification 020 exists. Nothing here has a public address, so only this workstation can reach the application.

## What runs
- **Settings.** The ignored root `.env` switches on the live `instagram` and `youtube` adapters ([connector guide](connectors.md)), with the token keyring that seals every connection's tokens.
- **Database.** The native `tracking_sys` on 127.0.0.1:5432 stores the agency, the connections and the synchronized records. It must record this checkout's migration head.
- **Relay.** `python -m app.callback_relay` listens on `https://localhost` and forwards provider redirects to the API, because Meta redirects only to an HTTPS address (see [The relay](#the-relay)).
- **Run command.** `python -m app.local_live` starts the API, the frontend, the relay and the workers together, and stops them all on Ctrl+C.

## One-time steps
### 1. Meta app (owner)
In the Meta App Dashboard, open the development app of the [010-B checklist](../../specs/010-instagram/feasibility-checklist.md):
1. The Instagram account must be a **professional** account (business or creator) and public.
2. Under **App roles > Roles**, or **Instagram > API setup with Instagram login**, add the account for testing, then accept the invitation from that Instagram account. In development mode Meta lets only people with a role on the app authorize it (no App Review is needed for them).
3. Under **Business login settings**, add the OAuth redirect URI `https://localhost/connectors/oauth/callback` exactly, without a trailing slash.
4. Keep only the permissions `instagram_business_basic` and `instagram_business_manage_insights` on the app. Instagram grants every permission that is configured.
5. If the dashboard requires deauthorize and data deletion URLs, enter `https://localhost/connectors/instagram/deauthorize` and `https://localhost/connectors/instagram/data-deletion`. Meta cannot reach this workstation, so they are never called. Removing the app in Instagram is noticed only when its token stops working.

### 2. Google Cloud project `connectapp` (owner)
1. Under **Google Auth Platform > Audience > Test users**, add the Google account that owns the channel. While the project is in Testing, only test users can authorize.
2. Under **Clients**, open the YouTube connector's Web client (not the sign-in or Gmail client) and add `https://localhost/connectors/oauth/callback` to its authorized redirect URIs.
3. Recommended: rotate that client's secret, because it was pasted into a conversation (D-058). Enter the new value in `TRACKING_YOUTUBE_CLIENT_SECRET` yourself.

### 3. The lifecycle role (owner, pgAdmin)
Migration `0005` refuses to run without the `tracking_lifecycle` role. Skip this step if the role already exists (in pgAdmin, **Login/Group Roles** lists `tracking_lifecycle`):
1. Open the **Query Tool** on `tracking_sys` as its administrator (`postgres`) and run [lifecycle-role.sql](../../infra/postgres/lifecycle-role.sql). It creates only the login role, with no table rights; the migrations grant those.
2. Set the role's password under **Login/Group Roles > tracking_lifecycle > Properties > Definition**.
3. Enter the same value in `.env` as `TRACKING_LIFECYCLE_PASSWORD`. Until it is set, the run command leaves the lifecycle runner off.

### 4. Back up and upgrade `tracking_sys`
Run every command in a PowerShell window in the owner's main checkout, `C:\Code\Tracking-system`, where the ignored `.env` is. Stop everything that uses `tracking_sys` first: press Ctrl+C in the window of `app.local_live`, and stop any other API or worker.

1. **Get the code.** The `main` branch is checked out in another worktree, so the main checkout follows `origin/main` without a branch of its own ("detached", which is expected):

   ```powershell
   git fetch origin
   git switch --detach origin/main
   ```

   The owner upgrades `tracking_sys` only to migrations merged on `main` (D-122), so this step always uses `origin/main`. Untracked files, such as notes in `reports/`, stay as they are. If `backend/requirements.txt` or `frontend/package-lock.json` changed since the last run, install them first: `.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt`, and `npm ci` in `frontend`. Neither changed between `codex/local-live-accounts` and L0.

2. **See where the database is.** From `backend`:

   ```powershell
   cd backend
   ..\.venv\Scripts\python.exe -m alembic current
   ```

   It prints the recorded revision, for example `0004_identity` or `0034_saas_billing`. When it already ends with `(head)`, nothing needs upgrading: go to [Running](#running).

3. **Back up and verify.** Still in `backend`:

   ```powershell
   ..\.venv\Scripts\python.exe -m app.native_backup
   ```

   It connects as the migrator of `.env`, writes `local-data\backups\tracking_sys-<revision>-<UTC time>.dump` and verifies it: `pg_restore` must read the whole file, and its table of contents must hold the definition and the data of every table, `alembic_version` included. It prints the file, its size, the revision and the number of tables (20 at `0004_identity`), never a setting value. If PostgreSQL's programs are not on `PATH` and not in `C:\Program Files\PostgreSQL\18\bin`, add `--pg-bin <bin folder>`. If it prints **Not verified**, stop here and do not upgrade.

4. **Upgrade.** Still in `backend`, with the migrator role:

   ```powershell
   ..\.venv\Scripts\python.exe -m alembic upgrade head
   ```

   Alembic prints each revision it applies. Every migration is additive and keeps the existing rows; the rehearsal of the [L0 evidence](../../specs/021-growth-backlog/evidence-021-l0.md) took a copy of this state (two users, their sessions and delivered mail at `0004_identity`) to `0035_shopify_commerce` in about 2 seconds.

5. **Confirm.**

   ```powershell
   ..\.venv\Scripts\python.exe -m alembic current
   ..\.venv\Scripts\python.exe -m app.local_live --check
   ..\.venv\Scripts\python.exe -m app.native_backup
   ```

   The first prints the head revision followed by `(head)`. The second prints **Every check passed** with the providers and workers it would start, and starts nothing; if it prints **Not started**, the reason follows. The third keeps a verified backup of the upgraded database next to the first.

**Every later upgrade.** When a later unit adds a migration and the owner wants it in `tracking_sys`, repeat steps 1 to 5. The backups stay in `local-data\backups`; delete old ones yourself when they are no longer needed.

**Returning to a backup.** Restore it as the administrator into a new, empty database, never over a database that is in use, then compare it before pointing `.env` at it:

```powershell
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" --host=127.0.0.1 --username=postgres tracking_sys_restored
& "C:\Program Files\PostgreSQL\18\bin\pg_restore.exe" --host=127.0.0.1 --username=postgres --dbname=tracking_sys_restored --exit-on-error local-data\backups\<file>.dump
```

The roles `tracking_app`, `tracking_migrator` and `tracking_lifecycle` already exist on the server, so the restored tables keep their owner and grants.

## The `.env` keys
| Key | Value |
|---|---|
| `TRACKING_TOKEN_KEYRING`, `TRACKING_TOKEN_KEYRING_ACTIVE` | A random 32-byte key, `dev1`. It seals every connection's tokens. Changing or losing it means connecting again; never share or commit it. |
| `TRACKING_TOMBSTONE_KEYRING`, `TRACKING_TOMBSTONE_KEYRING_ACTIVE` | A random 32-byte key, `tomb1`, for deletion tombstones. |
| `TRACKING_CONNECTOR_INSTAGRAM_ENABLED`, `TRACKING_CONNECTOR_YOUTUBE_ENABLED` | `true`, with the app and client values already in `.env`. |
| `TRACKING_CONNECTOR_REDIRECT_URI` | `https://localhost/connectors/oauth/callback`, the relay. |
| `TRACKING_GOOGLE_COMPLETE_URL` | `http://127.0.0.1:5173/auth/google/complete`, so that Google sign-in ends in the frontend. |
| `TRACKING_LIFECYCLE_PASSWORD` | Set by the owner (step 3). |

`TRACKING_MAIL_MODE` stays as the owner set it. With `gmail`, real messages are sent. While `connectapp` is in Testing, the Gmail refresh token also lasts 7 days: authorize again with `python -m app.gmail_authorize`, or set `local` to save messages as `.eml` files in `local-data/mail`.

## Running
From `backend`:

```powershell
..\.venv\Scripts\python.exe -m app.local_live
```

Run it with the project's virtual environment, as above, in a PowerShell or Terminal window of its own, so that Ctrl+C reaches it. `--check` runs the same checks, prints what it would start and starts nothing.

### Checks before anything starts
Nothing starts unless every check passes. The command prints only the reason, never a setting value. It checks:
- the settings, including the token keyring;
- that the addresses match the fixed ports: API 8000, frontend 5173, relay 443;
- the migration head of `tracking_sys`;
- the registered live providers;
- that the ports are free;
- the frontend packages.

### What it starts
- The API, with its output in `local-data/live/api.log`. Access logs are off, because a callback's request line carries its code.
- The frontend development server, with its output in `local-data/live/web.log`.
- The relay.
- The workers:
  - mail every 10 seconds;
  - the connector worker every minute;
  - attribution and reports every 5 minutes;
  - offboarding every 10 minutes;
  - billing every 5 minutes, only while `TRACKING_BILLING_ENABLED` is set (017-C);
  - lifecycle every hour, once `TRACKING_LIFECYCLE_PASSWORD` is set.

A pass that did something prints its counts. A failing worker is reported when it starts failing and when it recovers, with details in `local-data/live/workers.log`. The command is not a scheduler or supervisor (020): when the API or the frontend ends, everything stops.

### First use
1. Open `https://localhost/` once and accept the certificate warning (Advanced, then continue to localhost). The relay's certificate is self-signed.
2. Open `http://127.0.0.1:5173`. Sign in with Google, or create an account by email, which sends a verification code. The welcome page then creates the agency.
3. Add a client.
4. On the client's **Connections** page, connect Instagram and YouTube. For YouTube, the connect dialog asks for the agent approval (011 D13).

### Data that arrives
- **Instagram.** A connect reads the last 7 days: account days, posts and reels, and the live stories.
- **YouTube.** A connect reads the channel's last 90 days, every upload and each video's lifetime totals. Analytics days are complete only 72 hours after they end.
- **Older history.** Instagram keeps up to 729 account days and 730 days of posts, and YouTube up to 730 channel days. Older history needs a backfill. An Owner or Admin starts one from the connection card: **Sync** opens a dialog with each stream, its covered history and a backfill of whole days within the stream's limit (021-A1).
- **Daily allocation.** Each connection reads at most its daily allocation: 100 pages per UTC day for Instagram (`TRACKING_CONNECTOR_CONNECTION_DAILY_UNITS`), and the YouTube quotas for YouTube. A large backfill is therefore spread over several days.

## The relay
`app.callback_relay` listens on 127.0.0.1 and ::1 at the port of `TRACKING_CONNECTOR_REDIRECT_URI`, which must be `https://localhost[:port]/connectors/oauth/callback`. It uses a self-signed certificate for localhost in `local-data/relay`, replaced a week before its 90 days end.

It answers that one path with a temporary redirect (307) to the same path and query on `http://127.0.0.1:8000`. There the browser holds its session and binding cookies, so the API checks the single-use state, the binding cookie and PKCE exactly as for a direct callback. The API then exchanges the code with the registered redirect URI.

`https://localhost/` answers with a short page. Every other path is 404. Nothing is logged or stored, and the answers are neither cached nor sent with a referrer. With a loopback HTTP callback, as in the sandbox, no relay is needed.

## Provider live checks
Each provider unit of Spec 021 adds an owner-operated, read-only check on top of this guide (D-120 f). Run a check only after its unit is merged on `main` and `tracking_sys` is upgraded to that migration as in step 4.
- [Shopify](live-checks/shopify.md) (021-B1.1, D-124): a development store, the Dev Dashboard app with the irreversible public distribution of SH-2, the workstation's IP allowlist entry, protected customer data Level 1, and the read-only checks.
- [Instagram public profiles](live-checks/instagram-public.md) (021-IG-P, D-122): the Instagram professional account linked to a Facebook Page, Facebook Login for Business on the Meta app, the reader and one followed public account. It needs `0036_public_profiles`.
- [WooCommerce](live-checks/woocommerce.md) (021-B1.2, D-127): a WordPress test site with WooCommerce at a public HTTPS address, synthetic orders and a read-only key. It cannot run on this workstation yet, because the store's server must reach Connect's key route; the guide names the two ways forward. It needs `0049_woocommerce_commerce`.
- [Salla](live-checks/salla.md) (021-B2.1, D-141 (4)): the owner's app in the Salla Partners portal in Custom Mode, the owner's demo store and the read-only checks; every order stays unconfirmed and nothing posts. It needs `0050_salla_commerce`.
- [Zid](live-checks/zid.md) (021-B2.2, D-145): the owner's app in the Zid Partner Dashboard with two read scopes, the app's development store and the read-only checks; every order stays unconfirmed and nothing posts. It needs `0052_zid_commerce`.
- The Wave A guides (Tally, Cal.com, Typeform, ClickFunnels, Calendly, HighLevel, Stripe, Whop and Kashier) are listed with what each needs and its state in section 2 of the [Wave A closing summary](../../specs/021-growth-backlog/closure-021-wave-a.md). The resumed units of D-143, in the draft [PR 55](https://github.com/nebo23/tracking_sys/pull/55) and not merged, add [ManyChat](live-checks/manychat.md) and [Paymob reads](live-checks/paymob-reads.md); both are also in [live-tests-wave-a.md](../../specs/021-growth-backlog/live-tests-wave-a.md).

## Limits
- **YouTube reconnects.** While `connectapp` is in Testing, a YouTube connection needs a new consent every 7 days. It then shows `reconnect_required`, and its data is purged after 14 more days without a reconnect. Changing the publishing status removes that limit, but it affects Google sign-in and the Gmail sender too, and it is a separate owner decision.
- **Instagram tokens.** The long-lived Instagram token lasts about 60 days. The connector worker refreshes it while the command runs.
- **Inbound callbacks.** Meta's deauthorize and deletion callbacks, Paymob, Cal.com, CRM, WhatsApp, Shopify, WooCommerce and Salla webhooks, WooCommerce's key delivery, Paddle, and tracking a public website all need a public HTTPS address (020).
- **Meta advertising.** Live Meta advertising calls stay off (014, D-063).

## Stopping and removing
- **Stopping.** Ctrl+C stops everything. The data stays in `tracking_sys`.
- **Removing one connection.** Disconnect it on the Connections page. YouTube grants are revoked, and the records are purged by the connector worker.
- **Switching off YouTube.** Set `TRACKING_CONNECTOR_YOUTUBE_ENABLED=false`. Within 30 days, run `python -m app.connector_purge --provider youtube --confirm` from `backend` (P-1).
