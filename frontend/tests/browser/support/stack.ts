// The disposable stack behind the browser journeys: a PostgreSQL container of its own, the real
// API and the built application, each on a port that nothing else in the project uses.
//
// It never touches the owner's database (D-015). Every setting that could point the API somewhere
// else is set here explicitly, inherited TRACKING_ variables are dropped, and the API's own view
// of its settings is checked before anything connects. Every secret is random and lives for one run.
import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { createWriteStream, existsSync, mkdirSync, rmSync } from 'node:fs';
import { createConnection } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
export const frontendRoot = path.resolve(here, '../../..');
export const repositoryRoot = path.resolve(frontendRoot, '..');
const backendRoot = path.join(repositoryRoot, 'backend');

/** Build, captured mail and logs of a run. Ignored by git and removed when the stack stops. */
export const workDirectory = path.join(frontendRoot, '.e2e');
export const mailDirectory = path.join(workDirectory, 'mail');
/** The files in which the stand-in providers keep their made-up accounts. They contact nobody. */
const providerDirectory = path.join(workDirectory, 'providers');

export const stack = {
  composeProject: 'tracking-e2e-frontend',
  databaseName: 'tracking_e2e_frontend',
  databasePort: 56434,
  apiPort: 8010,
  webPort: 5183,
  apiOrigin: 'http://127.0.0.1:8010',
  webOrigin: 'http://127.0.0.1:5183',
} as const;

export type BackendEnvironment = Record<string, string>;

/** What a run of the stack switches on beyond its defaults. */
export interface StackOptions {
  /**
   * Google sign-in, for the owner's own smoke test (D-022); off unless asked for. The API reads the
   * Web client's ID and secret from the ignored .env at the repository root: this file never reads
   * or copies them. Only choosing Google in the browser contacts Google.
   */
  google?: boolean;
  /**
   * Billing (017-C) with synthetic Paddle keys in Paddle's formats, made for one run. The API then
   * answers the billing reads; every route that would call Paddle is answered in the browser by the
   * journey that uses it, so nothing reaches Paddle.
   */
  billing?: boolean;
}

const hex = (bytes: number) => randomBytes(bytes).toString('hex');
const lower = 'abcdefghijklmnopqrstuvwxyz0123456789';
const mixed = `${lower}ABCDEFGHIJKLMNOPQRSTUVWXYZ`;
/** Random characters of one alphabet, for a synthetic key in a provider's format. */
const pick = (alphabet: string, length: number) => Array.from(randomBytes(length), (byte) => alphabet[byte % alphabet.length]).join('');

/** The interpreter of the project's virtual environment (D-011), or the one named by the caller. */
function findPython(): string {
  const named = process.env.TRACKING_E2E_PYTHON;
  if (named) return named;
  const candidates = [repositoryRoot, path.resolve(repositoryRoot, '../..')].flatMap((root) => [
    path.join(root, '.venv', 'Scripts', 'python.exe'),
    path.join(root, '.venv', 'bin', 'python'),
  ]);
  const found = candidates.find((candidate) => existsSync(candidate));
  if (!found) {
    throw new Error('No project virtual environment was found. Set TRACKING_E2E_PYTHON to its Python interpreter.');
  }
  return found;
}

/** The parent's environment without anything that configures the backend, PostgreSQL, Python or the build. */
function neutralEnvironment(): Record<string, string> {
  const kept: Record<string, string> = {};
  for (const [name, value] of Object.entries(process.env)) {
    if (value !== undefined && !/^(TRACKING_|PG|PYTHON|VITE_)/i.test(name)) kept[name] = value;
  }
  return kept;
}

