import { readFileSync } from 'node:fs';

import { screen, waitFor, within } from '@testing-library/react';
import userEvent, { type UserEvent } from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { preferences } from '@/app/preferences';
import { pendingConnection } from '@/features/connections/pendingConnection';
import { paymentReasons, readReasons, refusalReasons } from '@/features/integrations/shared';
import { messages } from '@/i18n';
import { goTo } from '@/lib/browser';

import { enter, everythingStored } from '../support/actions';
import { agency, asRole, client, connection, fakeApi, json, refused, withClients } from '../support/api';
import { forgetEverything, openApp } from '../support/app';
import { inRepository } from '../support/files';

// Leaving the application for a provider is recorded instead of done.
vi.mock('@/lib/browser', async (original) => ({ ...(await original<typeof import('@/lib/browser')>()), goTo: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-11-26T12:00:00Z') });
});
afterEach(() => {
  vi.useRealTimers();
  vi.mocked(goTo).mockClear();
  forgetEverything();
});

const base = `/agencies/${agency.id}/clients/${client.id}`;
const page = `${base}/integrations`;
const stamp = { created_at: '2026-11-20T09:00:00Z', updated_at: '2026-11-20T09:00:00Z' };

const paymob = {
  id: 'a1111111-1111-4111-8111-111111111111',
  provider: 'paymob',
  region: 'egypt',
  name: 'Online shop',
  status: 'active',
  callback_path: `/payments/paymob/callback/ppk_${'P'.repeat(43)}`,
  live_integration_ids: [4567890, 4567891],
  read_key_saved: false,
  ...stamp,
};
const calcom = { id: 'a2222222-2222-4222-8222-222222222222', kind: 'cal_com', name: 'Bookings', status: 'active', callback_path: `/integrations/cal-com/isk_${'C'.repeat(43)}`, ...stamp };
const rule = { id: 'a3333333-3333-4333-8333-333333333333', pipeline: 'Sales', stage: 'Closed won', outcome: 'won', status: 'active', ...stamp };
const pending = { id: 'a4444444-4444-4444-8444-444444444444', phone_number_id: '106540352242922', name: 'Orders line', status: 'pending', verified_at: null, ...stamp };
const verified = { ...pending, id: 'a5555555-5555-4555-8555-555555555555', name: 'Support line', phone_number_id: '106540352242923', status: 'active', verified_at: '2026-11-21T09:00:00Z' };
const dataset = connection({ id: 'd2222222-2222-4222-8222-222222222222', provider: 'meta_capi', account: { external_account_id: '1234567890', label: 'Olive pixel' } });
const destination = {
  id: 'a6666666-6666-4666-8666-666666666666',
  connection_id: dataset.id,
  event_name: 'Purchase',
  test_event_code: 'TEST123',
  enabled: false,
  actions: { update: true },
  ...stamp,
};
// W1 (D-138 4.4): the delivery counts of a payment source; nothing arrived in the window.
const noDeliveries = { days: 30, outcomes: { stored: 0, duplicate: 0, not_posted: 0, unmapped: 0, test_mode: 0 }, reasons: [] };
// W4 (D-138 4.9): the delivery counts of an integration source; nothing arrived in the window.
const noIntegrationDeliveries = { days: 30, outcomes: { applied: 0, ignored: 0, invalid: 0 }, reasons: [] };
const delivery = (given: Record<string, unknown> = {}) => ({
  id: 'a7777777-7777-4777-8777-777777777777',
  destination_id: destination.id,
  event_name: 'Purchase',
  action_source: 'website',
  event_time: '2026-11-25T10:00:00Z',
  status: 'rejected',
  reason: null,
  rejection_class: 'configuration',
  value: '250.00',
  currency: 'EGP',
  attempts: 1,
  requeues: 0,
  next_attempt_at: null,
  deadline: '2026-12-02T09:00:00Z',
  created_at: '2026-11-25T10:00:01Z',
  delivered_at: null,
  ended_at: '2026-11-25T10:00:05Z',
  actions: { requeue: true, dismiss: true },
  ...given,
});

type Routes = Parameters<typeof fakeApi>[0];

const serving = (more: Routes = {}): Routes => ({
  ...withClients([client], { [client.id]: [dataset] }),
  [`GET ${base}/payment-sources`]: json(200, [paymob]),
  [`GET ${base}/payment-sources/${paymob.id}/delivery-counts`]: json(200, noDeliveries),
  [`GET ${base}/integration-sources`]: json(200, [calcom]),
  [`GET ${base}/integration-sources/${calcom.id}/delivery-counts`]: json(200, noIntegrationDeliveries),
  [`GET ${base}/bookings`]: json(200, { totals: { requested: 1, scheduled: 6, cancelled: 2, rejected: 0, completed: 9, linked: 4 }, bookings: [] }),
  [`GET ${base}/crm/stage-rules`]: json(200, [rule]),
  [`GET ${base}/crm/deals`]: json(200, { totals: { open: 12, won_verified: 3, won_unverified: 1, lost: 5 }, deals: [], has_more: false, next_after: null }),
  [`GET ${base}/whatsapp-numbers`]: json(200, [pending, verified]),
  [`GET ${base}/whatsapp/referrals`]: json(200, {
    since: '2026-10-28',
    until: '2026-11-26',
    total: 30,
    unknown: 8,
    sources: [{ source_type: 'ad', source_id: '120210000000001', messages: 22, with_click_id: 20 }],
  }),
  [`GET ${base}/manychat/referrals`]: json(200, { since: '2026-10-28', until: '2026-11-27', total: 0, groups: [], truncated: false }),
  [`GET ${base}/conversion-destinations`]: json(200, [destination]),
  [`GET ${base}/conversion-deliveries`]: json(200, [delivery()]),
  ...more,
});

const tab = async (user: UserEvent, name: string) => user.click(await screen.findByRole('tab', { name }));
const card = async (title: string) => within((await screen.findByRole('heading', { name: title, level: 2 })).closest('section') as HTMLElement);
const rowOf = async (text: string) => within((await screen.findByText(text, { selector: '.c-table__primary' })).closest('tr') as HTMLElement);
/** The lines under Not counted of a read-back summary: each reason with its count (O-4, D-136). */
const notCounted = (scope: ReturnType<typeof within>) => {
  const list = scope.getByText('Not counted').nextElementSibling as HTMLElement;
  return [...list.querySelectorAll('dt')].map((term) => [term.textContent, term.nextElementSibling?.textContent]);
};
const menuOf = async (user: UserEvent, row: ReturnType<typeof within>, name: string) => {
  await user.click(row.getByRole('button', { name: `Actions for ${name}` }));
  return within(await screen.findByRole('menu'));
};
const cached = (queryClient: ReturnType<typeof openApp>['queryClient']) =>
  JSON.stringify(queryClient.getQueryCache().getAll().map((query) => query.state.data)) +
  JSON.stringify(queryClient.getMutationCache().getAll().map((mutation) => [mutation.state.data, mutation.state.variables]));

describe('the integrations of a client', () => {
  it('give a manager the payments, bookings and CRM, forms, WhatsApp, ManyChat and Meta conversions', async () => {
    fakeApi(serving());
    openApp(page);
    const tabs = within(await screen.findByRole('tablist', { name: 'Integrations' }));
    expect(tabs.getAllByRole('tab').map((item) => item.textContent)).toEqual(['Payments', 'Bookings and CRM', 'Forms', 'WhatsApp', 'ManyChat', 'Meta conversions']);
    expect(await card('Paymob payments')).toBeTruthy();
  });

  it('show a reader what the tools delivered, and never ask for what only managers may list', async () => {
    const server = fakeApi(asRole('analyst', serving()));
    const user = userEvent.setup();
    openApp(page);

    const tabs = within(await screen.findByRole('tablist', { name: 'Integrations' }));
    expect(tabs.getAllByRole('tab').map((item) => item.textContent)).toEqual(['Bookings and CRM', 'WhatsApp', 'ManyChat', 'Meta conversions']);
    const bookings = await card('Bookings');
    expect(within(bookings.getByText('Completed').closest('div') as HTMLElement).getByText('9')).toBeInTheDocument();
    expect(within((await card('CRM stages')).getByText('Won and paid').closest('div') as HTMLElement).getByText('3')).toBeInTheDocument();
    await tab(user, 'WhatsApp');
    expect(await card('Conversations started by ads')).toBeTruthy();
    await tab(user, 'Meta conversions');
    expect(await screen.findByText('Olive pixel')).toBeInTheDocument();
    for (const list of ['payment-sources', 'integration-sources', 'crm/stage-rules', 'whatsapp-numbers']) expect(server.sent(`GET ${base}/${list}`), list).toHaveLength(0);
    expect(server.requests.filter((request) => request.path.endsWith('/delivery-counts'))).toHaveLength(0);
  });
});

describe('a Paymob source', () => {
  const secret = 'synthetic-hmac-secret-0123456789';

  it('is added with its live integrations, and its secret is kept nowhere', async () => {
    const server = fakeApi(serving({ [`POST ${base}/payment-sources`]: json(201, paymob) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(page);

    await user.click(await (await card('Paymob payments')).findByRole('button', { name: 'Add Paymob source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add Paymob source' }));
    await enter(user, dialog.getByLabelText('Name'), 'Online shop');
    await enter(user, dialog.getByLabelText('HMAC secret'), secret);
    await enter(user, dialog.getByLabelText('Live integration IDs'), '4567890, test');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText('An integration ID is a whole number, such as 4567890.')).toBeInTheDocument();
    expect(dialog.getByText(/Never list a test integration/)).toBeInTheDocument();

    await user.clear(dialog.getByLabelText('Live integration IDs'));
    await enter(user, dialog.getByLabelText('Live integration IDs'), '4567890 4567891');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(`POST ${base}/payment-sources`)).toHaveLength(1));
    expect(server.sent(`POST ${base}/payment-sources`)[0]?.body).toEqual({
      provider: 'paymob',
      region: 'egypt',
      name: 'Online shop',
      hmac_secret: secret,
      live_integration_ids: [4567890, 4567891],
      confirm_no_overlap: false,
    });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(cached(queryClient)).not.toContain(secret);
    expect(everythingStored()).not.toContain(secret);
  });

  it('shows where Paymob calls back, and replaces its secret', async () => {
    const server = fakeApi(serving({ [`PUT ${base}/payment-sources/${paymob.id}/secret`]: json(200, paymob) }));
    const user = userEvent.setup();
    openApp(page);

    const source = within((await screen.findByRole('heading', { name: 'Online shop', level: 3 })).closest('article') as HTMLElement);
    expect(source.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${paymob.callback_path}`);
    expect(source.getByText('Egypt · 2 live integrations')).toBeInTheDocument();
    await user.click((await menuOf(user, source, 'Online shop')).getByRole('menuitem', { name: 'Replace secret' }));
    const dialog = within(await screen.findByRole('dialog'));
    await enter(user, dialog.getByLabelText('HMAC secret'), 'short');
    await user.click(dialog.getByRole('button', { name: 'Save secret' }));
    expect(await dialog.findByText('Use 16 to 256 letters, digits and symbols, without spaces.')).toBeInTheDocument();
    await user.clear(dialog.getByLabelText('HMAC secret'));
    await enter(user, dialog.getByLabelText('HMAC secret'), secret);
    await user.click(dialog.getByRole('button', { name: 'Save secret' }));
    await waitFor(() => expect(server.sent(`PUT ${base}/payment-sources/${paymob.id}/secret`)[0]?.body).toEqual({ hmac_secret: secret }));
  });

  it('says at once when the server has payments switched off', async () => {
    fakeApi(serving({ [`GET ${base}/payment-sources`]: refused(503, 'payments_unavailable') }));
    openApp(page);
    expect(await screen.findByText('Paymob payments are not switched on on this server.')).toBeInTheDocument();
  });

  // 021-B1.1 (D-118 A1): while a store of the client records payments itself, a source that
  // starts receiving payments asks first whether the same payments reach the store.
  it('asks to confirm that a store does not record the same payments when the API asks', async () => {
    let answers = 0;
    const route = `POST ${base}/payment-sources`;
    const server = fakeApi(serving({ [route]: () => (answers++ === 0 ? refused(409, 'overlap_confirmation_required') : json(201, paymob)) }));
    const user = userEvent.setup();
    openApp(page);
    await user.click(await (await card('Paymob payments')).findByRole('button', { name: 'Add Paymob source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add Paymob source' }));
    await enter(user, dialog.getByLabelText('Name'), 'Online shop');
    await enter(user, dialog.getByLabelText('HMAC secret'), secret);
    await enter(user, dialog.getByLabelText('Live integration IDs'), '4567890');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    const box = await dialog.findByRole('checkbox', { name: 'The payments this source receives are not also recorded by the store' });
    expect(dialog.getByText(/If this source receives the same payments, each sale would be counted twice/)).toBeInTheDocument();
    expect(dialog.getByText('Tick the box to confirm.')).toBeInTheDocument();
    expect(server.sent(route)[0]?.body).toMatchObject({ confirm_no_overlap: false });

    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(server.sent(route)).toHaveLength(1);
    await user.click(box);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(route)).toHaveLength(2));
    expect(server.sent(route)[1]?.body).toMatchObject({ name: 'Online shop', live_integration_ids: [4567890], confirm_no_overlap: true });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('asks before turning a source on again while a store records payments', async () => {
    let answers = 0;
    const route = `PATCH ${base}/payment-sources/${paymob.id}`;
    const server = fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: json(200, [{ ...paymob, status: 'disabled' }]),
        [route]: () => (answers++ === 0 ? refused(409, 'overlap_confirmation_required') : json(200, paymob)),
      }),
    );
    const user = userEvent.setup();
    openApp(page);
    const source = within((await screen.findByRole('heading', { name: 'Online shop', level: 3 })).closest('article') as HTMLElement);
    await user.click((await menuOf(user, source, 'Online shop')).getByRole('menuitem', { name: 'Turn on' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Turn Online shop on?' }));
    expect(server.sent(route)[0]?.body).toEqual({ status: 'active', confirm_no_overlap: false });
    expect(dialog.getByText(/Turn this source on only if the payments it receives are not also recorded by the store/)).toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Confirm and turn on' }));
    await waitFor(() => expect(server.sent(route)).toHaveLength(2));
    expect(server.sent(route)[1]?.body).toEqual({ status: 'active', confirm_no_overlap: true });
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
  });
});

// 021-A6.4 (D-138 (3), D-143): a Paymob source's read key, kept apart from its HMAC secret, and
// lookups by transaction or order ID that record a payment as its callback would.
describe('a Paymob lookup (021-A6.4)', () => {
  const readKey = 'synthetic-paymob-read-key-0123456789';
  const lookup = `POST ${base}/payment-sources/${paymob.id}/paymob-lookup`;
  const withKey = { ...paymob, read_key_saved: true };
  const sourceCard = async () => within((await screen.findByRole('heading', { name: 'Online shop', level: 3 })).closest('article') as HTMLElement);
  const lookUp = async (user: UserEvent, source: ReturnType<typeof within>, value: string) => {
    await user.click((await menuOf(user, source, 'Online shop')).getByRole('menuitem', { name: 'Look up a payment' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Look up a payment of Online shop' }));
    await enter(user, dialog.getByRole('textbox', { name: 'Transaction ID' }), value);
    await user.click(dialog.getByRole('button', { name: 'Look up' }));
    return dialog;
  };

  it('saves a read key that is kept nowhere, and only then offers a lookup', async () => {
    let saved = false;
    const route = `PUT ${base}/payment-sources/${paymob.id}/paymob-read-key`;
    const server = fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: () => json(200, [{ ...paymob, read_key_saved: saved }]),
        [route]: () => {
          saved = true;
          return json(200, withKey);
        },
      }),
    );
    const user = userEvent.setup();
    const { queryClient } = openApp(page);
    const source = await sourceCard();
    expect(source.getByText('Not saved; lookups are off for this source.')).toBeInTheDocument();
    const menu = await menuOf(user, source, 'Online shop');
    expect(menu.queryByRole('menuitem', { name: 'Look up a payment' })).not.toBeInTheDocument();
    await user.click(menu.getByRole('menuitem', { name: 'Save read key' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Read key for Online shop' }));
    await enter(user, dialog.getByLabelText('Read key'), 'short key');
    await user.click(dialog.getByRole('button', { name: 'Save secret' }));
    expect(await dialog.findByText('Paste the whole API key: 16 to 2,048 characters without spaces.')).toBeInTheDocument();
    expect(server.sent(route)).toHaveLength(0);
    await user.clear(dialog.getByLabelText('Read key'));
    await enter(user, dialog.getByLabelText('Read key'), readKey);
    await user.click(dialog.getByRole('button', { name: 'Save secret' }));
    await waitFor(() => expect(server.sent(route)[0]?.body).toEqual({ api_key: readKey }));
    expect(await source.findByText("Saved; lookups can read this merchant's transactions.")).toBeInTheDocument();
    const after = await menuOf(user, source, 'Online shop');
    expect(after.getByRole('menuitem', { name: 'Look up a payment' })).toBeInTheDocument();
    expect(after.getByRole('menuitem', { name: 'Replace read key' })).toBeInTheDocument();
    expect(cached(queryClient)).not.toContain(readKey);
  });

  it('looks up a transaction and says what became of it, never an amount', async () => {
    const answers = [
      { found: true, kind: 'sale', outcome: 'stored', reason: null, deferred: true },
      { found: true, kind: 'refund', outcome: 'duplicate', reason: null, deferred: false },
    ];
    const server = fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [withKey]), [lookup]: () => json(200, answers.shift()) }));
    const user = userEvent.setup();
    openApp(page);
    const source = await sourceCard();
    const dialog = await lookUp(user, source, '012');
    expect(await dialog.findByText('A Paymob ID is 1 to 19 digits and does not start with 0.')).toBeInTheDocument();
    expect(server.sent(lookup)).toHaveLength(0);
    await user.clear(dialog.getByRole('textbox', { name: 'Transaction ID' }));
    await enter(user, dialog.getByRole('textbox', { name: 'Transaction ID' }), '700000001');
    await user.click(dialog.getByRole('button', { name: 'Look up' }));
    await waitFor(() => expect(server.sent(lookup)[0]?.body).toEqual({ transaction_id: '700000001' }));
    expect(await source.findByText('Recorded')).toBeInTheDocument();
    expect(source.getByText(/The sale was recorded\. If it disagrees with what Connect already had/)).toBeInTheDocument();
    expect(source.getByText(/Revenue figures update in a moment\./)).toBeInTheDocument();
    // By order: the order's latest transaction, already recorded.
    await user.click((await menuOf(user, source, 'Online shop')).getByRole('menuitem', { name: 'Look up a payment' }));
    const second = within(await screen.findByRole('dialog', { name: 'Look up a payment of Online shop' }));
    await user.click(second.getByRole('button', { name: /Look up by/ }));
    await user.click(await screen.findByRole('option', { name: /Order ID/ }));
    await enter(user, second.getByRole('textbox', { name: 'Order ID' }), '810000001');
    await user.click(second.getByRole('button', { name: 'Look up' }));
    await waitFor(() => expect(server.sent(lookup)[1]?.body).toEqual({ order_id: '810000001' }));
    expect(await source.findByText('Already recorded')).toBeInTheDocument();
    expect(source.getByText('This refund was already recorded; nothing changed.')).toBeInTheDocument();
  });

  it('says when Paymob found nothing, answered for another payment, or the payment is not counted', async () => {
    const answers = [
      { found: false, kind: null, outcome: null, reason: null, deferred: false },
      { found: true, kind: null, outcome: 'unmapped', reason: 'account_mismatch', deferred: false },
      { found: true, kind: null, outcome: 'test_mode', reason: 'undeclared_integration', deferred: false },
      { found: true, kind: null, outcome: 'test_mode', reason: null, deferred: false },
    ];
    fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [withKey]), [lookup]: () => json(200, answers.shift()) }));
    const user = userEvent.setup();
    openApp(page);
    const source = await sourceCard();
    await lookUp(user, source, '700000001');
    expect(await source.findByText('Paymob has no transaction with that ID for this merchant.')).toBeInTheDocument();
    await lookUp(user, source, '700000002');
    expect(await source.findByText(/Paymob answered for another transaction or order; nothing was recorded\./)).toBeInTheDocument();
    await lookUp(user, source, '700000003');
    expect(await source.findByText('Integration IDs this source does not declare live')).toBeInTheDocument();
    expect(source.getByText('Not counted')).toBeInTheDocument();
    await lookUp(user, source, '700000004');
    expect(await source.findByText('A test-mode payment; it is not counted.')).toBeInTheDocument();
  });

  it.each([
    ['read_key_rejected', 409, "Paymob refused the read key. Replace it with the API key of this merchant's dashboard."],
    ['provider_unavailable', 503, 'Paymob did not answer. Try again in a few minutes; nothing was recorded.'],
    ['payments_unavailable', 503, 'Paymob lookups are not available on this workspace.'],
    ['read_key_required', 409, 'Save a read key for this source first.'],
    ['source_inactive', 409, 'Turn the source on before looking up a payment.'],
    ['source_changed', 409, 'The source changed while Paymob was answering, so nothing was recorded. Look the payment up again.'],
  ])('explains a refused lookup (%s) in the dialog', async (code, status, sentence) => {
    fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [withKey]), [lookup]: refused(status, code) }));
    const user = userEvent.setup();
    openApp(page);
    const dialog = await lookUp(user, await sourceCard(), '700000001');
    expect(await dialog.findByText(sentence)).toBeInTheDocument();
  });

  it('offers no lookup while the source is off', async () => {
    fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [{ ...withKey, status: 'disabled' }]) }));
    const user = userEvent.setup();
    openApp(page);
    const menu = await menuOf(user, await sourceCard(), 'Online shop');
    expect(menu.queryByRole('menuitem', { name: 'Look up a payment' })).not.toBeInTheDocument();
    expect(menu.getByRole('menuitem', { name: 'Replace read key' })).toBeInTheDocument();
  });
});

describe('booking and CRM sources', () => {
  it('add Cal.com with its own secret, then say what to set in Cal.com', async () => {
    const created = { ...calcom, id: 'a8888888-8888-4888-8888-888888888888', name: 'Clinic bookings' };
    const server = fakeApi(serving({ [`POST ${base}/integration-sources`]: json(201, { source: created, signing_secret: null }) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);

    await user.click(await (await card('Booking and CRM sources')).findByRole('button', { name: 'Add source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add source' }));
    expect(dialog.getByRole('radio', { name: /Cal\.com/ })).toBeChecked();
    await enter(user, dialog.getByLabelText('Name'), 'Clinic bookings');
    await enter(user, dialog.getByLabelText('Cal.com secret'), 'cal-com-secret-0123456789');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(`POST ${base}/integration-sources`)[0]?.body).toEqual({ kind: 'cal_com', name: 'Clinic bookings', secret: 'cal-com-secret-0123456789' }));
    const setup = within(await screen.findByRole('dialog', { name: 'Set up Clinic bookings in Cal.com' }));
    expect(setup.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${calcom.callback_path}`);
    expect(setup.getByText(/Booking Created, Requested, Rescheduled, Cancelled, Rejected and Meeting Ended/)).toBeInTheDocument();
    // D-129: the booking link carries only the tracker's one-time reference, never a token.
    const [question, link] = setup.getAllByText('ts_ref').map((item) => item.closest('li') as HTMLElement);
    expect(question).toHaveTextContent(/^In the event type, add a hidden booking question with the identifier ts_ref\.$/);
    expect(link).toHaveTextContent('continuityReference("cal_com")');
    expect(link).toHaveTextContent(/Never put a visitor's tracking token in the booking link\./);
    expect(setup.queryByText('ts_subject')).toBeNull();
  });

  it('add a signed webhook whose issued secret is shown once and kept nowhere', async () => {
    const issued = 'whsec_synthetic-integration-secret';
    const created = { ...calcom, id: 'a9999999-9999-4999-8999-999999999999', kind: 'signed_webhook', name: 'CRM', callback_path: `/integrations/webhook/isk_${'W'.repeat(43)}` };
    const server = fakeApi(serving({ [`POST ${base}/integration-sources`]: json(201, { source: created, signing_secret: issued }) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(`${page}?tab=bookings`);

    await user.click(await (await card('Booking and CRM sources')).findByRole('button', { name: 'Add source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add source' }));
    await user.click(dialog.getByRole('radio', { name: /Signed webhook/ }));
    expect(dialog.queryByLabelText('Cal.com secret')).not.toBeInTheDocument();
    await enter(user, dialog.getByLabelText('Name'), 'CRM');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(`POST ${base}/integration-sources`)[0]?.body).toEqual({ kind: 'signed_webhook', name: 'CRM' }));
    const shown = within(await screen.findByRole('dialog', { name: 'Signing secret of CRM' }));
    expect(shown.getByRole('textbox', { name: 'Signing secret' })).toHaveValue(issued);
    await user.click(shown.getByRole('button', { name: 'I have copied it' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(document.body.textContent).not.toContain(issued);
    expect(cached(queryClient)).not.toContain(issued);
  });

  it('count a CRM stage as won or lost by rule', async () => {
    const server = fakeApi(
      serving({
        [`POST ${base}/crm/stage-rules`]: refused(409, 'state_conflict'),
        [`PATCH ${base}/crm/stage-rules/${rule.id}`]: json(200, { ...rule, outcome: 'lost' }),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);

    const row = await rowOf('Closed won');
    expect(row.getByText('Won')).toBeInTheDocument();
    await user.click((await menuOf(user, row, 'Sales · Closed won')).getByRole('menuitem', { name: 'Count as lost' }));
    await waitFor(() => expect(server.sent(`PATCH ${base}/crm/stage-rules/${rule.id}`)[0]?.body).toEqual({ outcome: 'lost' }));

    await user.click(await (await card('CRM stages')).findByRole('button', { name: 'Add stage rule' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add stage rule' }));
    await enter(user, dialog.getByLabelText('Pipeline'), 'Sales');
    await enter(user, dialog.getByLabelText('Stage'), 'Closed won');
    await user.click(dialog.getByRole('button', { name: 'Add rule' }));
    expect(await dialog.findByText('This pipeline and stage already have a rule.')).toBeInTheDocument();
    expect(server.sent(`POST ${base}/crm/stage-rules`)[0]?.body).toEqual({ pipeline: 'Sales', stage: 'Closed won', outcome: 'won' });
  });
});

describe('a WhatsApp number', () => {
  it('is registered as a claim the operator verifies, and only a verified one can be turned off', async () => {
    const server = fakeApi(
      serving({
        [`POST ${base}/whatsapp-numbers`]: json(201, pending),
        [`PATCH ${base}/whatsapp-numbers/${verified.id}`]: refused(409, 'verification_required'),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=whatsapp`);

    const claim = await rowOf('Orders line');
    expect(claim.getByText('Waiting for verification')).toBeInTheDocument();
    expect((await menuOf(user, claim, 'Orders line')).getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['Rename']);
    await user.keyboard('{Escape}');

    await user.click((await menuOf(user, await rowOf('Support line'), 'Support line')).getByRole('menuitem', { name: 'Turn off' }));
    const ask = within(await screen.findByRole('alertdialog', { name: 'Turn Support line off?' }));
    await user.click(ask.getByRole('button', { name: 'Turn off' }));
    expect(await ask.findByText('The Connect operator has not verified this number yet, so it cannot be switched.')).toBeInTheDocument();
    await user.click(ask.getByRole('button', { name: 'Keep it on' }));

    await user.click(await (await card('WhatsApp numbers')).findByRole('button', { name: 'Register number' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Register number' }));
    expect(dialog.getByText(/waits until the Connect operator confirms/)).toBeInTheDocument();
    await enter(user, dialog.getByLabelText('Phone number ID'), '+20 100 000');
    await enter(user, dialog.getByLabelText('Name'), 'Sales line');
    await user.click(dialog.getByRole('button', { name: 'Register' }));
    expect(await dialog.findByText('A phone number ID is a whole number of up to 32 digits.')).toBeInTheDocument();
    await user.clear(dialog.getByLabelText('Phone number ID'));
    await enter(user, dialog.getByLabelText('Phone number ID'), '106540352242924');
    await user.click(dialog.getByRole('button', { name: 'Register' }));
    await waitFor(() => expect(server.sent(`POST ${base}/whatsapp-numbers`)[0]?.body).toEqual({ phone_number_id: '106540352242924', name: 'Sales line' }));
  });

  it('counts the conversations that ads started', async () => {
    fakeApi(serving());
    const user = userEvent.setup();
    openApp(page);
    await tab(user, 'WhatsApp');
    const referrals = await card('Conversations started by ads');
    // The API's until day is not counted, so the range ends the day before it.
    expect(referrals.getByText('From Oct 28, 2026 through Nov 25, 2026, in UTC.')).toBeInTheDocument();
    expect(within(referrals.getByText('From an ad or post').closest('div') as HTMLElement).getByText('22')).toBeInTheDocument();
    const row = within(referrals.getByText('An ad').closest('tr') as HTMLElement);
    expect(row.getByText('120210000000001')).toBeInTheDocument();
    expect(row.getByText('20')).toBeInTheDocument();
  });
});

describe('Meta conversions', () => {
  it('turn a destination on, and add one only for a dataset that has none', async () => {
    const server = fakeApi(serving({ [`PATCH ${base}/conversion-destinations/${destination.id}`]: json(200, { ...destination, enabled: true }) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=conversions`);

    const row = await rowOf('Olive pixel');
    expect(row.getByText('Test events, code TEST123')).toBeInTheDocument();
    expect(row.getByText('Off')).toBeInTheDocument();
    // The only dataset has its destination already.
    expect((await card('Meta conversions')).queryByRole('button', { name: 'Add destination' })).not.toBeInTheDocument();
    await user.click((await menuOf(user, row, 'Olive pixel')).getByRole('menuitem', { name: 'Turn on' }));
    await waitFor(() => expect(server.sent(`PATCH ${base}/conversion-destinations/${destination.id}`)[0]?.body).toEqual({ clear_test_event_code: false, enabled: true }));
  });

  it('add a destination for a new dataset, off, with the Purchase event', async () => {
    const server = fakeApi(
      serving({
        [`GET ${base}/conversion-destinations`]: json(200, []),
        [`POST ${base}/conversion-destinations`]: json(201, destination),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=conversions`);

    await user.click(await (await card('Meta conversions')).findByRole('button', { name: 'Add destination' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add destination' }));
    expect(dialog.getByRole('textbox', { name: 'Event name' })).toHaveValue('Purchase');
    expect(dialog.getByText(/A new destination starts off/)).toBeInTheDocument();
    await enter(user, dialog.getByLabelText('Test event code'), 'TEST 1');
    await user.click(dialog.getByRole('button', { name: 'Add destination' }));
    expect(await dialog.findByText('Use up to 32 letters and digits.')).toBeInTheDocument();
    await user.clear(dialog.getByLabelText('Test event code'));
    await user.click(dialog.getByRole('button', { name: 'Add destination' }));
    await waitFor(() => expect(server.sent(`POST ${base}/conversion-destinations`)[0]?.body).toEqual({ connection_id: dataset.id, event_name: 'Purchase', test_event_code: null }));
  });

  it('connect a dataset by its number and come back to this page', async () => {
    const server = fakeApi(serving({ [`POST ${base}/connections`]: json(201, { authorization_url: 'https://www.facebook.com/dialog/oauth?state=synthetic' }) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=conversions`);

    await user.click(await (await card('Meta conversions')).findByRole('button', { name: 'Connect a dataset' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    // A dataset receives the sales Connect sends; the dialog does not speak of reading it.
    expect(dialog.getByText(/allow Connect to send the verified sales of Olive & Thyme to the dataset/)).toBeInTheDocument();
    expect(dialog.getAllByRole('radio').map((item) => (item.closest('label') as HTMLElement).textContent)).toEqual([expect.stringContaining('Meta conversions')]);
    await enter(user, dialog.getByLabelText('Dataset ID'), 'act_123');
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(await dialog.findByText('Enter the dataset ID: digits only.')).toBeInTheDocument();
    await user.clear(dialog.getByLabelText('Dataset ID'));
    await enter(user, dialog.getByLabelText('Dataset ID'), '1234567890');
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(goTo).toHaveBeenCalledWith('https://www.facebook.com/dialog/oauth?state=synthetic'));
    expect(server.sent(`POST ${base}/connections`)[0]?.body).toEqual({ provider: 'meta_capi', account: '1234567890' });
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, place: 'integrations' });
  });

  it('return from Meta to the conversions of the client that was connecting', async () => {
    fakeApi(serving());
    pendingConnection.set({ agencyId: agency.id, clientId: client.id, place: 'integrations' });
    const { router } = openApp(`/connections/complete?result=connected&connection_id=${dataset.id}`);
    await waitFor(() => expect(router.state.location.pathname).toBe(page));
    expect(await screen.findByText('Add a destination for the dataset to start sending its conversions.')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Meta conversions', selected: true })).toBeInTheDocument();
    await waitFor(() => expect(router.state.location.search).toEqual({ tab: 'conversions' }));
    expect(pendingConnection.get()).toBeNull();
  });

  it('list deliveries with their value and what Meta answered, and dismiss one after asking', async () => {
    const server = fakeApi(serving({ [`POST ${base}/conversion-deliveries/${delivery().id}/dismiss`]: json(200, delivery({ status: 'dismissed', actions: { requeue: false, dismiss: false } })) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=conversions`);

    const deliveries = await card('Deliveries');
    const row = within((await deliveries.findByText('Refused by Meta')).closest('tr') as HTMLElement);
    expect(row.getByText('Meta refused the settings of the destination')).toBeInTheDocument();
    expect(row.getByText(/250\.00/)).toBeInTheDocument();
    await user.click((await menuOf(user, row, 'Purchase')).getByRole('menuitem', { name: 'Dismiss' }));
    const ask = within(await screen.findByRole('alertdialog', { name: 'Dismiss this delivery?' }));
    await user.click(ask.getByRole('button', { name: 'Dismiss' }));
    await waitFor(() => expect(server.sent(`POST ${base}/conversion-deliveries/${delivery().id}/dismiss`)).toHaveLength(1));
  });

  it('say that deliveries need financial access when the API refuses them', async () => {
    fakeApi(asRole('analyst', serving({ [`GET ${base}/conversion-deliveries`]: refused(403, 'access_denied') })));
    openApp(`${page}?tab=conversions`);
    expect(await screen.findByText('Deliveries carry the value of each sale. People with financial access to this client see them.')).toBeInTheDocument();
  });
});

describe('a Tally form (021-A3.1)', () => {
  const tally = { id: 'a7777777-7777-4777-8777-777777777777', kind: 'tally', name: 'Lead form', status: 'active', form_id: 'wA8bQ2', callback_path: `/integrations/tally/isk_${'T'.repeat(43)}`, ...stamp };
  const secret = 'tally-signing-secret-0123456789';

  it('is added with its form and the secret set in Tally, then says what to set in Tally', async () => {
    const server = fakeApi(serving({ [`POST ${base}/integration-sources`]: json(201, { source: tally, signing_secret: null }) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(`${page}?tab=forms`);

    await user.click(await (await card('Tally forms')).findByRole('button', { name: 'Add a Tally form' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add a Tally form' }));
    await enter(user, dialog.getByLabelText('Name'), 'Lead form');
    await enter(user, dialog.getByLabelText('Form ID'), 'https://tally.so/r/wA8bQ2');
    await enter(user, dialog.getByLabelText('Signing secret'), secret);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText(/Enter 3 to 32 letters and digits/)).toBeInTheDocument();
    expect(server.sent(`POST ${base}/integration-sources`)).toHaveLength(0);
    await user.clear(dialog.getByLabelText('Form ID'));
    await enter(user, dialog.getByLabelText('Form ID'), 'wA8bQ2');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(`POST ${base}/integration-sources`)[0]?.body).toEqual({ kind: 'tally', name: 'Lead form', form_id: 'wA8bQ2', secret }));
    const setup = within(await screen.findByRole('dialog', { name: 'Set up Lead form in Tally' }));
    expect(setup.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${tally.callback_path}`);
    expect(setup.getByText('wA8bQ2')).toBeInTheDocument();
    // R031-01 and D-129: Tally fills hidden fields from the form's address, so the hidden field
    // ts_ref carries only the tracker's one-time reference and never a visitor's tracking token.
    expect(setup.getByText('ts_ref').closest('li')).toHaveTextContent(/^In the form, add a hidden field named ts_ref\.$/);
    const referenceStep = setup.getByText('continuityReference("tally")').closest('li') as HTMLElement;
    expect(referenceStep).toHaveTextContent(/Pass only that reference to the form/);
    expect(referenceStep).toHaveTextContent(/Never put a visitor's tracking token in the form or its address\./);
    expect(setup.queryByText('ts_subject')).toBeNull();
    expect(cached(queryClient)).not.toContain(secret);
  });

  it('is listed under Forms only, never among the booking and CRM sources', async () => {
    fakeApi(serving({ [`GET ${base}/integration-sources`]: json(200, [calcom, tally]) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=forms`);
    const forms = await card('Tally forms');
    expect(await forms.findByText('Lead form')).toBeInTheDocument();
    expect(forms.getByText('wA8bQ2')).toBeInTheDocument();
    expect(forms.queryByText('Bookings')).not.toBeInTheDocument();
    await tab(user, 'Bookings and CRM');
    const sources = await card('Booking and CRM sources');
    expect(await sources.findByText('Bookings')).toBeInTheDocument();
    expect(sources.queryByText('Lead form')).not.toBeInTheDocument();
  });
});

describe('a Typeform form (021-A3.2)', () => {
  const account = connection({ id: 'd3333333-3333-4333-8333-333333333333', provider: 'typeform', account: { external_account_id: 'tfacct01', label: 'Olive forms' }, last_successful_sync_at: null });
  const typeform = {
    id: 'a8888888-8888-4888-8888-888888888888',
    kind: 'typeform',
    name: 'Consultation request',
    status: 'active',
    form_id: 'kQx2Lm',
    connection_id: account.id,
    callback_path: `/integrations/typeform/isk_${'Y'.repeat(43)}`,
    ...stamp,
  };
  const formsOf = `GET ${base}/connections/${account.id}/forms`;

  it('connects a Typeform account from the Forms tab and returns there', async () => {
    const server = fakeApi(serving({ [`POST ${base}/connections`]: json(201, { authorization_url: 'https://api.typeform.com/oauth/authorize?state=synthetic' }) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=forms`);

    const typeformCard = await card('Typeform forms');
    expect(await typeformCard.findByText('Connect your Typeform account first; then choose the forms whose responses Connect receives.')).toBeInTheDocument();
    await user.click(typeformCard.getByRole('button', { name: 'Connect Typeform' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    // Only form tools are offered here, never the accounts or datasets of other pages.
    expect(dialog.getAllByRole('radio').map((item) => (item.closest('label') as HTMLElement).textContent)).toEqual([expect.stringContaining('Typeform')]);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(goTo).toHaveBeenCalledWith('https://api.typeform.com/oauth/authorize?state=synthetic'));
    expect(server.sent(`POST ${base}/connections`)[0]?.body).toEqual({ provider: 'typeform' });
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, place: 'integrations', forms: true });
  });

  it('comes back from Typeform to the Forms tab', async () => {
    fakeApi(serving({ [`GET ${base}/connections`]: json(200, [dataset, account]) }));
    pendingConnection.set({ agencyId: agency.id, clientId: client.id, place: 'integrations', forms: true });
    const { router } = openApp(`/connections/complete?result=connected&connection_id=${account.id}`);
    await waitFor(() => expect(router.state.location.pathname).toBe(page));
    expect(screen.getByRole('tab', { name: 'Forms', selected: true })).toBeInTheDocument();
  });

  it('adds a form chosen from the account, then says what to set in Typeform', async () => {
    const server = fakeApi(
      serving({
        [`GET ${base}/connections`]: json(200, [dataset, account]),
        [formsOf]: json(200, { forms: [{ id: 'kQx2Lm', title: 'Consultation request' }, { id: 'Pz81aB', title: 'Newsletter' }] }),
        [`POST ${base}/integration-sources`]: json(201, { source: typeform, signing_secret: null, warnings: ['hidden_field_missing'] }),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=forms`);

    await user.click(await (await card('Typeform forms')).findByRole('button', { name: 'Add a Typeform form' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add a Typeform form' }));
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText('Choose a form.')).toBeInTheDocument();
    expect(server.sent(`POST ${base}/integration-sources`)).toHaveLength(0);
    await user.click(await dialog.findByRole('button', { name: /Form/ }));
    await user.click(await screen.findByRole('option', { name: /Consultation request/ }));
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() =>
      expect(server.sent(`POST ${base}/integration-sources`)[0]?.body).toEqual({ kind: 'typeform', name: 'Consultation request', form_id: 'kQx2Lm', connection_id: account.id }),
    );
    const setup = within(await screen.findByRole('dialog', { name: 'Consultation request in Typeform' }));
    // D-129: the form needs ts_ref, which carries only the tracker's one-time reference.
    expect(setup.getByText(/has no hidden field named/)).toBeInTheDocument();
    expect(setup.getAllByText('ts_ref').length).toBeGreaterThan(0);
    expect(setup.getByText('continuityReference("typeform")')).toBeInTheDocument();
    expect(setup.getByText(/Never put a visitor's tracking token in the form or its address\./)).toBeInTheDocument();
    expect(setup.getByText('Typeform sends webhooks and fills hidden fields only on a paid plan.')).toBeInTheDocument();
    expect(setup.queryByRole('textbox')).toBeNull();
  });

  it('lists Typeform sources in their own card, never among bookings, and turns one off', async () => {
    const server = fakeApi(
      serving({
        [`GET ${base}/connections`]: json(200, [dataset, account]),
        [`GET ${base}/integration-sources`]: json(200, [calcom, typeform]),
        [`PATCH ${base}/integration-sources/${typeform.id}`]: json(200, { ...typeform, status: 'disabled' }),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=forms`);
    const typeformCard = await card('Typeform forms');
    expect(await typeformCard.findByText('Consultation request')).toBeInTheDocument();
    expect(typeformCard.getByText('kQx2Lm')).toBeInTheDocument();
    const menu = await menuOf(user, await rowOf('Consultation request'), 'Consultation request');
    expect(menu.queryByRole('menuitem', { name: 'Replace secret' })).toBeNull();
    await user.click(menu.getByRole('menuitem', { name: 'Turn off' }));
    const confirm = within(await screen.findByRole('alertdialog'));
    expect(confirm.getByText(/Connect removes the form's webhook/)).toBeInTheDocument();
    await user.click(confirm.getByRole('button', { name: 'Turn off' }));
    await waitFor(() => expect(server.sent(`PATCH ${base}/integration-sources/${typeform.id}`)[0]?.body).toEqual({ status: 'disabled' }));
    await tab(user, 'Bookings and CRM');
    const sources = await card('Booking and CRM sources');
    expect(await sources.findByText('Bookings')).toBeInTheDocument();
    expect(sources.queryByText('Consultation request')).not.toBeInTheDocument();
  });
});

describe('a ClickFunnels source (021-A3.3)', () => {
  const clickfunnels = {
    id: 'a9999999-9999-4999-8999-999999999990',
    kind: 'clickfunnels',
    name: 'Webinar opt-in',
    status: 'active',
    form_id: '42',
    funnel_id: '77',
    connection_id: null,
    callback_path: `/integrations/clickfunnels/isk_${'K'.repeat(43)}`,
    ...stamp,
  };
  const secret = 'clickfunnels-webhook-secret-0123';

  it('is added with its workspace, an optional funnel and the secret, then says what to set in ClickFunnels', async () => {
    const server = fakeApi(serving({ [`POST ${base}/integration-sources`]: json(201, { source: clickfunnels, signing_secret: null }) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(`${page}?tab=forms`);

    await user.click(await (await card('ClickFunnels opt-ins')).findByRole('button', { name: 'Add a ClickFunnels source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add a ClickFunnels source' }));
    await enter(user, dialog.getByLabelText('Name'), 'Webinar opt-in');
    await enter(user, dialog.getByLabelText('Workspace ID'), 'ws-42');
    await enter(user, dialog.getByLabelText('Funnel ID (optional)'), '77');
    await enter(user, dialog.getByLabelText('Webhook secret'), secret);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText('Enter digits only.')).toBeInTheDocument();
    expect(server.sent(`POST ${base}/integration-sources`)).toHaveLength(0);
    await user.clear(dialog.getByLabelText('Workspace ID'));
    await enter(user, dialog.getByLabelText('Workspace ID'), '42');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() =>
      expect(server.sent(`POST ${base}/integration-sources`)[0]?.body).toEqual({ kind: 'clickfunnels', name: 'Webinar opt-in', form_id: '42', funnel_id: '77', secret }),
    );
    const setup = within(await screen.findByRole('dialog', { name: 'Set up Webinar opt-in in ClickFunnels' }));
    expect(setup.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${clickfunnels.callback_path}`);
    expect(setup.getByText('form_submission.created')).toBeInTheDocument();
    // 021-A3.3 review O-1: the step names the action that takes ClickFunnels' secret.
    expect(setup.getByText('Replace secret').closest('li')).toHaveTextContent(/then enter it here with Replace secret in this source's menu\.$/);
    // D-129: the hidden input carries only the tracker's one-time reference, never a token.
    expect(setup.getByText('ts_ref').closest('li')).toHaveTextContent(/^In the opt-in form, add a hidden input named ts_ref\.$/);
    expect(setup.getByText('continuityReference("clickfunnels")').closest('li')).toHaveTextContent(/Never put a visitor's tracking token in the form or its address\./);
    expect(cached(queryClient)).not.toContain(secret);
  });

  it('is listed with its funnel in its own card, never among bookings', async () => {
    fakeApi(serving({ [`GET ${base}/integration-sources`]: json(200, [calcom, clickfunnels]) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=forms`);
    const sourcesCard = await card('ClickFunnels opt-ins');
    expect(await sourcesCard.findByText('Webinar opt-in')).toBeInTheDocument();
    expect(sourcesCard.getByText('42')).toBeInTheDocument();
    expect(sourcesCard.getByText('77')).toBeInTheDocument();
    // D-138 4.6: no ClickFunnels order source; its sales count through the processor's source.
    expect(sourcesCard.getByText(/ClickFunnels sales are counted through the payment source that processed them, for example a Stripe source\./)).toBeInTheDocument();
    await tab(user, 'Bookings and CRM');
    const bookings = await card('Booking and CRM sources');
    expect(await bookings.findByText('Bookings')).toBeInTheDocument();
    expect(bookings.queryByText('Webinar opt-in')).not.toBeInTheDocument();
  });
});

describe('ManyChat referrals (021-A5)', () => {
  const manychat = {
    id: 'a9999999-9999-4999-8999-999999999995',
    kind: 'manychat',
    name: 'Instagram DMs',
    status: 'active',
    form_id: null,
    funnel_id: null,
    connection_id: null,
    callback_path: `/integrations/manychat/isk_${'M'.repeat(43)}`,
    ...stamp,
  };
  const issued = `mck_${'k'.repeat(43)}`;
  const report = {
    since: '2026-10-27',
    until: '2026-11-27',
    total: 7,
    groups: [
      { flow: 'Welcome', campaign: 'Ramadan', content: 'Reel 3', ad_id: '1234567890123456', referrals: 5 },
      { flow: null, campaign: null, content: null, ad_id: null, referrals: 2 },
    ],
    truncated: true,
  };
  const withManychat = (more: Routes = {}): Routes =>
    serving({
      [`GET ${base}/integration-sources`]: json(200, [calcom, manychat]),
      [`GET ${base}/integration-sources/${manychat.id}/delivery-counts`]: json(200, {
        days: 30,
        outcomes: { applied: 2, ignored: 0, invalid: 1 },
        reasons: [{ outcome: 'invalid', reason: 'invalid_submission', count: 1 }],
      }),
      [`GET ${base}/manychat/referrals`]: json(200, report),
      ...more,
    });

  it('adds a source whose issued key is shown once with the request to set in the flow, and kept nowhere', async () => {
    const server = fakeApi(serving({ [`POST ${base}/integration-sources`]: json(201, { source: manychat, signing_secret: issued }) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(`${page}?tab=manychat`);

    await user.click(await (await card('ManyChat flows')).findByRole('button', { name: 'Add a ManyChat source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add a ManyChat source' }));
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(server.sent(`POST ${base}/integration-sources`)).toHaveLength(0);
    await enter(user, dialog.getByLabelText('Name'), 'Instagram DMs');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(`POST ${base}/integration-sources`)[0]?.body).toEqual({ kind: 'manychat', name: 'Instagram DMs' }));

    const shown = within(await screen.findByRole('dialog', { name: 'Key of Instagram DMs' }));
    expect(shown.getByRole('textbox', { name: 'Key' })).toHaveValue(issued);
    expect(shown.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${manychat.callback_path}`);
    const body = JSON.parse((shown.getByRole('textbox', { name: 'Request body' }) as HTMLTextAreaElement).value) as Record<string, string>;
    expect(Object.keys(body)).toEqual(['event_key', 'flow', 'campaign', 'content', 'ad_id', 'ts_ref']);
    expect(JSON.stringify(body)).not.toContain(issued);
    expect(shown.getByText('X-Connect-Key').closest('li')).toHaveTextContent(/use Replace key in this source's menu\.$/);
    expect(shown.getByText('event_key').closest('li')).toHaveTextContent(/the same value on every retry of one referral/);
    // D-129: ts_ref carries only the tracker's one-time reference, never a token.
    expect(shown.getByText('continuityReference("manychat")').closest('li')).toHaveTextContent(/never a visitor's tracking token\./);
    await user.click(shown.getByRole('button', { name: 'I have copied it' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(document.body.textContent).not.toContain(issued);
    expect(cached(queryClient)).not.toContain(issued);
  });

  it('says when ManyChat sources are not available on this server', async () => {
    fakeApi(serving({ [`POST ${base}/integration-sources`]: refused(503, 'integration_unavailable') }));
    const user = userEvent.setup();
    openApp(`${page}?tab=manychat`);

    await user.click(await (await card('ManyChat flows')).findByRole('button', { name: 'Add a ManyChat source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add a ManyChat source' }));
    await enter(user, dialog.getByLabelText('Name'), 'Instagram DMs');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText('ManyChat sources are not available on this workspace.')).toBeInTheDocument();
  });

  it('lists the source as a custom sender in its own card, replaces its key after asking, and turns it off', async () => {
    const replaced = `mck_${'r'.repeat(43)}`;
    const server = fakeApi(
      withManychat({
        [`PUT ${base}/integration-sources/${manychat.id}/secret`]: json(200, { source: manychat, signing_secret: replaced }),
        [`PATCH ${base}/integration-sources/${manychat.id}`]: json(200, { ...manychat, status: 'disabled' }),
      }),
    );
    const user = userEvent.setup();
    const { queryClient } = openApp(`${page}?tab=manychat`);

    const sources = await card('ManyChat flows');
    expect(await sources.findByText('Instagram DMs')).toBeInTheDocument();
    expect(sources.queryByText('Bookings')).not.toBeInTheDocument();
    const row = await rowOf('Instagram DMs');
    expect(row.getByText('ManyChat, custom sender')).toBeInTheDocument();
    const deliveries = await row.findByRole('group', { name: 'Deliveries in the last 30 days' });
    expect([...deliveries.querySelectorAll('dt')].map((term) => [term.textContent, term.nextElementSibling?.textContent])).toEqual([
      ['Counted', '2'],
      ['Submissions Connect could not read', '1'],
    ]);
    expect(sources.getByText(/never that a referral came from an ad/)).toBeInTheDocument();

    await user.click((await menuOf(user, row, 'Instagram DMs')).getByRole('menuitem', { name: 'Replace key' }));
    const confirm = within(await screen.findByRole('alertdialog', { name: 'Replace the key of Instagram DMs?' }));
    expect(server.sent(`PUT ${base}/integration-sources/${manychat.id}/secret`)).toHaveLength(0);
    await user.click(confirm.getByRole('button', { name: 'Replace key' }));
    await waitFor(() => expect(server.sent(`PUT ${base}/integration-sources/${manychat.id}/secret`)[0]?.body).toEqual({}));
    const shown = within(await screen.findByRole('dialog', { name: 'New key of Instagram DMs' }));
    expect(shown.getByRole('textbox', { name: 'Key' })).toHaveValue(replaced);
    expect(shown.getByText(/The previous key keeps working for 24 hours/)).toBeInTheDocument();
    await user.click(shown.getByRole('button', { name: 'I have copied it' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(cached(queryClient)).not.toContain(replaced);

    await user.click((await menuOf(user, await rowOf('Instagram DMs'), 'Instagram DMs')).getByRole('menuitem', { name: 'Turn off' }));
    const off = within(await screen.findByRole('alertdialog', { name: 'Turn Instagram DMs off?' }));
    expect(off.getByText(/Referrals and leads already recorded stay\./)).toBeInTheDocument();
    await user.click(off.getByRole('button', { name: 'Turn off' }));
    await waitFor(() => expect(server.sent(`PATCH ${base}/integration-sources/${manychat.id}`)[0]?.body).toEqual({ status: 'disabled' }));

    await tab(user, 'Bookings and CRM');
    const bookings = await card('Booking and CRM sources');
    expect(await bookings.findByText('Bookings')).toBeInTheDocument();
    expect(bookings.queryByText('Instagram DMs')).not.toBeInTheDocument();
  });

  it('shows every reader the referrals by flow, campaign, content and ad ID, and never a source', async () => {
    const server = fakeApi(asRole('analyst', withManychat()));
    const user = userEvent.setup();
    openApp(page);

    await tab(user, 'ManyChat');
    const referrals = await card('Referrals from ManyChat flows');
    expect(await referrals.findByText('From Oct 27, 2026 through Nov 26, 2026, in UTC.')).toBeInTheDocument();
    expect(within(referrals.getByText('Referrals', { selector: 'dt' }).closest('div') as HTMLElement).getByText('7')).toBeInTheDocument();
    const labelled = within(referrals.getByText('Welcome').closest('tr') as HTMLElement);
    expect(labelled.getByText('Ramadan')).toBeInTheDocument();
    expect(labelled.getByText('Reel 3')).toBeInTheDocument();
    expect(labelled.getByText('1234567890123456')).toBeInTheDocument();
    expect(labelled.getByText('5')).toBeInTheDocument();
    const unlabelled = referrals.getByText('2', { selector: '.u-num' }).closest('tr') as HTMLElement;
    expect(within(unlabelled).getAllByText('—')).toHaveLength(4);
    expect(referrals.getByText('Only the 500 largest groups are listed.')).toBeInTheDocument();
    expect(referrals.getByText(/Subscriber IDs, names, phone numbers and messages are never stored\./)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'ManyChat flows' })).not.toBeInTheDocument();
    expect(server.sent(`GET ${base}/integration-sources`)).toHaveLength(0);
    expect(server.requests.filter((request) => request.path.endsWith('/delivery-counts'))).toHaveLength(0);
  });

  it('says when no flow sent a referral', async () => {
    fakeApi(withManychat({ [`GET ${base}/manychat/referrals`]: json(200, { ...report, total: 0, groups: [], truncated: false }) }));
    openApp(`${page}?tab=manychat`);
    const referrals = await card('Referrals from ManyChat flows');
    expect(await referrals.findByText('No ManyChat flow sent a referral in these days.')).toBeInTheDocument();
    expect(referrals.queryByText('Only the 500 largest groups are listed.')).not.toBeInTheDocument();
  });
});

describe('Calendly bookings (021-A4.1)', () => {
  const account = connection({ id: 'd4444444-4444-4444-8444-444444444444', provider: 'calendly', account: { external_account_id: 'KITUSER0000000001', label: 'Olive calls' }, last_successful_sync_at: null });
  const calendly = {
    id: 'a9999999-9999-4999-8999-999999999991',
    kind: 'calendly',
    name: 'Discovery calls',
    status: 'active',
    form_id: null,
    funnel_id: null,
    connection_id: account.id,
    callback_path: `/integrations/calendly/isk_${'L'.repeat(43)}`,
    ...stamp,
  };

  it('connects a Calendly user from the Bookings tab and returns there', async () => {
    const server = fakeApi(serving({ [`POST ${base}/connections`]: json(201, { authorization_url: 'https://auth.calendly.com/oauth/authorize?state=synthetic' }) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);

    const calendlyCard = await card('Calendly bookings');
    expect(await calendlyCard.findByText('Connect a Calendly user first; then Connect receives its bookings.')).toBeInTheDocument();
    await user.click(calendlyCard.getByRole('button', { name: 'Connect Calendly' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    // Only booking tools are offered here, and the lead speaks of receiving, not of a dataset.
    expect(dialog.getAllByRole('radio').map((item) => (item.closest('label') as HTMLElement).textContent)).toEqual([expect.stringContaining('Calendly')]);
    expect(dialog.getByText(/allow Connect to receive what the tool sends/)).toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(goTo).toHaveBeenCalledWith('https://auth.calendly.com/oauth/authorize?state=synthetic'));
    expect(server.sent(`POST ${base}/connections`)[0]?.body).toEqual({ provider: 'calendly' });
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, place: 'integrations', bookings: true });
  });

  it('comes back from Calendly to the Bookings tab', async () => {
    fakeApi(serving({ [`GET ${base}/connections`]: json(200, [dataset, account]) }));
    pendingConnection.set({ agencyId: agency.id, clientId: client.id, place: 'integrations', bookings: true });
    const { router } = openApp(`/connections/complete?result=connected&connection_id=${account.id}`);
    await waitFor(() => expect(router.state.location.pathname).toBe(page));
    expect(screen.getByRole('tab', { name: 'Bookings and CRM', selected: true })).toBeInTheDocument();
  });

  it('receives the bookings of a connected user, then says how the embed links a visitor', async () => {
    const server = fakeApi(
      serving({
        [`GET ${base}/connections`]: json(200, [dataset, account]),
        [`POST ${base}/integration-sources`]: json(201, { source: calendly, signing_secret: null }),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);

    await user.click(await (await card('Calendly bookings')).findByRole('button', { name: 'Receive Calendly bookings' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Receive Calendly bookings' }));
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() =>
      expect(server.sent(`POST ${base}/integration-sources`)[0]?.body).toEqual({ kind: 'calendly', name: 'Calendly Olive calls', connection_id: account.id }),
    );
    const setup = within(await screen.findByRole('dialog', { name: 'Discovery calls in Calendly' }));
    expect(setup.getByText('continuity: { calendly: true }')).toBeInTheDocument();
    expect(setup.getByText(/linked to the visitor once/)).toBeInTheDocument();
    expect(setup.getByText(/the free plan included/)).toBeInTheDocument();
    expect(setup.queryByRole('textbox')).toBeNull();
  });

  it('lists the source with its user in its own card, offers no second source for that user, and turns it off', async () => {
    const server = fakeApi(
      serving({
        [`GET ${base}/connections`]: json(200, [dataset, account]),
        [`GET ${base}/integration-sources`]: json(200, [calcom, calendly]),
        [`PATCH ${base}/integration-sources/${calendly.id}`]: json(200, { ...calendly, status: 'disabled' }),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);
    const calendlyCard = await card('Calendly bookings');
    expect(await calendlyCard.findByText('Discovery calls')).toBeInTheDocument();
    expect(calendlyCard.getByText('Olive calls')).toBeInTheDocument();
    // The user already has its active source: the card offers a new connection instead.
    expect(calendlyCard.queryByRole('button', { name: 'Receive Calendly bookings' })).toBeNull();
    expect(calendlyCard.getByRole('button', { name: 'Connect Calendly' })).toBeInTheDocument();
    const sources = await card('Booking and CRM sources');
    expect(await sources.findByText('Bookings')).toBeInTheDocument();
    expect(sources.queryByText('Discovery calls')).not.toBeInTheDocument();
    const menu = await menuOf(user, await rowOf('Discovery calls'), 'Discovery calls');
    expect(menu.queryByRole('menuitem', { name: 'Replace secret' })).toBeNull();
    await user.click(menu.getByRole('menuitem', { name: 'Turn off' }));
    const confirm = within(await screen.findByRole('alertdialog'));
    expect(confirm.getByText(/Connect deletes the Calendly subscription/)).toBeInTheDocument();
    await user.click(confirm.getByRole('button', { name: 'Turn off' }));
    await waitFor(() => expect(server.sent(`PATCH ${base}/integration-sources/${calendly.id}`)[0]?.body).toEqual({ status: 'disabled' }));
  });
});

describe('HighLevel CRM (021-A4.2)', () => {
  const account = connection({ id: 'd5555555-5555-4555-8555-555555555555', provider: 'gohighlevel', account: { external_account_id: 'LocAlpha0000000001', label: 'Olive sales' }, last_successful_sync_at: null });
  const highlevel = {
    id: 'a9999999-9999-4999-8999-999999999992',
    kind: 'gohighlevel',
    name: 'Sales pipeline',
    status: 'active',
    form_id: null,
    funnel_id: null,
    connection_id: account.id,
    callback_path: '/integrations/gohighlevel/webhook',
    ...stamp,
  };

  it('connects a sub-account from the Bookings tab and returns there', async () => {
    const server = fakeApi(serving({ [`POST ${base}/connections`]: json(201, { authorization_url: 'https://marketplace.gohighlevel.com/oauth/chooselocation?state=synthetic' }) }));
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);

    const highlevelCard = await card('HighLevel CRM');
    expect(await highlevelCard.findByText('Connect a HighLevel sub-account first; then Connect receives its events.')).toBeInTheDocument();
    await user.click(highlevelCard.getByRole('button', { name: 'Connect HighLevel' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    // Only CRM accounts are offered here.
    expect(dialog.getAllByRole('radio').map((item) => (item.closest('label') as HTMLElement).textContent)).toEqual([expect.stringContaining('HighLevel')]);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(goTo).toHaveBeenCalledWith('https://marketplace.gohighlevel.com/oauth/chooselocation?state=synthetic'));
    expect(server.sent(`POST ${base}/connections`)[0]?.body).toEqual({ provider: 'gohighlevel' });
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, place: 'integrations', crm: true });
  });

  it('comes back from HighLevel to the Bookings tab', async () => {
    fakeApi(serving({ [`GET ${base}/connections`]: json(200, [dataset, account]) }));
    pendingConnection.set({ agencyId: agency.id, clientId: client.id, place: 'integrations', crm: true });
    const { router } = openApp(`/connections/complete?result=connected&connection_id=${account.id}`);
    await waitFor(() => expect(router.state.location.pathname).toBe(page));
    expect(screen.getByRole('tab', { name: 'Bookings and CRM', selected: true })).toBeInTheDocument();
  });

  it('adds the source of a connected sub-account, then shows the one app-level address and the six events', async () => {
    const server = fakeApi(
      serving({
        [`GET ${base}/connections`]: json(200, [dataset, account]),
        [`POST ${base}/integration-sources`]: json(201, { source: highlevel, signing_secret: null }),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);

    await user.click(await (await card('HighLevel CRM')).findByRole('button', { name: 'Receive HighLevel events' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Receive HighLevel events' }));
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() =>
      expect(server.sent(`POST ${base}/integration-sources`)[0]?.body).toEqual({ kind: 'gohighlevel', name: 'HighLevel Olive sales', connection_id: account.id }),
    );
    const setup = within(await screen.findByRole('dialog', { name: 'Sales pipeline in HighLevel' }));
    expect(setup.getByRole('textbox', { name: 'Callback address' })).toHaveValue('http://127.0.0.1:8000/integrations/gohighlevel/webhook');
    expect(setup.getByText('OpportunityCreate, OpportunityStageUpdate, OpportunityStatusUpdate, AppointmentCreate, AppointmentUpdate, AppointmentDelete')).toBeInTheDocument();
    expect(setup.getByText(/never moves a deal back/)).toBeInTheDocument();
    expect(setup.getByText('won').closest('li')).toHaveTextContent(/add a stage rule with the opportunity's pipeline ID and the stage won\.$/);
  });

  it('says when the sub-account already sends to another source', async () => {
    fakeApi(
      serving({
        [`GET ${base}/connections`]: json(200, [dataset, account]),
        [`POST ${base}/integration-sources`]: refused(409, 'source_exists'),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);
    await user.click(await (await card('HighLevel CRM')).findByRole('button', { name: 'Receive HighLevel events' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Receive HighLevel events' }));
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText('This sub-account already sends its events to an active source in Connect.')).toBeInTheDocument();
  });

  it('lists the source with its sub-account in its own card and turns it off', async () => {
    const server = fakeApi(
      serving({
        [`GET ${base}/connections`]: json(200, [dataset, account]),
        [`GET ${base}/integration-sources`]: json(200, [calcom, highlevel]),
        [`PATCH ${base}/integration-sources/${highlevel.id}`]: json(200, { ...highlevel, status: 'disabled' }),
      }),
    );
    const user = userEvent.setup();
    openApp(`${page}?tab=bookings`);
    const highlevelCard = await card('HighLevel CRM');
    expect(await highlevelCard.findByText('Sales pipeline')).toBeInTheDocument();
    expect(highlevelCard.getByText('Olive sales')).toBeInTheDocument();
    expect(highlevelCard.queryByRole('button', { name: 'Receive HighLevel events' })).toBeNull();
    const sources = await card('Booking and CRM sources');
    expect(await sources.findByText('Bookings')).toBeInTheDocument();
    expect(sources.queryByText('Sales pipeline')).not.toBeInTheDocument();
    const menu = await menuOf(user, await rowOf('Sales pipeline'), 'Sales pipeline');
    expect(menu.queryByRole('menuitem', { name: 'Replace secret' })).toBeNull();
    await user.click(menu.getByRole('menuitem', { name: 'Turn off' }));
    const confirm = within(await screen.findByRole('alertdialog'));
    expect(confirm.getByText(/This sub-account's events stop being received/)).toBeInTheDocument();
    await user.click(confirm.getByRole('button', { name: 'Turn off' }));
    await waitFor(() => expect(server.sent(`PATCH ${base}/integration-sources/${highlevel.id}`)[0]?.body).toEqual({ status: 'disabled' }));
  });
});

describe('Stripe payments (021-A6.1)', () => {
  const signing = 'whsec_synthetic-signing-0001';
  const restricted = `rk_test_${'K'.repeat(16)}`;
  const stripe = {
    id: 'a8888888-8888-4888-8888-888888888888',
    provider: 'stripe',
    region: 'global',
    name: 'Online store',
    status: 'active',
    callback_path: `/payments/stripe/callback/ppk_${'S'.repeat(43)}`,
    live_integration_ids: [],
    ...stamp,
  };

  it('adds a source with both keys, keeps neither, and shows how to set up Stripe', async () => {
    const server = fakeApi(serving({ [`POST ${base}/payment-sources/stripe`]: json(201, stripe) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(page);

    const stripeCard = await card('Stripe payments');
    expect(await stripeCard.findByText('No Stripe source yet')).toBeInTheDocument();
    await user.click(stripeCard.getByRole('button', { name: 'Add Stripe source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add Stripe source' }));
    await enter(user, dialog.getByLabelText('Name'), 'Online store');
    await enter(user, dialog.getByLabelText('Endpoint signing secret'), 'sk_live_wrong_kind_of_key');
    await enter(user, dialog.getByLabelText('Restricted key'), restricted);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText('Paste the secret that starts with whsec_.')).toBeInTheDocument();
    expect(server.sent(`POST ${base}/payment-sources/stripe`)).toHaveLength(0);
    await user.clear(dialog.getByLabelText('Endpoint signing secret'));
    await enter(user, dialog.getByLabelText('Endpoint signing secret'), signing);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() =>
      expect(server.sent(`POST ${base}/payment-sources/stripe`)[0]?.body).toEqual({ name: 'Online store', webhook_secret: signing, restricted_key: restricted, confirm_no_overlap: false }),
    );
    const setup = within(await screen.findByRole('dialog', { name: 'Set up Online store in Stripe' }));
    expect(setup.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${stripe.callback_path}`);
    expect(setup.getByText('2026-11-18.endive')).toBeInTheDocument();
    expect(setup.getByText(/charge\.succeeded, charge\.captured, refund\.created, refund\.updated, refund\.failed, charge\.dispute\.created, charge\.dispute\.closed/)).toBeInTheDocument();
    expect(setup.getByText(/Read on Charges, Refunds and Disputes and None on everything else/)).toBeInTheDocument();
    expect(cached(queryClient)).not.toContain(signing);
    expect(cached(queryClient)).not.toContain(restricted);
    expect(everythingStored()).not.toContain(restricted);
  });

  it('asks to confirm that a store does not record the same payments when the API asks', async () => {
    let answers = 0;
    const route = `POST ${base}/payment-sources/stripe`;
    const server = fakeApi(serving({ [route]: () => (answers++ === 0 ? refused(409, 'overlap_confirmation_required') : json(201, stripe)) }));
    const user = userEvent.setup();
    openApp(page);
    await user.click(await (await card('Stripe payments')).findByRole('button', { name: 'Add Stripe source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add Stripe source' }));
    await enter(user, dialog.getByLabelText('Name'), 'Online store');
    await enter(user, dialog.getByLabelText('Endpoint signing secret'), signing);
    await enter(user, dialog.getByLabelText('Restricted key'), restricted);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    const confirm = await dialog.findByRole('checkbox');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(server.sent(route)).toHaveLength(1);
    await user.click(confirm);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(route)[1]?.body).toMatchObject({ confirm_no_overlap: true }));
  });

  it('lists the source in its own card, reads back 30 days and says what it found', async () => {
    const reconcile = `POST ${base}/payment-sources/${stripe.id}/reconcile`;
    const server = fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: json(200, [paymob, stripe]),
        [reconcile]: json(200, {
          charges: 4,
          refunds: 1,
          disputes: 2,
          outcomes: { stored: 4, duplicate: 1, not_posted: 2, unmapped: 0, test_mode: 0 },
          reasons: [
            { outcome: 'not_posted', reason: 'authorization', count: 1 },
            { outcome: 'not_posted', reason: 'dispute_held', count: 1 },
          ],
          truncated: false,
          deferred: false,
        }),
      }),
    );
    const user = userEvent.setup();
    openApp(page);
    const paymobCard = await card('Paymob payments');
    expect(await paymobCard.findByText('Online shop')).toBeInTheDocument();
    expect(paymobCard.queryByText('Online store')).toBeNull();
    const source = within((await screen.findByRole('heading', { name: 'Online store', level: 3 })).closest('article') as HTMLElement);
    expect(source.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${stripe.callback_path}`);
    const menu = await menuOf(user, source, 'Online store');
    expect(menu.queryByRole('menuitem', { name: 'Replace secret' })).toBeNull();
    await user.click(menu.getByRole('menuitem', { name: 'Read the last 30 days' }));
    await waitFor(() => expect(server.sent(reconcile)[0]?.body).toEqual({ days: 30 }));
    expect(await source.findByText('4 charges, 1 refund and 2 disputes read: 4 new, 1 already recorded, 0 in test mode.')).toBeInTheDocument();
    // O-4 (D-136): what was not counted and why. Authorized and disputed payments are expected states.
    expect(notCounted(source)).toEqual([
      ['Authorized, not captured', '1'],
      ['Disputes still open', '1'],
    ]);
    expect(source.getByText('Read from Stripe').closest('.c-banner')).toHaveClass('c-banner--success');
  });

  it('warns when the read met objects it could not map, and says which (O-4)', async () => {
    const reconcile = `POST ${base}/payment-sources/${stripe.id}/reconcile`;
    fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: json(200, [stripe]),
        [reconcile]: json(200, {
          charges: 1,
          refunds: 1,
          disputes: 0,
          outcomes: { stored: 1, duplicate: 0, not_posted: 0, unmapped: 1, test_mode: 0 },
          reasons: [{ outcome: 'unmapped', reason: 'invalid_parent', count: 1 }],
          truncated: false,
          deferred: false,
        }),
      }),
    );
    const user = userEvent.setup();
    openApp(page);
    const source = within((await screen.findByRole('heading', { name: 'Online store', level: 3 })).closest('article') as HTMLElement);
    await user.click((await menuOf(user, source, 'Online store')).getByRole('menuitem', { name: 'Read the last 30 days' }));
    expect(await source.findByText('1 charge, 1 refund and 0 disputes read: 1 new, 0 already recorded, 0 in test mode.')).toBeInTheDocument();
    expect(source.getByText('Read from Stripe').closest('.c-banner')).toHaveClass('c-banner--warning');
    expect(notCounted(source)).toEqual([['Refunds or disputes that name no payment', '1']]);
  });

  it('says when Stripe refuses the restricted key', async () => {
    fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [stripe]), [`POST ${base}/payment-sources/${stripe.id}/reconcile`]: refused(409, 'read_key_rejected') }));
    const user = userEvent.setup();
    openApp(page);
    const source = within((await screen.findByRole('heading', { name: 'Online store', level: 3 })).closest('article') as HTMLElement);
    await user.click((await menuOf(user, source, 'Online store')).getByRole('menuitem', { name: 'Read the last 30 days' }));
    expect(await source.findByText(/Stripe refused the restricted key/)).toBeInTheDocument();
  });

  it('says when the keys changed while Stripe was answering', async () => {
    fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [stripe]), [`POST ${base}/payment-sources/${stripe.id}/reconcile`]: refused(409, 'source_changed') }));
    const user = userEvent.setup();
    openApp(page);
    const source = within((await screen.findByRole('heading', { name: 'Online store', level: 3 })).closest('article') as HTMLElement);
    await user.click((await menuOf(user, source, 'Online store')).getByRole('menuitem', { name: 'Read the last 30 days' }));
    expect(await source.findByText(/keys changed while Stripe was answering, so nothing was recorded/)).toBeInTheDocument();
  });

  it('replaces only the keys that changed', async () => {
    const route = `PUT ${base}/payment-sources/${stripe.id}/stripe-keys`;
    const server = fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [stripe]), [route]: json(200, stripe) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(page);
    const source = within((await screen.findByRole('heading', { name: 'Online store', level: 3 })).closest('article') as HTMLElement);
    await user.click((await menuOf(user, source, 'Online store')).getByRole('menuitem', { name: 'Replace keys' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Replace the keys of Online store' }));
    await user.click(dialog.getByRole('button', { name: 'Replace' }));
    expect(await dialog.findByText('Give a new signing secret, a new restricted key or both.')).toBeInTheDocument();
    await enter(user, dialog.getByLabelText('Restricted key'), restricted);
    await user.click(dialog.getByRole('button', { name: 'Replace' }));
    await waitFor(() => expect(server.sent(route)[0]?.body).toEqual({ restricted_key: restricted }));
    expect(cached(queryClient)).not.toContain(restricted);
  });
});

describe('Whop payments (021-A6.2)', () => {
  const secret = 'ws_synthetic-signing-0001';
  const key = 'whop-synthetic-api-key-0001';
  const whop = {
    id: 'a9999999-9999-4999-8999-999999999999',
    provider: 'whop',
    region: 'global',
    name: 'Course sales',
    status: 'active',
    callback_path: `/payments/whop/callback/ppk_${'W'.repeat(43)}`,
    live_integration_ids: [],
    account_ref: 'biz_SYNTHETIC1',
    environment: 'live',
    ...stamp,
  };
  const sandbox = {
    ...whop,
    id: 'a9999999-9999-4999-8999-99999999999a',
    name: 'Course tests',
    environment: 'sandbox',
    callback_path: `/payments/whop/callback/ppk_${'X'.repeat(43)}`,
  };
  const article = async (name: string) => within((await screen.findByRole('heading', { name, level: 3 })).closest('article') as HTMLElement);

  it('adds a source bound to a business and an environment, keeps neither key, and shows how to set up Whop', async () => {
    const route = `POST ${base}/payment-sources/whop`;
    // Without its secret the source starts off (D-135).
    const server = fakeApi(serving({ [route]: json(201, { ...sandbox, status: 'disabled' }) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(page);
    const whopCard = await card('Whop payments');
    expect(await whopCard.findByText('No Whop source yet')).toBeInTheDocument();
    await user.click(whopCard.getByRole('button', { name: 'Add Whop source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add Whop source' }));
    expect(dialog.getByRole('radio', { name: /^Sandbox/ })).toBeChecked();
    expect(dialog.getByText(/Optional: leave it empty to get the webhook address first\. The source stays off until you save the secret with Replace keys and choose Turn on\./)).toBeInTheDocument();
    await enter(user, dialog.getByLabelText('Name'), 'Course tests');
    await enter(user, dialog.getByLabelText('Business ID'), 'company_1');
    await enter(user, dialog.getByLabelText('Webhook secret'), 'whsec_wrong_kind_0001');
    await enter(user, dialog.getByLabelText('API key'), key);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText('Paste the business ID that starts with biz_.')).toBeInTheDocument();
    expect(dialog.getByText('Paste the secret that starts with ws_.')).toBeInTheDocument();
    expect(server.sent(route)).toHaveLength(0);
    await user.clear(dialog.getByLabelText('Business ID'));
    await enter(user, dialog.getByLabelText('Business ID'), 'biz_SYNTHETIC1');
    await user.clear(dialog.getByLabelText('Webhook secret'));
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() =>
      expect(server.sent(route)[0]?.body).toEqual({ name: 'Course tests', business_id: 'biz_SYNTHETIC1', environment: 'sandbox', api_key: key, confirm_no_overlap: false }),
    );
    const setup = within(await screen.findByRole('dialog', { name: 'Set up Course tests in Whop' }));
    expect(setup.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${sandbox.callback_path}`);
    // The webhook is created through the sandbox's API, pinned to the version Connect reads (D-135).
    expect(setup.getByText('https://sandbox-api.whop.com/api/v1/webhooks')).toBeInTheDocument();
    expect(setup.getAllByText('2026-12-04-1')).toHaveLength(2);
    expect(setup.getByText(/developer:manage_webhook: give this address and the API version date/)).toBeInTheDocument();
    expect(setup.getByText(/Connect records no event of a webhook without that version\./)).toBeInTheDocument();
    expect(setup.getByText('biz_SYNTHETIC1')).toBeInTheDocument();
    expect(setup.getByText(/payment\.succeeded, refund\.created, refund\.updated, dispute\.created, dispute\.updated/)).toBeInTheDocument();
    expect(setup.getByText(/into this source with Replace keys, then choose Turn on\./)).toBeInTheDocument();
    expect(setup.getByText(/payment:basic:read and nothing else/)).toBeInTheDocument();
    expect(setup.getByText(/never calls Whop's production API/)).toBeInTheDocument();
    expect(cached(queryClient)).not.toContain(secret);
    expect(cached(queryClient)).not.toContain(key);
    expect(everythingStored()).not.toContain(key);
  });

  it('asks to confirm that a store does not record the same payments when the API asks', async () => {
    let answers = 0;
    const route = `POST ${base}/payment-sources/whop`;
    const server = fakeApi(serving({ [route]: () => (answers++ === 0 ? refused(409, 'overlap_confirmation_required') : json(201, whop)) }));
    const user = userEvent.setup();
    openApp(page);
    await user.click(await (await card('Whop payments')).findByRole('button', { name: 'Add Whop source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add Whop source' }));
    await enter(user, dialog.getByLabelText('Name'), 'Course sales');
    await enter(user, dialog.getByLabelText('Business ID'), 'biz_SYNTHETIC1');
    await enter(user, dialog.getByLabelText('Webhook secret'), secret);
    await enter(user, dialog.getByLabelText('API key'), key);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    const confirm = await dialog.findByRole('checkbox');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(server.sent(route)).toHaveLength(1);
    await user.click(confirm);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(route)[1]?.body).toMatchObject({ environment: 'sandbox', confirm_no_overlap: true }));
  });

  it('lists live and sandbox sources in their own card, reads back 30 days and says what it found', async () => {
    const reconcile = `POST ${base}/payment-sources/${whop.id}/reconcile`;
    const server = fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: json(200, [paymob, whop, sandbox]),
        [reconcile]: json(200, {
          charges: 0,
          refunds: 0,
          disputes: 0,
          payments: 3,
          outcomes: { stored: 2, duplicate: 1, not_posted: 0, unmapped: 0, test_mode: 0 },
          reasons: [],
          truncated: false,
          deferred: false,
        }),
      }),
    );
    const user = userEvent.setup();
    openApp(page);
    const source = await article('Course sales');
    expect(source.getByText('biz_SYNTHETIC1')).toBeInTheDocument();
    expect(source.getByText('Live')).toBeInTheDocument();
    expect(source.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${whop.callback_path}`);
    expect((await article('Course tests')).getByText('Sandbox: tests only')).toBeInTheDocument();
    expect((await card('Stripe payments')).queryByText('Course sales')).toBeNull();
    expect((await card('Paymob payments')).queryByText('Course sales')).toBeNull();
    const menu = await menuOf(user, source, 'Course sales');
    expect(menu.queryByRole('menuitem', { name: 'Replace secret' })).toBeNull();
    await user.click(menu.getByRole('menuitem', { name: 'Read the last 30 days' }));
    await waitFor(() => expect(server.sent(reconcile)[0]?.body).toEqual({ days: 30 }));
    expect(await source.findByText('3 payments read: 2 new, 1 already recorded, 0 from the sandbox.')).toBeInTheDocument();
    // Nothing was left out, so nothing is listed as not counted.
    expect(source.queryByText('Not counted')).toBeNull();
    expect(source.getByText('Read from Whop').closest('.c-banner')).toHaveClass('c-banner--success');
  });

  it('says why payments were not counted, and warns when they belong to another business (O-4)', async () => {
    const reconcile = `POST ${base}/payment-sources/${whop.id}/reconcile`;
    fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: json(200, [whop]),
        [reconcile]: json(200, {
          charges: 0,
          refunds: 0,
          disputes: 0,
          payments: 4,
          outcomes: { stored: 0, duplicate: 0, not_posted: 0, unmapped: 4, test_mode: 0 },
          reasons: [
            { outcome: 'unmapped', reason: 'account_mismatch', count: 3 },
            { outcome: 'unmapped', reason: 'reason_added_later', count: 1 },
          ],
          truncated: false,
          deferred: false,
        }),
      }),
    );
    const user = userEvent.setup();
    openApp(page);
    const source = await article('Course sales');
    await user.click((await menuOf(user, source, 'Course sales')).getByRole('menuitem', { name: 'Read the last 30 days' }));
    expect(await source.findByText('4 payments read: 0 new, 0 already recorded, 0 from the sandbox.')).toBeInTheDocument();
    expect(source.getByText('Read from Whop').closest('.c-banner')).toHaveClass('c-banner--warning');
    expect(notCounted(source)).toEqual([
      ["Payments of another business: check this source's business ID", '3'],
      ['reason_added_later', '1'],
    ]);
    // A code without a sentence yet is shown as it is.
    expect(source.getByText('reason_added_later')).toHaveClass('u-mono');
  });

  it('says when Whop refuses the API key', async () => {
    fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [whop]), [`POST ${base}/payment-sources/${whop.id}/reconcile`]: refused(409, 'read_key_rejected') }));
    const user = userEvent.setup();
    openApp(page);
    const source = await article('Course sales');
    await user.click((await menuOf(user, source, 'Course sales')).getByRole('menuitem', { name: 'Read the last 30 days' }));
    expect(await source.findByText(/Whop refused the API key/)).toBeInTheDocument();
  });

  it('says when the keys changed while Whop was answering', async () => {
    fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [whop]), [`POST ${base}/payment-sources/${whop.id}/reconcile`]: refused(409, 'source_changed') }));
    const user = userEvent.setup();
    openApp(page);
    const source = await article('Course sales');
    await user.click((await menuOf(user, source, 'Course sales')).getByRole('menuitem', { name: 'Read the last 30 days' }));
    expect(await source.findByText(/keys changed while Whop was answering, so nothing was recorded/)).toBeInTheDocument();
  });

  it('asks for the webhook secret before a source turns on, then shows it receiving', async () => {
    const off = { ...whop, status: 'disabled' };
    const turn = `PATCH ${base}/payment-sources/${whop.id}`;
    const keys = `PUT ${base}/payment-sources/${whop.id}/whop-keys`;
    let saved = false;
    let on = false;
    const server = fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: () => json(200, [on ? whop : off]),
        [keys]: () => {
          saved = true;
          return json(200, off);
        },
        [turn]: () => {
          if (!saved) return refused(409, 'webhook_secret_required');
          on = true;
          return json(200, whop);
        },
      }),
    );
    const user = userEvent.setup();
    openApp(page);
    const source = await article('Course sales');
    expect(source.getByText('Off')).toBeInTheDocument();
    await user.click((await menuOf(user, source, 'Course sales')).getByRole('menuitem', { name: 'Turn on' }));
    expect(await source.findByText('Save the webhook secret first: choose Replace keys, paste the secret that starts with ws_, then choose Turn on.')).toBeInTheDocument();
    expect(source.getByText('Off')).toBeInTheDocument();
    await user.click((await menuOf(user, source, 'Course sales')).getByRole('menuitem', { name: 'Replace keys' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Replace the keys of Course sales' }));
    expect(dialog.getByText('Starts with ws_. Whop shows it when the webhook is created.')).toBeInTheDocument();
    await enter(user, dialog.getByLabelText('Webhook secret'), secret);
    await user.click(dialog.getByRole('button', { name: 'Replace' }));
    await waitFor(() => expect(server.sent(keys)[0]?.body).toEqual({ webhook_secret: secret }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Replace the keys of Course sales' })).toBeNull());
    await user.click((await menuOf(user, source, 'Course sales')).getByRole('menuitem', { name: 'Turn on' }));
    expect(await source.findByText('Receiving')).toBeInTheDocument();
    expect(server.sent(turn).map((request) => request.body)).toEqual([
      { status: 'active', confirm_no_overlap: false },
      { status: 'active', confirm_no_overlap: false },
    ]);
    expect(source.queryByText(/Save the webhook secret first/)).toBeNull();
  });

  it('replaces only the keys that changed', async () => {
    const route = `PUT ${base}/payment-sources/${whop.id}/whop-keys`;
    const server = fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [whop]), [route]: json(200, whop) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(page);
    const source = await article('Course sales');
    await user.click((await menuOf(user, source, 'Course sales')).getByRole('menuitem', { name: 'Replace keys' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Replace the keys of Course sales' }));
    await user.click(dialog.getByRole('button', { name: 'Replace' }));
    expect(await dialog.findByText('Give a new webhook secret, a new API key or both.')).toBeInTheDocument();
    await enter(user, dialog.getByLabelText('API key'), key);
    await user.click(dialog.getByRole('button', { name: 'Replace' }));
    await waitFor(() => expect(server.sent(route)[0]?.body).toEqual({ api_key: key }));
    expect(cached(queryClient)).not.toContain(key);
  });
});

describe('Kashier payments (021-A6.3)', () => {
  const key = 'kashier-synthetic-payment-key-0001';
  const kashier = {
    id: 'abbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
    provider: 'kashier',
    region: 'egypt',
    name: 'Kashier shop',
    status: 'active',
    callback_path: `/payments/kashier/callback/ppk_${'K'.repeat(43)}`,
    live_integration_ids: [],
    account_ref: 'MID-12345-678',
    environment: 'live',
    ...stamp,
  };
  const testMode = {
    ...kashier,
    id: 'abbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbc',
    name: 'Kashier tests',
    environment: 'test',
    callback_path: `/payments/kashier/callback/ppk_${'T'.repeat(43)}`,
  };
  const article = async (name: string) => within((await screen.findByRole('heading', { name, level: 3 })).closest('article') as HTMLElement);

  it('adds a source bound to a declared merchant and mode, keeps no key, and says that no amount counts yet', async () => {
    const route = `POST ${base}/payment-sources/kashier`;
    const server = fakeApi(serving({ [route]: json(201, testMode) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(page);
    const kashierCard = await card('Kashier payments');
    expect(await kashierCard.findByText('No Kashier source yet')).toBeInTheDocument();
    // The gate (D-136 (4)) is stated on the card itself, before any source exists.
    expect(kashierCard.getByText('Amounts are not counted yet')).toBeInTheDocument();
    expect(kashierCard.getByText(/payments received before then may never be counted\./)).toBeInTheDocument();
    await user.click(kashierCard.getByRole('button', { name: 'Add Kashier source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add Kashier source' }));
    expect(dialog.getByRole('radio', { name: /^Test mode/ })).toBeChecked();
    expect(dialog.getByText(/Kashier's events carry neither, so Connect cannot check them\./)).toBeInTheDocument();
    expect(dialog.getByText(/It is not the Secret Key\./)).toBeInTheDocument();
    await enter(user, dialog.getByLabelText('Name'), 'Kashier tests');
    await enter(user, dialog.getByLabelText('Merchant ID'), 'mid-12345');
    await enter(user, dialog.getByLabelText('Payment API Key'), 'short');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(await dialog.findByText('Enter the merchant ID that starts with MID-.')).toBeInTheDocument();
    expect(dialog.getByText('Paste the Payment API Key: 8 to 256 characters without spaces.')).toBeInTheDocument();
    expect(server.sent(route)).toHaveLength(0);
    await user.clear(dialog.getByLabelText('Merchant ID'));
    await enter(user, dialog.getByLabelText('Merchant ID'), 'MID-12345-678');
    await user.clear(dialog.getByLabelText('Payment API Key'));
    await enter(user, dialog.getByLabelText('Payment API Key'), key);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() =>
      expect(server.sent(route)[0]?.body).toEqual({ name: 'Kashier tests', merchant_id: 'MID-12345-678', mode: 'test', payment_api_key: key, confirm_no_overlap: false }),
    );
    const setup = within(await screen.findByRole('dialog', { name: 'Set up Kashier tests in Kashier' }));
    expect(setup.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${testMode.callback_path}`);
    expect(setup.getByText(/in test mode, add a webhook with this address for the events/)).toBeInTheDocument();
    expect(setup.getByText('pay, refund')).toBeInTheDocument();
    expect(setup.getByText(/counts no amount until the amount unit is confirmed\. A partial refund matches no webhook subscription in Kashier\./)).toBeInTheDocument();
    expect(cached(queryClient)).not.toContain(key);
    expect(everythingStored()).not.toContain(key);
  });

  it('asks to confirm that a store does not record the same payments when the API asks', async () => {
    let answers = 0;
    const route = `POST ${base}/payment-sources/kashier`;
    const server = fakeApi(serving({ [route]: () => (answers++ === 0 ? refused(409, 'overlap_confirmation_required') : json(201, kashier)) }));
    const user = userEvent.setup();
    openApp(page);
    await user.click(await (await card('Kashier payments')).findByRole('button', { name: 'Add Kashier source' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add Kashier source' }));
    await enter(user, dialog.getByLabelText('Name'), 'Kashier shop');
    await enter(user, dialog.getByLabelText('Merchant ID'), 'MID-12345-678');
    await user.click(dialog.getByRole('radio', { name: /^Live/ }));
    await enter(user, dialog.getByLabelText('Payment API Key'), key);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    const confirm = await dialog.findByRole('checkbox');
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    expect(server.sent(route)).toHaveLength(1);
    await user.click(confirm);
    await user.click(dialog.getByRole('button', { name: 'Add source' }));
    await waitFor(() => expect(server.sent(route)[1]?.body).toMatchObject({ mode: 'live', confirm_no_overlap: true }));
  });

  it('lists live and test sources with the merchant as entered, and offers no read-back', async () => {
    fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [paymob, kashier, testMode]) }));
    const user = userEvent.setup();
    openApp(page);
    const live = await article('Kashier shop');
    expect(live.getByText('MID-12345-678')).toBeInTheDocument();
    expect(live.getByText(/, as entered/)).toBeInTheDocument();
    expect(live.getByText('Live')).toBeInTheDocument();
    expect(live.getByText('Receiving')).toBeInTheDocument();
    expect(live.getByRole('textbox', { name: 'Callback address' })).toHaveValue(`http://127.0.0.1:8000${kashier.callback_path}`);
    expect((await article('Kashier tests')).getByText('Test mode: tests only')).toBeInTheDocument();
    const menu = await menuOf(user, live, 'Kashier shop');
    // Nothing in this unit reads Kashier (fact sheet section 4).
    expect(menu.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['How to set up', 'Replace key', 'Rename', 'Turn off']);
    await user.keyboard('{Escape}');
    // Each card lists only its own provider's sources.
    expect((await card('Paymob payments')).queryByText('Kashier shop')).toBeNull();
    expect((await card('Kashier payments')).queryByText('Online shop')).toBeNull();
  });

  it('replaces the Payment API Key and keeps none of it', async () => {
    const route = `PUT ${base}/payment-sources/${kashier.id}/kashier-key`;
    const server = fakeApi(serving({ [`GET ${base}/payment-sources`]: json(200, [kashier]), [route]: json(200, kashier) }));
    const user = userEvent.setup();
    const { queryClient } = openApp(page);
    const source = await article('Kashier shop');
    await user.click((await menuOf(user, source, 'Kashier shop')).getByRole('menuitem', { name: 'Replace key' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Replace the Payment API Key of Kashier shop' }));
    expect(dialog.getByText(/The current key keeps working for 24 hours/)).toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Replace key' }));
    expect(await dialog.findByText('This field is needed.')).toBeInTheDocument();
    expect(server.sent(route)).toHaveLength(0);
    await enter(user, dialog.getByLabelText('Payment API Key'), key);
    await user.click(dialog.getByRole('button', { name: 'Replace key' }));
    await waitFor(() => expect(server.sent(route)[0]?.body).toEqual({ payment_api_key: key }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Replace the Payment API Key of Kashier shop' })).toBeNull());
    expect(cached(queryClient)).not.toContain(key);
    expect(everythingStored()).not.toContain(key);
  });

  it('asks before turning a source off, and about a store when it turns on again', async () => {
    let on = true;
    let answers = 0;
    const route = `PATCH ${base}/payment-sources/${kashier.id}`;
    const server = fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: () => json(200, [on ? kashier : { ...kashier, status: 'disabled' }]),
        [route]: (request) => {
          const body = request.body as { status: string };
          if (body.status === 'disabled') {
            on = false;
            return json(200, { ...kashier, status: 'disabled' });
          }
          if (answers++ === 0) return refused(409, 'overlap_confirmation_required');
          on = true;
          return json(200, kashier);
        },
      }),
    );
    const user = userEvent.setup();
    openApp(page);
    const source = await article('Kashier shop');
    await user.click((await menuOf(user, source, 'Kashier shop')).getByRole('menuitem', { name: 'Turn off' }));
    const off = within(await screen.findByRole('alertdialog', { name: 'Turn Kashier shop off?' }));
    expect(off.getByText("Kashier's events to this source stop being recorded and are refused.")).toBeInTheDocument();
    await user.click(off.getByRole('button', { name: 'Turn off' }));
    await waitFor(() => expect(server.sent(route)[0]?.body).toEqual({ status: 'disabled', confirm_no_overlap: false }));
    expect(await source.findByText('Off')).toBeInTheDocument();
    await user.click((await menuOf(user, source, 'Kashier shop')).getByRole('menuitem', { name: 'Turn on' }));
    const ask = within(await screen.findByRole('alertdialog', { name: 'Turn Kashier shop on?' }));
    await user.click(ask.getByRole('button', { name: 'Confirm and turn on' }));
    await waitFor(() => expect(server.sent(route)).toHaveLength(3));
    expect(server.sent(route).map((request) => request.body)).toEqual([
      { status: 'disabled', confirm_no_overlap: false },
      { status: 'active', confirm_no_overlap: false },
      { status: 'active', confirm_no_overlap: true },
    ]);
    expect(await source.findByText('Receiving')).toBeInTheDocument();
  });
});

describe('the deliveries of a payment source (W1, D-138 4.3 and 4.4)', () => {
  const stripe = {
    id: 'acccccc1-cccc-4ccc-8ccc-cccccccccccc',
    provider: 'stripe',
    region: 'global',
    name: 'Online store',
    status: 'active',
    callback_path: `/payments/stripe/callback/ppk_${'S'.repeat(43)}`,
    live_integration_ids: [],
    account_ref: null,
    environment: null,
    ...stamp,
  };
  const kashier = {
    id: 'acccccc2-cccc-4ccc-8ccc-cccccccccccc',
    provider: 'kashier',
    region: 'egypt',
    name: 'Kashier shop',
    status: 'active',
    callback_path: `/payments/kashier/callback/ppk_${'K'.repeat(43)}`,
    live_integration_ids: [],
    account_ref: 'MID-12345-678',
    environment: 'live',
    ...stamp,
  };
  const countsOf = (id: string) => `GET ${base}/payment-sources/${id}/delivery-counts`;
  const counts = (outcomes: Partial<(typeof noDeliveries)['outcomes']>, reasons: Array<{ outcome: string; reason: string; count: number }> = []) => ({
    days: 30,
    outcomes: { ...noDeliveries.outcomes, ...outcomes },
    reasons,
  });
  const sourceOf = async (name: string) => within((await screen.findByRole('heading', { name, level: 3 })).closest('article') as HTMLElement);
  const lines = (group: HTMLElement) => [...group.querySelectorAll('dt')].map((term) => [term.textContent, term.nextElementSibling?.textContent]);

  it('shows what each source received, why the rest was not counted, and a refund that failed after it was issued', async () => {
    const server = fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: json(200, [paymob, stripe, kashier]),
        [countsOf(stripe.id)]: json(
          200,
          counts({ stored: 2, duplicate: 1, not_posted: 2, unmapped: 1 }, [
            { outcome: 'not_posted', reason: 'failed', count: 1 },
            { outcome: 'unmapped', reason: 'unsupported_event', count: 1 },
          ]),
        ),
        [countsOf(kashier.id)]: json(
          200,
          counts({ not_posted: 3, unmapped: 1 }, [
            { outcome: 'not_posted', reason: 'amount_unit_unconfirmed', count: 3 },
            { outcome: 'unmapped', reason: 'unsigned_field', count: 1 },
          ]),
        ),
      }),
    );
    openApp(page);

    const store = await sourceOf('Online store');
    const deliveries = await store.findByRole('group', { name: 'Deliveries in the last 30 days' });
    expect(lines(deliveries)).toEqual([
      ['Counted', '2'],
      ['Repeats of a delivery already counted', '1'],
      ['Test mode, never counted', '0'],
      ['Failed, declined or canceled. A refund that failed after it was issued stays recorded: the merchant must refund the customer another way', '1'],
      ['Events Connect does not read', '1'],
      // One not_posted delivery carries no reason, so it shows on a line of its own.
      ['Not counted, no reason recorded', '1'],
    ]);
    expect(within(deliveries).getByText('Not counted, by reason')).toBeInTheDocument();
    const shop = await sourceOf('Kashier shop');
    expect(lines(await shop.findByRole('group', { name: 'Deliveries in the last 30 days' })).slice(3)).toEqual([
      ["Held until a test confirms the unit of Kashier's amounts", '3'],
      ['A field Connect relies on was not signed', '1'],
    ]);
    // A window without deliveries draws nothing.
    const quiet = await sourceOf('Online shop');
    await waitFor(() => expect(server.sent(countsOf(paymob.id))).toHaveLength(1));
    expect(quiet.queryByRole('group', { name: 'Deliveries in the last 30 days' })).toBeNull();
    expect(quiet.queryByText('The delivery counts could not be loaded.')).toBeNull();
    for (const source of [paymob, stripe, kashier]) expect(server.sent(countsOf(source.id))).toHaveLength(1);
  });

  it('says when the counts could not be loaded, instead of drawing an empty window', async () => {
    fakeApi(
      serving({
        [`GET ${base}/payment-sources`]: json(200, [paymob, stripe]),
        [countsOf(stripe.id)]: refused(503, 'temporarily_unavailable'),
      }),
    );
    openApp(page);
    const store = await sourceOf('Online store');
    expect(await store.findByText('The delivery counts could not be loaded.')).toBeInTheDocument();
    expect(store.queryByRole('group', { name: 'Deliveries in the last 30 days' })).toBeNull();
    expect(store.getByRole('textbox', { name: 'Callback address' })).toBeInTheDocument();
  });

  it('names a Paymob integration that the source does not declare live and a card-token callback', async () => {
    fakeApi(
      serving({
        [countsOf(paymob.id)]: json(
          200,
          counts({ stored: 1, test_mode: 2, unmapped: 1 }, [
            { outcome: 'test_mode', reason: 'undeclared_integration', count: 1 },
            { outcome: 'unmapped', reason: 'card_token', count: 1 },
          ]),
        ),
      }),
    );
    openApp(page);
    const source = await sourceOf('Online shop');
    const deliveries = await source.findByRole('group', { name: 'Deliveries in the last 30 days' });
    expect(lines(deliveries)).toEqual([
      ['Counted', '1'],
      ['Repeats of a delivery already counted', '0'],
      ['Test mode, never counted', '2'],
      ['Integration IDs this source does not declare live', '1'],
      ['Card-token callbacks, which record no sale', '1'],
    ]);
  });
});

describe('the reasons of a payment read-back (O-4, D-136)', () => {
  it('have a sentence in English and Arabic for every code the Stripe and Whop mappers give', () => {
    const found = new Set<string>();
    for (const name of ['stripe.py', 'whop.py']) {
      const source = readFileSync(inRepository('backend', 'app', 'payments', name), 'utf8');
      for (const match of source.matchAll(/Mapped\("(?:not_posted|unmapped)", "([a-z_]+)"/g)) found.add(match[1] ?? '');
      // The reasons of an amount that cannot be read: Whop's _money and Stripe's _amount_reason.
      for (const match of source.matchAll(/return None, "([a-z_]+)"/g)) found.add(match[1] ?? '');
      for (const match of source.matchAll(/return "([a-z_]+)" if _money\(1, code\) is not None else "([a-z_]+)"/g)) {
        found.add(match[1] ?? '');
        found.add(match[2] ?? '');
      }
    }
    // Webhooks only: a read-back maps no event.
    expect(found.delete('unsupported_event')).toBe(true);
    expect([...found].sort()).toEqual([...readReasons].sort());
    for (const reason of readReasons) {
      expect(messages.en[`integrations.read.reason.${reason}`]).toBeTruthy();
      expect(messages.ar[`integrations.read.reason.${reason}`]).toBeTruthy();
    }
  });

  it('have a sentence in English and Arabic for every code a payment delivery can carry (W1, D-138 4.4)', () => {
    const model = readFileSync(inRepository('backend', 'app', 'models', 'payments.py'), 'utf8');
    const block = /^REASONS = \(([\s\S]*?)^\)/m.exec(model)?.[1] ?? '';
    const codes = [...block.matchAll(/^\s+"([a-z_]+)",/gm)].map((match) => match[1]);
    expect(codes.length).toBeGreaterThanOrEqual(16);
    expect(codes).toEqual([...paymentReasons]);
    for (const reason of paymentReasons) {
      expect(messages.en[`integrations.read.reason.${reason}`], reason).toBeTruthy();
      expect(messages.ar[`integrations.read.reason.${reason}`], reason).toBeTruthy();
    }
  });
});

describe('the deliveries of a booking and CRM source (W4, D-138 4.9)', () => {
  const webhook = { ...calcom, id: 'acccccc3-cccc-4ccc-8ccc-cccccccccccc', kind: 'signed_webhook', name: 'Deals feed', callback_path: `/integrations/webhook/isk_${'W'.repeat(43)}` };
  const calendlyAccount = connection({ id: 'd4444444-4444-4444-8444-444444444444', provider: 'calendly', account: { external_account_id: 'KITUSER0000000001', label: 'Olive calls' }, last_successful_sync_at: null });
  const highlevelAccount = connection({ id: 'd5555555-5555-4555-8555-555555555555', provider: 'gohighlevel', account: { external_account_id: 'LocAlpha0000000001', label: 'Olive sales' }, last_successful_sync_at: null });
  const calendly = { ...calcom, id: 'acccccc4-cccc-4ccc-8ccc-cccccccccccc', kind: 'calendly', name: 'Discovery calls', form_id: null, funnel_id: null, connection_id: calendlyAccount.id, callback_path: `/integrations/calendly/isk_${'L'.repeat(43)}` };
  const highlevel = { ...calcom, id: 'acccccc5-cccc-4ccc-8ccc-cccccccccccc', kind: 'gohighlevel', name: 'Sales pipeline', form_id: null, funnel_id: null, connection_id: highlevelAccount.id, callback_path: '/integrations/gohighlevel/webhook' };
  const countsOf = (id: string) => `GET ${base}/integration-sources/${id}/delivery-counts`;
  const counts = (outcomes: Partial<(typeof noIntegrationDeliveries)['outcomes']>, reasons: Array<{ outcome: string; reason: string; count: number }> = []) => ({
    days: 30,
    outcomes: { ...noIntegrationDeliveries.outcomes, ...outcomes },
    reasons,
  });
  const all = (more: Routes = {}): Routes =>
    serving({
      [`GET ${base}/connections`]: json(200, [dataset, calendlyAccount, highlevelAccount]),
      [`GET ${base}/integration-sources`]: json(200, [calcom, webhook, calendly, highlevel]),
      [countsOf(webhook.id)]: json(
        200,
        counts({ applied: 3, ignored: 1, invalid: 3 }, [
          { outcome: 'ignored', reason: 'unsupported_event', count: 1 },
          { outcome: 'invalid', reason: 'invalid_deal', count: 2 },
        ]),
      ),
      [countsOf(calendly.id)]: json(200, counts({ applied: 2, invalid: 1 }, [{ outcome: 'invalid', reason: 'form_mismatch', count: 1 }])),
      [countsOf(highlevel.id)]: json(
        200,
        counts({ applied: 4, ignored: 2, invalid: 1 }, [
          { outcome: 'ignored', reason: 'object_missing', count: 1 },
          { outcome: 'ignored', reason: 'read_failed', count: 1 },
          { outcome: 'invalid', reason: 'location_mismatch', count: 1 },
        ]),
      ),
      ...more,
    });
  const lines = (group: HTMLElement) => [...group.querySelectorAll('dt')].map((term) => [term.textContent, term.nextElementSibling?.textContent]);
  const deliveriesOf = async (name: string) => (await rowOf(name)).findByRole('group', { name: 'Deliveries in the last 30 days' });

  it('shows on each source what was counted and why the rest was not, and nothing for an empty window', async () => {
    const server = fakeApi(all());
    openApp(`${page}?tab=bookings`);

    expect(lines(await deliveriesOf('Deals feed'))).toEqual([
      ['Counted', '3'],
      ['Events Connect does not read', '1'],
      ['Deal changes Connect could not read: check the fields of the contract', '2'],
      // One invalid delivery carries no reason, so it shows on a line of its own.
      ['Not counted, no reason recorded', '1'],
    ]);
    expect(within(await deliveriesOf('Deals feed')).getByText('Not counted, by reason')).toBeInTheDocument();
    expect(lines(await deliveriesOf('Discovery calls'))).toEqual([
      ['Counted', '2'],
      ["Deliveries of another form, funnel or user than this source's", '1'],
    ]);
    expect(lines(await deliveriesOf('Sales pipeline'))).toEqual([
      ['Counted', '4'],
      ['Objects that no longer exist at HighLevel', '1'],
      ['HighLevel did not let Connect read the object: reconnect the account if this repeats', '1'],
      ["Objects of another location than this source's", '1'],
    ]);
    // A window without deliveries draws nothing.
    const quiet = await rowOf('Bookings');
    await waitFor(() => expect(server.sent(countsOf(calcom.id))).toHaveLength(1));
    expect(quiet.queryByRole('group', { name: 'Deliveries in the last 30 days' })).toBeNull();
    expect(quiet.queryByText('The delivery counts could not be loaded.')).toBeNull();
    for (const source of [calcom, webhook, calendly, highlevel]) expect(server.sent(countsOf(source.id))).toHaveLength(1);
    // Only ever counts: no identifier, digest or time of a delivery is shown.
    expect(screen.queryByText(/isk_/, { selector: 'dd, dt' })).toBeNull();
  });

  it('says when the counts of a source could not be loaded, instead of drawing an empty window', async () => {
    fakeApi(all({ [countsOf(webhook.id)]: refused(503, 'temporarily_unavailable') }));
    openApp(`${page}?tab=bookings`);
    const row = await rowOf('Deals feed');
    expect(await row.findByText('The delivery counts could not be loaded.')).toBeInTheDocument();
    expect(row.queryByRole('group', { name: 'Deliveries in the last 30 days' })).toBeNull();
    expect(lines(await deliveriesOf('Sales pipeline'))[0]).toEqual(['Counted', '4']);
  });

  it.each(['analyst', 'client_viewer'] as const)('asks nothing for a %s, who sees the bookings and deals but no source', async (role) => {
    const server = fakeApi(asRole(role, all()));
    openApp(`${page}?tab=bookings`);
    const won = await (await card('CRM stages')).findByText('Won and paid');
    expect(within(won.closest('div') as HTMLElement).getByText('3')).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Deliveries in the last 30 days' })).toBeNull();
    expect(server.requests.filter((request) => request.path.endsWith('/delivery-counts'))).toHaveLength(0);
  });

  it('speaks Arabic', async () => {
    preferences.setLanguage('ar');
    fakeApi(all());
    openApp(`${page}?tab=bookings`);
    const group = await (await rowOf('Deals feed')).findByRole('group', { name: messages.ar['integrations.received.title'] });
    expect(lines(group).map(([term]) => term)).toEqual([
      messages.ar['integrations.received.applied'],
      messages.ar['integrations.received.reason.unsupported_event'],
      messages.ar['integrations.received.reason.invalid_deal'],
      messages.ar['integrations.received.unexplained'],
    ]);
  });

  it('have a sentence in English and Arabic for every refusal reason of an integration delivery', () => {
    const model = readFileSync(inRepository('backend', 'app', 'models', 'integrations.py'), 'utf8');
    const block = /^REFUSAL_REASONS = \(([\s\S]*?)^\)/m.exec(model)?.[1] ?? '';
    const codes = [...block.matchAll(/^\s+"([a-z_]+)",/gm)].map((match) => match[1]);
    expect(codes.length).toBeGreaterThanOrEqual(8);
    expect(codes).toEqual([...refusalReasons]);
    for (const reason of refusalReasons) {
      expect(messages.en[`integrations.received.reason.${reason}`], reason).toBeTruthy();
      expect(messages.ar[`integrations.received.reason.${reason}`], reason).toBeTruthy();
    }
  });
});
