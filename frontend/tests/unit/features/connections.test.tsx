import { focusManager } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent, { type UserEvent } from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { clientKey } from '@/api/clients';
import { preferences } from '@/app/preferences';
import { pendingConnection } from '@/features/connections/pendingConnection';
import { goTo } from '@/lib/browser';

import { enter, everythingStored } from '../support/actions';
import { agency, asRole, client, connection, connectionsPath, coverage, empty, fakeApi, json, otherClient, providerCatalog, refused, session, withClients } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

// Leaving the application for a provider is recorded instead of done.
vi.mock('@/lib/browser', async (original) => ({ ...(await original<typeof import('@/lib/browser')>()), goTo: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-11-26T12:00:00Z') });
});
afterEach(() => {
  vi.useRealTimers();
  forgetEverything();
});

const base = `/agencies/${agency.id}/clients/${client.id}/connections`;
const one = `${base}/${connection().id}`;
const quiet = { state: 'idle', kind: null, reason: null, next_attempt_at: null };
type Routes = Parameters<typeof fakeApi>[0];

/** The client with the given connections, each with the same coverage unless a test replaces it. */
const serving = (connections: unknown[], given: Record<string, unknown> = {}, more: Routes = {}): Routes => ({
  ...withClients([client], { [client.id]: connections }),
  [`GET ${one}/coverage`]: json(200, coverage(given)),
  ...more,
});

const card = async (name = 'Sample provider') => within((await screen.findByRole('heading', { name, level: 2 })).closest('article') as HTMLElement);

const run = (state: string, kind: string | null = 'incremental', reason: string | null = null, next: string | null = null) => ({
  state,
  kind,
  reason,
  next_attempt_at: next,
});

/** One stream as the coverage returns it: complete over thirty days unless a test says otherwise. */
const stream = (name: string, given: Record<string, unknown> = {}) => ({
  stream: name,
  state: 'complete',
  covered_from: '2026-10-27T00:00:00Z',
  complete_through: '2026-11-25T00:00:00Z',
  history_limit_days: 30,
  sync: quiet,
  ...given,
});

/** The streams of a channel as the stand-in YouTube declares them: a snapshot, two years of days, and video totals. */
const channel = (given: Partial<Record<'channel' | 'channel_daily' | 'video_totals', Record<string, unknown>>> = {}) => ({
  streams: [
    stream('channel', { history_limit_days: 1, covered_from: '2026-11-25T00:00:00Z', complete_through: '2026-11-26T00:00:00Z', ...given.channel }),
    stream('channel_daily', { history_limit_days: 730, ...given.channel_daily }),
    stream('video_totals', { history_limit_days: 1, covered_from: '2026-11-25T00:00:00Z', complete_through: '2026-11-26T00:00:00Z', ...given.video_totals }),
  ],
});

const accepted = (kind: string, name: string, status = 'queued') => json(202, { run_id: 'r1', kind, status, stream: name });

/** An answer the test gives later, to look at the page while the request is on its way. */
function later() {
  let release: (answer: Response) => void = () => undefined;
  const answer = (() => new Promise<Response>((resolve) => (release = resolve))) as unknown as () => Response;
  return { answer, release: (response: Response) => release(response) };
}

const openSync = async (user: UserEvent, name = 'Sample provider') => {
  await user.click((await card(name)).getByRole('button', { name: 'Sync' }));
  return within(await screen.findByRole('dialog', { name: `Sync ${name}` }));
};

/** Chooses older history of the channel's days and types the days. */
async function olderDays(user: UserEvent, dialog: ReturnType<typeof within>, text: string) {
  await user.click(dialog.getByRole('radio', { name: /^Channel days/ }));
  await user.click(dialog.getByRole('radio', { name: /^Older history/ }));
  const days = dialog.getByRole('textbox', { name: 'Days of older history' });
  if (text !== '') await enter(user, days, text);
  return days;
}

describe('a connected account', () => {
  it('shows what it is, whether it works and how much is stored', async () => {
    fakeApi(serving([connection()]));
    openApp(connectionsPath);

    const account = await card();
    expect(account.getByText('@olive.thyme')).toBeInTheDocument();
    expect(account.getByText('Connected')).toBeInTheDocument();
    expect(await account.findByText('3 hours ago')).toBeInTheDocument();
    expect(account.getByText('Fresh')).toBeInTheDocument();
    expect(account.getByText('Account days')).toBeInTheDocument();
    expect(account.getByText('Complete')).toBeInTheDocument();
    expect(account.getByRole('img', { name: 'Oct 27, 2026 to Nov 25, 2026' })).toBeInTheDocument();
    expect(account.getByRole('img', { name: '38 of 100 used today' })).toBeInTheDocument();
    // Nothing is running, so the latest run is not mentioned.
    expect(account.queryByText('Latest sync')).not.toBeInTheDocument();
  });

  it.each([
    ['stale', 'Stale'],
    ['never_synced', 'Not synced'],
  ])('says when its data is %s, and never calls it fresh', async (freshness, word) => {
    fakeApi(serving([connection()], { freshness, last_successful_sync_at: freshness === 'stale' ? '2026-11-22T09:00:00Z' : null }));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText(word)).toBeInTheDocument();
    expect(account.queryByText('Fresh')).not.toBeInTheDocument();
  });

  it('names a stream it does not know by the API\'s own word, and shows no range for one that was never read', async () => {
    const streams = [
      { stream: 'something_new', state: 'not_synced', covered_from: null, complete_through: null, history_limit_days: 30, sync: quiet },
      { stream: 'media', state: 'partial', covered_from: '2026-11-01T00:00:00Z', complete_through: '2026-11-20T00:00:00Z', history_limit_days: 730, sync: quiet },
    ];
    fakeApi(serving([connection()], { streams }));
    openApp(connectionsPath);

    const account = await card();
    expect(await account.findByText('something_new')).toBeInTheDocument();
    expect(account.getByText('Posts and reels')).toBeInTheDocument();
    expect(account.getByText('Partial')).toBeInTheDocument();
    expect(account.getAllByRole('img', { name: / to / })).toHaveLength(1);
  });

  it.each([
    [{ state: 'queued', kind: 'incremental', reason: null, next_attempt_at: null }, 'Waiting to start', null],
    [{ state: 'running', kind: 'incremental', reason: null, next_attempt_at: null }, 'Reading now', null],
    [{ state: 'delayed', kind: 'incremental', reason: 'rate_limited', next_attempt_at: '2026-11-26T14:00:00Z' }, 'Delayed', 'The provider asked Connect to slow down.'],
    [{ state: 'budget_stopped', kind: 'incremental', reason: 'budget_exhausted', next_attempt_at: '2026-11-27T00:00:00Z' }, 'Paused for today', "Today's allowance for this account is used."],
    [{ state: 'failed', kind: 'incremental', reason: 'forbidden', next_attempt_at: null }, 'Failed', 'The provider refused the request.'],
  ])('says what the latest run is doing ($0.state)', async (sync, word, why) => {
    fakeApi(serving([connection()], { sync }));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText('Latest sync')).toBeInTheDocument();
    expect(account.getByText(word)).toBeInTheDocument();
    if (why) expect(account.getByText(why, { exact: false })).toBeInTheDocument();
    if (sync.next_attempt_at) expect(account.getByText(/Next attempt:/)).toBeInTheDocument();
  });

  it('says why the allowance of the day is used up', async () => {
    const cost = { ...coverage().cost, consumed: 100, remaining: 0, state: 'exhausted', reason: 'connection_allocation' };
    fakeApi(serving([connection()], { cost }));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText('This account has used its allowance for today.')).toBeInTheDocument();
    expect(account.getByRole('img', { name: '100 of 100 used today' })).toHaveClass('c-meter--danger');
  });

  it('shows one allowance for each of a provider\'s limits', async () => {
    const bucket = (name: string, consumed: number, allocation: number) => ({
      bucket: name,
      unit: 'unit',
      period_start: '2026-11-26T08:00:00Z',
      consumed,
      allocation,
      remaining: allocation - consumed,
      state: 'available',
    });
    const cost = { ...coverage().cost, buckets: [bucket('youtube_data', 12, 100), bucket('youtube_analytics', 3, 30)] };
    fakeApi(serving([connection({ provider: 'youtube' })], { cost }));
    openApp(connectionsPath);
    const account = await card('YouTube');
    expect(await account.findByRole('img', { name: '12 of 100 used today' })).toBeInTheDocument();
    expect(account.getByRole('img', { name: '3 of 30 used today' })).toBeInTheDocument();
  });

  it('says so when its coverage could not be read, and still shows the account', async () => {
    fakeApi(serving([connection()], {}, { [`GET ${one}/coverage`]: refused(403, 'access_denied') }));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByRole('alert')).toHaveTextContent('Only an owner or admin of the agency can do this.');
    expect(account.getByText('Connected')).toBeInTheDocument();
  });
});

