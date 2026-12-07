import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';

import { agency, client, connection, fakeApi, json, refused, withClients } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

afterEach(forgetEverything);

const base = `/agencies/${agency.id}/clients/${client.id}/attribution`;
const reports = `GET /agencies/${agency.id}/clients/${client.id}/reports`;
const meta = connection({ id: 'e2222222-2222-4222-8222-222222222222', provider: 'synthetic_meta_ads', account: { external_account_id: 'act_42', label: 'Olive ads' } });
const share = (decimal: string) => ({ numerator: Math.round(Number(decimal) * 10), denominator: 10, decimal });
const money = (decimal: string) => ({ minor: Math.round(Number(decimal) * 100), decimal });
const period = { start: '2026-11-01', end: '2026-11-08', days: 7 };
const page = { page: 1, page_size: 500, total_rows: 0, total_pages: 1 };
const linear = { id: 'b1111111-1111-4111-8111-111111111111', version_key: 'linear-30', model: 'linear', window_days: 30, rules: 'r', is_default: true, status: 'active', created_at: '2026-11-01T00:00:00Z', retired_at: null };
const first = { ...linear, id: 'b2222222-2222-4222-8222-222222222222', version_key: 'first-30', model: 'first_click', is_default: false };
const caughtUp = { state: 'caught_up', reason: null, published_generation: 3, published_at: '2026-11-28T07:00:00Z', failure_code: null, unit: 'incremental', consumer: {}, current: {} };

const attribution = (given: Record<string, unknown> = {}) => ({
  contract_version: '016b.1',
  family: 'attribution',
  client_id: client.id,
  view: 'groups',
  group_by: 'campaign',
  period,
  comparison_period: null,
  day_zone: 'UTC',
  basis: 'conversion_date',
  generated_at: '2026-11-28T08:00:00Z',
  revision: 'a1',
  model_version: linear,
  model_versions: null,
  attribution: caughtUp,
  finance: 'available',
  values: { state: 'available', reason: null },
  totals: {
    sales: { state: 'available', reason: null, items: [{ period: 'current', currency: 'EGP', exponent: 2, recipient: 'all', credited_revenue: money('1500.00'), credited_sales: share('3'), conversions: 3 }] },
    leads: { state: 'available', reason: null, items: [{ period: 'current', recipient: 'all', credited_leads: share('58.5'), conversions: 60 }] },
  },
  model_totals: null,
  reconciliation: { state: 'available', reason: null, ledger: 'available', items: [{ period: 'current', currency: 'EGP', exponent: 2, credited_revenue: money('1500.00'), ledger_net: money('1600.00'), difference: money('100.00'), state: 'difference', reason: 'attribution_behind' }] },
  model_reconciliation: null,
  comparison: null,
  rows: [
    { recipient: 'campaign', group_ref: 'ramadan', registered: true, content_items: null, sales: { state: 'available', items: [{ currency: 'EGP', exponent: 2, credited_revenue: money('1200.00'), credited_sales: share('2.5'), conversions: 3 }] }, leads: { credited_leads: share('40.5'), conversions: 41 }, models: null },
    { recipient: 'unknown', group_ref: null, registered: null, content_items: null, sales: { state: 'available', items: [] }, leads: { credited_leads: share('18'), conversions: 18 }, models: null },
  ],
  page,
  dependencies: [],
  ...given,
});

