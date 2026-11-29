import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';

import { agency, asRole, client, fakeApi, json, refused, withClients } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

afterEach(forgetEverything);

// The People tab and a person's journey (C11; D6 of the entry review of the remaining screens).

const base = `/agencies/${agency.id}/clients/${client.id}`;
const subjects = `GET ${base}/identity/subjects`;
const lena = 'a3f2c91d-4b6e-4f10-9c2a-1d2e3f4a5b6c';
const omar = 'b7e1d04a-2c3f-4a51-8e6d-7f8091a2b3c4';
const personPath = `${base}/attribution/people/${lena}`;

const summary = (id: string, given: Record<string, unknown> = {}) => ({
  id,
  version: 3,
  stage: 'lead',
  flags: [],
  journey_revision: 2,
  updated_at: '2026-11-27T09:30:00Z',
  ...given,
});

const profile = (given: Record<string, unknown> = {}) => ({
  id: lena,
  requested_id: lena,
  status: 'active',
  version: 3,
  stage: 'customer',
  flags: ['purchase_reported'],
  customer_qualification: 'customer',
  first_seen_at: '2026-11-20T18:04:00Z',
  last_seen_at: '2026-11-26T10:12:00Z',
  keys: [{ kind: 'email', normalizer: 'email:v1', method: 'email_code', verified_at: '2026-11-20T18:05:00Z', contested: false }],
  device_subjects: 2,
  touchpoints: 3,
  first_touch: { link_id: 'l1', campaign: 'ramadan-2026', content: 'teaser-reel', path: '/ramadan-box' },
  last_touch: { link_id: null, campaign: null, content: null, path: '/checkout' },
  journey_revision: 2,
  review_items: 0,
  ...given,
});

const entry = (type: string, given: Record<string, unknown> = {}) => ({
  event_id: `${type}-1`,
  type,
  occurred_at: '2026-11-20T18:04:00Z',
  received_at: '2026-11-20T18:04:01Z',
  late: false,
  trust: 'browser',
  revision: 1,
  provenance: { link_id: null, campaign: null, content: null, path: null },
  evidence: { device_subject: 'device-1', assertion_id: null, keys: [], methods: [] },
  ...given,
});

const journey = (entries: unknown[], next: string | null = null) => ({ subject_id: lena, journey_revision: 2, entries, next_cursor: next });

const world = (routes: Record<string, unknown> = {}) =>
  ({
    ...withClients([client]),
    [`GET ${base}/attribution/models`]: json(200, { versions: [], default_version_id: null, active_limit: 5 }),
    [subjects]: json(200, { items: [summary(lena, { flags: ['lead_reported_unverified'] }), summary(omar, { stage: 'known' })], next_cursor: null }),
    [`${subjects}/${lena}`]: json(200, profile()),
    [`${subjects}/${lena}/timeline`]: json(
      200,
      journey([
        entry('link_click', { provenance: { link_id: 'l1', campaign: 'ramadan-2026', content: 'teaser-reel', path: '/ramadan-box' } }),
        entry('page_view', { event_id: 'view-2', provenance: { link_id: null, campaign: null, content: null, path: '/ramadan-box' }, late: true, received_at: '2026-11-22T08:00:00Z' }),
        entry('lead_signal', { event_id: 'lead-3', trust: 'trusted_sender', evidence: { device_subject: 'device-2', assertion_id: 'x', keys: ['email'], methods: ['email_code'] } }),
        entry('purchase_signal', { event_id: 'purchase-4' }),
      ]),
    ),
    [`${subjects}/${lena}/revenue`]: json(200, {
      generation: 4,
      financial_revision: 9,
      customer_qualification: 'customer',
      sales: [{ association_id: 's1', revision: 1, sale_effective_at: '2026-11-26T10:00:00Z', currency: 'EGP', currency_exponent: 2, captured_minor: 100000, net_minor: 80000 }],
    }),
    ...routes,
  }) as Parameters<typeof fakeApi>[0];