function newBackendEnvironment(options: StackOptions): BackendEnvironment {
  return {
    TRACKING_ENVIRONMENT: 'development',
    TRACKING_DATABASE_HOST: '127.0.0.1',
    TRACKING_DATABASE_PORT: String(stack.databasePort),
    TRACKING_DATABASE_NAME: stack.databaseName,
    TRACKING_DATABASE_USER: 'tracking_app',
    TRACKING_DATABASE_PASSWORD: hex(24),
    TRACKING_MIGRATION_USER: 'tracking_migrator',
    TRACKING_MIGRATION_PASSWORD: hex(24),
    TRACKING_LIFECYCLE_PASSWORD: hex(24),
    TRACKING_POSTGRES_PASSWORD: hex(24),
    TRACKING_AUTH_SECRET: hex(32),
    TRACKING_OTP_SECRET: hex(32),
    // A Fernet key: 32 random bytes in URL-safe base64 with its padding.
    TRACKING_MAIL_ENCRYPTION_KEY: `${randomBytes(32).toString('base64url')}=`,
    TRACKING_COOKIE_SECURE: 'false',
    TRACKING_ALLOWED_ORIGINS: JSON.stringify([stack.webOrigin]),
    TRACKING_FRONTEND_ORIGIN: stack.webOrigin,
    // Mail is captured as files. Nothing is sent to a real mailbox and no provider is contacted.
    TRACKING_MAIL_MODE: 'local',
    TRACKING_MAIL_DIRECTORY: mailDirectory,
    TRACKING_BILLING_ENABLED: options.billing ? 'true' : 'false',
    ...(options.billing
      ? {
          TRACKING_BILLING_PADDLE_ENVIRONMENT: 'sandbox',
          TRACKING_BILLING_PADDLE_API_KEY: `pdl_sdbx_apikey_${pick(lower, 26)}_${pick(mixed, 22)}_${pick(mixed, 3)}`,
          TRACKING_BILLING_PADDLE_WEBHOOK_SECRET: `pdl_ntfset_${pick(mixed, 32)}`,
          TRACKING_BILLING_PADDLE_CLIENT_TOKEN: `test_${pick(mixed, 27)}`,
        }
      : {}),
    TRACKING_GOOGLE_SIGN_IN_ENABLED: options.google ? 'true' : 'false',
    // With Google on, Google returns the browser to this API, which then opens the application's
    // completion page. Both addresses are set here, whatever the .env says.
    ...(options.google
      ? {
          TRACKING_GOOGLE_REDIRECT_URI: `${stack.apiOrigin}/auth/google/callback`,
          TRACKING_GOOGLE_COMPLETE_URL: `${stack.webOrigin}/auth/google/complete`,
        }
      : {}),
    // Both browsers run from one address, so the per-address limit is raised. The limits per
    // account stay at their defaults; one journey shows the message a person sees at that limit.
    TRACKING_AUTH_REQUESTS_PER_MINUTE: '1000',
    // Connections use the stand-in providers only. Their tokens are sealed with a key of this run.
    TRACKING_TOKEN_KEYRING: `dev1:${randomBytes(32).toString('base64url')}`,
    TRACKING_TOKEN_KEYRING_ACTIVE: 'dev1',
    TRACKING_CONNECTOR_SYNTHETIC_STATE: path.join(providerDirectory, 'synthetic.sqlite'),
    TRACKING_CONNECTOR_REDIRECT_URI: `${stack.apiOrigin}/connectors/oauth/callback`,
    TRACKING_CONNECTOR_INSTAGRAM_ENABLED: 'false',
    TRACKING_CONNECTOR_YOUTUBE_ENABLED: 'false',
    TRACKING_CONNECTOR_META_ADS_ENABLED: 'false',
    // Short links (018-D) are served by this API itself, as a platform host.
    TRACKING_LINK_PLATFORM_HOSTS: JSON.stringify([`127.0.0.1:${stack.apiPort}`]),
    // Erasure writes tombstones under a keyring of its own, also random for one run.
    TRACKING_TOMBSTONE_KEYRING: `tomb1:${hex(32)}`,
    TRACKING_TOMBSTONE_KEYRING_ACTIVE: 'tomb1',
    // The integrations are switched on so their screens can be used. Nothing here calls Paymob,
    // Cal.com or Meta: the journeys sign their own synthetic callbacks with secrets of this run.
    TRACKING_PAYMENTS_PAYMOB_ENABLED: 'true',
    // 021-A6.4: Paymob lookups stay off, so no journey can reach Paymob; a lookup answers
    // payments_unavailable before any outbound call.
    TRACKING_PAYMENTS_PAYMOB_READS_ENABLED: 'false',
    TRACKING_PAYMENTS_STRIPE_ENABLED: 'true',
    TRACKING_PAYMENTS_WHOP_ENABLED: 'true',
    TRACKING_PAYMENTS_KASHIER_ENABLED: 'true',
    TRACKING_INTEGRATIONS_CALCOM_ENABLED: 'true',
    TRACKING_INTEGRATIONS_WEBHOOK_ENABLED: 'true',
    TRACKING_INTEGRATIONS_TALLY_ENABLED: 'true',
    TRACKING_INTEGRATIONS_CLICKFUNNELS_ENABLED: 'true',
    // 021-A5: switched on, yet ManyChat stays closed while its provider rule is stale; journey
    // 19 shows that refusal.
    TRACKING_INTEGRATIONS_MANYCHAT_ENABLED: 'true',
    // 021-A3.2: the stand-in Typeform registers its webhooks at this API's own address.
    TRACKING_INTEGRATIONS_PUBLIC_ORIGIN: stack.apiOrigin,
    TRACKING_WHATSAPP_ENABLED: 'true',
    TRACKING_WHATSAPP_APP_SECRET: hex(24),
    TRACKING_WHATSAPP_VERIFY_TOKEN: hex(24),
  };
}

