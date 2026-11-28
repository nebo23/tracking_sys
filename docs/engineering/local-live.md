# Connect with the owner's real accounts (D-110)
Status: prepared on 2026-11-29 under D-110. It is for the owner's own Instagram professional account and YouTube channel on the owner's workstation, not for customer accounts.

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
Migration `0005` refuses to run without the `tracking_lifecycle` role:
1. Run [lifecycle-role.sql](../../infra/postgres/lifecycle-role.sql) on `tracking_sys` as its administrator.
2. Set the role's password under **Properties > Definition**.
3. Enter the same value in `.env` as `TRACKING_LIFECYCLE_PASSWORD`. Until it is set, the run command leaves the lifecycle runner off.

### 4. Upgrade `tracking_sys`
1. Take a backup first. The one taken for D-110 is `local-data/backups/tracking_sys-0004_identity-2026-11-29.dump` (pg_dump custom format, made as the migrator).
2. From the repository root, apply the reviewed additive migrations with the migrator role:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

To return to the backup, restore it with `pg_restore` as the administrator into a new, empty database. Never restore over a database that is in use.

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
  - lifecycle every hour.

A pass that did something prints its counts. A failing worker is reported when it starts failing and when it recovers, with details in `local-data/live/workers.log`. The command is not a scheduler or supervisor (020): when the API or the frontend ends, everything stops.

### First use
1. Open `https://localhost/` once and accept the certificate warning (Advanced, then continue to localhost). The relay's certificate is self-signed.
2. Open `http://127.0.0.1:5173`. Sign in with Google, or create an account by email, which sends a verification code. The welcome page then creates the agency.
3. Add a client.
4. On the client's **Connections** page, connect Instagram and YouTube. For YouTube, the connect dialog asks for the agent approval (011 D13).

### Data that arrives
- **Instagram.** A connect reads the last 7 days: account days, posts and reels, and the live stories.
- **YouTube.** A connect reads the channel's last 90 days, every upload and each video's lifetime totals. Analytics days are complete only 72 hours after they end.
- **Older history.** Instagram keeps up to 729 account days and 730 days of posts, and YouTube up to 730 channel days. Older history needs a backfill request. The API accepts one from an Owner or Admin (`POST .../connections/{id}/sync` with `kind` `backfill`, its `stream` and `days`), but the frontend does not offer it yet.
- **Daily allocation.** Each connection reads at most its daily allocation: 100 pages per UTC day for Instagram (`TRACKING_CONNECTOR_CONNECTION_DAILY_UNITS`), and the YouTube quotas for YouTube. A large backfill is therefore spread over several days.

## The relay
`app.callback_relay` listens on 127.0.0.1 and ::1 at the port of `TRACKING_CONNECTOR_REDIRECT_URI`, which must be `https://localhost[:port]/connectors/oauth/callback`. It uses a self-signed certificate for localhost in `local-data/relay`, replaced a week before its 90 days end.

It answers that one path with a temporary redirect (307) to the same path and query on `http://127.0.0.1:8000`. There the browser holds its session and binding cookies, so the API checks the single-use state, the binding cookie and PKCE exactly as for a direct callback. The API then exchanges the code with the registered redirect URI.

`https://localhost/` answers with a short page. Every other path is 404. Nothing is logged or stored, and the answers are neither cached nor sent with a referrer. With a loopback HTTP callback, as in the sandbox, no relay is needed.

## Limits
- **YouTube reconnects.** While `connectapp` is in Testing, a YouTube connection needs a new consent every 7 days. It then shows `reconnect_required`, and its data is purged after 14 more days without a reconnect. Changing the publishing status removes that limit, but it affects Google sign-in and the Gmail sender too, and it is a separate owner decision.
- **Instagram tokens.** The long-lived Instagram token lasts about 60 days. The connector worker refreshes it while the command runs.
- **Inbound callbacks.** Meta's deauthorize and deletion callbacks, Paymob, Cal.com, CRM and WhatsApp webhooks, Paddle, and tracking a public website all need a public HTTPS address (020).
- **Meta advertising.** Live Meta advertising calls stay off (014, D-063).

## Stopping and removing
- **Stopping.** Ctrl+C stops everything. The data stays in `tracking_sys`.
- **Removing one connection.** Disconnect it on the Connections page. YouTube grants are revoked, and the records are purged by the connector worker.
- **Switching off YouTube.** Set `TRACKING_CONNECTOR_YOUTUBE_ENABLED=false`. Within 30 days, run `python -m app.connector_purge --provider youtube --confirm` from `backend` (P-1).
