import { randomBytes, randomUUID } from 'node:crypto';

import { expect, test, type Locator, type Page } from '@playwright/test';

import { stripePost, tallyPost } from './support/collect.ts';
import { accountMenu, enterWorkspace, expectStatus, newPerson, registered, send, signedIn, withAgency } from './support/people.ts';
import { stack } from './support/stack.ts';
import { attributionPass, standInAccount, withClient, withConnection, workerPass } from './support/tenants.ts';

// Spec 019-A (D-136): the acceptance chain of one agency through the product's own entry points,
// ending on its pages. A stand-in Instagram account is synchronized by the connector worker; a
// managed link names one of its posts; a consented, identified visitor follows the link; a signed
// Tally submission carries the visitor's one-time reference; a signed Stripe charge is associated
// with the person through the 007-C route; a signed partial refund follows. The charge and the
// refund are each delivered twice and the attribution worker runs twice. The Revenue, Attribution
// and Content pages then show the net once, the credit of the campaign and of the post, and the
// post's figures. Every value is synthetic; nothing calls Instagram, Tally or Stripe.

const shop = 'https://shop.acceptance.example';
const everything = { 'analytics.first_party': 'granted', attribution: 'granted', identity_link: 'granted' };
const formId = 'Fm019a';
const charge = `ch_${'1901'.padStart(24, '0')}`;
const refund = `re_${'1902'.padStart(24, '0')}`;
// 125.00 captured and 25.00 refunded: 100.00 net, once.
const captured = 12_500;
const refunded = 2_500;
// The stand-in account's posts are published from 2026-11-01 00:00 UTC back, one a day.
const contentDays = 'from=2026-10-28&to=2026-11-01';
// The column names of the content cohort and the metrics they show.
const columns: Record<string, string> = { Views: 'views', Reach: 'reach', Interactions: 'total_interactions', Likes: 'likes', Follows: 'follows' };

const utcDay = (moment: number) => new Date(moment).toISOString().slice(0, 10);
const addDays = (day: string, days: number) => utcDay(Date.parse(`${day}T00:00:00Z`) + days * 86_400_000);
const card = (page: Page, title: string) => page.locator('article').filter({ has: page.getByRole('heading', { name: title, exact: true }) });
// A locator inside filter({ has }) is resolved within each row, so it starts from the page.
const row = (table: Locator, header: string, exact = true) => table.getByRole('row').filter({ has: table.page().getByRole('rowheader', { name: header, exact }) });

interface MediaRecord {
  provider_object_id: string;
  metrics: Record<string, { state: string; value: number | null }>;
}

async function answer<T>(response: Response, status: number, what: string): Promise<T> {
  await expectStatus(response, status, what);
  return (await response.json()) as T;
}

/** What the shop's pages send to the public collect API, from the shop's origin. */
async function collected<T>(publicKey: string, path: string, body: unknown, status: number, what: string): Promise<T> {
  const response = await fetch(`${stack.apiOrigin}/collect/v1/${publicKey}/${path}`, {
    method: 'POST',
    headers: { Origin: shop, 'Content-Type': 'text/plain' },
    body: JSON.stringify(body),
  });
  if (response.status !== status) throw new Error(`${what}: the API answered ${response.status} ${await response.text()}`);
  return (response.status === 202 ? {} : await response.json()) as T;
}

/**
 * A whole second strictly after the given instant, by this machine's clock. The touches and the
 * lead are dated by the same clock, so the charge and the refund always come after them.
 */