function run(command: string, args: string[], options: { cwd: string; env: Record<string, string> }, what: string): string {
  const result = spawnSync(command, args, { ...options, encoding: 'utf8', windowsHide: true });
  if (result.error) throw new Error(`${what} could not start: ${result.error.message}`);
  if (result.status !== 0) {
    throw new Error(`${what} failed (exit ${result.status}).\n${result.stdout ?? ''}\n${result.stderr ?? ''}`);
  }
  return result.stdout ?? '';
}

function portInUse(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = createConnection({ host: '127.0.0.1', port });
    socket.once('connect', () => {
      socket.destroy();
      resolve(true);
    });
    socket.once('error', () => resolve(false));
    socket.setTimeout(1000, () => {
      socket.destroy();
      resolve(false);
    });
  });
}

interface Service {
  child: ChildProcess;
  /** The last lines the process wrote, for the message of a failed start. */
  recent: string[];
}

function start(command: string, args: string[], options: { cwd: string; env: Record<string, string> }, log: string): Service {
  const child = spawn(command, args, { ...options, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true });
  const file = createWriteStream(path.join(workDirectory, log));
  const recent: string[] = [];
  for (const stream of [child.stdout, child.stderr]) {
    stream?.pipe(file, { end: false });
    stream?.on('data', (chunk: Buffer) => {
      recent.push(...chunk.toString('utf8').split(/\r?\n/).filter(Boolean));
      recent.splice(0, Math.max(0, recent.length - 40));
    });
  }
  return { child, recent };
}

async function waitFor(url: string, what: string, service: Service, seconds = 90): Promise<void> {
  const deadline = Date.now() + seconds * 1000;
  while (Date.now() < deadline) {
    if (service.child.exitCode !== null) {
      throw new Error(`${what} stopped early (exit ${service.child.exitCode}).\n${service.recent.join('\n')}`);
    }
    try {
      const response = await fetch(url);
      if (response.ok) return;
    } catch {
      // Not listening yet.
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`${what} did not answer at ${url} within ${seconds} seconds.\n${service.recent.join('\n')}`);
}

/** Ends a process and what it started. On Windows a virtual environment's python starts a second one. */
function stopTree(child: ChildProcess): void {
  if (child.exitCode !== null || child.pid === undefined) return;
  if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true });
  else child.kill('SIGTERM');
}

function compose(env: Record<string, string>, args: string[], what: string): void {
  run(
    'docker',
    ['compose', '-p', stack.composeProject, '-f', path.join(repositoryRoot, 'infra', 'docker', 'compose.yaml'), ...args],
    { cwd: repositoryRoot, env },
    what,
  );
}

// Asks the backend itself which settings it will use, before anything connects to a database. A
// refusal prints only its reasons, never the values the settings were read from.
const settingsCheck = (options: StackOptions) => `
import sys
from pydantic import ValidationError
from app.config import MigrationSettings, Settings
try:
    s, m = Settings(), MigrationSettings()
except ValidationError as error:
    print("settings-refused: " + "; ".join(item["msg"] for item in error.errors()))
    sys.exit(1)
expected = ("127.0.0.1", ${stack.databasePort}, "${stack.databaseName}")
assert (s.database_host, s.database_port, s.database_name) == expected, "runtime database"
assert (m.database_host, m.database_port, m.database_name) == expected, "migration database"
assert s.environment == "development" and s.mail_mode == "local", "mail"
assert s.google_sign_in_enabled == ${options.google ? 'True' : 'False'}, "google"
assert s.billing_enabled == ${options.billing ? 'True' : 'False'} and s.billing_paddle_environment == "sandbox", "billing"
if s.google_sign_in_enabled:
    assert s.google_redirect_uri == "${stack.apiOrigin}/auth/google/callback", "google callback"
    assert s.google_completion_url == "${stack.webOrigin}/auth/google/complete", "google return"
assert s.allowed_origins == ["${stack.webOrigin}"] and s.frontend_origin == "${stack.webOrigin}", "origins"
live = (s.connector_instagram_enabled, s.connector_youtube_enabled, s.connector_meta_ads_enabled)
assert s.connector_synthetic_state is not None and not any(live), "providers"
assert s.connector_redirect_uri == "${stack.apiOrigin}/connectors/oauth/callback", "provider callback"
assert s.connector_completion_url == "${stack.webOrigin}/connections/complete", "provider return"
assert s.link_platform_hosts == ["127.0.0.1:${stack.apiPort}"] and not s.link_allow_loopback_destinations, "links"
assert s.link_domain_verification != "live", "domain checks"
print("settings-ok")
`;

export interface RunningStack {
  backendEnvironment: BackendEnvironment;
  python: string;
  stop: () => void;
}