const funnel = () => ({
  contract_version: '016b.1',
  family: 'funnel',
  client_id: client.id,
  group_by: 'campaign',
  period,
  comparison_period: null,
  day_zone: 'UTC',
  basis: 'mixed',
  bases: { visits: 'received_date', leads: 'conversion_date', sales: 'conversion_date', revenue: 'conversion_date' },
  generated_at: '2026-11-28T08:00:00Z',
  revision: 'f1',
  model_version: linear,
  attribution: caughtUp,
  finance: 'available',
  values: { state: 'available', reason: null },
  totals: [{ period: 'current', page_views: 4821, link_page_views: 1290, leads: { state: 'available', credited_leads: share('58.5'), lead_conversions: 60 }, sales: { state: 'available', ledger: 'available', items: [] } }],
  comparison: null,
  rows: [
    { recipient: 'campaign', group_ref: 'ramadan', registered: true, content_items: null, visits: { state: 'available', count: 684 }, leads: { credited_leads: share('40.5'), conversions: 41 }, sales: { state: 'available', items: [] } },
    { recipient: 'unknown', group_ref: null, registered: null, content_items: null, visits: { state: 'unsupported', count: null }, leads: { credited_leads: share('18'), conversions: 18 }, sales: { state: 'available', items: [] } },
  ],
  page,
  dependencies: [],
});

const instagram = 'e3333333-3333-4333-8333-333333333333';
const measure = (metric: string, value: number | null, given: Record<string, unknown> = {}) => ({
  metric,
  unit: 'count',
  metric_class: 'additive',
  value,
  availability: value === null ? 'missing' : 'available',
  reason: value === null ? 'not_returned' : null,
  provisional: false,
  definition_since: null,
  observed_at: '2026-11-07T00:00:00Z',
  fetched_at: '2026-11-07T01:00:00Z',
  ...given,
});
const post = (given: Record<string, unknown> = {}) => ({
  connection_id: instagram,
  provider: 'synthetic_instagram',
  stream: 'media',
  content_id: 'post-1',
  product_type: 'FEED',
  published_at: '2026-11-03T10:00:00Z',
  published_date: '2026-11-03',
  day_zone: 'UTC',
  measures: [measure('likes', 11), measure('comments', 4), measure('reach', null)],
  ...given,
});
const unread = post({
  content_id: 'vid-9',
  provider: 'synthetic_youtube',
  stream: 'video_totals',
  product_type: null,
  published_date: '2026-11-01',
  measures: [measure('views', null, { reason: 'no_record' }), measure('likes', null, { reason: 'no_record' })],
});
const contentFunnel = (given: Record<string, unknown> = {}) => ({
  contract_version: '021a7.1',
  family: 'content_funnel',
  client_id: client.id,
  period,
  comparison_period: null,
  day_zone: 'UTC',
  basis: 'conversion_date',
  bases: { visits: 'received_date', leads: 'conversion_date', sales: 'conversion_date', revenue: 'conversion_date', social: 'latest_lifetime', bookings: 'first_received_date' },
  generated_at: '2026-11-28T08:00:00Z',
  revision: 'c1',
  model_version: linear,
  attribution: caughtUp,
  finance: 'available',
  values: { state: 'available', reason: null },
  totals: funnel().totals,
  comparison: null,
  revenue: {
    state: 'available',
    reason: null,
    ledger: 'available',
    items: [
      {
        currency: 'EGP',
        exponent: 2,
        captured: money('1700.00'),
        refunded: money('100.00'),
        charged_back: money('0.00'),
        reversed: money('0.00'),
        corrected: money('0.00'),
        ledger_net: money('1600.00'),
        content_credit: money('1200.00'),
        unassigned_credit: money('300.00'),
        unreconciled: money('100.00'),
        state: 'difference',
        reason: 'attribution_behind',
      },
    ],
  },
  stages: {
    bookings: { state: 'no_source', count: null, by_content: { state: 'unsupported', reason: 'bookings_not_credited' } },
    qualified_leads: { state: 'unavailable', reason: 'qualification_not_available' },
  },
  freshness: {
    ledger: { state: 'available', ledger: 'available', updated_at: '2026-11-28T07:00:00Z', last_received_at: '2026-11-28T06:00:00Z' },
    connections: [
      {
        connection_id: instagram,
        provider: 'synthetic_instagram',
        status: 'active',
        day_zone: 'UTC',
        last_successful_sync_at: '2026-11-28T06:00:00Z',
        streams: [
          { stream: 'media', freshness: 'fresh', freshness_hours: 26, last_stream_success_at: '2026-11-28T06:00:00Z', complete_through: null },
          { stream: 'stories', freshness: 'stale', freshness_hours: 26, last_stream_success_at: '2026-11-25T06:00:00Z', complete_through: null },
        ],
      },
    ],
  },
  health: {
    sources_without_events: { state: 'available', reason: null, total: 1, items: [{ source_id: 'f4444444-4444-4444-8444-444444444444', kind: 'webhook' }] },
    forms_with_failed_deliveries: {
      state: 'available',
      reason: null,
      total: 1,
      items: [
        {
          source_id: 'f5555555-5555-4555-8555-555555555555',
          kind: 'tally',
          deliveries: [
            { outcome: 'applied', reason: 'reference_unknown', count: 2 },
            { outcome: 'invalid', reason: 'form_mismatch', count: 1 },
          ],
        },
      ],
    },
    stale_connections: {
      state: 'available',
      reason: null,
      total: 1,
      items: [{ connection_id: instagram, provider: 'synthetic_instagram', status: 'active', streams: [{ stream: 'stories', freshness: 'stale', last_stream_success_at: '2026-11-25T06:00:00Z' }] }],
    },
    links_without_visits: { state: 'unsupported', reason: 'redirect_clicks_not_stored', total: null, items: null },
  },
  rows: [
    {
      recipient: 'campaign',
      group_ref: 'reel-launch',
      registered: true,
      content_items: [post(), unread],
      visits: { state: 'available', count: 684 },
      leads: { credited_leads: share('40.5'), conversions: 41 },
      sales: { state: 'available', items: [{ currency: 'EGP', exponent: 2, credited_revenue: money('1200.00'), credited_sales: share('2.5'), conversions: 3 }] },
    },
    { recipient: 'campaign', group_ref: 'old-post', registered: false, content_items: [], visits: { state: 'available', count: 12 }, leads: null, sales: { state: 'available', items: [] } },
    { recipient: 'unknown', group_ref: null, registered: null, content_items: null, visits: { state: 'unsupported', count: null }, leads: { credited_leads: share('18'), conversions: 18 }, sales: { state: 'available', items: [] } },
  ],
  page,
  dependencies: [],
  ...given,
});