describe('an account that stopped', () => {
  const stopped = (reason: string) =>
    connection({ provider: 'youtube', status: 'reconnect_required', status_reason: reason, actions: { reconnect: true, disconnect: true } });

  it.each([
    ['credential_expired', 'YouTube no longer accepts this connection'],
    ['provider_revoked', 'Access was removed at YouTube'],
    ['a_reason_added_later', 'YouTube no longer accepts this connection'],
  ])('says why (%s) and offers one action', async (reason, sentence) => {
    fakeApi(serving([stopped(reason)], { status: 'reconnect_required', freshness: 'stale' }));
    openApp(connectionsPath);
    const account = await card('YouTube');
    expect(account.getByText('Reconnect needed')).toBeInTheDocument();
    expect(account.getByText(sentence)).toBeInTheDocument();
    expect(account.getByText('Stored data stays available. New data stops until you reconnect the account.')).toBeInTheDocument();
    expect(account.getByRole('button', { name: 'Reconnect' })).toBeInTheDocument();
    // A state of the page is read in its place; it is not announced as news on every visit.
    expect(account.queryByRole('alert')).not.toBeInTheDocument();
    expect(account.queryByRole('button', { name: 'Sync now' })).not.toBeInTheDocument();
  });

  it('tells a person who cannot reconnect who can', async () => {
    const forMember = { ...stopped('credential_expired'), actions: { reconnect: false, disconnect: false } };
    fakeApi(asRole('analyst', serving([forMember], { status: 'reconnect_required' })));
    openApp(connectionsPath);
    const account = await card('YouTube');
    expect(account.getByText('Stored data stays available. New data stops until an owner or admin reconnects the account.')).toBeInTheDocument();
    expect(account.queryByRole('button')).not.toBeInTheDocument();
  });

  it('reconnects a provider that needs nothing more with one request, and goes where the API says', async () => {
    const instagram = connection({ provider: 'instagram', status: 'reconnect_required', actions: { reconnect: true, disconnect: true } });
    const server = fakeApi(
      serving([instagram], { status: 'reconnect_required' }, { [`POST ${one}/reconnect`]: json(200, { authorization_url: 'https://provider.example/authorize?state=abc' }) }),
    );
    const user = userEvent.setup();
    openApp(connectionsPath);

    await user.click((await card('Instagram')).getByRole('button', { name: 'Reconnect' }));

    await waitFor(() => expect(goTo).toHaveBeenCalledWith('https://provider.example/authorize?state=abc'));
    expect(server.sent(`POST ${one}/reconnect`)[0]?.headers.get('X-CSRF-Token')).toBe(session.csrf_token);
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id });
  });

  it('asks for the account holder\'s approval again before reconnecting a provider that needs it', async () => {
    const server = fakeApi(
      serving([stopped('credential_expired')], { status: 'reconnect_required' }, { [`POST ${one}/reconnect`]: json(200, { authorization_url: 'https://accounts.example/o/oauth2' }) }),
    );
    const user = userEvent.setup();
    openApp(connectionsPath);

    await user.click((await card('YouTube')).getByRole('button', { name: 'Reconnect' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Reconnect YouTube' }));
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(await dialog.findByText('Tick the box to give this approval before you continue.')).toBeInTheDocument();
    expect(server.sent(`POST ${one}/reconnect`)).toHaveLength(0);

    await user.click(dialog.getByRole('checkbox', { name: /approve the agency/ }));
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));

    await waitFor(() => expect(goTo).toHaveBeenCalledWith('https://accounts.example/o/oauth2'));
    expect(server.sent(`POST ${one}/reconnect`)[0]?.body).toEqual({ agent_approval: { approved: true, disclosure: 'dev-agent-approval-1' } });
  });

  it('asks for the approval version the catalog names when reconnecting (H1)', async () => {
    const server = fakeApi({
      ...serving([stopped('credential_expired')], { status: 'reconnect_required' }, { [`POST ${one}/reconnect`]: json(200, { authorization_url: 'https://accounts.example/o/oauth2' }) }),
      [`GET /agencies/${agency.id}/clients/${client.id}/connection-providers`]: json(
        200,
        providerCatalog({ youtube: { requirements: { account: null, approval: 'owner-text-2', account_types: [] } } }),
      ),
    });
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click((await card('YouTube')).getByRole('button', { name: 'Reconnect' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Reconnect YouTube' }));
    await user.click(dialog.getByRole('checkbox', { name: /approve the agency/ }));
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(`POST ${one}/reconnect`)).toHaveLength(1));
    expect(server.sent(`POST ${one}/reconnect`)[0]?.body).toEqual({ agent_approval: { approved: true, disclosure: 'owner-text-2' } });
  });

  it('shows an account that is being removed, with the date its data is gone, and no way to use it', async () => {
    const leaving = connection({
      status: 'disconnecting',
      status_reason: 'user_requested',
      actions: { reconnect: false, disconnect: false },
      disconnect: {
        requested_at: '2026-11-26T11:00:00Z',
        completed_at: null,
        revocation: 'pending',
        secret_destruction: 'pending',
        data_purge: 'pending',
        purge_due_at: '2026-11-29T11:00:00Z',
        deadline_met: null,
      },
    });
    fakeApi(serving([leaving], { status: 'disconnecting' }));
    openApp(connectionsPath);
    const account = await card();
    expect(account.getByText('Disconnecting')).toBeInTheDocument();
    expect(account.getByText('This account is being disconnected')).toBeInTheDocument();
    expect(account.getByText(/Its stored data is removed by/)).toHaveTextContent('Nov 29, 2026');
    expect(account.queryByRole('button')).not.toBeInTheDocument();
  });

  it('lists accounts that were disconnected apart, with what became of them', async () => {
    const gone = (id: string, revocation: string) =>
      connection({
        id,
        provider: 'instagram',
        account: null,
        status: 'disconnected',
        actions: { reconnect: false, disconnect: false },
        disconnect: {
          requested_at: '2026-11-20T11:00:00Z',
          completed_at: '2026-11-21T11:00:00Z',
          revocation,
          secret_destruction: 'done',
          data_purge: 'done',
          purge_due_at: '2026-11-23T11:00:00Z',
          deadline_met: true,
        },
      });
    fakeApi(serving([gone('d8', 'unsupported'), gone('d9', 'failed')]));
    openApp(connectionsPath);

    const past = within((await screen.findByRole('heading', { name: 'Past connections' })).closest('section') as HTMLElement);
    expect(past.getAllByRole('row')).toHaveLength(3);
    expect(past.getByText('Data removed')).toBeInTheDocument();
    expect(past.getByText("Data removed. Remove Connect's access in the provider's settings.")).toBeInTheDocument();
    // With nothing live, the page still invites the first connection.
    expect(screen.getByRole('heading', { name: 'Connect the first account' })).toBeInTheDocument();
  });
});