export async function startStack(announce: (line: string) => void = () => {}, options: StackOptions = {}): Promise<RunningStack> {
  const python = findPython();
  const backendEnvironment = newBackendEnvironment(options);
  const env = { ...neutralEnvironment(), ...backendEnvironment };
  const backend = { cwd: backendRoot, env };

  for (const port of [stack.apiPort, stack.webPort]) {
    if (await portInUse(port)) throw new Error(`Port ${port} is already in use. Stop what uses it, then run again.`);
  }

  rmSync(workDirectory, { recursive: true, force: true });
  mkdirSync(mailDirectory, { recursive: true });
  mkdirSync(providerDirectory, { recursive: true });

  announce('Checking the settings the API will use');
  let checked: string;
  try {
    checked = run(python, ['-c', settingsCheck(options)], backend, 'The settings check');
  } catch (error) {
    if (options.google && error instanceof Error && error.message.includes('Google sign-in requires its client ID and secret')) {
      throw new Error('Google sign-in needs TRACKING_GOOGLE_CLIENT_ID and TRACKING_GOOGLE_CLIENT_SECRET in the ignored .env at the repository root.');
    }
    throw error;
  }
  if (!checked.includes('settings-ok')) {
    throw new Error('The settings check did not confirm the disposable database.');
  }
  if (options.google) announce(`Google sign-in is on: Google returns the browser to ${stack.apiOrigin}/auth/google/callback`);
  if (options.billing) announce('Billing is on, with synthetic Paddle keys that never reach Paddle');

  announce(`Starting a disposable PostgreSQL on 127.0.0.1:${stack.databasePort}`);
  compose(env, ['down', '--volumes', '--remove-orphans'], 'Removing an earlier disposable database');
  compose(env, ['up', '--detach', '--wait', 'database'], 'Starting the disposable database');

  const started: Service[] = [];
  const stop = () => {
    for (const service of started) stopTree(service.child);
    try {
      compose(env, ['down', '--volumes', '--remove-orphans'], 'Removing the disposable database');
    } finally {
      rmSync(workDirectory, { recursive: true, force: true });
    }
  };

  try {
    announce('Applying the migrations');
    run(python, ['-m', 'alembic', '-c', 'alembic.ini', 'upgrade', 'head'], backend, 'The migration');

    announce(`Starting the API on ${stack.apiOrigin}`);
    const api = start(
      python,
      ['-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', '127.0.0.1', '--port', String(stack.apiPort), '--no-access-log'],
      backend,
      'api.log',
    );
    started.push(api);
    await waitFor(`${stack.apiOrigin}/health/ready`, 'The API', api);

    announce('Building the application');
    const vite = path.join(frontendRoot, 'node_modules', 'vite', 'bin', 'vite.js');
    const build = path.join(workDirectory, 'app');
    const web = {
      cwd: frontendRoot,
      env: {
        ...neutralEnvironment(),
        VITE_API_ORIGIN: stack.apiOrigin,
        VITE_GOOGLE_SIGN_IN: options.google ? 'true' : 'false',
        VITE_BILLING: options.billing ? 'true' : 'false',
        VITE_SYNTHETIC_PROVIDERS: 'true',
      },
    };
    run(process.execPath, [vite, 'build', '--outDir', build, '--emptyOutDir'], web, 'The build');

    announce(`Serving the application on ${stack.webOrigin}`);
    const preview = start(
      process.execPath,
      [vite, 'preview', '--outDir', build, '--host', '127.0.0.1', '--port', String(stack.webPort), '--strictPort'],
      web,
      'web.log',
    );
    started.push(preview);
    await waitFor(stack.webOrigin, 'The application', preview);
  } catch (error) {
    stop();
    throw error;
  }

  return { backendEnvironment, python, stop };
}

