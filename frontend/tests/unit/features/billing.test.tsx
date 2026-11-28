import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { openPaddle } from '@/lib/paddle';

import { agency, asRole, empty, fakeApi, json, member, signedIn, withClients, client } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

// A build with billing switched on (VITE_BILLING=true), as the API has it (017-C).
vi.mock('@/app/config', async (original) => ({ ...(await original<typeof import('@/app/config')>()), billingEnabled: true }));

// Paddle's own window is not opened in tests: the stand-in reports at once that the person paid.
vi.mock('@/lib/paddle', () => ({
  PADDLE_SCRIPT: 'https://cdn.paddle.com/paddle/v2/paddle.js',
  openPaddle: vi.fn(async (_environment: string, _token: string, _transaction: string, onOutcome: (outcome: 'completed' | 'closed') => void) => {
    onOutcome('completed');
  }),
}));

afterEach(() => {
  forgetEverything();
  vi.mocked(openPaddle).mockClear();
});

const at = `/agencies/${agency.id}/billing`;
const plan = { key: 'development', name: 'Development', limits: { clients: 5, seats: 10, connections: 10, managed_links: 500 } };
const monthly = { id: 'p1111111-1111-4111-8111-111111111111', plan, amount_cents: 4900, currency: 'USD', interval: 'month' };
const yearly = { id: 'p2222222-2222-4222-8222-222222222222', plan, amount_cents: 49000, currency: 'USD', interval: 'year' };
const prices = { environment: 'sandbox', client_token: 'test_000000000000000000000000000', prices: [monthly, yearly] };

const billing = (given: Record<string, unknown> = {}) => ({
  agency_id: agency.id,
  standing: 'trialing',
  reason: 'new_agency',
  trial_ends_at: '2099-12-12T10:00:00Z',
  grant_ends_at: null,
  hold_started_at: null,
  plan: { key: 'development', name: 'Development' },
  subscription: null,
  last_payment: null,
  version: 1,
  ...given,
});
const subscribed = (given: Record<string, unknown> = {}) =>
  billing({
    standing: 'subscribed',
    reason: 'subscription_active',
    trial_ends_at: null,
    subscription: {
      id: 's1',
      status: 'active',
      price: { id: monthly.id, amount_cents: 4900, currency: 'USD', interval: 'month' },
      current_period_ends_at: '2099-12-28T10:00:00Z',
      next_billed_at: '2099-12-28T10:00:00Z',
      scheduled_change: null,
    },
    ...given,
  });
const payment = {
  id: 'y1111111-1111-4111-8111-111111111111',
  status: 'completed',
  origin: 'subscription_charge',
  currency: 'USD',
  subtotal_cents: 4900,
  tax_cents: 0,
  total_cents: 4900,
  billed_at: '2026-11-28T10:00:00Z',
  invoice_number: 'INV-1',
  invoice_available: true,
};

const world = (routes: Record<string, unknown> = {}) =>
  ({
    ...signedIn(),
    ...withClients([client]),
    'GET /billing/prices': json(200, prices),
    [`GET ${at}`]: json(200, billing()),
    [`GET ${at}/payments`]: json(200, []),
    ...routes,
  }) as Parameters<typeof fakeApi>[0];

