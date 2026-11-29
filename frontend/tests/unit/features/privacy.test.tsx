import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';

import { exportsKey } from '@/api/reportDelivery';
import { afterErasure } from '@/features/privacy/PrivacyPage';

import { agency, asRole, client, fakeApi, json, refused, withClients } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

afterEach(forgetEverything);

// Privacy and data (B12; D7 of the entry review of the remaining screens), and the erasure of a
// person from their page.

const base = `/agencies/${agency.id}/clients/${client.id}`;
const privacy = `${base}/privacy`;
const erasures = `POST ${base}/identity/erasures`;
const review = `GET ${base}/identity/review`;
const lena = 'a3f2c91d-4b6e-4f10-9c2a-1d2e3f4a5b6c';
const omar = 'b7e1d04a-2c3f-4a51-8e6d-7f8091a2b3c4';
const request = 'c1d2e3f4-1111-4111-8111-111111111111';

const erasure = (given: Record<string, unknown> = {}) => ({
  id: request,
  status: 'completed',
  objected: false,
  received_at: '2026-11-28T10:00:00Z',
  completed_at: '2026-11-28T10:00:01Z',
  target_outcomes: { identity_records: 'done', collected_events: 'done', booking_links: 'not_applicable', unresolved_events: 'not_applicable' },
  ...given,
});
const nothingWaits = { ambiguous_segments: [], contested_keys: [], erasure_requests: [], ambiguous_associations: [] };

const world = (routes: Record<string, unknown> = {}) =>
  ({
    ...withClients([client]),
    [review]: json(200, nothingWaits),
    [`GET ${base}/deletion-requests`]: json(200, []),
    ...routes,
  }) as Parameters<typeof fakeApi>[0];

async function eraseBy(kind: string, value: string, objected = false) {
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Erase a person' }));
  const dialog = within(await screen.findByRole('alertdialog'));
  await user.click(dialog.getByRole('radio', { name: kind }));
  await user.type(dialog.getByRole('textbox', { name: kind }), value);
  if (objected) await user.click(dialog.getByRole('checkbox', { name: 'The person also objects to any further use of their data' }));
  await user.click(dialog.getByRole('button', { name: 'Erase person' }));
  return dialog;
}