describe('the People tab of Attribution (C11, D-111)', () => {
  it('lists the client\'s people by their labels, with their stage and the API\'s notes, and no days or model', async () => {
    const server = fakeApi(world());
    openApp(`${base}/attribution?tab=people`);
    const table = within(await screen.findByRole('region', { name: 'People' }));
    const first = table.getByRole('link', { name: 'Person A3F2-C91D' });
    expect(first).toHaveAttribute('href', personPath);
    const row = first.closest('tr') as HTMLElement;
    expect(row).toHaveTextContent('Lead');
    expect(row).toHaveTextContent('A browser reported a lead; it is not verified.');
    expect(table.getByRole('link', { name: 'Person B7E1-D04A' }).closest('tr')).toHaveTextContent('Known');
    // The tab reads no days and no model: neither is offered, and no report is asked for.
    expect(screen.queryByRole('checkbox', { name: 'Compare with the previous period' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Download CSV' })).not.toBeInTheDocument();
    expect(server.sent(`GET ${base}/reports/attribution`)).toHaveLength(0);
    // No identifier's value is on the page: the API returns none, and the page invents none.
    expect(document.body.textContent).not.toMatch(/@|\+20/);
  });

  it('filters by stage, keeps the stage in the address and asks the API for it', async () => {
    const server = fakeApi(world());
    const user = userEvent.setup();
    openApp(`${base}/attribution?tab=people`);
    await screen.findByRole('region', { name: 'People' });
    await user.click(screen.getByRole('button', { name: /All stages/ }));
    await user.click(screen.getByRole('option', { name: 'Customer' }));
    await waitFor(() => expect(window.location.search).toContain('stage=customer'));
    await waitFor(() => expect(server.sent(subjects).some((request) => new URL(request.url).searchParams.get('stage') === 'customer')).toBe(true));
  });

  it('reads the next page when asked, from the cursor the API gave', async () => {
    const server = fakeApi(
      world({
        [subjects]: ({ url }: { url: string }) =>
          new URL(url).searchParams.get('after') === 'next-1'
            ? json(200, { items: [summary(omar, { stage: 'known' })], next_cursor: null })
            : json(200, { items: [summary(lena)], next_cursor: 'next-1' }),
      }),
    );
    const user = userEvent.setup();
    openApp(`${base}/attribution?tab=people`);
    await user.click(await screen.findByRole('button', { name: 'Show more people' }));
    expect(await screen.findByRole('link', { name: 'Person B7E1-D04A' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Person A3F2-C91D' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Show more people' })).not.toBeInTheDocument();
    expect(server.sent(subjects).map((request) => new URL(request.url).searchParams.get('after'))).toEqual([null, 'next-1']);
  });

  it('says why when the reader may not see the client\'s people', async () => {
    fakeApi(asRole('analyst', world({ [subjects]: refused(403, 'access_denied') })));
    openApp(`${base}/attribution?tab=people`);
    expect(await screen.findByText('Your access to this client does not include its people. Owners and admins of the agency see them.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it('names an empty list and an empty stage', async () => {
    const server = fakeApi(world({ [subjects]: json(200, { items: [], next_cursor: null }) }));
    openApp(`${base}/attribution?tab=people`);
    expect(await screen.findByText(/No one has been identified yet\./)).toBeInTheDocument();
    server.routes[subjects] = json(200, { items: [], next_cursor: null });
    openApp(`${base}/attribution?tab=people&stage=lead`);
    expect(await screen.findByText('No one is at this stage.')).toBeInTheDocument();
  });

  it('says that customers need financial access when none is listed (review of PR 24)', async () => {
    fakeApi(world({ [subjects]: json(200, { items: [], next_cursor: null }) }));
    openApp(`${base}/attribution?tab=people&stage=customer`);
    expect(await screen.findByText('No customer is listed. People who bought appear here only to members with financial access to this client.')).toBeInTheDocument();
  });

  it('says that the sales are being brought up to date when the stage filter needs them', async () => {
    fakeApi(world({ [subjects]: refused(503, 'ledger_projection_unavailable') }));
    openApp(`${base}/attribution?tab=people&stage=customer`);
    expect(await screen.findByText('The client\'s sales are being brought up to date. Try again in a moment.')).toBeInTheDocument();
  });
});

describe('a person\'s journey (C11, D-111)', () => {
  it('shows the stage, the first and last touch, and how the person was identified, never a value', async () => {
    fakeApi(world());
    openApp(personPath);
    expect(await screen.findByRole('heading', { name: 'Person A3F2-C91D', level: 1 })).toBeInTheDocument();
    const summaryCard = within(screen.getByRole('heading', { name: 'Summary' }).closest('article') as HTMLElement);
    expect(summaryCard.getByText('Customer')).toBeInTheDocument();
    expect(summaryCard.getByText('A purchase was reported; it is not a verified sale.')).toBeInTheDocument();
    // A label and its value are a term and its description.
    const value = (label: string) => summaryCard.getByText(label).nextElementSibling as HTMLElement;
    expect(value('First touch')).toHaveTextContent('Campaign ramadan-2026. Content teaser-reel. Page /ramadan-box.');
    expect(value('Last touch')).toHaveTextContent('Page /checkout.');
    expect(value('Touches')).toHaveTextContent('3');
    expect(value('Devices')).toHaveTextContent('2');
    const keys = within(screen.getByRole('heading', { name: 'How they were identified' }).closest('article') as HTMLElement);
    expect(keys.getByText('Email address')).toBeInTheDocument();
    expect(keys.getByText(/Confirmed with a code sent by email\./)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain('@');
    expect(screen.getByRole('link', { name: 'All people' })).toHaveAttribute('href', `${base}/attribution?tab=people`);
  });

  it('draws every event in order, with its device, its source and a late arrival', async () => {
    fakeApi(world());
    openApp(personPath);
    const card = within((await screen.findByRole('heading', { name: 'Journey' })).closest('article') as HTMLElement);
    await card.findByText('Opened a link');
    const items = card.getAllByRole('listitem');
    expect(items.map((item) => item.querySelector('.c-timeline__title')?.textContent)).toEqual(['Opened a link', 'Viewed a page', 'Became a lead', 'A purchase was reported']);
    expect(items[0]).toHaveTextContent('Campaign ramadan-2026. Content teaser-reel. Page /ramadan-box. Device 1. From the browser.');
    expect(items[1]).toHaveTextContent(/Received late, on/);
    expect(items[2]).toHaveTextContent('Device 2. From the client\'s server.');
    expect(items[3]).toHaveTextContent('A reported purchase is not verified sale evidence.');
  });

  it('lists the verified sales in their currency with financial access', async () => {
    fakeApi(world());
    openApp(personPath);
    const sales = within(await screen.findByRole('region', { name: 'Verified sales' }));
    const row = sales.getAllByRole('row')[1] as HTMLElement;
    expect(row).toHaveTextContent('1,000.00');
    expect(row).toHaveTextContent('800.00');
  });

  it('does not ask for the sales without financial access, and says why', async () => {
    const server = fakeApi(world({ [`${subjects}/${lena}`]: json(200, profile({ stage: 'lead', customer_qualification: 'permission_unavailable', flags: [] })) }));
    openApp(personPath);
    expect(await screen.findByText('Whether this person bought needs financial access to this client.')).toBeInTheDocument();
    expect(screen.getByText(/Revenue and spend need financial access to this client\./)).toBeInTheDocument();
    expect(server.sent(`${subjects}/${lena}/revenue`)).toHaveLength(0);
  });

  it('says when a person was merged into another, and when links wait for review', async () => {
    fakeApi(world({ [`${subjects}/${lena}`]: json(200, profile({ requested_id: omar, review_items: 2 })) }));
    openApp(personPath);
    expect(await screen.findByText('This person was merged with another. The page shows the person they belong to now.')).toBeInTheDocument();
    expect(screen.getByText('2 identity links of this person wait for review.')).toBeInTheDocument();
  });

  it('reads later events when asked, from the cursor the API gave', async () => {
    const server = fakeApi(
      world({
        [`${subjects}/${lena}/timeline`]: ({ url }: { url: string }) =>
          new URL(url).searchParams.get('after') === 'later'
            ? json(200, journey([entry('form_submit', { event_id: 'form-9' })]))
            : json(200, journey([entry('page_view')], 'later')),
      }),
    );
    const user = userEvent.setup();
    openApp(personPath);
    await user.click(await screen.findByRole('button', { name: 'Show later events' }));
    expect(await screen.findByText('Sent a form')).toBeInTheDocument();
    expect(server.sent(`${subjects}/${lena}/timeline`)).toHaveLength(2);
  });

  it('answers "Page not found" for a person the reader may not see, and for an address that is not an ID', async () => {
    const server = fakeApi(world({ [`${subjects}/${lena}`]: refused(403, 'access_denied') }));
    openApp(personPath);
    expect(await screen.findByRole('heading', { name: 'Page not found', level: 1 })).toBeInTheDocument();
    openApp(`${base}/attribution/people/not-an-id`);
    expect(await screen.findByRole('heading', { name: 'Page not found', level: 1 })).toBeInTheDocument();
    expect(server.sent(`${subjects}/not-an-id`)).toHaveLength(0);
  });
});