describe('what a person may do with a connection', () => {
  it('asks which data to read, sends the token, and says the run waits rather than calling it done (A1-03)', async () => {
    const server = fakeApi(serving([connection()], {}, { [`POST ${one}/sync`]: accepted('incremental', 'account') }));
    const user = userEvent.setup();
    openApp(connectionsPath);

    const dialog = await openSync(user);
    expect(dialog.getByRole('radio', { name: /^Account days/ })).toBeChecked();
    expect(dialog.getByRole('radio', { name: /^New data/ })).toBeChecked();
    expect(dialog.queryByRole('textbox')).not.toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));

    const account = await card();
    expect(await account.findByRole('status')).toHaveTextContent(
      'A read of new data was requested for Account days. It is waiting to start. New figures appear here when it finishes.',
    );
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    const [sent] = server.sent(`POST ${one}/sync`);
    expect(sent?.body).toEqual({ kind: 'incremental', stream: 'account' });
    expect(sent?.headers.get('X-CSRF-Token')).toBe(session.csrf_token);
  });

  it('disconnects only after the person has ticked that it cannot be undone', async () => {
    let listed = [connection()];
    const server = fakeApi(
      serving([], {}, {
        [`GET ${base}`]: () => json(200, listed),
        [`POST ${one}/disconnect`]: () => {
          listed = [];
          return json(202, connection({ status: 'disconnecting' }));
        },
      }),
    );
    const user = userEvent.setup();
    openApp(connectionsPath);

    await user.click((await card()).getByRole('button', { name: 'Disconnect' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Disconnect Sample provider (@olive.thyme)?' }));
    await user.click(dialog.getByRole('button', { name: 'Disconnect' }));
    expect(await dialog.findByText('Tick the box to confirm.')).toBeInTheDocument();
    expect(dialog.getByRole('checkbox')).toHaveFocus();
    expect(server.sent(`POST ${one}/disconnect`)).toHaveLength(0);

    await user.click(dialog.getByRole('checkbox', { name: 'I understand that this cannot be undone' }));
    await user.click(dialog.getByRole('button', { name: 'Disconnect' }));

    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(server.sent(`POST ${one}/disconnect`)).toHaveLength(1);
    expect(await screen.findByRole('heading', { name: 'Connect the first account' })).toBeInTheDocument();
  });

  it('keeps the account when the person chooses to', async () => {
    const server = fakeApi(serving([connection()], {}, { [`POST ${one}/disconnect`]: empty() }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click((await card()).getByRole('button', { name: 'Disconnect' }));
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Keep connected' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(server.sent(`POST ${one}/disconnect`)).toHaveLength(0);
  });

  it.each(['analyst', 'client_viewer'] as const)('lets a %s read the accounts and change nothing', async (role) => {
    const readOnly = connection({ actions: { reconnect: false, disconnect: false } });
    fakeApi(asRole(role, serving([readOnly])));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText('Fresh')).toBeInTheDocument();
    expect(account.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Connect account' })).not.toBeInTheDocument();
  });

  it('tells a person who cannot connect who can, when nothing is connected', async () => {
    fakeApi(asRole('analyst', serving([])));
    openApp(connectionsPath);
    expect(await screen.findByText('No account is connected for Olive & Thyme yet. An owner or admin of the agency can connect one.')).toBeInTheDocument();
  });
});

describe('form, booking and CRM accounts (W3, D-138 4.8)', () => {
  const typeform = connection({ id: 'd2222222-2222-4222-8222-222222222222', provider: 'typeform', account: { external_account_id: 'TFACCOUNT1', label: 'Olive forms' } });
  const calendly = connection({
    id: 'd3333333-3333-4333-8333-333333333333',
    provider: 'calendly',
    account: { external_account_id: 'KITUSER0000000001', label: 'Olive calls' },
    status: 'reconnect_required',
    actions: { reconnect: true, disconnect: true },
  });
  const highlevel = connection({ id: 'd4444444-4444-4444-8444-444444444444', provider: 'gohighlevel', account: { external_account_id: 'Loc0000000001', label: 'Olive sales' } });
  const three = [connection(), typeform, calendly, highlevel];
  const section = async (name = 'Form, booking and CRM accounts') => within(await screen.findByRole('region', { name }));
  const row = (region: ReturnType<typeof within>, text: string) => within(region.getAllByRole('row').find((item: HTMLElement) => item.textContent?.includes(text)) as HTMLElement);

  it('leave the account grid for a section of their own, with the tab that uses each', async () => {
    const server = fakeApi(serving(three));
    openApp(connectionsPath);

    const accounts = await section();
    expect(accounts.getAllByRole('row')).toHaveLength(4);
    const forms = row(accounts, 'Olive forms');
    expect(forms.getByText('Typeform')).toBeInTheDocument();
    expect(forms.getByText('Connected')).toBeInTheDocument();
    expect(forms.getByRole('link', { name: 'Forms' })).toHaveAttribute('href', `${connectionsPath.replace('/connections', '/integrations')}?tab=forms`);
    const calls = row(accounts, 'Olive calls');
    expect(calls.getByText('Reconnect needed')).toBeInTheDocument();
    expect(calls.getByRole('link', { name: 'Bookings and CRM' })).toHaveAttribute('href', `${connectionsPath.replace('/connections', '/integrations')}?tab=bookings`);
    expect(row(accounts, 'Olive sales').getByRole('link', { name: 'Bookings and CRM' })).toBeInTheDocument();
    // The grid keeps the account whose data Connect reads, and only that one.
    expect(await card()).toBeTruthy();
    const grid = screen.getByRole('region', { name: 'Connected accounts' });
    expect(within(grid).getAllByRole('article')).toHaveLength(1);
    for (const name of ['Typeform', 'Calendly', 'HighLevel']) expect(screen.queryByRole('heading', { name, level: 2 })).not.toBeInTheDocument();
    // These accounts have no streams of their own: no coverage is read for them.
    await waitFor(() => expect(server.sent(`GET ${one}/coverage`).length).toBeGreaterThan(0));
    for (const item of [typeform, calendly, highlevel]) expect(server.sent(`GET ${base}/${item.id}/coverage`)).toHaveLength(0);
  });

  it('disconnects one with the existing confirmation', async () => {
    let listed = three;
    const server = fakeApi(
      serving([], {}, {
        [`GET ${base}`]: () => json(200, listed),
        [`POST ${base}/${typeform.id}/disconnect`]: () => {
          listed = [connection(), calendly, highlevel];
          return json(202, { ...typeform, status: 'disconnecting' });
        },
      }),
    );
    const user = userEvent.setup();
    openApp(connectionsPath);

    await user.click(row(await section(), 'Olive forms').getByRole('button', { name: 'Disconnect' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Disconnect Typeform (Olive forms)?' }));
    await user.click(dialog.getByRole('button', { name: 'Disconnect' }));
    expect(server.sent(`POST ${base}/${typeform.id}/disconnect`)).toHaveLength(0);
    await user.click(dialog.getByRole('checkbox', { name: 'I understand that this cannot be undone' }));
    await user.click(dialog.getByRole('button', { name: 'Disconnect' }));

    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(server.sent(`POST ${base}/${typeform.id}/disconnect`)).toHaveLength(1);
    await waitFor(() => expect(screen.queryByText('Olive forms')).not.toBeInTheDocument());
    expect((await section()).getAllByRole('row')).toHaveLength(3);
  });

  it('reconnects one with one request, and goes where the API says', async () => {
    const server = fakeApi(serving(three, {}, { [`POST ${base}/${calendly.id}/reconnect`]: json(200, { authorization_url: 'https://auth.calendly.com/oauth/authorize?state=abc' }) }));
    const user = userEvent.setup();
    openApp(connectionsPath);

    const calls = row(await section(), 'Olive calls');
    expect(row(await section(), 'Olive forms').queryByRole('button', { name: 'Reconnect' })).not.toBeInTheDocument();
    await user.click(calls.getByRole('button', { name: 'Reconnect' }));

    await waitFor(() => expect(goTo).toHaveBeenCalledWith('https://auth.calendly.com/oauth/authorize?state=abc'));
    expect(server.sent(`POST ${base}/${calendly.id}/reconnect`)).toHaveLength(1);
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id });
  });

  it('shows an account that is being removed without actions', async () => {
    const leaving = { ...typeform, status: 'disconnecting' as const, actions: { reconnect: false, disconnect: false } };
    fakeApi(serving([connection(), leaving, calendly, highlevel]));
    openApp(connectionsPath);

    const accounts = await section();
    const forms = row(accounts, 'Olive forms');
    expect(forms.getByText('Disconnecting')).toBeInTheDocument();
    expect(forms.queryByRole('button')).not.toBeInTheDocument();
    // The others keep what the API allows them.
    expect(row(accounts, 'Olive calls').getByRole('button', { name: 'Disconnect' })).toBeInTheDocument();
  });

  it.each(['analyst', 'client_viewer'] as const)('lets a %s see them, change nothing and open only the tabs it may', async (role) => {
    const readOnly = three.map((item) => ({ ...item, actions: { reconnect: false, disconnect: false } }));
    fakeApi(asRole(role, serving(readOnly)));
    openApp(connectionsPath);

    const accounts = await section();
    expect(accounts.queryByRole('button')).not.toBeInTheDocument();
    expect(accounts.queryByRole('columnheader', { name: 'Actions' })).not.toBeInTheDocument();
    // The Forms tab is for owners and admins: its name is shown without a link.
    const forms = row(accounts, 'Olive forms');
    expect(forms.getByText('Forms')).toBeInTheDocument();
    expect(forms.queryByRole('link')).not.toBeInTheDocument();
    expect(row(accounts, 'Olive calls').getByRole('link', { name: 'Bookings and CRM' })).toBeInTheDocument();
  });

  it('are not drawn when the client has none, and a disconnected one stays with the past connections', async () => {
    const gone = connection({
      ...typeform,
      status: 'disconnected',
      actions: { reconnect: false, disconnect: false },
      disconnect: {
        requested_at: '2026-11-20T11:00:00Z',
        completed_at: '2026-11-21T11:00:00Z',
        revocation: 'done',
        secret_destruction: 'done',
        data_purge: 'done',
        purge_due_at: '2026-11-23T11:00:00Z',
        deadline_met: true,
      },
    });
    fakeApi(serving([connection(), gone]));
    openApp(connectionsPath);

    await card();
    const past = within((await screen.findByRole('heading', { name: 'Past connections' })).closest('section') as HTMLElement);
    expect(past.getByText('Typeform')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Form, booking and CRM accounts' })).not.toBeInTheDocument();
  });

  it('speaks Arabic', async () => {
    preferences.setLanguage('ar');
    fakeApi(serving(three));
    openApp(connectionsPath);

    const accounts = await section('حسابات النماذج والحجوزات وإدارة العملاء');
    expect(accounts.getByRole('columnheader', { name: 'يُستخدم في' })).toBeInTheDocument();
    expect(row(accounts, 'Olive forms').getByRole('link', { name: 'النماذج' })).toBeInTheDocument();
    expect(row(accounts, 'Olive calls').getByRole('link', { name: 'الحجوزات وإدارة العملاء' })).toBeInTheDocument();
    expect(row(accounts, 'Olive calls').getByText('يحتاج إلى إعادة ربط')).toBeInTheDocument();
  });
});

describe('connecting an account', () => {
  const connectRoute = `POST ${base}`;
  const openDialog = async (user: UserEvent) => {
    await user.click(await screen.findByRole('button', { name: 'Connect account' }));
    return within(await screen.findByRole('dialog', { name: 'Connect an account' }));
  };
  const answering = (address = 'https://provider.example/authorize?state=abc') => serving([], {}, { [connectRoute]: json(200, { authorization_url: address }) });

  it('offers the product\'s providers, and no stand-in in an ordinary build', async () => {
    fakeApi(answering());
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    expect(dialog.getAllByRole('radio').map((radio) => (radio as HTMLInputElement).value)).toEqual(['instagram', 'youtube', 'meta_ads', 'shopify', 'woocommerce', 'salla', 'zid']);
    expect(dialog.getByRole('radio', { name: /Instagram/ })).toBeChecked();
  });

  it('sends the provider alone when it needs nothing more, and leaves for the address the API gave', async () => {
    const server = fakeApi(answering());
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));

    await waitFor(() => expect(goTo).toHaveBeenCalledWith('https://provider.example/authorize?state=abc'));
    const [request] = server.sent(connectRoute);
    expect(request?.body).toEqual({ provider: 'instagram' });
    expect(request?.headers.get('X-CSRF-Token')).toBe(session.csrf_token);
    expect(request?.credentials).toBe('include');
    // Only the two identifiers are remembered for the way back, for this tab.
    expect(window.sessionStorage.getItem('connect.pendingConnection')).toBe(JSON.stringify({ agencyId: agency.id, clientId: client.id }));
    expect(everythingStored()).not.toContain('state=abc');
  });

  it('asks for the number of the ad account, and sends it', async () => {
    const server = fakeApi(answering());
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    await user.click(dialog.getByRole('radio', { name: /Meta ads/ }));
    const field = dialog.getByLabelText('Ad account number');

    await enter(user, field, 'my account');
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(await dialog.findByText('Enter the account number: digits only, with or without “act_”.')).toBeInTheDocument();
    expect(field).toHaveFocus();
    expect(server.sent(connectRoute)).toHaveLength(0);

    await user.clear(field);
    await enter(user, field, ' act_1234567890 ');
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(connectRoute)).toHaveLength(1));
    expect(server.sent(connectRoute)[0]?.body).toEqual({ provider: 'meta_ads', account: 'act_1234567890' });
  });

  it('asks for the account holder\'s approval where the provider needs it, and sends its version', async () => {
    const server = fakeApi(answering());
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    await user.click(dialog.getByRole('radio', { name: /YouTube/ }));
    const approval = dialog.getByRole('checkbox', { name: /approve the agency and the people it gives access to Olive & Thyme/ });
    expect(approval).not.toBeChecked();

    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(await dialog.findByText('Tick the box to give this approval before you continue.')).toBeInTheDocument();
    expect(approval).toHaveFocus();
    expect(server.sent(connectRoute)).toHaveLength(0);

    await user.click(approval);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(connectRoute)).toHaveLength(1));
    expect(server.sent(connectRoute)[0]?.body).toEqual({ provider: 'youtube', agent_approval: { approved: true, disclosure: 'dev-agent-approval-1' } });
  });

  const catalogRoute = `GET /agencies/${agency.id}/clients/${client.id}/connection-providers`;

  it('explains a provider that cannot be connected before the click, and never sends it (H1)', async () => {
    const server = fakeApi({
      ...answering(),
      [catalogRoute]: json(
        200,
        providerCatalog({
          youtube: { availability: 'not_enabled', reason: 'switched_off' },
          meta_ads: { availability: 'not_enabled', reason: 'rules_not_current' },
          shopify: { availability: 'plan_limit_reached' },
          woocommerce: { availability: 'not_enabled', reason: 'switched_off' },
          salla: { availability: 'not_enabled', reason: 'switched_off' },
          zid: { availability: 'not_enabled', reason: 'switched_off' },
        }),
      ),
    });
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    // The one that can be connected comes first and is chosen; the others say why not.
    expect(dialog.getAllByRole('radio').map((radio) => (radio as HTMLInputElement).value)).toEqual(['instagram', 'youtube', 'meta_ads', 'shopify', 'woocommerce', 'salla', 'zid']);
    expect(dialog.getByRole('radio', { name: /Instagram/ })).toBeChecked();
    const youtube = dialog.getByRole('radio', { name: /YouTube/ });
    expect(youtube).toBeDisabled();
    expect(youtube).toHaveAccessibleDescription('This server does not offer it yet.');
    expect(dialog.getByRole('radio', { name: /Meta ads/ })).toHaveAccessibleDescription('It waits for a review of the provider\'s terms.');
    expect(dialog.getByRole('radio', { name: /Shopify/ })).toHaveAccessibleDescription('The agency\'s plan allows no more connections.');
    expect(dialog.getByText('Plan limit reached')).toBeInTheDocument();
    expect(dialog.getAllByText('Not available yet')).toHaveLength(5);
    await user.click(youtube);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(connectRoute)).toHaveLength(1));
    expect(server.sent(connectRoute)[0]?.body).toEqual({ provider: 'instagram' });
  });

  it('states the account types and the test-account limit before the person leaves (H1)', async () => {
    fakeApi({ ...answering(), [catalogRoute]: json(200, providerCatalog({ instagram: { availability: 'test_accounts_only' } })) });
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    // Instagram's, and those of Salla and Zid, which connect the owner's own store only (021-B2.1, 021-B2.2).
    expect(dialog.getAllByText('Test accounts only')).toHaveLength(3);
    expect(dialog.getByText('Instagram connects only a Business or Creator account. A personal account cannot be connected.')).toBeInTheDocument();
    expect(dialog.getByText('Until Instagram approves Connect for every account, only accounts added as testers to Connect\'s app can connect.')).toBeInTheDocument();
    await user.click(dialog.getByRole('radio', { name: /Meta ads/ }));
    expect(dialog.queryByText(/Business or Creator account/)).not.toBeInTheDocument();
    expect(dialog.queryByText(/added as testers/)).not.toBeInTheDocument();
  });

  it('sends the approval version the catalog names (H1)', async () => {
    const server = fakeApi({
      ...answering(),
      [catalogRoute]: json(200, providerCatalog({ youtube: { requirements: { account: null, approval: 'owner-text-2', account_types: [] } } })),
    });
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    await user.click(dialog.getByRole('radio', { name: /YouTube/ }));
    await user.click(dialog.getByRole('checkbox', { name: /approve the agency/ }));
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(connectRoute)).toHaveLength(1));
    expect(server.sent(connectRoute)[0]?.body).toEqual({ provider: 'youtube', agent_approval: { approved: true, disclosure: 'owner-text-2' } });
  });

  it('says so when nothing can be connected, and sends nothing (H1)', async () => {
    const off = { availability: 'not_enabled' as const, reason: 'switched_off' as const };
    const server = fakeApi({ ...answering(), [catalogRoute]: json(200, providerCatalog({ instagram: off, youtube: off, meta_ads: off, shopify: off, woocommerce: off, salla: off, zid: off })) });
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    expect(dialog.getByText('No account can be connected here right now.')).toBeInTheDocument();
    expect(dialog.getAllByRole('radio').every((radio) => (radio as HTMLInputElement).disabled)).toBe(true);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(server.sent(connectRoute)).toHaveLength(0);
  });

  it('says so when the catalog cannot be read, and offers nothing that would fail (H1)', async () => {
    const server = fakeApi({ ...answering(), [catalogRoute]: refused(503, 'temporarily_unavailable') });
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    expect(await dialog.findByText('The accounts that can be connected could not be read. Close this and try again.', undefined, { timeout: 15_000 })).toBeInTheDocument();
    expect(dialog.queryAllByRole('radio')).toHaveLength(0);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(server.sent(connectRoute)).toHaveLength(0);
  });

  it('speaks Arabic about what cannot be connected (H1)', async () => {
    preferences.setLanguage('ar');
    fakeApi({ ...answering(), [catalogRoute]: json(200, providerCatalog({ youtube: { availability: 'not_enabled', reason: 'switched_off' } })) });
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click(await screen.findByRole('button', { name: '\u0631\u0628\u0637 \u062d\u0633\u0627\u0628' }));
    const dialog = within(await screen.findByRole('dialog'));
    expect(await dialog.findByText('\u063a\u064a\u0631 \u0645\u062a\u0627\u062d \u0628\u0639\u062f')).toBeInTheDocument();
    expect(dialog.getByText('\u0647\u0630\u0627 \u0627\u0644\u062e\u0627\u062f\u0645 \u0644\u0627 \u064a\u0648\u0641\u0651\u0631\u0647 \u0628\u0639\u062f.')).toBeInTheDocument();
  });

  it.each(['http://provider.example/authorize', 'javascript:alert(1)', '/somewhere'])('goes nowhere when the address is %s', async (address) => {
    fakeApi(answering(address));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(await dialog.findByRole('alert')).toHaveTextContent('The connection could not be completed. Try again.');
    expect(goTo).not.toHaveBeenCalled();
    expect(pendingConnection.get()).toBeNull();
  });

  it.each([
    [404, 'provider_unavailable', 'This kind of account cannot be connected on this server yet.'],
    [503, 'connector_not_configured', 'This kind of account cannot be connected on this server yet.'],
    [403, 'access_denied', 'Only an owner or admin of the agency can do this.'],
    [422, 'invalid_account', 'The account number was not accepted. Check it and try again.'],
  ])('explains a refusal (%i %s) and stays', async (status, code, sentence) => {
    fakeApi(serving([], {}, { [connectRoute]: refused(status, code) }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openDialog(user);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(await dialog.findByRole('alert', undefined, { timeout: 15_000 })).toHaveTextContent(sentence);
    expect(goTo).not.toHaveBeenCalled();
  });
});

