import { randomBytes, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';

import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { tallyPost, tallySubmission } from './support/collect.ts';
import { linkIn } from './support/mail.ts';
import { enterWorkspace, expectStatus, newPerson, registered, send, signedIn, signedInBrowser, withAgency } from './support/people.ts';
import { stack } from './support/stack.ts';
import { acceptInvitation, attributionPass, inviteAs, standInAccount, withClient, withConnection, workerPass } from './support/tenants.ts';

// Content to sale (021-A7) on the real API of the disposable stack. A stand-in Instagram account
// is synchronized by the connector worker; a managed link names one of its posts; a consented,
// identified visitor follows the link and becomes a lead, which one attribution pass credits. A
// second website source receives nothing and a Tally submission arrives without the visitor's
// reference. The owner reads the post's figures beside the visit and the lead, the steps that are
// not credited to content and the four checks, downloads the CSV, and keeps the report as an
// export whose file holds none of the checks for Owners and Admins only (W2); an analyst without
// financial access, in Arabic, sees the same content but neither the source checks nor a sale value.
// Every value is synthetic; nothing calls Instagram or Tally.

const shop = 'https://shop.content.example';
const everything = { 'analytics.first_party': 'granted', attribution: 'granted', identity_link: 'granted' };
const formId = 'Fm021a7';
// The figures a post shows first, in this order, and their names in English (ContentSaleTab).
const preferred: Record<string, string> = { views: 'Views', reach: 'Reach', likes: 'Likes', comments: 'Comments', shares: 'Shares', saved: 'Saves', total_interactions: 'Interactions' };

const utcDay = (moment: number) => new Date(moment).toISOString().slice(0, 10);
const card = (page: Page, title: string) => page.locator('article').filter({ has: page.getByRole('heading', { name: title, exact: true }) });
// axe-core on the populated tab (D12: WCAG 2.2 AA). The accessibility journey's client has no
// post, no warning and no check for Owners and Admins only; this one has all three.
const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];

async function axe(page: Page, screen: string): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => `${screen}: ${violation.impact ?? 'unknown'} ${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`);
}

// One check of the Tracking checks card; a locator inside filter({ has }) starts from the page.
const check = (page: Page, title: string, name: string) => card(page, title).locator('.a-checks > li').filter({ has: page.getByText(name, { exact: true }) });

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