const roasRow = (objectId: string, given: Record<string, unknown> = {}) => ({
  level: 'campaign',
  object_id: objectId,
  campaign_id: objectId,
  adset_id: null,
  currency: 'EGP',
  exponent: 2,
  spend: money('1000.00'),
  credited_revenue: money('1650.00'),
  roas: share('1.65'),
  roas_reason: null,
  spend_state: 'complete',
  credited_leads: share('3'),
  cost_per_lead: share('333.33'),
  cost_per_lead_reason: null,
  ...given,
});
const roas = () => ({
  contract_version: '016b.1',
  family: 'roas',
  client_id: client.id,
  connection_id: meta.id,
  level: 'campaign',
  period,
  comparison_period: null,
  day_zone: 'Africa/Cairo',
  basis: 'account_local_days',
  generated_at: '2026-11-28T08:00:00Z',
  revision: 'r1',
  model_version: linear,
  attribution: caughtUp,
  finance: 'available',
  values: { state: 'available', reason: null },
  totals: [{ ...roasRow('act_42', { level: 'account' }), period: 'current' }],
  unmatched: [{ period: 'current', currency: 'EGP', exponent: 2, credited_revenue: money('74.10') }],
  unmatched_leads: [{ period: 'current', credited_leads: share('6.5') }],
  comparison: null,
  rows: [roasRow('1201'), roasRow('1209', { spend: money('0.00'), roas: null, roas_reason: 'zero_spend', cost_per_lead: null, cost_per_lead_reason: 'zero_spend' })],
  page,
  spend_source: {},
  dependencies: [],
});