describe('coming back from a provider', () => {
  const started = () => pendingConnection.set({ agencyId: agency.id, clientId: client.id });

  it('returns to the client that was being connected and says the account is connected, once', async () => {
    started();
    fakeApi(serving([connection()]));
    openApp(`/connections/complete?result=connected&connection_id=${connection().id}`);

    expect(await screen.findByText('The account is connected.')).toBeInTheDocument();
    expect(screen.getByText('The first sync is running. Data appears here when it finishes.')).toBeInTheDocument();
    await waitFor(() => expect(window.location.pathname).toBe(connectionsPath));
    // The outcome leaves the address, so a reload or a shared link does not repeat it.
    await waitFor(() => expect(window.location.search).toBe(''));
    expect(pendingConnection.get()).toBeNull();
  });

  it('says a reconnected account is connected again', async () => {
    started();
    fakeApi(serving([connection()]));
    openApp(`/connections/complete?result=reconnected&connection_id=${connection().id}`);
    expect(await screen.findByText('The account is connected again.')).toBeInTheDocument();
  });

  it.each([
    ['connection_cancelled', 'The connection was cancelled at the provider.'],
    ['account_mismatch', 'You signed in with a different account. Reconnect with the account that was connected before.'],
    ['account_already_connected', 'This account is already connected to this client.'],
    ['connection_denied', 'This connection was started by another session. Start it again from here.'],
  ])('explains %s in the client\'s connections', async (code, sentence) => {
    started();
    fakeApi(serving([]));
    openApp(`/connections/complete?error=${code}`);
    expect(await screen.findByRole('alert')).toHaveTextContent(sentence);
    expect(window.location.pathname).toBe(connectionsPath);
  });

  it('reads nothing but the fixed outcomes from the address', async () => {
    started();
    fakeApi(serving([]));
    openApp('/connections/complete?error=%3Cimg%20src%3Dx%3E&result=owned&connection_id=not-an-id');
    await screen.findByRole('heading', { name: 'Connections', level: 1 });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText(/connected/)).not.toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain('<img src=x>');
  });

  it('ignores an outcome it does not know when no connection was started in this tab', async () => {
    fakeApi(serving([]));
    openApp('/connections/complete?error=made_up&result=owned');
    expect(await screen.findByText('There is no connection to finish here.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('reads only the fixed outcomes from the address of the connections page itself', async () => {
    fakeApi(serving([]));
    openApp(`${connectionsPath}?failed=made_up&outcome=owned&connection=not-an-id`);
    await screen.findByRole('heading', { name: 'Connect the first account' });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText(/is connected/)).not.toBeInTheDocument();
  });

  it('says what happened and offers the clients when no connection was started in this tab', async () => {
    fakeApi(serving([]));
    openApp('/connections/complete?error=connection_cancelled');
    expect(await screen.findByRole('heading', { name: 'Back from the provider', level: 1 })).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('The connection was cancelled at the provider.');
    expect(screen.getByRole('link', { name: 'Go to your clients' })).toBeInTheDocument();
  });

  it('ignores a record that does not hold two identifiers', async () => {
    window.sessionStorage.setItem('connect.pendingConnection', JSON.stringify({ agencyId: '../../account', clientId: client.id }));
    fakeApi(serving([]));
    openApp('/connections/complete?result=connected');
    expect(await screen.findByRole('heading', { name: 'Back from the provider', level: 1 })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/connections/complete');
  });
});

describe('an account authorized but not read yet (A1-01)', () => {
  const unread = (sync: object) => ({
    freshness: 'never_synced',
    last_successful_sync_at: null,
    sync,
    streams: [stream('account', { state: 'not_synced', covered_from: null, complete_through: null, sync })],
  });

  it.each([
    ['queued', run('queued'), 'The first sync is waiting or running. Figures appear here when it finishes; until then nothing is shown as zero.'],
    ['delayed', run('delayed', 'incremental', 'rate_limited', '2026-11-26T14:00:00Z'), 'The first sync is waiting or running. Figures appear here when it finishes; until then nothing is shown as zero.'],
    ['failed', run('failed', 'incremental', 'forbidden'), 'The first sync did not finish. Each data set below says why.'],
    ['idle', quiet, 'No sync is waiting. Use Sync to read the first data.'],
  ])('says the authorization worked and no data is read yet (%s), and asks the API for nothing', async (_state, sync, sentence) => {
    const server = fakeApi(serving([connection({ last_successful_sync_at: null })], unread(sync)));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText('Connected. No data has been read yet.')).toBeInTheDocument();
    expect(account.getByText(sentence)).toBeInTheDocument();
    expect(account.queryByText('Fresh')).not.toBeInTheDocument();
    expect(account.queryByText('Complete')).not.toBeInTheDocument();
    expect(server.requests.filter((sent) => sent.method !== 'GET')).toEqual([]);
  });

  it('tells a person who cannot sync who can', async () => {
    fakeApi(asRole('analyst', serving([connection({ last_successful_sync_at: null })], unread(quiet))));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText('No sync is waiting. An owner or admin of the agency can request one.')).toBeInTheDocument();
    expect(account.queryByRole('button', { name: 'Sync' })).not.toBeInTheDocument();
  });

  it('says nothing of the kind once data has been read', async () => {
    fakeApi(serving([connection()]));
    openApp(connectionsPath);
    const account = await card();
    await account.findByText('Fresh');
    expect(account.queryByText('Connected. No data has been read yet.')).not.toBeInTheDocument();
  });
});