test('021-A7: an owner follows a post to the lead it brought, and an analyst sees what an analyst may', async ({ page, browser }, testInfo) => {
  const owner = await registered(newPerson(testInfo));
  const analyst = await registered(newPerson(testInfo, 'Youssef Salah'));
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
  const shown = Object.keys(preferred)
    .filter((metric) => post.metrics[metric]?.state === 'observed' && typeof post.metrics[metric]?.value === 'number')
    .slice(0, 3);
  expect(shown.length).toBeGreaterThan(0);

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

  // 3. The shop's website source and server key, a second website source that receives nothing,
  // and a Tally form.
  const website = await made<{ source: { public_key: string } }>(
    `POST ${client}/ingestion-sources`,
    { kind: 'browser', name: 'Shop', allowed_origins: [shop], notice_sha256: 'd'.repeat(64) },
    'The website source',
  );
  await made(
    `POST ${client}/ingestion-sources`,
    { kind: 'browser', name: 'Landing pages', allowed_origins: ['https://landing.content.example'], notice_sha256: 'e'.repeat(64) },
    'The quiet website source',
  );
  const issued = await made<{ key: string }>(`POST /agencies/${agencyId}/service-credentials`, { name: 'Shop server', kind: 'ingest', clients: [{ client_id: clientId }] }, 'The ingest key');
  const tallySecret = `synthetic-tally-${randomBytes(12).toString('hex')}`;
  const tally = await made<{ source: { callback_path: string } }>(`POST ${client}/integration-sources`, { kind: 'tally', name: 'Lead form', secret: tallySecret, form_id: formId }, 'The Tally source');
  const ingest = async (route: string, body: unknown, what: string) => {
    const response = await fetch(`${stack.apiOrigin}${client}/${route}`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${issued.key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (response.status !== 200 && response.status !== 201) throw new Error(`${what}: the API answered ${response.status} ${await response.text()}`);
  };

  // 4. The visitor agrees, is identified, follows the link, views the page and becomes a lead.
  const key = website.source.public_key;
  const { subject_token: token } = await collected<{ subject_token: string }>(key, 'consent', { choices: everything }, 200, 'The consent');
  const challenge = randomBytes(24).toString('base64url');
  const handoff = await collected<{ code: string }>(key, 'identity-handoff', { subject_token: token, challenge }, 201, 'The identity handoff');
  await ingest(
    'identity-assertions',
    {
      assertion_id: randomUUID(),
      identifiers: [{ kind: 'email', value: `buyer-${stamp}@example.test`, method: 'email_code', verified_at: new Date(Date.now() - 5_000).toISOString() }],
      handoff: handoff.code,
      challenge,
    },
    'The identity assertion',
  );
  const redirect = await send(`GET /r/${link.slug}`);
  expect(redirect.status).toBe(302);
  const event = (type: string, payload: Record<string, unknown>, extra: Record<string, unknown> = {}) => ({
    schema_version: 1,
    event_id: randomUUID(),
    event_type: type,
    occurred_at: new Date().toISOString(),
    subject_token: token,
    payload,
    ...extra,
  });
  await collected(key, 'events', event('page_view', { url: link.target_url }, { link_id: link.id }), 202, 'The page view');
  await ingest('events', event('lead_signal', { action: 'consultation_request' }), 'The lead signal');

  // 5. A Tally submission without the visitor's one-time reference: recorded, linked to no one.
  expect((await tallyPost(`${stack.apiOrigin}${tally.source.callback_path}`, tallySecret, tallySubmission(`s${stamp}`, formId))).status).toBe(200);

  // 6. One attribution pass credits the lead to the campaign and the post; an analyst of the client
  // joins without financial access.
  attributionPass();
  await inviteAs(session, agencyId, analyst.email, 'analyst', [{ client_id: clientId }]);
  await acceptInvitation(analyst, linkIn(analyst.email, 'Agency invitation').split('#token=')[1] ?? '');

  // The visit and the lead are today's: the range ends today.
  const today = utcDay(Date.now());
  const from = utcDay(Date.now() - 6 * 86_400_000);
  const address = `${client}/attribution?tab=content&from=${from}&to=${today}`;
  await enterWorkspace(page, owner);

  await test.step('the owner reads the post beside the visit and the lead it brought', async () => {
    await page.goto(address);
    await expect(page.getByRole('tab', { name: 'Content to sale' })).toHaveAttribute('aria-selected', 'true');
    const item = page.getByRole('region', { name: 'Content and its sales' }).getByRole('row').filter({ hasText: post.provider_object_id });
    await expect(item).toContainText('Content in Connect');
    await expect(item).toContainText('Sample Instagram');
    await expect(item).toContainText('Published');
    for (const metric of shown) {
      await expect(item).toContainText(`${preferred[metric]} ${new Intl.NumberFormat('en').format(post.metrics[metric]?.value ?? 0)}`);
    }
    // Page views through the link, credited leads, then credited revenue: no sale, so none.
    await expect(item.locator('td').nth(1)).toHaveText('1');
    await expect(item.locator('td').nth(2)).toHaveText('1');
    await expect(item.locator('td').nth(3)).toHaveText('None');
    await expect(card(page, 'Where the verified net went')).toContainText('No verified sale in this range.');
    await expect(card(page, 'Steps not credited to content')).toContainText('No booking source');
    await expect(card(page, 'Steps not credited to content')).toContainText('Connect does not record which leads are qualified.');
  });

  await test.step('the owner sees the checks: a quiet source, a submission that did not link, links not measured', async () => {
    const title = 'Tracking checks';
    const quiet = check(page, title, 'Tracking sources that received no event');
    await expect(quiet.locator('.c-badge')).toHaveText('1');
    await expect(quiet).toContainText('Website tracker');
    const forms = check(page, title, 'Form submissions that did not link to a visitor');
    await expect(forms).toContainText('1 without a tracking reference');
    await expect(check(page, title, 'Accounts whose posts are not up to date').locator('.c-badge').first()).toBeVisible();
    await expect(check(page, title, 'Links without visits')).toContainText('Connect does not store link clicks');
    await expect(card(page, title).getByText('Owners and Admins only')).toHaveCount(0);
  });

  await test.step('the tab with a post, its figures and the warnings has no accessibility finding, light and dark', async () => {
    const found: string[] = [];
    for (const theme of ['light', 'dark'] as const) {
      await page.evaluate((chosen) => window.localStorage.setItem('connect.theme', chosen), theme);
      await page.goto(address);
      await expect(page.locator('main .a-items').first()).toBeVisible();
      await expect(check(page, 'Tracking checks', 'Tracking sources that received no event').locator('.c-badge')).toHaveText('1');
      found.push(...(await axe(page, `owner, English, ${theme}`)));
    }
    await page.evaluate(() => window.localStorage.setItem('connect.theme', 'light'));
    expect(found).toEqual([]);
  });

  await test.step('content to sale is downloaded as a CSV, never compared', async () => {
    await expect(page.getByRole('checkbox', { name: 'Compare with the previous period' })).toHaveCount(0);
    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Download CSV' }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe(`content_funnel-${from}-${today}.csv`);
    const text = readFileSync(await file.path(), 'utf8');
    expect(text).toContain(post.provider_object_id);
    expect(text).toContain('content_item');
    // The owner's own file names the quiet source and the submission that did not link.
    expect(text).toContain('source_without_events');
    expect(text).toContain('form_delivery');
  });

  await test.step('the owner keeps it as an export, whose file holds no check for Owners and Admins only (W2)', async () => {
    await page.getByRole('button', { name: 'Save as export' }).click();
    const dialog = page.getByRole('dialog', { name: 'Save this report as an export?' });
    await expect(dialog.getByText('Content to sale', { exact: true })).toBeVisible();
    await expect(dialog.getByText('Compared with')).toHaveCount(0);
    await dialog.getByRole('button', { name: 'Save export' }).click();
    await page.getByRole('link', { name: 'Open the export' }).click();
    await expect(page.getByRole('heading', { level: 1, name: /^Content to sale/ })).toBeVisible();
    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Download CSV' }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe('report-content_funnel.csv');
    const text = readFileSync(await file.path(), 'utf8');
    expect(text).toContain(post.provider_object_id);
    expect(text).toContain('content_item');
    expect(text).not.toContain('source_without_events');
    expect(text).not.toContain('form_delivery');
    expect(text).toContain('permission_unavailable');
    // The export opens the tab again on its days, without a comparison.
    await page.getByRole('link', { name: 'Open Content to sale for these days' }).click();
    await expect(page.getByRole('tab', { name: 'Content to sale' })).toHaveAttribute('aria-selected', 'true');
    const opened = new URL(page.url()).searchParams;
    expect([opened.get('from'), opened.get('to'), opened.get('compare')]).toEqual([from, today, null]);
  });

  await test.step('an analyst without financial access, in Arabic, sees the content but not the source checks or a sale value', async () => {
    const theirs = await browser.newContext({ baseURL: stack.webOrigin, locale: 'ar-EG' });
    await signedInBrowser(theirs, analyst);
    const other = await theirs.newPage();
    await other.goto(address);
    await expect(other.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(other.getByRole('tab', { name: 'من المحتوى للبيع' })).toHaveAttribute('aria-selected', 'true');
    const item = other.getByRole('region', { name: 'المحتوى ومبيعاته' }).getByRole('row').filter({ hasText: post.provider_object_id });
    await expect(item.locator('td').nth(2)).toHaveText('1');
    await expect(item.locator('td').nth(3)).toHaveText('يحتاج صلاحية مالية');
    const title = 'فحوصات التتبع';
    for (const name of ['مصادر تتبع لم تستقبل أي حدث', 'إرسالات نماذج لم ترتبط بزائر']) {
      await expect(check(other, title, name)).toContainText('للمالكين والمديرين فقط');
    }
    await expect(card(other, title).getByText('للمالكين والمديرين فقط')).toHaveCount(2);
    await expect(card(other, 'أين ذهب الصافي المؤكد')).toContainText('قيم المبيعات تحتاج صلاحية مالية على هذا العميل.');
    // Nothing spills past the edge of the page in the right-to-left layout.
    const overflow = await other.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    // The checks for Owners and Admins only and the sale values that need financial access.
    expect(await axe(other, 'analyst, Arabic, light')).toEqual([]);
    await theirs.close();
  });
});