/** Runs one batch of the mail worker: queued messages become .eml files in the mail directory. */
export function deliverMail(python: string, backendEnvironment: BackendEnvironment): void {
  run(python, ['-m', 'app.mail_worker'], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The mail worker');
}

// Stands in for a provider's own consent page, which no browser can open: the stand-in providers
// live in files. Approves an authorization for one made-up account and prints the code the
// provider would hand back.
const approval = `
import sys
from app.config import Settings
from app.services.connectors import build_providers
provider, url, account, label = sys.argv[1:5]
stand_in = build_providers(Settings())[provider]
if provider == "synthetic_meta_capi":
    # A dataset is made up first, then the business grants it.
    stand_in.define_dataset(account, label)
    print(stand_in.approve(url, (account,)))
elif provider == "synthetic_meta_ads":
    # The ad account was made up with its campaigns before; the business grants it.
    print(stand_in.approve(url, (account,)))
elif provider == "synthetic_shopify":
    # The store was made up with its orders before; Shopify signs the whole callback query.
    import json
    print(json.dumps(stand_in.approve(url)))
elif provider == "synthetic_woocommerce":
    # The store posts the read key to the API, then sends the browser back (021-B1.2, WB-1).
    import json, urllib.request
    granted = stand_in.approve(url)
    delivery = urllib.request.Request(granted.callback_url, data=granted.body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(delivery, timeout=30) as answer:
        assert json.loads(answer.read()) == {"result": "accepted"}, "The key delivery was not accepted."
    print(granted.return_url)
elif provider in ("synthetic_salla", "synthetic_zid"):
    # The store was made up with its orders before; Salla returns the code, the scopes and the state (021-B2.1), Zid the code and the state (021-B2.2).
    import json
    print(json.dumps(stand_in.approve(url, store=account)))
else:
    print(stand_in.approve(url, account, label))
`;

export interface StandInAccount {
  provider:
    | 'synthetic'
    | 'synthetic_instagram'
    | 'synthetic_youtube'
    | 'synthetic_meta_capi'
    | 'synthetic_meta_ads'
    | 'synthetic_shopify'
    | 'synthetic_woocommerce'
    | 'synthetic_salla'
    | 'synthetic_zid'
    | 'synthetic_instagram_public'
    | 'synthetic_typeform'
    | 'synthetic_calendly'
    | 'synthetic_gohighlevel';
  /** The account's identifier at the stand-in provider. */
  account: string;
  /** The name the provider gives the account, as a person knows it. */
  label: string;
}

/**
 * Approves the authorization a connection started and returns the address the provider would
 * send the browser to: the API's own callback, with the code and the state of that authorization.
 */
export function approveAtProvider(python: string, backendEnvironment: BackendEnvironment, authorizationUrl: string, account: StandInAccount): string {
  const options = { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } };
  const code = run(python, ['-c', approval, account.provider, authorizationUrl, account.account, account.label], options, 'The approval').trim();
  // A WooCommerce store sends the browser to the return address it was given, after the key.
  if (account.provider === 'synthetic_woocommerce') return code.split(/\r?\n/).at(-1) ?? '';
  const asked = new URL(authorizationUrl).searchParams;
  const back = new URL(asked.get('redirect_uri') ?? '');
  if (account.provider === 'synthetic_shopify' || account.provider === 'synthetic_salla' || account.provider === 'synthetic_zid') {
    // Shopify's callback carries the code, the store, a time stamp and the state, all signed;
    // Salla's carries the code, the granted scopes and the state, and Zid's the code and the state.
    for (const [name, value] of JSON.parse(code.split(/\r?\n/).at(-1) ?? '[]') as Array<[string, string]>) back.searchParams.set(name, value);
    return back.toString();
  }
  back.searchParams.set('code', code);
  back.searchParams.set('state', asked.get('state') ?? '');
  return back.toString();
}

// Makes up a store at the stand-in Shopify, in Egyptian pounds, with its orders and their
// transactions (021-B1.1). Each transaction was processed the given hours ago.
const store = `
import json, sys
from datetime import datetime, timedelta, timezone
from app.config import Settings
from app.services.connectors import build_providers
shop, label, orders = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
stand_in = build_providers(Settings())["synthetic_shopify"]
now = datetime.now(timezone.utc)
stand_in.define_shop(shop, name=label, currency="EGP", development=True)
for order in orders:
    ref = stand_in.add_order(shop, order["id"], updated_at=now)
    for item in order["transactions"]:
        stand_in.add_transaction(
            ref,
            item["id"],
            kind=item.get("kind", "SALE"),
            status=item.get("status", "SUCCESS"),
            gateway=item["gateway"],
            amount=item["amount"],
            currency="EGP",
            parent=f"gid://shopify/OrderTransaction/{item['parent']}" if item.get("parent") else None,
            manual=item.get("manual", False),
            test=item.get("test", False),
            processed_at=now - timedelta(hours=item.get("hours", 1)),
        )
print("defined")
`;

// Makes up a public Instagram Business or Creator account at the stand-in reader (021-IG-P), with
// its counts and recent posts. A count given as null is hidden by its owner (likes, comments and
// views) or not returned (follows), as Business Discovery leaves it out.
const publicProfile = `
import json, sys
from datetime import datetime, timedelta, timezone
from app.config import Settings
from app.services.connectors import build_providers
username, profile = sys.argv[1], json.loads(sys.argv[2])
stand_in = build_providers(Settings())["synthetic_instagram_public"]
now = datetime.now(timezone.utc)
stand_in.define_profile(
    username,
    account_id=profile["account"],
    followers=profile.get("followers"),
    follows=profile.get("follows"),
    media_count=profile.get("media"),
)
for post in profile["posts"]:
    stand_in.add_media(
        username,
        post["id"],
        product=post.get("product", "FEED"),
        media_type=post.get("type", "IMAGE"),
        published_at=now - timedelta(hours=post.get("hours", 1)),
        likes=post.get("likes"),
        comments=post.get("comments"),
        views=post.get("views"),
    )
print("defined")
`;