describe('requesting a sync of one stream', () => {
  const youtube = connection({ provider: 'synthetic_youtube' });

  it('sends exactly the data chosen, and no days with a read of new data (A1-02)', async () => {
    const server = fakeApi(serving([youtube], channel(), { [`POST ${one}/sync`]: accepted('incremental', 'channel_daily') }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user, 'Sample YouTube');
    expect(dialog.getByRole('radio', { name: /^Channel(?! days)/ })).toBeChecked();

    await olderDays(user, dialog, '30');
    await user.click(dialog.getByRole('radio', { name: /^New data/ }));
    expect(dialog.queryByRole('textbox', { name: 'Days of older history' })).not.toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));

    await waitFor(() => expect(server.sent(`POST ${one}/sync`)).toHaveLength(1));
    expect(server.sent(`POST ${one}/sync`)[0]?.body).toEqual({ kind: 'incremental', stream: 'channel_daily' });
  });

  it('asks for older history in whole days before the oldest stored day, and reads the coverage again (A1-03)', async () => {
    const server = fakeApi(serving([youtube], channel(), { [`POST ${one}/sync`]: accepted('backfill', 'channel_daily') }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user, 'Sample YouTube');
    const daily = dialog.getByRole('radio', { name: /^Channel days/ });
    expect(daily).toHaveAccessibleName(/Stored Oct 27, 2026 to Nov 25, 2026/);
    expect(daily).toHaveAccessibleName(/History limit: 730 days/);
    expect(dialog.getByRole('radio', { name: /^Channel(?! days)/ })).toHaveAccessibleName(/Latest state only/);

    const days = await olderDays(user, dialog, '');
    expect(days).toHaveValue('');
    expect(days).toHaveAccessibleDescription(
      'A whole number from 1 to 730. Connect reads that many days before Oct 27, 2026, the oldest stored day, and stops where Sample YouTube keeps no older data.',
    );
    await enter(user, days, '30');
    const readBefore = server.sent(`GET ${one}/coverage`).length;
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));

    const account = await card('Sample YouTube');
    expect(await account.findByRole('status')).toHaveTextContent('A read of 30 older days was requested for Channel days. It is waiting to start.');
    expect(server.sent(`POST ${one}/sync`).map((sent) => sent.body)).toEqual([{ kind: 'backfill', stream: 'channel_daily', days: 30 }]);
    await waitFor(() => expect(server.sent(`GET ${one}/coverage`).length).toBeGreaterThan(readBefore));
  });

  it.each([
    ['', 730, 'Enter how many days to read.'],
    ['0', 730, 'Read at least 1 day.'],
    ['-3', 730, 'Use a whole number of days, such as 30.'],
    ['1.5', 730, 'Use a whole number of days, such as 30.'],
    ['1e2', 730, 'Use a whole number of days, such as 30.'],
    ['30 days', 730, 'Use a whole number of days, such as 30.'],
    ['731', 730, 'That is more than this data can reach. Use a number within the range under the field.'],
    ['3651', 5000, 'That is more than this data can reach. Use a number within the range under the field.'],
  ])('sends nothing for the days %j with a limit of %i, and says why (A1-04)', async (text, limit, sentence) => {
    const server = fakeApi(serving([youtube], channel({ channel_daily: { history_limit_days: limit } })));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user, 'Sample YouTube');
    const days = await olderDays(user, dialog, text);
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));

    expect(await dialog.findByText(sentence)).toBeInTheDocument();
    expect(days).toHaveAttribute('aria-invalid', 'true');
    expect(days).toHaveFocus();
    expect(server.sent(`POST ${one}/sync`)).toHaveLength(0);
  });

  it.each([
    ['1', 1, 730],
    ['730', 730, 730],
    ['3650', 3650, 5000],
    ['\u0663\u0660', 30, 730],
  ])('accepts the days %j within a limit of %i (A1-04)', async (text, sent, limit) => {
    const server = fakeApi(serving([youtube], channel({ channel_daily: { history_limit_days: limit } }), { [`POST ${one}/sync`]: accepted('backfill', 'channel_daily') }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user, 'Sample YouTube');
    await olderDays(user, dialog, text);
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));
    await waitFor(() => expect(server.sent(`POST ${one}/sync`)).toHaveLength(1));
    expect(server.sent(`POST ${one}/sync`)[0]?.body).toEqual({ kind: 'backfill', stream: 'channel_daily', days: sent });
  });

  it('offers older history only where a stored range can be extended (A1-05)', async () => {
    const streams = [
      stream('channel', { history_limit_days: 1 }),
      stream('channel_daily', { state: 'not_synced', covered_from: null, complete_through: null, history_limit_days: 730 }),
    ];
    fakeApi(serving([youtube], { streams }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user, 'Sample YouTube');

    const older = dialog.getByRole('radio', { name: /^Older history/ });
    expect(older).toBeDisabled();
    expect(older).toHaveAccessibleDescription('This data keeps only its latest state, so it has no older history to read.');
    await user.click(dialog.getByRole('radio', { name: /^Channel days/ }));
    expect(dialog.getByRole('radio', { name: /^Channel days/ })).toHaveAccessibleName(/Nothing stored yet/);
    expect(older).toBeDisabled();
    expect(older).toHaveAccessibleDescription('Older history can be read once the first sync of this data has finished.');
    expect(dialog.queryByRole('textbox')).not.toBeInTheDocument();
  });

  it('keeps a sync_required answer actionable when the stored range was gone by the time the API answered (A1-05)', async () => {
    const server = fakeApi(serving([youtube], channel(), { [`POST ${one}/sync`]: refused(409, 'sync_required') }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user, 'Sample YouTube');
    await olderDays(user, dialog, '30');
    const readBefore = server.sent(`GET ${one}/coverage`).length;
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));

    expect(await dialog.findByRole('alert')).toHaveTextContent('A first sync must finish before more history can be read.');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await waitFor(() => expect(server.sent(`GET ${one}/coverage`).length).toBeGreaterThan(readBefore));
  });

  it.each([
    ['invalid_backfill', 422, 'This data cannot reach that far back. Check the days and try again.'],
    ['invalid_stream', 422, 'This data is not offered for this account any more. Reload to see what it offers.'],
    ['sync_in_progress', 409, 'Another sync of this data is still waiting or running.'],
    ['access_denied', 403, 'Only an owner or admin of the agency can do this.'],
    ['not_found', 404, 'This could not be found.'],
  ])('turns the refusal %s into a sentence and stays open (A1-06, A1-07)', async (code, status, sentence) => {
    fakeApi(serving([youtube], channel(), { [`POST ${one}/sync`]: refused(status, code) }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user, 'Sample YouTube');
    await olderDays(user, dialog, '30');
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));
    expect(await dialog.findByRole('alert')).toHaveTextContent(sentence);
    // The page behind the dialog says nothing was requested.
    expect(screen.queryByText(/was requested/)).not.toBeInTheDocument();
  });

  it('does not offer data whose run is still open, and starts on data that can be read (A1-06)', async () => {
    fakeApi(serving([youtube], channel({ channel: { sync: run('queued') }, video_totals: { sync: run('running') } })));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user, 'Sample YouTube');

    const snapshot = dialog.getByRole('radio', { name: /^Channel(?! days)/ });
    expect(snapshot).toBeDisabled();
    expect(snapshot).toHaveAccessibleName(/Waiting to start/);
    expect(dialog.getByRole('radio', { name: /^Video totals/ })).toBeDisabled();
    expect(dialog.getByRole('radio', { name: /^Channel days/ })).toBeChecked();
  });

  it('offers no sync while every stream has a run under way (A1-06)', async () => {
    fakeApi(serving([connection()], { sync: run('running'), streams: [stream('account', { sync: run('running') })] }));
    openApp(connectionsPath);
    const account = await card();
    await account.findByText('Reading now');
    expect(account.getByRole('button', { name: 'Sync' })).toBeDisabled();
  });

  it('sends one request however often the button is pressed, and says a running answer is running (A1-06)', async () => {
    const reply = later();
    const server = fakeApi(serving([connection()], {}, { [`POST ${one}/sync`]: reply.answer }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user);
    const submit = dialog.getByRole('button', { name: 'Request sync' });
    await user.click(submit);
    await user.click(submit);
    await user.keyboard('{Enter}');
    expect(server.sent(`POST ${one}/sync`)).toHaveLength(1);

    reply.release(accepted('incremental', 'account', 'running'));
    expect(await (await card()).findByRole('status')).toHaveTextContent('A read of new data was requested for Account days. It is running now.');
    expect(server.sent(`POST ${one}/sync`)).toHaveLength(1);
  });

  it('closes when the account stops being active while it is open, and offers no sync (A1-07)', async () => {
    let listed = [connection()];
    fakeApi(
      serving([], {}, {
        [`GET ${base}`]: () => json(200, listed),
        [`POST ${one}/sync`]: () => {
          listed = [connection({ status: 'reconnect_required', status_reason: 'credential_expired', actions: { reconnect: true, disconnect: true } })];
          return refused(409, 'connection_not_active');
        },
      }),
    );
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await openSync(user);
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    const account = await card();
    expect(await account.findByText('Reconnect needed')).toBeInTheDocument();
    expect(account.queryByRole('button', { name: 'Sync' })).not.toBeInTheDocument();
  });

  it.each([
    ['finished', quiet, null],
    ['running', run('running'), 'Reading now'],
    ['delayed', run('delayed', 'incremental', 'rate_limited'), 'Delayed'],
    ['paused for its budget', run('budget_stopped', 'incremental', 'budget_exhausted'), 'Paused for today'],
    ['failed', run('failed', 'incremental', 'permanent'), 'Failed'],
    ['replaced by a backfill', run('queued', 'backfill'), 'Waiting to start'],
  ] as const)('ends the accepted-request notice when the latest run is %s (A1-06)', async (_state, next, liveLabel) => {
    let now = quiet as ReturnType<typeof run>;
    fakeApi(
      serving([connection()], {}, {
        [`GET ${one}/coverage`]: () => json(200, coverage({ sync: now, streams: [stream('account', { sync: now })] })),
        [`POST ${one}/sync`]: () => {
          now = run('queued');
          return accepted('incremental', 'account');
        },
      }),
    );
    const user = userEvent.setup();
    const { queryClient } = openApp(connectionsPath);
    const dialog = await openSync(user);
    vi.setSystemTime(new Date('2026-11-26T12:00:01Z'));
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));

    const account = await card();
    expect(await account.findByRole('status')).toHaveTextContent('It is waiting to start.');
    expect(await account.findByText('Waiting to start')).toBeInTheDocument();

    // The acknowledgment must not contradict newer authoritative coverage, including an open run.
    now = next;
    vi.setSystemTime(new Date('2026-11-26T12:00:06Z'));
    await queryClient.invalidateQueries({ queryKey: clientKey(agency.id, client.id) });
    if (liveLabel) expect(await account.findByText(liveLabel, { exact: true })).toBeInTheDocument();
    await waitFor(() => expect(account.queryByRole('status')).not.toBeInTheDocument(), { timeout: 2000 });
    expect(account.queryByText(/It is waiting to start\./)).not.toBeInTheDocument();
  });

  it('keeps a late answer for one client off the page of the next client (A1-08)', async () => {
    const other = connection({ id: 'd2222222-2222-4222-8222-222222222222', account: { external_account_id: 'acct-2', label: '@cedar.fit' } });
    const reply = later();
    const server = fakeApi({
      ...withClients([client, otherClient], { [client.id]: [connection()], [otherClient.id]: [other] }),
      [`GET ${one}/coverage`]: json(200, coverage()),
      [`GET /agencies/${agency.id}/clients/${otherClient.id}/connections/${other.id}/coverage`]: json(200, coverage({ connection_id: other.id })),
      [`POST ${one}/sync`]: reply.answer,
    });
    const user = userEvent.setup();
    const { router } = openApp(connectionsPath);
    const dialog = await openSync(user);
    await user.click(dialog.getByRole('button', { name: 'Request sync' }));
    await waitFor(() => expect(server.sent(`POST ${one}/sync`)).toHaveLength(1));

    await router.navigate({ to: '/agencies/$agencyId/clients/$clientId/connections', params: { agencyId: agency.id, clientId: otherClient.id } });
    const next = await card();
    expect(await next.findByText('@cedar.fit')).toBeInTheDocument();
    reply.release(accepted('incremental', 'account'));
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(next.queryByRole('status')).not.toBeInTheDocument();
    expect(screen.queryByText(/was requested/)).not.toBeInTheDocument();
    expect(server.requests.filter((sent) => sent.method === 'POST' && sent.path.includes(otherClient.id))).toEqual([]);
  });

  it.each([
    ['delayed', 'rate_limited', 'Delayed'],
    ['budget_stopped', 'budget_exhausted', 'Paused for today'],
  ])('refreshes a %s stream at its next attempt without requesting another sync (A1-09)', async (state, reason, label) => {
    let current = run(state, 'incremental', reason, '2026-11-26T12:00:05Z');
    const server = fakeApi(
      serving([connection()], {}, {
        [`GET ${one}/coverage`]: () => json(200, coverage({ sync: current, streams: [stream('account', { sync: current })] })),
      }),
    );
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText(label, { exact: true })).toBeInTheDocument();
    expect(account.getByRole('button', { name: 'Sync' })).toBeDisabled();
    const reads = server.sent(`GET ${one}/coverage`).length;

    // The worker finishes after its delay. No navigation or explicit query invalidation follows.
    current = run('idle', null);
    vi.setSystemTime(new Date('2026-11-26T12:00:06Z'));
    await waitFor(() => expect(account.getByRole('button', { name: 'Sync' })).toBeEnabled(), { timeout: 7500 });
    expect(server.sent(`GET ${one}/coverage`).length).toBeGreaterThan(reads);
    expect(server.sent(`POST ${one}/sync`)).toHaveLength(0);
    expect(account.queryByText(label, { exact: true })).not.toBeInTheDocument();
  });

  it('refreshes a paused connection on returning from a background tab (A1-09)', async () => {
    let current = run('budget_stopped', 'incremental', 'budget_exhausted', '2026-11-27T00:00:00Z');
    const server = fakeApi(
      serving([connection()], {}, {
        [`GET ${one}/coverage`]: () => json(200, coverage({ sync: current, streams: [stream('account', { sync: current })] })),
      }),
    );
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText('Paused for today', { exact: true })).toBeInTheDocument();
    expect(account.getByRole('button', { name: 'Sync' })).toBeDisabled();

    focusManager.setFocused(false);
    try {
      current = run('idle', null);
      vi.setSystemTime(new Date('2026-11-27T00:00:01Z'));
      focusManager.setFocused(true);
      await waitFor(() => expect(account.getByRole('button', { name: 'Sync' })).toBeEnabled());
      expect(server.sent(`POST ${one}/sync`)).toHaveLength(0);
    } finally {
      focusManager.setFocused(undefined);
    }
  });

  it('shows each stream its own run, and why it waits or failed (A1-09)', async () => {
    fakeApi(
      serving(
        [youtube],
        channel({
          channel: { sync: run('budget_stopped', 'incremental', 'budget_exhausted', '2026-11-27T00:00:00Z') },
          channel_daily: { sync: run('delayed', 'backfill', 'rate_limited', '2026-11-26T14:00:00Z') },
          video_totals: { sync: run('failed', 'incremental', 'something_new') },
        }),
      ),
    );
    openApp(connectionsPath);
    const account = await card('Sample YouTube');
    expect(await account.findByText('Paused for today')).toBeInTheDocument();
    expect(account.getByText("Today's allowance for this account is used.", { exact: false })).toBeInTheDocument();
    expect(account.getByText('Delayed')).toBeInTheDocument();
    expect(account.getByText('The provider asked Connect to slow down.', { exact: false })).toBeInTheDocument();
    expect(account.getByText('Failed')).toBeInTheDocument();
    expect(account.getByText('The sync did not finish.')).toBeInTheDocument();
    expect(account.getAllByText(/Next attempt:/)).toHaveLength(2);
  });

  it('says a failed run failed even when its reason has no sentence of its own (A1-09)', async () => {
    fakeApi(serving([connection()], { sync: run('failed', 'incremental', null) }));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText('Failed')).toBeInTheDocument();
    expect(account.getByText('The sync did not finish.')).toBeInTheDocument();
  });

  it('offers nothing when the coverage of the account cannot be read, and says why (A1-09)', async () => {
    fakeApi(serving([connection()], {}, { [`GET ${one}/coverage`]: refused(503, 'provider_unavailable') }));
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByRole('alert')).toHaveTextContent('This kind of account cannot be connected on this server yet.');
    expect(account.getByRole('button', { name: 'Sync' })).toBeDisabled();
  });

  it('labels a stand-in account for testing on its own card, and a product account not (A1-10)', async () => {
    const real = connection({ id: 'd3333333-3333-4333-8333-333333333333', provider: 'instagram', account: { external_account_id: 'ig-1', label: '@olive.kitchen' } });
    fakeApi({
      ...serving([connection(), real]),
      [`GET ${base}/${real.id}/coverage`]: json(200, coverage({ connection_id: real.id })),
    });
    openApp(connectionsPath);
    expect(await (await card()).findByText('For testing')).toBeInTheDocument();
    const product = await card('Instagram');
    expect(await product.findByText('@olive.kitchen')).toBeInTheDocument();
    expect(product.queryByText('For testing')).not.toBeInTheDocument();
  });

  it('speaks Arabic, reads Arabic digits, and gives focus back when it closes (A1-11)', async () => {
    preferences.setLanguage('ar');
    const server = fakeApi(serving([youtube], channel(), { [`POST ${one}/sync`]: accepted('backfill', 'channel_daily') }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const heading = await screen.findByRole('heading', { name: '\u064a\u0648\u062a\u064a\u0648\u0628 \u062a\u062c\u0631\u064a\u0628\u064a', level: 2 });
    const account = within(heading.closest('article') as HTMLElement);
    const button = account.getByRole('button', { name: '\u0645\u0632\u0627\u0645\u0646\u0629' });
    expect(document.documentElement).toHaveAttribute('dir', 'rtl');

    await user.click(button);
    await screen.findByRole('dialog');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    // React Aria gives focus back in the animation frame after the dialog unmounts (FocusScope),
    // so the check waits for that frame instead of racing it (T.F).
    await waitFor(() => expect(button).toHaveFocus());

    await user.click(button);
    const dialog = within(await screen.findByRole('dialog'));
    await user.click(dialog.getByRole('radio', { name: /^\u0623\u064a\u0627\u0645 \u0627\u0644\u0642\u0646\u0627\u0629/ }));
    await user.click(dialog.getByRole('radio', { name: /^\u0633\u062c\u0644 \u0623\u0642\u062f\u0645/ }));
    await enter(user, dialog.getByRole('textbox'), '\u0663\u0660');
    await user.keyboard('{Enter}');
    await waitFor(() => expect(server.sent(`POST ${one}/sync`)).toHaveLength(1));
    expect(server.sent(`POST ${one}/sync`)[0]?.body).toEqual({ kind: 'backfill', stream: 'channel_daily', days: 30 });
  });
});

describe('the connections of a client in the cache', () => {
  it('are keyed under the agency and the client', async () => {
    fakeApi(serving([connection()]));
    const { queryClient } = openApp(connectionsPath);
    await (await card()).findByText('Fresh');
    const keys = queryClient
      .getQueryCache()
      .findAll({ queryKey: clientKey(agency.id, client.id) })
      .map((query) => query.queryKey.slice(4).join('/'));
    expect(keys.sort()).toEqual(['connections', `connections/${connection().id}/coverage`, 'profile', 'public-profiles']);
  });
});