async function secondAfter(moment: number): Promise<number> {
  for (;;) {
    const seconds = Math.floor(Date.now() / 1000);
    if (seconds * 1000 > moment) return seconds;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
}

const stripeEvent = (id: string, type: string, object: Record<string, unknown>, created: number) => ({
  id,
  object: 'event',
  type,
  api_version: '2026-11-18.endive',
  created,
  livemode: true,
  data: { object },
  request: { id: null, idempotency_key: null },
});

test('019-A: a visitor from synced content becomes a lead and a customer, and the agency reads the net once on its pages', async ({ page }, testInfo) => {
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  // The API limits sign-ins per account and minute: the preparation signs in once.
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  const client = `/agencies/${agencyId}/clients/${clientId}`;
  const made = async <T,>(route: string, body: unknown, what: string) => answer<T>(await send(route, body, session), 201, what);

  // 1. The social content: the stand-in account, read by one pass of the connector worker.
  const connectionId = await withConnection(session, agencyId, clientId, standInAccount('@olive.thyme', 'synthetic_instagram'));
  workerPass();
  const { records } = await answer<{ records: MediaRecord[] }>(
    await send(`GET ${client}/connections/${connectionId}/records?stream=media`, undefined, session),
    200,
    'The synchronized posts',
  );
  const post = records.find((item) => item.provider_object_id.endsWith('-media-1'));
  if (!post) throw new Error('The stand-in account gave no first post.');

  // 2. A managed link whose campaign and content reference name that post.
  const stamp = Date.now().toString(36);
  await made(`POST ${client}/link-destination-origins`, { origin: shop, query_names: [] }, 'The site');
  const campaign = await made<{ id: string }>(`POST ${client}/link-campaigns`, { public_code: 'launch-2026', label: 'Launch 2026' }, 'The campaign');
  const content = await made<{ id: string }>(`POST ${client}/link-content-references`, { external_code: post.provider_object_id, platform_label: 'Instagram' }, 'The content');
  const link = await made<{ id: string; slug: string; target_url: string }>(
    `POST ${client}/managed-links`,
    { slug: `launch-${stamp}`, destination: `${shop}/offer`, campaign_id: campaign.id, content_reference_id: content.id },
    'The link',
  );

  // 3. The shop's website source and server key, its Tally form and its Stripe account.
  const website = await made<{ source: { public_key: string } }>(
    `POST ${client}/ingestion-sources`,
    { kind: 'browser', name: 'Shop', allowed_origins: [shop], notice_sha256: 'd'.repeat(64) },
    'The website source',
  );
  const key = website.source.public_key;
  const issued = await made<{ key: string }>(`POST /agencies/${agencyId}/service-credentials`, { name: 'Shop server', kind: 'ingest', clients: [{ client_id: clientId }] }, 'The ingest key');
  const ingest = async (route: string, body: unknown, what: string) => {
    const response = await fetch(`${stack.apiOrigin}${client}/${route}`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${issued.key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    await expectStatus(response, 201, what);
  };
  const tallySecret = `synthetic-tally-${randomBytes(12).toString('hex')}`;
  const tally = await made<{ source: { callback_path: string } }>(`POST ${client}/integration-sources`, { kind: 'tally', name: 'Lead form', secret: tallySecret, form_id: formId }, 'The Tally source');
  const stripeSecret = `whsec_synthetic-${randomBytes(12).toString('hex')}`;
  const stripe = await made<{ callback_path: string }>(
    `POST ${client}/payment-sources/stripe`,
    { name: 'Stripe shop', webhook_secret: stripeSecret, restricted_key: `rk_live_${randomBytes(8).toString('hex')}` },
    'The Stripe source',
  );
  const deliver = async (body: unknown) => expect((await stripePost(`${stack.apiOrigin}${stripe.callback_path}`, stripeSecret, body)).status).toBe(200);

  // 4. The visitor agrees, is identified, follows the link, views the page it lands on and gets
  // the one-time reference the page puts in the form's hidden field.
  const { subject_token: token } = await collected<{ subject_token: string }>(key, 'consent', { choices: everything }, 200, 'The consent');
  const challenge = randomBytes(24).toString('base64url');
  const handoff = await collected<{ code: string }>(key, 'identity-handoff', { subject_token: token, challenge }, 201, 'The identity handoff');
  const assertion = randomUUID();
  await ingest(
    'identity-assertions',
    {
      assertion_id: assertion,
      identifiers: [{ kind: 'email', value: `buyer-${stamp}@example.test`, method: 'email_code', verified_at: new Date(Date.now() - 5_000).toISOString() }],
      handoff: handoff.code,
      challenge,
    },
    'The identity assertion',
  );
  const redirect = await send(`GET /r/${link.slug}`);
  expect(redirect.status).toBe(302);
  const landing = redirect.headers.get('location') ?? '';
  expect(landing).toBe(link.target_url);
  expect(new URL(landing).searchParams.get('ts_link')).toBe(link.id);
  const visited = Date.now();
  await collected(
    key,
    'events',
    { schema_version: 1, event_id: randomUUID(), event_type: 'page_view', occurred_at: new Date(visited).toISOString(), subject_token: token, payload: { url: landing }, link_id: link.id },
    202,
    'The page view',
  );
  const { reference } = await collected<{ reference: string }>(key, 'continuity-references', { subject_token: token, destination: 'tally' }, 201, 'The form reference');

  // 5. The signed form submission: the reference becomes the trusted lead of the visitor.
  const submitted = Date.now();
  const createdAt = new Date(submitted).toISOString();
  const submission = {
    eventId: randomUUID(),
    eventType: 'FORM_RESPONSE',
    createdAt,
    data: {
      responseId: `s${stamp}`,
      submissionId: `s${stamp}`,
      respondentId: `r${stamp}`,
      formId,
      formName: 'Synthetic lead form',
      createdAt,
      fields: [{ key: 'question_ref', label: 'ts_ref', type: 'HIDDEN_FIELDS', value: reference }],
    },
  };
  expect((await tallyPost(`${stack.apiOrigin}${tally.source.callback_path}`, tallySecret, submission)).status).toBe(200);

  // 6. The signed charge, after the lead; the shop's server associates it with the person.
  const chargedAt = await secondAfter(submitted);
  const chargeBody = stripeEvent(
    'evt_019aCharge',
    'charge.succeeded',
    { id: charge, object: 'charge', amount: captured, amount_captured: captured, amount_refunded: 0, captured: true, paid: true, status: 'succeeded', currency: 'usd', created: chargedAt, livemode: true },
    chargedAt,
  );
  await deliver(chargeBody);
  await ingest(
    'revenue/identity-associations',
    { request_id: randomUUID(), source_account_id: 'stripe', sale_operation_id: charge, assertion_id: assertion, expected_revision: null },
    'The association of the sale',
  );

  // 7. The signed partial refund; then the charge and the refund once more. The worker runs twice.
  const refundedAt = await secondAfter(chargedAt * 1000);
  const refundBody = stripeEvent(
    'evt_019aRefund',
    'refund.created',
    { id: refund, object: 'refund', amount: refunded, charge, currency: 'usd', status: 'succeeded', created: refundedAt },
    refundedAt,
  );
  await deliver(refundBody);
  attributionPass();
  await deliver(chargeBody);
  await deliver(refundBody);
  attributionPass();

  // The visit and the sale fall within these two UTC days, even if midnight passed between them.
  const days = `from=${addDays(utcDay(visited), -1)}&to=${utcDay(refundedAt * 1000)}`;
  await enterWorkspace(page, owner);

  await test.step('revenue shows the payment, the refund and the net once', async () => {
    await page.goto(`${client}/revenue?${days}`);
    await expect(page.getByRole('heading', { name: 'Revenue', level: 1 })).toBeVisible();
    const verified = card(page, 'Verified payments');
    await expect(verified.getByRole('columnheader', { name: 'USD' })).toBeVisible();
    await expect(row(verified, 'Captured').getByRole('cell')).toHaveText('$125.00');
    await expect(row(verified, 'Refunded').getByRole('cell')).toHaveText('$25.00');
    await expect(row(verified, 'Net').getByRole('cell')).toHaveText('$100.00');
    await expect(card(page, 'Declared').getByText('125.00')).toHaveCount(0);
    const waiting = card(page, 'Waiting to be matched');
    for (const label of ['Pending', 'Held', 'To reconcile']) {
      await expect(waiting.locator('.a-figures__item').filter({ has: page.getByText(label, { exact: true }) }).locator('dd')).toHaveText('0');
    }
  });

  await test.step('credit gives the campaign the lead, the sale and the net', async () => {
    await page.goto(`${client}/attribution?${days}`);
    await expect(page.getByRole('heading', { name: 'Attribution', level: 1 })).toBeVisible();
    const credit = page.getByRole('region', { name: 'Credit by campaign' });
    const launch = credit.getByRole('row').filter({ hasText: 'launch-2026' });
    await expect(launch).toContainText('A Connect campaign');
    await expect(launch.locator('td').nth(0)).toHaveText('1');
    await expect(launch.locator('td').nth(1)).toHaveText('1');
    await expect(launch.locator('td').nth(2)).toHaveText('$100.00');
    await expect(card(page, 'The models side by side').getByRole('rowheader')).toHaveCount(3);
  });

  await test.step('credit by content names the synchronized post', async () => {
    await page.goto(`${client}/attribution?${days}&group=content`);
    const credit = page.getByRole('region', { name: 'Credit by content' });
    const item = credit.getByRole('row').filter({ hasText: post.provider_object_id });
    await expect(item).toContainText('Content in Connect');
    await expect(item.locator('td').nth(0)).toHaveText('1');
    await expect(item.locator('td').nth(2)).toHaveText('$100.00');
  });

  await test.step('the funnel counts the visit through the link, the lead and the sale', async () => {
    await page.goto(`${client}/attribution?${days}&tab=funnel`);
    const steps = page.getByRole('region', { name: 'Steps by campaign' }).getByRole('row').filter({ hasText: 'launch-2026' });
    await expect(steps.locator('td').nth(0)).toHaveText('1');
    await expect(steps.locator('td').nth(1)).toHaveText('1');
    await expect(steps.locator('td').nth(2)).toHaveText('$100.00');
  });

  await test.step('content shows the post with the figures the connector stored', async () => {
    await page.goto(`${client}/content?${contentDays}`);
    await expect(page.getByRole('heading', { name: 'Content', level: 1 })).toBeVisible();
    const cohort = card(page, 'Published in this range');
    // The row header holds the post's ID and its kind.
    const item = row(cohort, post.provider_object_id, false);
    await expect(item).toHaveCount(1);
    const headers = await cohort.getByRole('columnheader').allTextContents();
    let compared = 0;
    for (const [index, header] of headers.entries()) {
      const metric = columns[header.trim()];
      const stored = metric ? post.metrics[metric] : undefined;
      if (!stored || stored.state !== 'observed' || stored.value === null) continue;
      // The first column is the post itself (a row header); the cells start at the second.
      await expect(item.locator('td').nth(index - 1)).toHaveText(String(stored.value));
      compared += 1;
    }
    expect(compared).toBeGreaterThanOrEqual(3);
  });

  await test.step('in Arabic, the same net with Western digits', async () => {
    await accountMenu(page, owner).click();
    await page.getByRole('menu').getByRole('menuitemradio', { name: 'العربية' }).click();
    await expect(page.locator('html')).toHaveAttribute('lang', 'ar');
    await page.goto(`${client}/revenue?${days}`);
    const verified = card(page, 'مدفوعات مؤكدة');
    await expect(row(verified, 'الصافي')).toContainText('100.00');
  });
});
