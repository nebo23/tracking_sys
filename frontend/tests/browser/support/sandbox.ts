// npm run sandbox: a throwaway copy of the whole application to try by hand. It starts the
// disposable stack and prepares an agency with a few clients and connected sample accounts, so
// the screens have something to show. While it runs it delivers queued mail, prints each captured
// message (a verification code or a link can be read here) and runs the connector worker, so a
// requested sync or removal is carried out. Ctrl+C removes everything again.
//
// Everything is synthetic. The sample providers keep made-up accounts in files and contact nobody.
//
// npm run sandbox:google (the flag --google) also switches on Google sign-in, for the owner's own
// smoke test (D-022): see the frontend guide for the redirect address its Web client must list.
import { randomBytes } from 'node:crypto';

import { registered, send, signedIn, withAgency, type Person } from './api.ts';
import { capturedMail } from './mail.ts';
import { deliverMail, runConnectorWorker, stack, startStack } from './stack.ts';
import { inviteAs, standInAccount, withClient, withConnection } from './tenants.ts';

const google = process.argv.slice(2).includes('--google');
const running = await startStack((line) => console.log(`- ${line}`), { google });
process.env.CONNECT_E2E_PYTHON = running.python;
process.env.CONNECT_E2E_BACKEND = JSON.stringify(running.backendEnvironment);

// A person of this run only: the password is random and is gone when the sandbox stops.
const owner: Person = { name: 'Mona Hassan', email: 'mona@sandbox.example.test', password: `sandbox-${randomBytes(8).toString('hex')}` };

async function prepare(): Promise<void> {
  console.log('- Preparing an agency with clients and sample accounts');
  await registered(owner);
  const agencyId = await withAgency(owner, 'Lumen Studio');
  // One sign-in for the whole preparation: the API limits how often an account signs in.
  const session = await signedIn(owner);
  const olive = await withClient(session, agencyId, 'Olive & Thyme');
  const cedar = await withClient(session, agencyId, 'Cedar Fitness');
  await withClient(session, agencyId, 'Nile Home');
  await withConnection(session, agencyId, olive, standInAccount('@olive.thyme'));
  await withConnection(session, agencyId, olive, standInAccount('Olive & Thyme Kitchen', 'synthetic_youtube'));
  await withConnection(session, agencyId, cedar, standInAccount('@cedar.fitness', 'synthetic_instagram'));
  await inviteAs(session, agencyId, 'youssef@sandbox.example.test', 'analyst', [{ client_id: olive, can_view_financials: true }]);
  await send('POST /auth/logout', undefined, session);
  runConnectorWorker(running.python, running.backendEnvironment);
}

let stopping = false;
const stop = (code = 0) => {
  if (stopping) return;
  stopping = true;
  console.log('\nStopping and removing the disposable data');
  running.stop();
  process.exit(code);
};
process.on('SIGINT', () => stop());
process.on('SIGTERM', () => stop());

try {
  await prepare();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  stop(1);
}

// With Google on, the owner is told which redirect address the Web client must list.
const googleNote = google
  ? `
Google sign-in is on, for your own smoke test. It uses the Web client in the ignored .env, whose
authorized redirect URIs must include ${stack.apiOrigin}/auth/google/callback. Only choosing
Google contacts Google, and the account it creates is removed with the sandbox.
`
  : '';

console.log(`
Connect is running at ${stack.webOrigin} on disposable data. Press Ctrl+C to stop and remove it.

  Sign in as   ${owner.email}
  Password     ${owner.password}

The agency "Lumen Studio" has three clients, three connected sample accounts and one invitation.
A new sample account cannot be connected by hand: its provider's consent page exists only in the
browser journeys. Everything else works, and mail is printed here as it is captured.
${googleNote}`);

const shown = new Set<string>(capturedMail().map((mail) => mail.file));
const timer = setInterval(() => {
  try {
    deliverMail(running.python, running.backendEnvironment);
    for (const message of capturedMail().filter((mail) => !shown.has(mail.file))) {
      shown.add(message.file);
      console.log(`--- mail to ${message.to}: ${message.subject}\n${message.body}\n`);
    }
    runConnectorWorker(running.python, running.backendEnvironment);
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
  }
}, 4000);
process.on('exit', () => clearInterval(timer));