describe('billing (017-C, D-111)', () => {
  it('is in the agency menu, and shows the trial with the days left and the plans', async () => {
    fakeApi(world());
    openApp(at);
    expect(await screen.findByRole('heading', { name: 'Billing', level: 1 })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Billing' }).length).toBeGreaterThan(0);
    expect(await screen.findByText('Trial')).toBeInTheDocument();
    expect(screen.getByText(/The trial ends on/)).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Choose Development, billed monthly' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Choose Development, billed yearly' })).toBeInTheDocument();
    expect(await screen.findByText('No payment yet.')).toBeInTheDocument();
  });

  it('opens Paddle for a checkout with the transaction the API made, and reads the billing again', async () => {
    const server = fakeApi(
      world({ [`POST ${at}/checkout`]: json(201, { checkout_id: 'c1', transaction_id: 'txn_01', status: 'open', expires_at: '2099-12-01T10:00:00Z' }) }),
    );
    const user = userEvent.setup();
    openApp(at);
    await user.click(await screen.findByRole('button', { name: 'Choose Development, billed monthly' }));
    expect(await screen.findAllByText('Thank you. The page shows the subscription as soon as Paddle confirms it.')).not.toHaveLength(0);
    expect(server.sent(`POST ${at}/checkout`)[0]?.body).toEqual({ price_id: monthly.id });
    expect(openPaddle).toHaveBeenCalledWith('sandbox', prices.client_token, 'txn_01', expect.any(Function));
    await waitFor(() => expect(server.sent(`GET ${at}`).length).toBeGreaterThan(1));
  });

  it('shows what a change of plan costs before asking Paddle for it', async () => {
    const preview = { proration: 'prorated_immediately', immediate: { currency: 'USD', subtotal_cents: 41000, tax_cents: 0, total_cents: 41000 }, next: null, credit_cents: null, charge_cents: 41000, result: null };
    const server = fakeApi(
      world({
        [`GET ${at}`]: json(200, subscribed()),
        [`POST ${at}/change`]: (sent: { body: unknown }) =>
          (sent.body as { preview: boolean }).preview ? json(200, preview) : json(202, { status: 'requested', proration: 'prorated_immediately' }),
      }),
    );
    const user = userEvent.setup();
    openApp(at);
    expect(await screen.findByText('Current plan')).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: 'Switch to Development, billed yearly' }));
    const dialog = within(await screen.findByRole('dialog'));
    expect(await dialog.findByText(/Charged now:/)).toBeInTheDocument();
    expect(dialog.getByText('$410.00')).toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Switch plan' }));
    expect(await screen.findByText('The change was sent to Paddle. This page shows it once Paddle confirms it.')).toBeInTheDocument();
    expect(server.sent(`POST ${at}/change`).map((request) => request.body)).toEqual([
      { price_id: yearly.id, preview: true },
      { price_id: yearly.id, preview: false },
    ]);
  });

  it('cancels at the end of the period after asking, and withdraws the cancellation', async () => {
    const cancels = { action: 'cancel', effective_at: '2099-12-28T10:00:00Z' };
    const server = fakeApi(world({ [`GET ${at}`]: json(200, subscribed()), [`POST ${at}/cancel`]: json(200, { scheduled_change: cancels }) }));
    const user = userEvent.setup();
    openApp(at);
    await user.click(await screen.findByRole('button', { name: 'Cancel at the end of the period' }));
    const dialog = within(await screen.findByRole('alertdialog'));
    server.routes[`GET ${at}`] = json(200, subscribed({ subscription: { ...(subscribed().subscription as unknown as Record<string, unknown>), scheduled_change: cancels } }));
    await user.click(dialog.getByRole('button', { name: 'Cancel the subscription' }));
    expect(await screen.findByText(/The subscription ends on/)).toBeInTheDocument();
    expect(server.sent(`POST ${at}/cancel`)).toHaveLength(1);

    server.routes[`DELETE ${at}/cancel`] = empty();
    server.routes[`GET ${at}`] = json(200, subscribed());
    await user.click(screen.getByRole('button', { name: 'Keep the subscription' }));
    await waitFor(() => expect(server.sent(`DELETE ${at}/cancel`)).toHaveLength(1));
    expect(await screen.findByText(/Next payment on/)).toBeInTheDocument();
  });

  it('lets an admin read the billing but change nothing', async () => {
    fakeApi(asRole('admin', world({ [`GET ${at}`]: json(200, subscribed()) })));
    openApp(at);
    expect(await screen.findByText('Only owners change the subscription.')).toBeInTheDocument();
    expect(await screen.findByText('Current plan')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Cancel at the end|Switch to|Update the payment method/ })).not.toBeInTheDocument();
  });

  it('lists the payments with a link to each invoice', async () => {
    fakeApi(world({ [`GET ${at}/payments`]: json(200, [payment]) }));
    openApp(at);
    const link = await screen.findByRole('link', { name: 'Invoice INV-1' });
    expect(link.getAttribute('href')).toMatch(new RegExp(`/agencies/${agency.id}/billing/payments/${payment.id}/invoice$`));
    expect(within(screen.getByRole('table')).getByText('$49.00')).toBeInTheDocument();
  });

  it('names the hold on every agency page and leads to Billing (O7)', async () => {
    fakeApi(world({ [`GET ${at}`]: json(200, billing({ standing: 'hold', reason: 'trial_ended', trial_ends_at: null, hold_started_at: '2026-11-28T10:00:00Z' })) }));
    openApp(`/agencies/${agency.id}/clients`);
    expect(await screen.findByText(/This agency is on hold: nothing stops/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to Billing' })).toHaveAttribute('href', at);
  });

  it('updates the payment method of an overdue subscription through Paddle', async () => {
    const server = fakeApi(
      world({
        [`GET ${at}`]: json(200, subscribed({ standing: 'past_due', reason: 'payment_failed' })),
        [`POST ${at}/payment-method`]: json(200, { transaction_id: 'txn_02' }),
      }),
    );
    const user = userEvent.setup();
    openApp(at);
    expect(await screen.findByText(/The last payment failed/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Update the payment method' }));
    await waitFor(() => expect(openPaddle).toHaveBeenCalledWith('sandbox', prices.client_token, 'txn_02', expect.any(Function)));
    expect(server.sent(`POST ${at}/payment-method`)).toHaveLength(1);
  });

  it('keeps the menu entry for owners and admins only', async () => {
    fakeApi(asRole('analyst', world()));
    openApp(`/agencies/${agency.id}/clients`);
    await screen.findByRole('heading', { name: 'Clients', level: 1 });
    expect(screen.queryByRole('link', { name: 'Billing' })).not.toBeInTheDocument();
    expect(member().role).toBe('owner');
  });
});