const world = (routes: Record<string, unknown> = {}) => ({
  ...withClients([client], { [client.id]: [meta] }),
  [`GET /agencies/${agency.id}/clients/${client.id}/attribution/models`]: json(200, { versions: [first, linear], default_version_id: linear.id, active_limit: 5 }),
  [`${reports}/attribution`]: ({ url }: { url: string }) =>
    json(200, new URL(url).searchParams.get('view') === 'models' ? attribution({ view: 'models', model_version: null, model_versions: [linear, first], model_totals: [] }) : attribution()),
  [`${reports}/funnel`]: json(200, funnel()),
  [`${reports}/roas`]: json(200, roas()),
  [`GET /agencies/${agency.id}/clients/${client.id}/ad-spend`]: json(200, { rows: [{ object_id: '1201', name: 'Ramadan offers' }], next_after: null }),
  ...routes,
});

describe('the credit of a client', () => {
  it('reads under the client default model first, and names every group and the difference with the ledger', async () => {
    const server = fakeApi(world() as never);
    openApp(base);
    expect(await screen.findByRole('heading', { name: 'Credit by campaign' })).toBeInTheDocument();
    expect(screen.getByText(/30-day window\. Linear is the default for this client\./)).toBeInTheDocument();
    const asked = new URL(server.sent(`${reports}/attribution`)[0]?.url ?? '').searchParams;
    expect(asked.get('model_version')).toBe(linear.id);
    const table = within(screen.getByRole('region', { name: 'Credit by campaign' }));
    const ramadan = table.getByText('ramadan').closest('tr') as HTMLElement;
    expect(ramadan).toHaveTextContent('A Connect campaign');
    expect(ramadan).toHaveTextContent('40.5');
    expect(ramadan).toHaveTextContent('2.5');
    expect(ramadan).toHaveTextContent('1,200.00');
    expect(table.getByText('No journey could be linked, often because the visitor did not consent')).toBeInTheDocument();
    const reconciliation = within(screen.getByRole('heading', { name: 'Checked against the ledger' }).closest('article') as HTMLElement);
    expect(reconciliation.getByText('The difference comes from attribution catching up with newer sales.')).toBeInTheDocument();
  });

  it('keeps lead credit and says what needs financial access when sale values are refused', async () => {
    const refused = attribution({
      finance: 'permission_unavailable',
      totals: { sales: { state: 'permission_unavailable', reason: null, items: null }, leads: attribution().totals.leads },
      reconciliation: { state: 'permission_unavailable', reason: null, ledger: null, items: null },
      rows: [{ ...attribution().rows[0], sales: { state: 'permission_unavailable', items: null } }],
    });
    fakeApi(world({ [`${reports}/attribution`]: json(200, refused) }) as never);
    openApp(base);
    const table = within(await screen.findByRole('region', { name: 'Credit by campaign' }));
    const ramadan = table.getByText('ramadan').closest('tr') as HTMLElement;
    expect(ramadan).toHaveTextContent('40.5');
    expect(within(ramadan).getAllByText('Needs financial access')).toHaveLength(2);
    expect(screen.queryByText(/1,200\.00/)).not.toBeInTheDocument();
  });

  it('names the values of the models side by side as leads when sale values need financial access (R018-03)', async () => {
    const leads = (recipient: string, decimal: string) => ({ period: 'current', recipient, credited_leads: { decimal } });
    const totals = [
      {
        model_version_id: linear.id,
        sales: { state: 'permission_unavailable', items: null },
        leads: { items: [leads('campaign', '40.5'), leads('direct', '3'), leads('unknown', '18')] },
      },
    ];
    const withheld = { finance: 'permission_unavailable', totals: { sales: { state: 'permission_unavailable', reason: null, items: null }, leads: attribution().totals.leads } };
    fakeApi(
      world({
        [`${reports}/attribution`]: ({ url }: { url: string }) =>
          json(
            200,
            new URL(url).searchParams.get('view') === 'models'
              ? attribution({ view: 'models', model_version: null, model_versions: [linear, first], model_totals: totals, ...withheld })
              : attribution(withheld),
          ),
      }) as never,
    );
    openApp(base);
    const card = within((await screen.findByRole('heading', { name: 'The models side by side' })).closest('article') as HTMLElement);
    expect(await card.findByText('40.5')).toBeInTheDocument();
    // The numbers are leads, and the card says so: sale values need financial access.
    expect(card.getByText('Credited leads under each model: sale values need financial access. Each model is calculated on its own; values do not add across models.')).toBeInTheDocument();
  });

  it('says that attribution has not been calculated instead of showing zero, and names a store that is behind', async () => {
    const notReady = attribution({
      values: { state: 'not_ready', reason: 'attribution_not_ready' },
      totals: { sales: { state: 'not_ready', reason: 'attribution_not_ready', items: null }, leads: { state: 'not_ready', reason: 'attribution_not_ready', items: null } },
      reconciliation: { state: 'not_ready', reason: 'attribution_not_ready', ledger: null, items: null },
      rows: [],
    });
    fakeApi(world({ [`${reports}/attribution`]: json(200, notReady) }) as never);
    openApp(base);
    expect((await screen.findAllByText(/has not been calculated for this client yet/)).length).toBeGreaterThan(0);
    expect(screen.queryByText('0.00')).not.toBeInTheDocument();
  });

  it('warns while the store is behind and keeps the published values', async () => {
    fakeApi(world({ [`${reports}/attribution`]: json(200, attribution({ attribution: { ...caughtUp, state: 'behind' } })) }) as never);
    openApp(base);
    expect(await screen.findByText(/Attribution is catching up with the newest conversions/)).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Credit by campaign' })).toHaveTextContent('1,200.00');
  });

  it('keeps the model and the grouping in the address and asks for them', async () => {
    const server = fakeApi(world() as never);
    const user = userEvent.setup();
    openApp(base);
    await screen.findByRole('heading', { name: 'Credit by campaign' });
    await user.click(screen.getByRole('button', { name: /Linear/ }));
    await user.click(await screen.findByRole('option', { name: /First click/ }));
    await waitFor(() => expect(new URLSearchParams(window.location.search).get('model')).toBe(first.id));
    await user.click(screen.getByRole('button', { name: /^Campaign/ }));
    await user.click(await screen.findByRole('option', { name: 'Link' }));
    await waitFor(() => expect(new URLSearchParams(window.location.search).get('group')).toBe('link'));
    await waitFor(() =>
      expect(
        server.sent(`${reports}/attribution`).some((request) => {
          const query = new URL(request.url).searchParams;
          return query.get('model_version') === first.id && query.get('group_by') === 'link';
        }),
      ).toBe(true),
    );
  });
});