describe('Privacy and data (B12, D-111)', () => {
  it('is in the client menu of owners and admins', async () => {
    fakeApi(world());
    openApp(privacy);
    expect(await screen.findByRole('heading', { name: 'Privacy and data', level: 1 })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Privacy and data' }).length).toBeGreaterThan(0);
  });

  it('is neither in the menu nor found for an analyst', async () => {
    fakeApi(asRole('analyst', world()));
    openApp(privacy);
    expect(await screen.findByRole('heading', { name: 'Page not found', level: 1 })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Privacy and data' })).not.toBeInTheDocument();
  });

  it('erases a person found by their email, with their objection, and says what was erased', async () => {
    const server = fakeApi(world({ [erasures]: json(201, erasure({ objected: true })) }));
    openApp(privacy);
    await eraseBy('Email address', 'lena@example.com', true);
    expect(await screen.findByText('The person\'s data was erased: identity records, events.')).toBeInTheDocument();
    expect(server.sent(erasures)[0]?.body).toEqual({ identifier: { kind: 'email', value: 'lena@example.com' }, objected: true });
    // The value is sent once, in the body of the request, and never in an address.
    expect(server.sent(erasures)[0]?.url).not.toContain('lena');
  });

  it('says that no one matches, and that a phone number needs its country code', async () => {
    const server = fakeApi(world({ [erasures]: refused(403, 'access_denied') }));
    openApp(privacy);
    const dialog = await eraseBy('Email address', 'nobody@example.com');
    expect(await dialog.findByText('No person of this client matches what you entered. Nothing was erased.')).toBeInTheDocument();
    server.routes[erasures] = refused(422, 'phone_country_required');
    const user = userEvent.setup();
    await user.click(dialog.getByRole('radio', { name: 'Phone number' }));
    await user.type(dialog.getByRole('textbox', { name: 'Phone number' }), '0100 123 4567');
    await user.click(dialog.getByRole('button', { name: 'Erase person' }));
    expect(await dialog.findByText('Add the country code at the start of the number.')).toBeInTheDocument();
    expect(server.sent(erasures).map((sent) => (sent.body as { identifier: { kind: string } }).identifier.kind)).toEqual(['email', 'phone']);
  });

  it('asks for a value before sending anything', async () => {
    const server = fakeApi(world());
    openApp(privacy);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Erase a person' }));
    const dialog = within(await screen.findByRole('alertdialog'));
    await user.click(dialog.getByRole('button', { name: 'Erase person' }));
    expect(dialog.getByRole('textbox', { name: 'Email address' })).toHaveFocus();
    expect(server.sent(erasures)).toHaveLength(0);
  });

  it('settles held events with the owner\'s decision', async () => {
    const held = { ...nothingWaits, erasure_requests: [{ id: request, status: 'on_hold', targets: { identity_records: 'done', unresolved_events: 'pending' } }] };
    const resolution = `POST ${base}/identity/erasures/${request}/resolution`;
    const server = fakeApi(world({ [review]: json(200, held), [resolution]: json(200, erasure({ target_outcomes: { identity_records: 'done', unresolved_events: 'done' } })) }));
    const user = userEvent.setup();
    openApp(privacy);
    await user.click(await screen.findByRole('button', { name: 'Erase the events too' }));
    const dialog = within(await screen.findByRole('alertdialog'));
    server.routes[review] = json(200, nothingWaits);
    await user.click(dialog.getByRole('button', { name: 'Erase the events too' }));
    expect(await screen.findByText(/The person's data was erased/)).toBeInTheDocument();
    expect(server.sent(resolution)[0]?.body).toEqual({ unresolved_events: 'erase' });
  });

  it('lets the owner choose the person when the details match more than one', async () => {
    const paused = {
      ...nothingWaits,
      contested_keys: [{ key_id: 'k1', kind: 'email', reason: 'conflicting_verified', candidates: [lena, omar] }],
      erasure_requests: [{ id: request, status: 'paused_for_clarification', targets: { identity_records: 'pending' } }],
    };
    const resolution = `POST ${base}/identity/erasures/${request}/resolution`;
    const server = fakeApi(world({ [review]: json(200, paused), [resolution]: json(200, erasure()) }));
    const user = userEvent.setup();
    openApp(privacy);
    const shared = within(await screen.findByRole('region', { name: 'Email address shared by these people' }));
    expect(shared.getByRole('link', { name: 'Person A3F2-C91D' })).toHaveAttribute('href', `${base}/attribution/people/${lena}`);
    await user.click(shared.getByRole('button', { name: 'Erase person B7E1-D04A' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Erase person B7E1-D04A?' }));
    await user.click(dialog.getByRole('button', { name: 'Erase person' }));
    await waitFor(() => expect(server.sent(resolution)[0]?.body).toEqual({ subject_id: omar }));
  });

  it('offers no person when the review cannot tell which shared identifier the request names (review of PR 24)', async () => {
    const several = {
      ...nothingWaits,
      contested_keys: [
        { key_id: 'k1', kind: 'email', reason: 'conflicting_verified', candidates: [lena, omar] },
        { key_id: 'k2', kind: 'phone', reason: 'conflicting_verified', candidates: ['c3333333-3333-4333-8333-333333333333', 'd4444444-4444-4444-8444-444444444444'] },
      ],
      erasure_requests: [{ id: request, status: 'paused_for_clarification', targets: { identity_records: 'pending' } }],
    };
    const server = fakeApi(world({ [review]: json(200, several) }));
    openApp(privacy);
    expect(await screen.findByText(/so Connect cannot tell which person this request names\./)).toBeInTheDocument();
    // The people are links to their own pages, and none can be erased from here.
    expect(screen.getByRole('link', { name: 'Person A3F2-C91D' })).toHaveAttribute('href', `${base}/attribution/people/${lena}`);
    expect(screen.queryByRole('button', { name: /^Erase person / })).not.toBeInTheDocument();
    expect(server.sent(`POST ${base}/identity/erasures/${request}/resolution`)).toHaveLength(0);
  });

  it('has the saved exports read again after an erasure, which revokes them (review of PR 24)', async () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(exportsKey(agency.id, client.id), []);
    await afterErasure(queryClient, agency.id, client.id);
    expect(queryClient.getQueryState(exportsKey(agency.id, client.id))?.isInvalidated).toBe(true);
  });

  it('lists what Connect keeps and for how long, as provisional periods', async () => {
    fakeApi(world());
    openApp(privacy);
    const kept = within(await screen.findByRole('region', { name: 'What Connect keeps, and for how long' }));
    expect(kept.getAllByRole('row')).toHaveLength(10);
    expect(kept.getByText('Website events and link visits').closest('tr')).toHaveTextContent('13 months');
    expect(kept.getByText('Saved report exports').closest('tr')).toHaveTextContent('7 days');
    expect(kept.getByText('Raw callback payloads and uploaded files').closest('tr')).toHaveTextContent('Never kept');
    expect(screen.getByText(/Provisional periods for development/)).toBeInTheDocument();
  });
});

describe('erasing a person from their page (D7, D-111)', () => {
  const profile = {
    id: lena,
    requested_id: lena,
    status: 'active',
    version: 3,
    stage: 'lead',
    flags: [],
    customer_qualification: 'not_customer',
    first_seen_at: '2026-11-20T18:04:00Z',
    last_seen_at: '2026-11-26T10:12:00Z',
    keys: [],
    device_subjects: 1,
    touchpoints: 1,
    first_touch: null,
    last_touch: null,
    journey_revision: 1,
    review_items: 0,
  };
  const person = (routes: Record<string, unknown> = {}) =>
    world({
      [`GET ${base}/identity/subjects/${lena}`]: json(200, profile),
      [`GET ${base}/identity/subjects/${lena}/timeline`]: json(200, { subject_id: lena, journey_revision: 1, entries: [], next_cursor: null }),
      [`GET ${base}/identity/subjects/${lena}/revenue`]: json(200, { generation: 1, financial_revision: 1, customer_qualification: 'not_customer', sales: [] }),
      ...routes,
    });

  it('erases the person after asking, and reads nothing of them again', async () => {
    const server = fakeApi(person({ [erasures]: json(201, erasure()) }));
    const user = userEvent.setup();
    openApp(`${base}/attribution/people/${lena}`);
    await user.click(await screen.findByRole('button', { name: 'Erase this person' }));
    const dialog = within(await screen.findByRole('alertdialog', { name: 'Erase person A3F2-C91D?' }));
    await user.click(dialog.getByRole('button', { name: 'Erase person' }));
    expect(await screen.findByText('The person\'s data was erased: identity records, events.')).toBeInTheDocument();
    expect(server.sent(erasures)[0]?.body).toEqual({ subject_id: lena, objected: false });
    const reads = server.sent(`GET ${base}/identity/subjects/${lena}`).length;
    expect(screen.queryByRole('heading', { name: 'Journey' })).not.toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(server.sent(`GET ${base}/identity/subjects/${lena}`)).toHaveLength(reads);
  });

  it('is not offered to an analyst', async () => {
    fakeApi(asRole('analyst', person()));
    openApp(`${base}/attribution/people/${lena}`);
    expect(await screen.findByRole('heading', { name: 'Person A3F2-C91D', level: 1 })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Erase this person' })).not.toBeInTheDocument();
  });
});
