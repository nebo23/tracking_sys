import { screen, waitFor, within } from '@testing-library/react';
import userEvent, { type UserEvent } from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { pendingConnection } from '@/features/connections/pendingConnection';
import { goTo } from '@/lib/browser';

import { enter } from '../support/actions';
import { agency, asRole, client, connection, connectionsPath, coverage, empty, fakeApi, json, refused, withClients } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

// Stores (specification 021-B1.1, D-118; WooCommerce 021-B1.2, D-127 WB-1; Salla 021-B2.1,
// D-141 (4); Zid 021-B2.2, D-145): the connect dialog, the store card with its Payments panel, the
// disconnect wording, the overlap confirmations, the optional order webhook and the gated stores.
// Every value is synthetic.

vi.mock('@/lib/browser', async (original) => ({ ...(await original<typeof import('@/lib/browser')>()), goTo: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-11-29T12:00:00Z') });
});
afterEach(() => {
  vi.useRealTimers();
  forgetEverything();
});

const base = `/agencies/${agency.id}/clients/${client.id}/connections`;
const shop = 'olive-thyme.myshopify.com';
const store = connection({
  id: 'e1111111-1111-4111-8111-111111111111',
  provider: 'shopify',
  account: { external_account_id: shop, label: 'Olive & Thyme Store' },
  granted_scopes: ['read_orders'],
});
const one = `${base}/${store.id}`;
const sources = `/agencies/${agency.id}/clients/${client.id}/payment-sources`;
const paymob = {
  id: 'f1111111-1111-4111-8111-111111111111',
  provider: 'paymob',
  region: 'egypt',
  name: 'Online shop',
  status: 'active',
  live_integration_ids: [4567890],
  callback_path: '/payments/paymob/callback/pk',
  created_at: '2026-11-20T10:00:00Z',
  updated_at: '2026-11-20T10:00:00Z',
};

const orders = (given: Record<string, unknown> = {}) => ({
  stream: 'orders',
  state: 'complete',
  covered_from: '2026-09-30T00:00:00Z',
  complete_through: '2026-11-29T00:00:00Z',
  history_limit_days: 60,
  history_limited: true,
  sync: { state: 'idle', kind: null, reason: null, next_attempt_at: null },
  ...given,
});

const gateway = (name: string, given: Record<string, unknown> = {}) => ({
  gateway: name,
  authority: 'unassigned',
  payment_source_id: null,
  manual: false,
  first_seen_at: '2026-11-28T10:00:00Z',
  decided_at: null,
  overlap_confirmed_at: null,
  locked: false,
  outcomes: {},
  ...given,
});

const summary = (given: Record<string, unknown> = {}) => ({
  connection_id: store.id,
  provider: 'shopify',
  store: { domain: shop, name: 'Olive & Thyme Store', development: true },
  history: { limited: true, limit_days: 60, reason: 'read_all_orders_not_granted' },
  last_read_at: '2026-11-29T09:00:00Z',
  outcomes: { held_authority: 2, posted: 3, test_mode: 1 },
  amounts: [
    { block: 'verified', kind: 'sales', currency: 'EGP', exponent: 2, amount: '1500.00' },
    { block: 'verified', kind: 'adjustments', currency: 'EGP', exponent: 2, amount: '200.00' },
    { block: 'held', kind: 'sales', currency: 'EGP', exponent: 2, amount: '700.00' },
  ],
  gateways: [
    gateway('shopify_payments', { authority: 'store', decided_at: '2026-11-28T11:00:00Z', locked: true, outcomes: { posted: 3, test_mode: 1 } }),
    gateway('paymob', { outcomes: { held_authority: 2 } }),
  ],
  active_payment_sources: 1,
  deleted_at_source: 0,
  webhook: null,
  ...given,
});

type Routes = Parameters<typeof fakeApi>[0];

const serving = (more: Routes = {}, summaryAnswer: Routes[string] = json(200, summary())): Routes => ({
  ...withClients([client], { [client.id]: [store] }),
  [`GET ${one}/coverage`]: json(200, coverage({ connection_id: store.id, streams: [orders()] })),
  [`GET ${one}/commerce`]: summaryAnswer,
  [`GET ${sources}`]: json(200, [paymob]),
  ...more,
});

const card = async () => within((await screen.findByRole('heading', { name: 'Shopify', level: 2 })).closest('article') as HTMLElement);
const panel = async () => within(await screen.findByRole('region', { name: 'Payments' }));

async function choose(user: UserEvent, method: string) {
  await user.click(await (await panel()).findByRole('button', { name: `Choose who records ${method}` }));
  return within(await screen.findByRole('dialog', { name: `Who records ${method}?` }));
}

describe('connecting a store', () => {
  it('asks for the store address, refuses anything else, and sends it in lowercase', async () => {
    const server = fakeApi({ ...withClients([client], { [client.id]: [] }), [`POST ${base}`]: json(200, { authorization_url: 'https://olive-thyme.myshopify.com/admin/oauth/authorize?state=abc' }) });
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click(await screen.findByRole('button', { name: 'Connect account' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    await user.click(dialog.getByRole('radio', { name: /^Shopify/ }));
    expect(dialog.getByText("The payments, refunds and captures of one store's orders, without customer details.")).toBeInTheDocument();
    const field = dialog.getByLabelText('Store address');

    await enter(user, field, 'olive-thyme.example');
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    expect(
      await dialog.findByText(
        "Enter the store's myshopify address, such as your-store.myshopify.com, shown in Shopify under Settings, Domains. A custom domain cannot be used here.",
      ),
    ).toBeInTheDocument();
    expect(field).toHaveFocus();
    expect(server.sent(`POST ${base}`)).toHaveLength(0);

    await user.clear(field);
    await enter(user, field, ' Olive-Thyme.myshopify.com ');
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(`POST ${base}`)).toHaveLength(1));
    expect(server.sent(`POST ${base}`)[0]?.body).toEqual({ provider: 'shopify', account: shop });
    // The return knows a store was connected, and nothing else of it.
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, store: true });
    expect(goTo).toHaveBeenCalledWith('https://olive-thyme.myshopify.com/admin/oauth/authorize?state=abc');
  });

  // D-124: a full address and the admin address become the myshopify address; a custom domain is
  // refused with the hint and never sent.
  it.each([
    ['https://Olive-Thyme.myshopify.com/', 'olive-thyme.myshopify.com'],
    ['http://olive-thyme.myshopify.com', 'olive-thyme.myshopify.com'],
    ['admin.shopify.com/store/olive-thyme', 'olive-thyme.myshopify.com'],
    ['https://admin.shopify.com/store/Olive-Thyme/orders?inbox=1', 'olive-thyme.myshopify.com'],
  ])('takes %s as the store %s', async (typed, sent) => {
    const server = fakeApi({ ...withClients([client], { [client.id]: [] }), [`POST ${base}`]: json(200, { authorization_url: 'https://olive-thyme.myshopify.com/admin/oauth/authorize?state=abc' }) });
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click(await screen.findByRole('button', { name: 'Connect account' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    await user.click(dialog.getByRole('radio', { name: /^Shopify/ }));
    await enter(user, dialog.getByLabelText('Store address'), typed);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(`POST ${base}`)).toHaveLength(1));
    expect(server.sent(`POST ${base}`)[0]?.body).toEqual({ provider: 'shopify', account: sent });
  });

  it('refuses a custom domain with the hint of where the myshopify address is shown', async () => {
    const server = fakeApi(withClients([client], { [client.id]: [] }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click(await screen.findByRole('button', { name: 'Connect account' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    await user.click(dialog.getByRole('radio', { name: /^Shopify/ }));
    expect(dialog.getByText(/shown in Shopify under Settings, Domains\. A full address or the admin address/)).toBeInTheDocument();
    for (const typed of ['https://brand.example/', 'www.brand.example', 'admin.shopify.com/store/', 'olive.myshopify.com.evil']) {
      await user.clear(dialog.getByLabelText('Store address'));
      await enter(user, dialog.getByLabelText('Store address'), typed);
      await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
      expect(await dialog.findByText(/A custom domain cannot be used here\./)).toBeInTheDocument();
    }
    expect(server.sent(`POST ${base}`)).toHaveLength(0);
  });

  it('names the store rule when the store is already connected anywhere in Connect', async () => {
    fakeApi(withClients([client], { [client.id]: [] }));
    openApp(`${connectionsPath}?failed=account_already_connected&store=true`);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This store is already connected in Connect, to this client or another. Disconnect that connection, or remove the app from the store in Shopify, then connect again.',
    );
  });

  it('keeps the general sentence for an account that is not a store', async () => {
    fakeApi(withClients([client], { [client.id]: [] }));
    openApp(`${connectionsPath}?failed=account_already_connected`);
    expect(await screen.findByRole('alert')).toHaveTextContent('This account is already connected to this client.');
  });
});

describe('the card of a store', () => {
  it('says that its history is limited, and offers no older history', async () => {
    fakeApi(serving());
    const user = userEvent.setup();
    openApp(connectionsPath);
    const account = await card();
    expect(await account.findByText('History limited to 60 days')).toBeInTheDocument();
    expect(account.getByText(/Refunds or captures of older orders may be missing/)).toBeInTheDocument();
    await user.click(account.getByRole('button', { name: 'Sync' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Sync Shopify' }));
    const older = dialog.getByRole('radio', { name: /older history/i });
    expect(older).toBeDisabled();
    expect(dialog.getByText("Shopify lets Connect read only this store's recent orders, so older history cannot be read.")).toBeInTheDocument();
  });

  it('shows who records each method, the counted and held amounts, and what was kept without counting', async () => {
    fakeApi(serving());
    openApp(connectionsPath);
    const payments = await panel();
    expect(await payments.findByText('2 payments wait for a choice')).toBeInTheDocument();
    expect(payments.getByText('Connect counts nothing of a payment method until you choose who records it. Choose below for each method.')).toBeInTheDocument();
    const rows = payments.getAllByRole('row');
    expect(within(rows[1] as HTMLElement).getByText('shopify_payments')).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText('This store')).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText('Final')).toBeInTheDocument();
    // A method whose payments posted can no longer be chosen again.
    expect(within(rows[1] as HTMLElement).queryByRole('button')).not.toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByText('Not chosen yet')).toBeInTheDocument();
    expect(payments.getByText('Counted sales').nextElementSibling).toHaveTextContent('1,500.00');
    expect(payments.getByText('Sales waiting for a choice').nextElementSibling).toHaveTextContent('700.00');
    expect(payments.getByText('Test payments').nextElementSibling).toHaveTextContent('1');
  });

  it('asks a reader without financial access for it, and shows no amount', async () => {
    fakeApi(asRole('analyst', serving({}, refused(403, 'access_denied'))));
    openApp(connectionsPath);
    const payments = await panel();
    expect(await payments.findByText(/The store's payments need financial access to this client/)).toBeInTheDocument();
    expect(payments.queryByRole('table')).not.toBeInTheDocument();
  });

  it('lets an analyst with financial access read the panel, without choosing', async () => {
    fakeApi(asRole('analyst', serving()));
    openApp(connectionsPath);
    const payments = await panel();
    expect(await payments.findByText(/until an owner or admin of the agency chooses who records it/)).toBeInTheDocument();
    expect(payments.queryByRole('button', { name: /Choose who records/ })).not.toBeInTheDocument();
  });
});

describe('choosing who records a payment method', () => {
  const route = `PUT ${one}/commerce/gateways`;
  const saved = json(200, { gateway: 'paymob', authority: 'store', payment_source_id: null, decided_at: '2026-11-29T12:00:00Z', overlap_confirmed_at: '2026-11-29T12:00:00Z', locked: false });

  it('asks to confirm that the payments do not also reach the client\'s payment source (A1)', async () => {
    const server = fakeApi(serving({ [route]: saved }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await choose(user, 'paymob');
    expect(dialog.getByRole('radio', { name: /Shopify records these payments/ })).toBeChecked();
    expect(dialog.getByText('Once a payment of this method is counted, this choice can no longer be changed.')).toBeInTheDocument();
    expect(dialog.getByText(/If the same payments reach that source, each sale would be counted twice/)).toBeInTheDocument();

    await user.click(dialog.getByRole('button', { name: 'Save choice' }));
    expect(await dialog.findByText('Tick the box to confirm.')).toBeInTheDocument();
    const box = dialog.getByRole('checkbox', { name: "The payments of this method do not also reach the client's payment source" });
    expect(box).toHaveFocus();
    expect(server.sent(route)).toHaveLength(0);

    await user.click(box);
    await user.click(dialog.getByRole('button', { name: 'Save choice' }));
    await waitFor(() => expect(server.sent(route)).toHaveLength(1));
    expect(server.sent(route)[0]?.body).toEqual({ gateway: 'paymob', authority: 'store', confirm_no_overlap: true });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('names the other source without asking about an overlap', async () => {
    const server = fakeApi(serving({ [route]: saved }));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await choose(user, 'paymob');
    await user.click(dialog.getByRole('radio', { name: /Another connected source records these payments/ }));
    expect(dialog.queryByRole('checkbox')).not.toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: /Payment source \(optional\)/ }));
    await user.click(await screen.findByRole('option', { name: 'Online shop' }));
    await user.click(dialog.getByRole('button', { name: 'Save choice' }));
    await waitFor(() => expect(server.sent(route)).toHaveLength(1));
    expect(server.sent(route)[0]?.body).toEqual({ gateway: 'paymob', authority: 'other_source', payment_source_id: paymob.id, confirm_no_overlap: false });
  });

  it('asks again when the API knows of a source the summary did not count', async () => {
    let answers = 0;
    const server = fakeApi(
      serving({ [route]: () => (answers++ === 0 ? refused(409, 'overlap_confirmation_required') : saved) }, json(200, summary({ active_payment_sources: 0 }))),
    );
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await choose(user, 'paymob');
    expect(dialog.queryByRole('checkbox')).not.toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Save choice' }));
    const box = await dialog.findByRole('checkbox', { name: "The payments of this method do not also reach the client's payment source" });
    expect(server.sent(route)[0]?.body).toEqual({ gateway: 'paymob', authority: 'store', confirm_no_overlap: false });
    await user.click(box);
    await user.click(dialog.getByRole('button', { name: 'Save choice' }));
    await waitFor(() => expect(server.sent(route)).toHaveLength(2));
    expect(server.sent(route)[1]?.body).toEqual({ gateway: 'paymob', authority: 'store', confirm_no_overlap: true });
  });

  it('says so when a payment of the method was counted in the meantime', async () => {
    fakeApi(serving({ [route]: refused(409, 'authority_locked') }, json(200, summary({ active_payment_sources: 0 }))));
    const user = userEvent.setup();
    openApp(connectionsPath);
    const dialog = await choose(user, 'paymob');
    await user.click(dialog.getByRole('button', { name: 'Save choice' }));
    expect(await dialog.findByRole('alert')).toHaveTextContent('A payment of this method was already counted, so the choice can no longer change.');
  });
});

describe('disconnecting a store', () => {
  it('says that its sales and refunds are erased and attribution is recalculated (A4)', async () => {
    fakeApi(serving());
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click((await card()).getByRole('button', { name: 'Disconnect' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Disconnect Shopify (Olive & Thyme Store)?' }));
    expect(
      dialog.getByText(
        "Connect stops reading this store now and erases the store's sales and refunds from Connect, then recalculates attribution without them. Reports will no longer include them. This cannot be undone.",
      ),
    ).toBeInTheDocument();
  });
});

// 021-B1.2 (D-127 WB-1, WB-2; D-141 (3)): a WooCommerce store, named by its HTTPS address.
describe('a WooCommerce store', () => {
  const woo = connection({
    id: 'e2222222-2222-4222-8222-222222222222',
    provider: 'woocommerce',
    account: { external_account_id: 'shop.olive-thyme.example/shop', label: 'Olive & Thyme Shop' },
    granted_scopes: ['read'],
  });
  const wooOne = `${base}/${woo.id}`;
  const secretRoute = `${wooOne}/woocommerce/webhook-secret`;
  const wooSummary = (given: Record<string, unknown> = {}) =>
    summary({
      connection_id: woo.id,
      provider: 'woocommerce',
      store: { domain: 'shop.olive-thyme.example/shop', name: 'Olive & Thyme Shop', development: false },
      history: { limited: false, limit_days: null, reason: null },
      outcomes: { posted: 2, declared: 1, pending: 1 },
      amounts: [
        { block: 'verified', kind: 'sales', currency: 'EGP', exponent: 2, amount: '900.00' },
        { block: 'declared', kind: 'sales', currency: 'EGP', exponent: 2, amount: '150.00' },
      ],
      gateways: [
        gateway('cod', { authority: 'store', decided_at: '2026-11-28T11:00:00Z', locked: true, outcomes: { posted: 2, pending: 1 } }),
        gateway('bacs', { authority: 'store', manual: true, decided_at: '2026-11-28T11:00:00Z', locked: true, outcomes: { declared: 1 } }),
      ],
      active_payment_sources: 0,
      deleted_at_source: 2,
      webhook: { secret_set: false },
      ...given,
    });
  const wooServing = (more: Routes = {}, summaryAnswer: Routes[string] = json(200, wooSummary())): Routes => ({
    ...withClients([client], { [client.id]: [woo] }),
    [`GET ${wooOne}/coverage`]: json(200, coverage({ connection_id: woo.id, streams: [orders({ history_limit_days: null, history_limited: false })] })),
    [`GET ${wooOne}/commerce`]: summaryAnswer,
    [`GET ${sources}`]: json(200, []),
    ...more,
  });
  const wooCard = async () => within((await screen.findByRole('heading', { name: 'WooCommerce', level: 2 })).closest('article') as HTMLElement);
  const webhookPart = async () => within(await (await panel()).findByRole('region', { name: 'Order webhook (optional)' }));
  const issued = {
    secret: 'sample-webhook-secret-0001',
    delivery_url: `https://localhost/connectors/webhooks/woocommerce/${woo.id}`,
    topics: ['order.created', 'order.deleted', 'order.restored', 'order.updated'],
  };

  it('asks for the HTTPS address, refuses another, and sends the address the API keeps', async () => {
    const authorize = 'https://shop.olive-thyme.example/shop/wc-auth/v1/authorize?app_name=Connect&scope=read&user_id=abc';
    const server = fakeApi({ ...withClients([client], { [client.id]: [] }), [`POST ${base}`]: json(200, { authorization_url: authorize }) });
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click(await screen.findByRole('button', { name: 'Connect account' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    await user.click(dialog.getByRole('radio', { name: /^WooCommerce/ }));
    expect(dialog.getByText(/read with a read-only key that the store gives Connect/)).toBeInTheDocument();
    const field = dialog.getByLabelText('Store address');

    for (const typed of ['http://shop.olive-thyme.example', 'https://127.0.0.1/shop', 'https://shop.olive-thyme.example:8443']) {
      await user.clear(field);
      await enter(user, field, typed);
      await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
      expect(await dialog.findByText(/Enter the store's address starting with https:\/\//)).toBeInTheDocument();
      expect(field).toHaveFocus();
    }
    expect(server.sent(`POST ${base}`)).toHaveLength(0);

    await user.clear(field);
    await enter(user, field, ' HTTPS://Shop.Olive-Thyme.example:443/shop/ ');
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(`POST ${base}`)).toHaveLength(1));
    expect(server.sent(`POST ${base}`)[0]?.body).toEqual({ provider: 'woocommerce', account: 'https://shop.olive-thyme.example/shop' });
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, store: true });
    expect(goTo).toHaveBeenCalledWith(authorize);
  });

  it('says when cash on delivery counts, which methods are only declared, and what the store deleted', async () => {
    fakeApi(wooServing());
    openApp(connectionsPath);
    const payments = await panel();
    expect(await payments.findByText('2 orders or refunds were deleted in the store. Connect keeps them out of the amounts.')).toBeInTheDocument();
    const rows = payments.getAllByRole('row');
    expect(within(rows[1] as HTMLElement).getByText('Cash on delivery: counted once the order is completed and the store records it as paid')).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByText('Manual method, such as a bank transfer or a cheque: declared, not verified')).toBeInTheDocument();
    expect(payments.getByText('Declared sales').nextElementSibling).toHaveTextContent('150.00');
  });

  it('issues the webhook secret and shows it once with the delivery URL and the four topics', async () => {
    let set = false;
    const server = fakeApi(
      wooServing({
        [`PUT ${secretRoute}`]: () => {
          set = true;
          return json(200, issued);
        },
        [`GET ${wooOne}/commerce`]: () => json(200, wooSummary({ webhook: { secret_set: set } })),
      }),
    );
    const user = userEvent.setup();
    openApp(connectionsPath);
    const part = await webhookPart();
    expect(part.getByText('Off')).toBeInTheDocument();
    expect(part.getByText(/Connect reads this store's orders every hour/)).toBeInTheDocument();
    await user.click(part.getByRole('button', { name: 'Set up the webhook' }));
    const shown = within(await screen.findByRole('dialog', { name: 'Set up the order webhook in WooCommerce' }));
    expect(server.sent(`PUT ${secretRoute}`)).toHaveLength(1);
    expect(shown.getByRole('textbox', { name: 'Secret' })).toHaveValue(issued.secret);
    expect(shown.getByRole('textbox', { name: 'Delivery URL' })).toHaveValue(issued.delivery_url);
    for (const topic of issued.topics) expect(shown.getByText(topic)).toBeInTheDocument();
    expect(shown.getByText(/WooCommerce, Settings, Advanced, Webhooks/)).toBeInTheDocument();
    await user.click(shown.getByRole('button', { name: 'I have copied it' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    // The secret lives nowhere after the dialog closes; the card now says the webhook is on.
    expect(screen.queryByDisplayValue(issued.secret)).not.toBeInTheDocument();
    expect(await (await webhookPart()).findByText('On')).toBeInTheDocument();
  });

  it('says that a new secret replaces the previous one at once, and turns the webhook off after a confirmation', async () => {
    const server = fakeApi(
      wooServing({ [`PUT ${secretRoute}`]: json(200, issued), [`DELETE ${secretRoute}`]: empty() }, json(200, wooSummary({ webhook: { secret_set: true } }))),
    );
    const user = userEvent.setup();
    openApp(connectionsPath);
    let part = await webhookPart();
    await user.click(part.getByRole('button', { name: 'Issue a new secret' }));
    const shown = within(await screen.findByRole('dialog', { name: 'New secret of the order webhook' }));
    expect(shown.getByText(/The previous secret no longer works/)).toBeInTheDocument();
    await user.click(shown.getByRole('button', { name: 'I have copied it' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    part = await webhookPart();
    await user.click(part.getByRole('button', { name: 'Turn off the webhook' }));
    const ask = within(await screen.findByRole('alertdialog', { name: 'Turn off the order webhook?' }));
    expect(ask.getByText(/Connect keeps reading the orders every hour/)).toBeInTheDocument();
    expect(server.sent(`DELETE ${secretRoute}`)).toHaveLength(0);
    await user.click(ask.getByRole('button', { name: 'Turn off the webhook' }));
    await waitFor(() => expect(server.sent(`DELETE ${secretRoute}`)).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
  });

  it('shows an analyst whether the webhook is on, without the actions', async () => {
    fakeApi(asRole('analyst', wooServing({}, json(200, wooSummary({ webhook: { secret_set: true } })))));
    openApp(connectionsPath);
    const part = await webhookPart();
    expect(part.getByText('On')).toBeInTheDocument();
    expect(part.queryByRole('button')).not.toBeInTheDocument();
  });

  it('offers no webhook for a Shopify store', async () => {
    fakeApi(serving());
    openApp(connectionsPath);
    const payments = await panel();
    await payments.findByText('Counted sales');
    expect(payments.queryByRole('region', { name: 'Order webhook (optional)' })).not.toBeInTheDocument();
  });

  it('tells the person to revoke the read key in WooCommerce when the store is disconnected', async () => {
    fakeApi(wooServing());
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click((await wooCard()).getByRole('button', { name: 'Disconnect' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Disconnect WooCommerce (Olive & Thyme Shop)?' }));
    expect(dialog.getByText(/erases the store's sales and refunds from Connect/)).toBeInTheDocument();
    expect(dialog.getByText(/Revoke it in WordPress under WooCommerce, Settings, Advanced, REST API/)).toBeInTheDocument();
  });
});

// 021-B2.1 (D-141 (4)): a Salla store, named by its ID, whose orders are recorded while posting is gated.
describe('a Salla store', () => {
  const salla = connection({
    id: 'e3333333-3333-4333-8333-333333333333',
    provider: 'salla',
    account: { external_account_id: '1305146709', label: 'Olive & Thyme Salla' },
    granted_scopes: ['offline_access', 'orders.read'],
  });
  const sallaOne = `${base}/${salla.id}`;
  const sallaSummary = (given: Record<string, unknown> = {}) =>
    summary({
      connection_id: salla.id,
      provider: 'salla',
      store: { domain: null, store_id: '1305146709', name: 'Olive & Thyme Salla', development: false, kind: 'live' },
      history: { limited: false, limit_days: 60, reason: null },
      outcomes: { unconfirmed: 4, unsupported: 1 },
      amounts: [],
      gateways: [],
      active_payment_sources: 0,
      deleted_at_source: 0,
      webhook: null,
      gated: true,
      ...given,
    });
  const sallaServing = (more: Routes = {}, summaryAnswer: Routes[string] = json(200, sallaSummary())): Routes => ({
    ...withClients([client], { [client.id]: [salla] }),
    [`GET ${sallaOne}/coverage`]: json(200, coverage({ connection_id: salla.id, streams: [orders({ history_limit_days: 60, history_limited: false })] })),
    [`GET ${sallaOne}/commerce`]: summaryAnswer,
    [`GET ${sources}`]: json(200, []),
    ...more,
  });
  const sallaCard = async () => within((await screen.findByRole('heading', { name: 'Salla', level: 2 })).closest('article') as HTMLElement);
  const term = (payments: ReturnType<typeof within>, name: string) => payments.getByText(name, { selector: 'dt' }).nextElementSibling;

  it('asks for no address, says it is for test accounts only, and sends the provider alone', async () => {
    const authorize = 'https://accounts.salla.sa/oauth2/auth?client_id=sample&response_type=code&scope=offline_access&state=abc';
    const server = fakeApi({ ...withClients([client], { [client.id]: [] }), [`POST ${base}`]: json(200, { authorization_url: authorize }) });
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click(await screen.findByRole('button', { name: 'Connect account' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    await user.click(dialog.getByRole('radio', { name: /^Salla/ }));
    expect(dialog.getByText(/with their status and currency, without customer details\. Nothing is counted while the store's payments are being confirmed/)).toBeInTheDocument();
    expect(dialog.queryByLabelText('Store address')).not.toBeInTheDocument();
    expect(dialog.queryByRole('textbox')).not.toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(`POST ${base}`)).toHaveLength(1));
    expect(server.sent(`POST ${base}`)[0]?.body).toEqual({ provider: 'salla' });
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, store: true });
    expect(goTo).toHaveBeenCalledWith(authorize);
  });

  it('says that nothing is counted yet, names the store by its ID and type, and lists what was recorded', async () => {
    fakeApi(sallaServing());
    openApp(connectionsPath);
    const payments = await panel();
    expect(await payments.findByText("This store's orders are not counted yet")).toBeInTheDocument();
    expect(payments.getByText(/until a check with a demo store confirms how the store reports payments and refunds/)).toBeInTheDocument();
    expect(term(payments, 'Store ID')).toHaveTextContent('1305146709');
    expect(term(payments, 'Store type')).toHaveTextContent('Live store');
    expect(term(payments, 'Orders recorded while counting is on hold')).toHaveTextContent('4');
    expect(term(payments, 'Not supported yet')).toHaveTextContent('1');
    // No payment method to choose and no amount while posting is gated, and no test-store notice for a live store.
    expect(payments.queryByRole('table')).not.toBeInTheDocument();
    expect(payments.queryByText(/Who records each payment method/)).not.toBeInTheDocument();
    expect(payments.queryByText(/This is a test store/)).not.toBeInTheDocument();
    expect(payments.queryByRole('region', { name: 'Order webhook (optional)' })).not.toBeInTheDocument();
  });

  it('says that a demo store posts nothing, and shows its test orders', async () => {
    fakeApi(sallaServing({}, json(200, sallaSummary({ store: { domain: null, store_id: '1305146709', name: 'Olive & Thyme Salla', development: false, kind: 'demo' }, outcomes: { test_mode: 3 } }))));
    openApp(connectionsPath);
    const payments = await panel();
    expect(await payments.findByText('This is a test store. Its orders are test orders and are never counted.')).toBeInTheDocument();
    expect(term(payments, 'Store type')).toHaveTextContent('Demo store');
    expect(term(payments, 'Test payments')).toHaveTextContent('3');
  });

  it('says when no order was read yet and when Salla does not state the store type', async () => {
    fakeApi(sallaServing({}, json(200, sallaSummary({ store: { domain: null, store_id: '1305146709', name: null, development: false, kind: null }, outcomes: {} }))));
    openApp(connectionsPath);
    const payments = await panel();
    expect(await payments.findByText('No order has been read from this store yet.')).toBeInTheDocument();
    expect(term(payments, 'Store type')).toHaveTextContent('Not stated');
    expect(payments.queryByText('Kept without counting')).not.toBeInTheDocument();
    expect(payments.queryByText(/This is a test store/)).not.toBeInTheDocument();
  });

  it('tells the person to remove the app in Salla when the store is disconnected', async () => {
    fakeApi(sallaServing());
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click((await sallaCard()).getByRole('button', { name: 'Disconnect' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Disconnect Salla (Olive & Thyme Salla)?' }));
    expect(dialog.getByText(/erases the store's sales and refunds from Connect/)).toBeInTheDocument();
    expect(dialog.getByText("Connect's app stays installed in the store. Remove it in Salla to end its access.")).toBeInTheDocument();
    expect(dialog.queryByText(/Revoke it in WordPress/)).not.toBeInTheDocument();
  });
});

// 021-B2.2 (D-145): a Zid store, named by its ID, whose type Zid does not state and whose orders
// are recorded while posting is gated.
describe('a Zid store', () => {
  const zid = connection({
    id: 'e4444444-4444-4444-8444-444444444444',
    provider: 'zid',
    account: { external_account_id: '556677', label: 'Olive & Thyme Zid' },
    granted_scopes: ['orders.read', 'third_store_details_read'],
  });
  const zidOne = `${base}/${zid.id}`;
  const zidServing = (): Routes => ({
    ...withClients([client], { [client.id]: [zid] }),
    [`GET ${zidOne}/coverage`]: json(200, coverage({ connection_id: zid.id, streams: [orders({ history_limit_days: 60, history_limited: false })] })),
    [`GET ${zidOne}/commerce`]: json(
      200,
      summary({
        connection_id: zid.id,
        provider: 'zid',
        store: { domain: null, store_id: '556677', name: 'Olive & Thyme Zid', development: false, kind: null },
        history: { limited: false, limit_days: 60, reason: null },
        outcomes: { unconfirmed: 6, unsupported: 2, unsupported_currency: 1 },
        amounts: [],
        gateways: [],
        active_payment_sources: 0,
        deleted_at_source: 0,
        webhook: null,
        gated: true,
      }),
    ),
    [`GET ${sources}`]: json(200, []),
  });

  it('asks for no address, says it is for test accounts only, and sends the provider alone', async () => {
    const authorize = 'https://oauth.zid.sa/oauth/authorize?client_id=sample&response_type=code&state=abc';
    const server = fakeApi({ ...withClients([client], { [client.id]: [] }), [`POST ${base}`]: json(200, { authorization_url: authorize }) });
    const user = userEvent.setup();
    openApp(connectionsPath);
    await user.click(await screen.findByRole('button', { name: 'Connect account' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    await user.click(dialog.getByRole('radio', { name: /^Zid/ }));
    expect(dialog.getByText(/with their payment status and currency, without customer details/)).toBeInTheDocument();
    expect(dialog.queryByRole('textbox')).not.toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(`POST ${base}`)).toHaveLength(1));
    expect(server.sent(`POST ${base}`)[0]?.body).toEqual({ provider: 'zid' });
    expect(goTo).toHaveBeenCalledWith(authorize);
  });

  it('says that nothing is counted yet, and that Zid does not state the store type', async () => {
    fakeApi(zidServing());
    openApp(connectionsPath);
    const payments = await panel();
    const term = (name: string) => payments.getByText(name, { selector: 'dt' }).nextElementSibling;
    expect(await payments.findByText("This store's orders are not counted yet")).toBeInTheDocument();
    expect(term('Store ID')).toHaveTextContent('556677');
    expect(term('Store type')).toHaveTextContent('Not stated');
    expect(term('Orders recorded while counting is on hold')).toHaveTextContent('6');
    expect(payments.queryByRole('table')).not.toBeInTheDocument();
    expect(payments.queryByRole('region', { name: 'Order webhook (optional)' })).not.toBeInTheDocument();
  });

  it('tells the person to remove the app in Zid when the store is disconnected', async () => {
    fakeApi(zidServing());
    const user = userEvent.setup();
    openApp(connectionsPath);
    const card = within((await screen.findByRole('heading', { name: 'Zid', level: 2 })).closest('article') as HTMLElement);
    await user.click(card.getByRole('button', { name: 'Disconnect' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Disconnect Zid (Olive & Thyme Zid)?' }));
    expect(dialog.getByText("Connect's app stays installed in the store. Remove it in Zid to end its access.")).toBeInTheDocument();
  });
});