describe('the funnel of a client', () => {
  it('counts each step on its own and names visits it cannot measure', async () => {
    fakeApi(world() as never);
    openApp(`${base}?tab=funnel`);
    const table = within(await screen.findByRole('region', { name: 'Steps by campaign' }));
    expect(table.getByText('ramadan').closest('tr')).toHaveTextContent('684');
    expect(table.getByText('Unknown').closest('tr')).toHaveTextContent('Not measured');
    expect(screen.getByText('4,821')).toBeInTheDocument();
    expect(screen.getByText(/the steps are not divided into one another/)).toBeInTheDocument();
  });
});

describe('the return on ad spend of a client', () => {
  it('offers neither the CSV nor an export once the report was refused for want of financial access (R018-06)', async () => {
    fakeApi(world({ [`${reports}/roas`]: refused(403, 'access_denied') }) as never);
    openApp(`${base}?tab=roas`);
    expect(await screen.findByText('Revenue and spend need financial access to this client. Ask an owner or admin of the agency to give it to you.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Download CSV' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save as export' })).not.toBeInTheDocument();
  });

  it('names each campaign from the ad account, and says why a return is not worked out', async () => {
    fakeApi(world() as never);
    openApp(`${base}?tab=roas`);
    const named = await screen.findByText('Ramadan offers');
    expect(named.closest('tr')).toHaveTextContent('1.65');
    const unnamed = screen.getByText('1209').closest('tr') as HTMLElement;
    expect(within(unnamed).getAllByText('No spend, so no return')).toHaveLength(2);
    const unmatched = within(screen.getByRole('heading', { name: 'Not matched to this account' }).closest('article') as HTMLElement);
    expect(unmatched.getByText(/74\.10/)).toBeInTheDocument();
    expect(unmatched.getByText('6.5')).toBeInTheDocument();
  });
});

describe('content to sale of a client (021-A7)', () => {
  const card = (title: string) => within(screen.getByRole('heading', { name: title }).closest('article') as HTMLElement);

  it('follows each content to its posts and videos and its sales, and names every figure it cannot give', async () => {
    fakeApi(world({ [`${reports}/content-funnel`]: json(200, contentFunnel()) }) as never);
    openApp(`${base}?tab=content`);
    const table = within(await screen.findByRole('region', { name: 'Content and its sales' }));
    const launch = table.getByText('reel-launch').closest('tr') as HTMLElement;
    expect(launch).toHaveTextContent('Published Nov 3, 2026');
    expect(launch).toHaveTextContent('Likes 11');
    expect(launch).toHaveTextContent('Comments 4');
    // A figure the platform did not return is left out, never shown as 0.
    expect(launch).not.toHaveTextContent('Reach');
    expect(launch).toHaveTextContent('Figures not synchronized yet');
    expect(launch).toHaveTextContent('684');
    expect(launch).toHaveTextContent('40.5');
    expect(launch).toHaveTextContent('1,200.00');
    expect(table.getByText('old-post').closest('tr')).toHaveTextContent('No synchronized post or video has this reference');
    expect(table.getByText('Unknown').closest('tr')).toHaveTextContent('Not measured');

    const revenue = card('Where the verified net went');
    const figure = (label: string) => revenue.getByText(label).closest('div') as HTMLElement;
    expect(figure('Verified net')).toHaveTextContent('1,600.00');
    expect(figure('Credited to content')).toHaveTextContent('1,200.00');
    expect(figure('Credited elsewhere')).toHaveTextContent('300.00');
    expect(figure('Not credited yet')).toHaveTextContent('100.00');
    expect(revenue.getByText('Captured').closest('li')).toHaveTextContent('1,700.00');
    expect(revenue.getByText('The difference comes from attribution catching up with newer sales.')).toBeInTheDocument();

    const stages = card('Steps not credited to content');
    expect(stages.getByText('No booking source')).toBeInTheDocument();
    expect(stages.getByText('Bookings are not credited to content.')).toBeInTheDocument();
    expect(stages.getByText('Connect does not record which leads are qualified.')).toBeInTheDocument();
    expect(stages.queryByText('0')).not.toBeInTheDocument();

    const health = card('Tracking checks');
    expect(health.getByText('Tracking sources that received no event').closest('li')).toHaveTextContent('Server events f4444444');
    const forms = health.getByText('Form submissions that did not link to a visitor').closest('li') as HTMLElement;
    expect(forms).toHaveTextContent('Tally f5555555: 2 with an unknown reference, 1 from another form');
    expect(forms).toHaveTextContent('Some are expected');
    expect(health.getByText('Accounts whose posts are not up to date').closest('li')).toHaveTextContent('Stale');
    const links = health.getByText('Links without visits').closest('li') as HTMLElement;
    expect(links).toHaveTextContent('Not measured');
    expect(links).toHaveTextContent('Connect does not store link clicks, only the page views that follow them.');
    expect(health.queryByText('Owners and Admins only')).not.toBeInTheDocument();
  });

  it('keeps the source checks to Owners and Admins and the sale values to financial access', async () => {
    const whole = contentFunnel();
    const withheld = contentFunnel({
      finance: 'permission_unavailable',
      totals: [{ ...funnel().totals[0], sales: { state: 'permission_unavailable', ledger: null, items: null } }],
      revenue: { state: 'permission_unavailable', reason: null, ledger: null, items: null },
      rows: whole.rows.map((row) => ({ ...row, sales: { state: 'permission_unavailable', items: null } })),
      freshness: { ...whole.freshness, ledger: { state: 'permission_unavailable', ledger: null, updated_at: null, last_received_at: null } },
      health: {
        ...whole.health,
        sources_without_events: { state: 'permission_unavailable', reason: null, total: null, items: null },
        forms_with_failed_deliveries: { state: 'permission_unavailable', reason: null, total: null, items: null },
      },
    });
    fakeApi(world({ [`${reports}/content-funnel`]: json(200, withheld) }) as never);
    openApp(`${base}?tab=content`);
    const table = within(await screen.findByRole('region', { name: 'Content and its sales' }));
    expect(table.getByText('reel-launch').closest('tr')).toHaveTextContent('Needs financial access');
    const health = card('Tracking checks');
    for (const check of ['Tracking sources that received no event', 'Form submissions that did not link to a visitor']) {
      expect(health.getByText(check).closest('li')).toHaveTextContent('Owners and Admins only');
    }
    expect(health.getAllByText('Owners and Admins only')).toHaveLength(2);
    expect(health.getByText('Accounts whose posts are not up to date').closest('li')).toHaveTextContent('Stale');
    expect(card('Where the verified net went').getByText('Sale values need financial access to this client.')).toBeInTheDocument();
    expect(screen.queryByText(/1,200\.00|1,600\.00|1,700\.00/)).not.toBeInTheDocument();
  });

  it('is read and kept without a comparison, even while the address asks for one (W2)', async () => {
    const keep = `POST /agencies/${agency.id}/clients/${client.id}/report-exports`;
    const saved = { id: 'e1111111-1111-4111-8111-111111111111', family: 'content_funnel', status: 'ready', expires_at: '2026-12-05T08:00:00Z' };
    const server = fakeApi(world({ [`${reports}/content-funnel`]: json(200, contentFunnel()), [keep]: json(201, saved) }) as never);
    const user = userEvent.setup();
    openApp(`${base}?tab=content&compare=true`);
    await screen.findByRole('region', { name: 'Content and its sales' });
    const asked = new URL(server.sent(`${reports}/content-funnel`)[0]?.url ?? '').searchParams;
    expect(asked.get('compare')).toBeNull();
    expect(asked.get('model_version')).toBe(linear.id);
    expect(screen.getByRole('button', { name: 'Download CSV' })).toBeInTheDocument();
    expect(screen.queryByRole('checkbox', { name: 'Compare with the previous period' })).not.toBeInTheDocument();
    // Keep export saves the tab's report as it reads it: by content, under its model, uncompared.
    await user.click(screen.getByRole('button', { name: 'Save as export' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Save this report as an export?' }));
    expect(dialog.getByText('Content to sale')).toBeInTheDocument();
    expect(dialog.queryByText('Compared with')).not.toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Save export' }));
    await waitFor(() => expect(server.sent(keep)).toHaveLength(1));
    expect(server.sent(keep)[0]?.body).toEqual({ family: 'content_funnel', start: asked.get('start'), end: asked.get('end'), model_version: linear.id, compare: null });
    expect(await screen.findByRole('link', { name: 'Open the export' })).toHaveAttribute('href', expect.stringContaining(`/reports/exports/${saved.id}`));
    // The funnel keeps its comparison.
    await user.click(screen.getByRole('tab', { name: 'Funnel' }));
    expect(await screen.findByRole('checkbox', { name: 'Compare with the previous period' })).toBeInTheDocument();
  });
});