export interface StandInPublicProfile {
  /** The account's Instagram ID, digits only. */
  account: string;
  followers: number | null;
  follows: number | null;
  media: number | null;
  posts: Array<{ id: string; product?: 'FEED' | 'REELS'; type?: 'IMAGE' | 'VIDEO' | 'CAROUSEL_ALBUM'; likes: number | null; comments: number | null; views?: number | null; hours?: number }>;
}

export function definePublicProfile(python: string, backendEnvironment: BackendEnvironment, username: string, profile: StandInPublicProfile): void {
  run(python, ['-c', publicProfile, username, JSON.stringify(profile)], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The public profile');
}

// Makes up a form of an account at the stand-in Typeform (021-A3.2), with its hidden fields, and
// prints nothing; webhooks() reads back the webhook Connect registered on it.
const typeformForm = `
import json, sys
from app.config import Settings
from app.services.connectors import build_providers
account, form, title = sys.argv[1:4]
stand_in = build_providers(Settings())["synthetic_typeform"]
stand_in.define_form(account, form, title)
print("defined")
`;
const typeformHooks = `
import json, sys
from app.config import Settings
from app.services.connectors import build_providers
stand_in = build_providers(Settings())["synthetic_typeform"]
print(json.dumps(stand_in.webhooks(sys.argv[1])))
`;

export function defineTypeformForm(python: string, backendEnvironment: BackendEnvironment, account: string, form: string, title: string): void {
  run(python, ['-c', typeformForm, account, form, title], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The form');
}

/** The webhooks Connect registered on a stand-in Typeform form: [tag, url, secret, enabled]. */
export function typeformWebhooks(python: string, backendEnvironment: BackendEnvironment, form: string): Array<[string, string, string, boolean]> {
  const printed = run(python, ['-c', typeformHooks, form], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The webhooks');
  return JSON.parse(printed.trim().split(/\r?\n/).at(-1) ?? '[]') as Array<[string, string, string, boolean]>;
}

// The webhook subscriptions Connect created at the stand-in Calendly (021-A4.1):
// [uuid, account, url, signing key].
const calendlyHooks = `
import json
from app.config import Settings
from app.services.connectors import build_providers
stand_in = build_providers(Settings())["synthetic_calendly"]
print(json.dumps(stand_in.subscriptions()))
`;

export function calendlySubscriptions(python: string, backendEnvironment: BackendEnvironment): Array<[string, string, string, string]> {
  const printed = run(python, ['-c', calendlyHooks], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The subscriptions');
  return JSON.parse(printed.trim().split(/\r?\n/).at(-1) ?? '[]') as Array<[string, string, string, string]>;
}

// Puts an opportunity at the stand-in HighLevel, as a sales team would change it (021-A4.2).
const highLevelOpportunity = `
import sys
from app.config import Settings
from app.services.connectors import build_providers
location, opportunity, pipeline, stage, status = sys.argv[1:6]
build_providers(Settings())["synthetic_gohighlevel"].put_opportunity(location, opportunity, pipeline, stage, status)
print("put")
`;

export function putHighLevelOpportunity(python: string, backendEnvironment: BackendEnvironment, location: string, opportunity: string, pipeline: string, stage: string, status: string): void {
  run(python, ['-c', highLevelOpportunity, location, opportunity, pipeline, stage, status], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The opportunity');
}

export interface StandInStoreOrder {
  id: string;
  transactions: Array<{ id: string; gateway: string; amount: string; kind?: string; status?: string; parent?: string; manual?: boolean; test?: boolean; hours?: number }>;
}

export function defineStore(python: string, backendEnvironment: BackendEnvironment, shop: string, label: string, orders: StandInStoreOrder[]): void {
  run(python, ['-c', store, shop, label, JSON.stringify(orders)], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The store');
}

// Makes up a store at the stand-in WooCommerce (021-B1.2) with its orders, each last changed the
// given hours ago and, when paid, paid then.
const wooStore = `
import json, sys
from datetime import datetime, timedelta, timezone
from app.config import Settings
from app.services.connectors import build_providers
address, label, orders = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
stand_in = build_providers(Settings())["synthetic_woocommerce"]
now = datetime.now(timezone.utc)
stand_in.define_store(address, name=label)
for order in orders:
    at = now - timedelta(hours=order.get("hours", 1))
    stand_in.add_order(
        address,
        order["id"],
        status=order["status"],
        total=order["total"],
        gateway=order["gateway"],
        modified_at=at,
        created_at=at,
        paid_at=at if order.get("paid") else None,
    )
print("defined")
`;

// Changes an order at the stand-in WooCommerce now: its status and, when paid, its payment time.
const wooOrder = `
import json, sys
from datetime import datetime, timezone
from app.config import Settings
from app.services.connectors import build_providers
address, order, changes = sys.argv[1], int(sys.argv[2]), json.loads(sys.argv[3])
stand_in = build_providers(Settings())["synthetic_woocommerce"]
now = datetime.now(timezone.utc)
if changes.pop("paid", False):
    changes["paid_at"] = now
stand_in.update_order(address, order, modified_at=now, **changes)
print("updated")
`;

// Sends the API one webhook delivery as the store would, signed with the secret in the
// environment, and prints the status of the answer.
const wooWebhook = `
import json, os, sys, urllib.error, urllib.request
from app.connectors.synthetic_woocommerce import SyntheticWooCommerceProvider
url, address, topic, order = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
body = json.dumps({"id": order}).encode()
headers = SyntheticWooCommerceProvider.webhook_headers(topic, body, os.environ["CONNECT_E2E_WEBHOOK_SECRET"], address)
delivery = urllib.request.Request(url, data=body, headers={**headers, "Content-Type": "application/json"}, method="POST")
try:
    with urllib.request.urlopen(delivery, timeout=30) as answer:
        print(answer.status)
except urllib.error.HTTPError as refused:
    print(refused.code)
`;

export interface StandInWooOrder {
  id: number;
  status: string;
  total: string;
  gateway: string;
  paid?: boolean;
  hours?: number;
}

export function defineWooStore(python: string, backendEnvironment: BackendEnvironment, address: string, label: string, orders: StandInWooOrder[]): void {
  run(python, ['-c', wooStore, address, label, JSON.stringify(orders)], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The WooCommerce store');
}

export function changeWooOrder(python: string, backendEnvironment: BackendEnvironment, address: string, order: number, changes: { status?: string; paid?: boolean }): void {
  run(python, ['-c', wooOrder, address, String(order), JSON.stringify(changes)], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The WooCommerce order');
}

/** Returns the status with which the API answered the delivery. */
export function sendWooWebhook(python: string, backendEnvironment: BackendEnvironment, url: string, address: string, topic: string, order: number, secret: string): number {
  const env = { ...neutralEnvironment(), ...backendEnvironment, CONNECT_E2E_WEBHOOK_SECRET: secret };
  return Number(run(python, ['-c', wooWebhook, url, address, topic, String(order)], { cwd: backendRoot, env }, 'The WooCommerce webhook').trim().split(/\r?\n/).at(-1));
}

// Makes up a store at the stand-in Salla (021-B2.1) of the given type, with its orders, each
// created and last changed the given hours ago.
const sallaStore = `
import json, sys
from datetime import datetime, timedelta, timezone
from app.config import Settings
from app.services.connectors import build_providers
store_id, label, kind, orders = sys.argv[1], sys.argv[2], sys.argv[3], json.loads(sys.argv[4])
stand_in = build_providers(Settings())["synthetic_salla"]
now = datetime.now(timezone.utc)
stand_in.define_store(store_id, name=label, kind=kind or None)
for order in orders:
    at = now - timedelta(hours=order.get("hours", 1))
    stand_in.add_order(store_id, order["id"], created_at=at, updated_at=at, slug=order.get("slug", "completed"), method=order.get("method", "credit_card"))
print("defined")
`;

export interface StandInSallaOrder {
  id: number;
  slug?: string;
  method?: string;
  hours?: number;
}

export function defineSallaStore(python: string, backendEnvironment: BackendEnvironment, storeId: string, label: string, kind: string, orders: StandInSallaOrder[]): void {
  run(python, ['-c', sallaStore, storeId, label, kind, JSON.stringify(orders)], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The Salla store');
}

// Makes up a store at the stand-in Zid (021-B2.2), in Riyadh time, with its orders, each created
// and last changed the given hours ago.
const zidStore = `
import json, sys
from datetime import datetime, timedelta, timezone
from app.config import Settings
from app.services.connectors import build_providers
store_id, label, orders = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
stand_in = build_providers(Settings())["synthetic_zid"]
now = datetime.now(timezone.utc)
stand_in.define_store(store_id, title=label)
for order in orders:
    at = now - timedelta(hours=order.get("hours", 1))
    stand_in.add_order(store_id, order["id"], created_at=at, updated_at=at, status=order.get("status", "paid"), method=order.get("method", "zidpay"))
print("defined")
`;

export interface StandInZidOrder {
  id: number;
  status?: string;
  method?: string;
  hours?: number;
}

export function defineZidStore(python: string, backendEnvironment: BackendEnvironment, storeId: string, label: string, orders: StandInZidOrder[]): void {
  run(python, ['-c', zidStore, storeId, label, JSON.stringify(orders)], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The stand-in Zid store');
}

// Makes up an ad account at the stand-in Meta ads provider, in Cairo time and Egyptian pounds,
// with its campaigns, ad sets and ads; an ad spends the same every day from its first day on.
const adAccount = `
import json, sys
from datetime import date
from app.config import Settings
from app.services.connectors import build_providers
account, label, objects = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
stand_in = build_providers(Settings())["synthetic_meta_ads"]
stand_in.define_account(account, currency="EGP", zone="Africa/Cairo", name=label)
for item in objects:
    first = date.fromisoformat(item.pop("first")) if item.get("first") else None
    stand_in.define_object(account, item.pop("id"), item.pop("level"), first=first, **item)
print("defined")
`;

export interface StandInAdObject {
  id: string;
  level: 'campaign' | 'adset' | 'ad';
  name: string;
  campaign?: string;
  adset?: string;
  first?: string;
  spend?: string;
  impressions?: number;
  clicks?: number;
}

export function defineAdAccount(python: string, backendEnvironment: BackendEnvironment, account: string, label: string, objects: StandInAdObject[]): void {
  run(python, ['-c', adAccount, account, label, JSON.stringify(objects)], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The ad account');
}

// Brings a schedule's next run to the past, as if its hour had come: the report worker only runs
// schedules that are due, and a new one first runs at its next slot (016-C, D10).
const dueSchedule = `
import sys
from sqlalchemy import text
from app.config import Settings
from app.database import create_database_engine
engine = create_database_engine(Settings())
try:
    with engine.begin() as connection:
        changed = connection.execute(
            text("UPDATE report_schedules SET next_run_at = now() - interval '1 minute' WHERE id = :id AND status = 'active'"),
            {"id": sys.argv[1]},
        ).rowcount
finally:
    engine.dispose()
print(changed)
`;

export function makeScheduleDue(python: string, backendEnvironment: BackendEnvironment, scheduleId: string): void {
  const changed = run(python, ['-c', dueSchedule, scheduleId], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'Making the schedule due').trim();
  if (changed !== '1') throw new Error(`No active schedule ${scheduleId} was made due.`);
}

/** Runs one pass of the offboarding worker, which builds the copies of closing agencies (017-B). */
export function runOffboardingWorker(python: string, backendEnvironment: BackendEnvironment): string {
  return run(python, ['-m', 'app.offboarding_worker'], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The offboarding worker');
}

// The operator registers prices with Paddle's own IDs (python -m app.agency_billing), which reads
// each price from Paddle. The journeys register two made-up prices of the development plan in the
// disposable database instead, once per run, so that no call reaches Paddle.
const billingPrices = `
import secrets
import string
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import Settings
from app.database import create_database_engine
from app.models.billing import BillingPrice
from app.models.saas import SaasPlan
engine = create_database_engine(Settings())
alphabet = string.ascii_lowercase + string.digits
try:
    with Session(engine) as session:
        plan = session.scalar(select(SaasPlan).where(SaasPlan.key == "development"))
        for interval, cents in (("month", 4900), ("year", 49000)):
            offered = select(BillingPrice).where(
                BillingPrice.plan_id == plan.id, BillingPrice.billing_interval == interval, BillingPrice.offered.is_(True)
            )
            if session.scalar(offered) is None:
                made_up = "pri_" + "".join(secrets.choice(alphabet) for _ in range(26))
                session.add(BillingPrice(plan_id=plan.id, provider="paddle", provider_price_id=made_up, currency="USD", amount_cents=cents, billing_interval=interval))
        session.commit()
finally:
    engine.dispose()
print("prices-ok")
`;

/** Offers a monthly and a yearly price of the development plan, unless they are offered already. */
export function offerBillingPrices(python: string, backendEnvironment: BackendEnvironment): void {
  const done = run(python, ['-c', billingPrices], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'Offering the prices');
  if (!done.includes('prices-ok')) throw new Error('The prices were not offered.');
}

/** Runs one pass of the report worker (016-C): due schedules are built and their recipients told. */
export function runReportWorker(python: string, backendEnvironment: BackendEnvironment): string {
  return run(python, ['-m', 'app.report_worker'], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The report worker');
}

/** Runs one pass of the attribution worker (008-B): conversions, credit and its publication. */
export function runAttributionWorker(python: string, backendEnvironment: BackendEnvironment): string {
  return run(python, ['-m', 'app.attribution_worker'], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The attribution worker');
}

/** Runs one pass of the connector worker: removals, the schedule and the queued reads. Returns its counts. */
export function runConnectorWorker(python: string, backendEnvironment: BackendEnvironment): string {
  return run(python, ['-m', 'app.connector_worker'], { cwd: backendRoot, env: { ...neutralEnvironment(), ...backendEnvironment } }, 'The connector worker');
}
