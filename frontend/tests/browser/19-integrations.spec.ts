import { randomBytes } from 'node:crypto';

import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page, type Route } from '@playwright/test';

import {
  bookingCreated,
  calendlyInvitee,
  calendlyPost,
  clickfunnelsPost,
  clickfunnelsSubmission,
  dealStage,
  stripeCharge,
  stripePost,
  whopPayment,
  whopPost,
  kashierPost,
  kashierTransaction,
  highLevelOpportunity,
  highLevelPost,
  signedPost,
  tallyPost,
  tallySubmission,
  typeformPost,
  typeformResponse,
} from './support/collect.ts';
import { newPerson, registered, signedInBrowser, withAgency } from './support/people.ts';
import { stack } from './support/stack.ts';
import {
  answerAtProvider,
  defineStandInTypeformForm,
  putStandInOpportunity,
  standInCalendlySubscriptions,
  standInDataset,
  standInTypeformWebhooks,
  withClient,
} from './support/tenants.ts';

// The integrations are switched on in the disposable stack. Nothing calls Paymob, Cal.com or Meta:
// the journey signs its own synthetic callbacks with the secrets this run issues, and the Meta
// dataset belongs to the stand-in provider, which contacts nobody.

const rowWith = (page: Page, text: string) => page.getByRole('row').filter({ hasText: text });

/** The digits followed by their Luhn check digit: a number that the card-number rule matches. */
function withCheckDigit(digits: string): string {
  let total = 0;
  [...digits].reverse().forEach((char, index) => {
    let digit = Number(char);
    if (index % 2 === 0) {
      digit *= 2;
      if (digit > 9) digit -= 9;
    }
    total += digit;
  });
  return `${digits}${(10 - (total % 10)) % 10}`;
}
const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];

/** The accessibility findings of the page as it is drawn. */
async function axe(page: Page, screen: string): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => `${screen}: ${violation.impact ?? 'unknown'} ${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`);
}

/** Answers a cross-origin route of the API in the browser, its preflight included. */
async function answer(route: Route, status: number, body: unknown): Promise<void> {
  const headers = {
    'access-control-allow-origin': stack.webOrigin,
    'access-control-allow-credentials': 'true',
    'access-control-allow-headers': 'content-type, x-csrf-token',
    'access-control-allow-methods': 'POST, OPTIONS',
  };
  if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
  return route.fulfill({ status, headers, contentType: 'application/json', body: JSON.stringify(body) });
}
const figure = (page: Page, region: string, label: string) =>
  page.getByRole('region', { name: region }).locator('.a-figures__item').filter({ has: page.getByText(label, { exact: true }) }).locator('dd');

test('an owner sets up payments, bookings, a CRM, WhatsApp and a Meta dataset', async ({ page, context }, testInfo) => {
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const clientId = await withClient(owner, agencyId, 'Olive & Thyme');
  await signedInBrowser(context, owner);
  const integrations = `/agencies/${agencyId}/clients/${clientId}/integrations`;
  await page.goto(integrations);
  await expect(page.getByRole('heading', { name: 'No Paymob source yet' })).toBeVisible();

  await test.step('a Paymob source with its live integrations and a write-only secret', async () => {
    const hmac = randomBytes(24).toString('hex');
    await page.getByRole('button', { name: 'Add Paymob source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add Paymob source' });
    await dialog.getByLabel('Name').fill('Online shop');
    await dialog.getByLabel('HMAC secret').fill(hmac);
    await dialog.getByLabel('Live integration IDs').fill('4567890, 4567891');
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const card = page.getByRole('article', { name: 'Online shop' });
    await expect(card.getByText('Egypt · 2 live integrations')).toBeVisible();
    await expect(card.getByRole('textbox', { name: 'Callback address' })).toHaveValue(new RegExp(`^${stack.apiOrigin}/payments/paymob/callback/ppk_`));
    expect(await page.content()).not.toContain(hmac);
  });

  await test.step('a Paymob read key is kept nowhere, and lookups stay off in this stack (021-A6.4)', async () => {
    const readKey = `synthetic-read-${randomBytes(16).toString('hex')}`;
    const card = page.getByRole('article', { name: 'Online shop' });
    await expect(card.getByText('Not saved; lookups are off for this source.')).toBeVisible();
    await card.getByRole('button', { name: 'Actions for Online shop' }).click();
    await page.getByRole('menuitem', { name: 'Save read key' }).click();
    const dialog = page.getByRole('dialog', { name: 'Read key for Online shop' });
    await dialog.getByLabel('Read key').fill(readKey);
    await dialog.getByRole('button', { name: 'Save secret' }).click();
    await expect(card.getByText("Saved; lookups can read this merchant's transactions.")).toBeVisible();
    await card.getByRole('button', { name: 'Actions for Online shop' }).click();
    await page.getByRole('menuitem', { name: 'Look up a payment' }).click();
    const lookup = page.getByRole('dialog', { name: 'Look up a payment of Online shop' });
    await lookup.getByRole('textbox', { name: 'Transaction ID' }).fill('700000001');
    await lookup.getByRole('button', { name: 'Look up', exact: true }).click();
    // The stack keeps lookups switched off: the API refuses before any call to Paymob.
    await expect(lookup.getByText('Paymob lookups are not available on this workspace.')).toBeVisible();
    await lookup.getByRole('button', { name: 'Cancel' }).click();
    expect(await page.content()).not.toContain(readKey);
  });

  await test.step('a Stripe source keeps both keys sealed and accepts only signed events (021-A6.1)', async () => {
    const signing = `whsec_synthetic-${randomBytes(12).toString('hex')}`;
    const restricted = `rk_test_${randomBytes(8).toString('hex')}`;
    await page.getByRole('region', { name: 'Stripe payments' }).getByRole('button', { name: 'Add Stripe source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add Stripe source' });
    await dialog.getByLabel('Name').fill('Online store');
    await dialog.getByLabel('Endpoint signing secret').fill(signing);
    await dialog.getByLabel('Restricted key').fill(restricted);
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const setup = page.getByRole('dialog', { name: 'Set up Online store in Stripe' });
    await expect(setup.getByText('2026-11-18.endive', { exact: true })).toBeVisible();
    const address = await setup.getByRole('textbox', { name: 'Callback address' }).inputValue();
    expect(address).toMatch(new RegExp(`^${stack.apiOrigin}/payments/stripe/callback/ppk_`));
    await setup.getByRole('button', { name: 'Done' }).click();
    await expect(page.getByRole('article', { name: 'Online store' }).getByText('Signed events and a read-only key')).toBeVisible();
    expect((await stripePost(address, signing, stripeCharge(Date.now()))).status).toBe(200);
    expect((await stripePost(address, `${signing}x`, stripeCharge(Date.now() + 1))).status).toBe(401);
    const content = await page.content();
    expect(content).not.toContain(signing);
    expect(content).not.toContain(restricted);
  });

  await test.step('a Whop source is bound to its business and accepts only signed events (021-A6.2)', async () => {
    const secret = `ws_synthetic-${randomBytes(12).toString('hex')}`;
    const key = `whop-synthetic-${randomBytes(12).toString('hex')}`;
    const business = 'biz_JOURNEY19';
    await page.getByRole('region', { name: 'Whop payments' }).getByRole('button', { name: 'Add Whop source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add Whop source' });
    await dialog.getByLabel('Name').fill('Course sales');
    await dialog.getByLabel('Business ID').fill(business);
    await expect(dialog.getByRole('radio', { name: /^Sandbox/ })).toBeChecked();
    await dialog.getByLabel('API key').fill(key);
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const setup = page.getByRole('dialog', { name: 'Set up Course sales in Whop' });
    // The webhook is created through the sandbox's API, pinned to the version Connect reads (D-135).
    await expect(setup.getByText('https://sandbox-api.whop.com/api/v1/webhooks', { exact: true })).toBeVisible();
    await expect(setup.getByText('2026-12-04-1', { exact: true })).toHaveCount(2);
    const address = await setup.getByRole('textbox', { name: 'Callback address' }).inputValue();
    expect(address).toMatch(new RegExp(`^${stack.apiOrigin}/payments/whop/callback/ppk_`));
    await setup.getByRole('button', { name: 'Done' }).click();
    const source = page.getByRole('article', { name: 'Course sales' });
    await expect(source.getByText(business)).toBeVisible();
    await expect(source.getByText('Sandbox: tests only', { exact: true })).toBeVisible();
    // Added without its secret, the source is off, and it cannot turn on before the secret is saved.
    await expect(source.getByText('Off', { exact: true })).toBeVisible();
    const actions = source.getByRole('button', { name: 'Actions for Course sales' });
    await actions.click();
    await page.getByRole('menuitem', { name: 'Turn on' }).click();
    await expect(source.getByText('Save the webhook secret first: choose Replace keys, paste the secret that starts with ws_, then choose Turn on.')).toBeVisible();
    await expect(source.getByText('Off', { exact: true })).toBeVisible();
    expect((await whopPost(address, secret, whopPayment(Date.now() - 1, business))).status).toBe(401);
    await actions.click();
    await page.getByRole('menuitem', { name: 'Replace keys' }).click();
    const keys = page.getByRole('dialog', { name: 'Replace the keys of Course sales' });
    await keys.getByLabel('Webhook secret').fill(secret);
    await keys.getByRole('button', { name: 'Replace', exact: true }).click();
    await expect(keys).toBeHidden();
    await actions.click();
    await page.getByRole('menuitem', { name: 'Turn on' }).click();
    await expect(source.getByText('Receiving', { exact: true })).toBeVisible();
    await expect(source.getByText(/Save the webhook secret first/)).toHaveCount(0);
    const sale = whopPayment(Date.now(), business);
    expect((await whopPost(address, secret, sale)).status).toBe(200);
    // Whop's retry of the same delivery is answered, and stores nothing new.
    expect((await whopPost(address, secret, sale)).status).toBe(200);
    expect((await whopPost(address, `${secret}x`, whopPayment(Date.now() + 1, business))).status).toBe(401);
    const content = await page.content();
    expect(content).not.toContain(secret);
    expect(content).not.toContain(key);
  });

  await test.step('a Kashier source is verified with its key and counts no amount yet (021-A6.3)', async () => {
    const key = `kashier-synthetic-${randomBytes(12).toString('hex')}`;
    const merchant = 'MID-19019-019';
    await page.getByRole('region', { name: 'Kashier payments' }).getByRole('button', { name: 'Add Kashier source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add Kashier source' });
    await expect(dialog.getByText('Amounts are not counted yet', { exact: true })).toBeVisible();
    await dialog.getByLabel('Name').fill('Kashier shop');
    await dialog.getByLabel('Merchant ID').fill(merchant);
    await expect(dialog.getByRole('radio', { name: /^Test mode/ })).toBeChecked();
    await dialog.getByRole('radio', { name: /^Live/ }).check();
    await dialog.getByLabel('Payment API Key').fill(key);
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const setup = page.getByRole('dialog', { name: 'Set up Kashier shop in Kashier' });
    await expect(setup.getByText('pay, refund', { exact: true })).toBeVisible();
    const address = await setup.getByRole('textbox', { name: 'Callback address' }).inputValue();
    expect(address).toMatch(new RegExp(`^${stack.apiOrigin}/payments/kashier/callback/ppk_`));
    await setup.getByRole('button', { name: 'Done' }).click();
    const source = page.getByRole('article', { name: 'Kashier shop' });
    await expect(source.getByText(merchant, { exact: true })).toBeVisible();
    await expect(source.getByText('Live', { exact: true })).toBeVisible();
    await expect(source.getByText('Receiving', { exact: true })).toBeVisible();
    // Kashier asks for an empty 200. The gate holds the sale, and a repeat is answered the same way.
    const sale = kashierTransaction(1);
    const received = await kashierPost(address, key, sale);
    expect(received.status).toBe(200);
    expect(await received.text()).toBe('');
    expect((await kashierPost(address, key, sale)).status).toBe(200);
    expect((await kashierPost(address, `${key}x`, kashierTransaction(2))).status).toBe(401);
    const content = await page.content();
    expect(content).not.toContain(key);
  });

  await test.step('each payment source shows what its deliveries of the last 30 days became (W1, D-138 4.4)', async () => {
    await page.reload();
    const received = (name: string) => page.getByRole('article', { name }).getByRole('group', { name: 'Deliveries in the last 30 days' });
    const line = (name: string, label: string) => received(name).locator('.a-contents').filter({ has: page.getByText(label, { exact: true }) }).locator('dd');
    // The signed Stripe charge was counted; the forged one was refused before anything was stored.
    await expect(line('Online store', 'Counted')).toHaveText('1');
    // Every event of a sandbox Whop source is a test, its retry included.
    await expect(line('Course sales', 'Test mode, never counted')).toHaveText('2');
    // Kashier's sale and its repeat are held by the amount gate.
    await expect(line('Kashier shop', "Held until a test confirms the unit of Kashier's amounts")).toHaveText('2');
    await expect(line('Kashier shop', 'Counted')).toHaveText('0');
    // The Paymob source received nothing, so it draws nothing.
    await expect(page.getByRole('article', { name: 'Online shop' }).getByRole('textbox', { name: 'Callback address' })).toBeVisible();
    await expect(received('Online shop')).toHaveCount(0);
  });

  await test.step('a read-back says what it did not count and why, in both themes (O-4, D-136)', async () => {
    // A live key, so a read maps what it finds. The read is answered in the browser, since it would
    // call Stripe and nothing in this journey contacts a provider; the answer has the contract's shape.
    await page.getByRole('region', { name: 'Stripe payments' }).getByRole('button', { name: 'Add Stripe source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add Stripe source' });
    await dialog.getByLabel('Name').fill('Live store');
    await dialog.getByLabel('Endpoint signing secret').fill(`whsec_synthetic-${randomBytes(12).toString('hex')}`);
    await dialog.getByLabel('Restricted key').fill(`rk_live_${randomBytes(8).toString('hex')}`);
    await dialog.getByRole('button', { name: 'Add source' }).click();
    await page.getByRole('dialog', { name: 'Set up Live store in Stripe' }).getByRole('button', { name: 'Done' }).click();
    await page.route(`${stack.apiOrigin}/agencies/${agencyId}/clients/${clientId}/payment-sources/*/reconcile`, (route) =>
      answer(route, 200, {
        charges: 4,
        refunds: 1,
        disputes: 1,
        payments: null,
        outcomes: { stored: 2, duplicate: 0, not_posted: 2, unmapped: 2, test_mode: 0 },
        reasons: [
          { outcome: 'not_posted', reason: 'authorization', count: 1 },
          { outcome: 'not_posted', reason: 'dispute_held', count: 1 },
          { outcome: 'unmapped', reason: 'invalid_parent', count: 1 },
          { outcome: 'unmapped', reason: 'unsupported_currency', count: 1 },
        ],
        truncated: false,
        deferred: false,
      }),
    );
    const found: string[] = [];
    for (const theme of ['light', 'dark'] as const) {
      await page.evaluate((chosen) => window.localStorage.setItem('connect.theme', chosen), theme);
      await page.goto(integrations);
      const source = page.getByRole('article', { name: 'Live store' });
      await source.getByRole('button', { name: 'Actions for Live store' }).click();
      await page.getByRole('menuitem', { name: 'Read the last 30 days' }).click();
      await expect(source.getByText('4 charges, 1 refund and 1 dispute read: 2 new, 0 already recorded, 0 in test mode.')).toBeVisible();
      // Payments it could not map make the summary a warning.
      await expect(source.locator('.c-banner--warning')).toContainText('Read from Stripe');
      await expect(source.getByText('Not counted', { exact: true })).toBeVisible();
      await expect(source.locator('.c-dl dt')).toHaveText([
        'Authorized, not captured',
        'Disputes still open',
        'Refunds or disputes that name no payment',
        'Currency not supported',
      ]);
      await expect(source.locator('.c-dl dd')).toHaveText(['1', '1', '1', '1']);
      found.push(...(await axe(page, `owner, English, ${theme}`)));
    }
    await page.evaluate(() => window.localStorage.setItem('connect.theme', 'light'));
    await page.unroute(`${stack.apiOrigin}/agencies/${agencyId}/clients/${clientId}/payment-sources/*/reconcile`);
    expect(found).toEqual([]);
  });

  let secret = '';
  let callback = '';
  await test.step('a signed webhook source shows its secret once, and a booking it delivers is counted', async () => {
    await page.getByRole('tab', { name: 'Bookings and CRM' }).click();
    await page.getByRole('button', { name: 'Add source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add source' });
    await dialog.getByRole('radio', { name: /Signed webhook/ }).check();
    await dialog.getByLabel('Name').fill('Booking tool');
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const shown = page.getByRole('dialog', { name: 'Signing secret of Booking tool' });
    secret = await shown.getByRole('textbox', { name: 'Signing secret' }).inputValue();
    callback = await shown.getByRole('textbox', { name: 'Callback address' }).inputValue();
    expect(callback).toMatch(new RegExp(`^${stack.apiOrigin}/integrations/webhook/isk_`));
    await shown.getByRole('button', { name: 'I have copied it' }).click();
    await expect(shown).toBeHidden();

    const delivered = await signedPost(callback, secret, bookingCreated(`booking-${Date.now()}`));
    expect(delivered.status).toBe(200);
    expect((await signedPost(callback, `${secret}x`, bookingCreated('booking-forged'))).status).toBe(401);
    await page.reload();
    await expect(figure(page, 'Bookings', 'Scheduled')).toHaveText('1');
    await expect(figure(page, 'Bookings', 'Linked to a visitor')).toHaveText('0');
  });

  await test.step('a Calendly user is connected and Connect creates its bookings subscription (021-A4.1)', async () => {
    const account = `cal-${Date.now()}`;
    await answerAtProvider(page, { provider: 'synthetic_calendly', account, label: 'Olive calls' });
    await page.getByRole('region', { name: 'Calendly bookings' }).getByRole('button', { name: 'Connect Calendly' }).click();
    const connect = page.getByRole('dialog', { name: 'Connect an account' });
    // The dialog lists the providers first; continuing before the list arrives sends nothing.
    await expect(connect.getByRole('radio', { name: /^Sample Calendly/ })).toBeChecked();
    await connect.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(page).toHaveURL(/\/integrations\?tab=bookings/);
    await page.getByRole('region', { name: 'Calendly bookings' }).getByRole('button', { name: 'Receive Calendly bookings' }).click();
    const dialog = page.getByRole('dialog', { name: 'Receive Calendly bookings' });
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const setup = page.getByRole('dialog', { name: 'Calendly Olive calls in Calendly' });
    await expect(setup.getByText('continuity: { calendly: true }', { exact: true })).toBeVisible();
    await setup.getByRole('button', { name: 'Done' }).click();
    await expect(rowWith(page, 'Calendly Olive calls').getByText('Olive calls', { exact: true })).toBeVisible();
    const subscription = standInCalendlySubscriptions().find((item) => item[1] === account);
    expect(subscription).toBeDefined();
    const [, , address, key] = subscription as [string, string, string, string];
    expect(address).toMatch(new RegExp(`^${stack.apiOrigin}/integrations/calendly/isk_`));
    expect((await calendlyPost(address, key, calendlyInvitee(`INV${Date.now()}`, account))).status).toBe(200);
    expect((await calendlyPost(address, `${key}x`, calendlyInvitee('INVFORGED', account))).status).toBe(401);
    expect(await page.content()).not.toContain(key);
    await page.reload();
    await expect(figure(page, 'Bookings', 'Scheduled')).toHaveText('2');
  });

  await test.step('a Tally form is bound to its form and accepts only its signed submissions (021-A3.1)', async () => {
    const tallySecret = randomBytes(24).toString('hex');
    await page.getByRole('tab', { name: 'Forms' }).click();
    await page.getByRole('button', { name: 'Add a Tally form' }).first().click();
    const dialog = page.getByRole('dialog', { name: 'Add a Tally form' });
    await dialog.getByLabel('Name').fill('Lead form');
    await dialog.getByLabel('Form ID').fill('wA8bQ2');
    await dialog.getByLabel('Signing secret').fill(tallySecret);
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const setup = page.getByRole('dialog', { name: 'Set up Lead form in Tally' });
    const address = await setup.getByRole('textbox', { name: 'Callback address' }).inputValue();
    expect(address).toMatch(new RegExp(`^${stack.apiOrigin}/integrations/tally/isk_`));
    // D-129 (021-A3.0): the hidden field carries only the tracker's one-time reference.
    await expect(setup.getByText('ts_ref', { exact: true })).toBeVisible();
    await expect(setup.getByText('continuityReference("tally")', { exact: true })).toBeVisible();
    await expect(setup.getByText('ts_subject')).toHaveCount(0);
    await setup.getByRole('button', { name: 'Done' }).click();
    await expect(rowWith(page, 'Lead form').getByText('wA8bQ2')).toBeVisible();
    expect((await tallyPost(address, tallySecret, tallySubmission(`s${Date.now()}`, 'wA8bQ2'))).status).toBe(200);
    expect((await tallyPost(address, `${tallySecret}x`, tallySubmission('forged', 'wA8bQ2'))).status).toBe(401);
    expect(await page.content()).not.toContain(tallySecret);
  });

  await test.step('a Typeform account is connected and Connect registers a form\'s webhook (021-A3.2)', async () => {
    const account = `tf-${Date.now()}`;
    const form = `Jf${String(Date.now()).slice(-8)}`;
    defineStandInTypeformForm(account, form, 'Consultation request');
    await answerAtProvider(page, { provider: 'synthetic_typeform', account, label: 'Olive forms' });
    const typeformCard = page.getByRole('region', { name: 'Typeform forms' });
    await typeformCard.getByRole('button', { name: 'Connect Typeform' }).click();
    const connect = page.getByRole('dialog', { name: 'Connect an account' });
    // The dialog lists the providers first; continuing before the list arrives sends nothing.
    await expect(connect.getByRole('radio', { name: /^Sample Typeform/ })).toBeChecked();
    await connect.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(page).toHaveURL(/\/integrations\?tab=forms/);
    await page.getByRole('region', { name: 'Typeform forms' }).getByRole('button', { name: 'Add a Typeform form' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add a Typeform form' });
    await dialog.getByRole('button', { name: /Form/ }).click();
    await page.getByRole('option', { name: /Consultation request/ }).click();
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const setup = page.getByRole('dialog', { name: 'Consultation request in Typeform' });
    await expect(setup.getByText('continuityReference("typeform")', { exact: true })).toBeVisible();
    await setup.getByRole('button', { name: 'Done' }).click();
    await expect(rowWith(page, 'Consultation request').getByText(form)).toBeVisible();
    const [hook] = standInTypeformWebhooks(form);
    expect(hook).toBeDefined();
    const [, address, secret, enabled] = hook as [string, string, string, boolean];
    expect(enabled).toBe(true);
    expect(address).toMatch(new RegExp(`^${stack.apiOrigin}/integrations/typeform/isk_`));
    expect((await typeformPost(address, secret, typeformResponse(`t${Date.now()}`, form))).status).toBe(200);
    expect((await typeformPost(address, `${secret}x`, typeformResponse('forged', form))).status).toBe(401);
    expect(await page.content()).not.toContain(secret);
    await page.getByRole('tab', { name: 'Bookings and CRM' }).click();
  });

  await test.step('a ClickFunnels source accepts only its workspace\'s signed opt-ins (021-A3.3)', async () => {
    const cfSecret = randomBytes(24).toString('hex');
    await page.getByRole('tab', { name: 'Forms' }).click();
    await page.getByRole('region', { name: 'ClickFunnels opt-ins' }).getByRole('button', { name: 'Add a ClickFunnels source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add a ClickFunnels source' });
    await dialog.getByLabel('Name').fill('Webinar opt-in');
    await dialog.getByLabel('Workspace ID').fill('42');
    await dialog.getByLabel('Webhook secret').fill(cfSecret);
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const setup = page.getByRole('dialog', { name: 'Set up Webinar opt-in in ClickFunnels' });
    const address = await setup.getByRole('textbox', { name: 'Callback address' }).inputValue();
    expect(address).toMatch(new RegExp(`^${stack.apiOrigin}/integrations/clickfunnels/isk_`));
    await expect(setup.getByText('continuityReference("clickfunnels")', { exact: true })).toBeVisible();
    await setup.getByRole('button', { name: 'Done' }).click();
    await expect(rowWith(page, 'Webinar opt-in').getByText('42', { exact: true })).toBeVisible();
    expect((await clickfunnelsPost(address, cfSecret, clickfunnelsSubmission(Date.now() % 1_000_000, 42))).status).toBe(200);
    expect((await clickfunnelsPost(address, `${cfSecret}x`, clickfunnelsSubmission(1, 42))).status).toBe(401);
    expect(await page.content()).not.toContain(cfSecret);
    await page.getByRole('tab', { name: 'Bookings and CRM' }).click();
  });

  await test.step('a CRM stage makes a deal won, still without a matching payment', async () => {
    await page.getByRole('button', { name: 'Add stage rule' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add stage rule' });
    await dialog.getByLabel('Pipeline', { exact: true }).fill('Sales');
    await dialog.getByLabel('Stage', { exact: true }).fill('Closed won');
    await dialog.getByRole('button', { name: 'Add rule' }).click();
    await expect(rowWith(page, 'Closed won').getByText('Won', { exact: true })).toBeVisible();

    // A short deal ID; since W4 a long numeric one is kept and counted too (a later step).
    expect((await signedPost(callback, secret, dealStage(`deal-${Date.now().toString(36)}`, 'Sales', 'Closed won'))).status).toBe(200);
    await page.reload();
    await expect(figure(page, 'CRM stages', 'Won, payment not matched')).toHaveText('1');
    await expect(figure(page, 'CRM stages', 'Won and paid')).toHaveText('0');
  });

  await test.step('a HighLevel sub-account is connected and its signed events are read through (021-A4.2)', async () => {
    const location = `Loc${Date.now()}`;
    const pipeline = `Pipe${Date.now()}`;
    await answerAtProvider(page, { provider: 'synthetic_gohighlevel', account: location, label: 'Olive sales' });
    await page.getByRole('region', { name: 'HighLevel CRM' }).getByRole('button', { name: 'Connect HighLevel' }).click();
    const connect = page.getByRole('dialog', { name: 'Connect an account' });
    // The dialog lists the providers first; continuing before the list arrives sends nothing.
    await expect(connect.getByRole('radio', { name: /^Sample HighLevel/ })).toBeChecked();
    await connect.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(page).toHaveURL(/\/integrations\?tab=bookings/);
    await page.getByRole('region', { name: 'HighLevel CRM' }).getByRole('button', { name: 'Receive HighLevel events' }).click();
    await page.getByRole('dialog', { name: 'Receive HighLevel events' }).getByRole('button', { name: 'Add source' }).click();
    const setup = page.getByRole('dialog', { name: 'HighLevel Olive sales in HighLevel' });
    const address = `${stack.apiOrigin}/integrations/gohighlevel/webhook`;
    await expect(setup.getByRole('textbox', { name: 'Callback address' })).toHaveValue(address);
    await setup.getByRole('button', { name: 'Done' }).click();
    await expect(rowWith(page, 'HighLevel Olive sales').getByText('Olive sales', { exact: true })).toBeVisible();

    // The won status takes the place of the stage, so a rule for the pipeline's "won" counts it.
    await page.getByRole('button', { name: 'Add stage rule' }).click();
    const rule = page.getByRole('dialog', { name: 'Add stage rule' });
    await rule.getByLabel('Pipeline', { exact: true }).fill(pipeline);
    await rule.getByLabel('Stage', { exact: true }).fill('won');
    await rule.getByRole('button', { name: 'Add rule' }).click();
    await expect(rowWith(page, pipeline).getByText('Won', { exact: true })).toBeVisible();
    const opportunity = `Opp${Date.now()}`;
    putStandInOpportunity(location, opportunity, pipeline, 'StageProposal', 'won');
    expect((await highLevelPost(address, highLevelOpportunity(location, opportunity))).status).toBe(200);
    expect((await highLevelPost(address, highLevelOpportunity(location, opportunity), true)).status).toBe(401);
    await page.reload();
    await expect(figure(page, 'CRM stages', 'Won, payment not matched')).toHaveText('2');
  });

  await test.step('a long numeric deal ID is counted, and a deal change Connect cannot read shows under Not counted on its source (W4, D-138 4.9)', async () => {
    // A Luhn-valid run of 16 digits, which the card-number rule refused before W4: the deal is kept
    // by a keyed digest of its ID, and it counts in the CRM figures.
    const longDeal = withCheckDigit(`70${Date.now()}`);
    expect(longDeal).toMatch(/^\d{16}$/);
    expect((await signedPost(callback, secret, dealStage(longDeal, 'Sales', 'Closed won'))).status).toBe(200);
    const unreadable = { ...dealStage('deal-unreadable', 'Sales', 'Closed won'), deal: 'not an object' };
    expect((await signedPost(callback, secret, unreadable)).status).toBe(200);
    await page.reload();
    await expect(figure(page, 'CRM stages', 'Won, payment not matched')).toHaveText('3');
    // The booking, the first deal and the long one are counted; the unreadable change is not.
    const deliveries = rowWith(page, 'Booking tool').getByRole('group', { name: 'Deliveries in the last 30 days' });
    await expect(deliveries.locator('dt')).toHaveText(['Counted', 'Deal changes Connect could not read: check the fields of the contract']);
    await expect(deliveries.locator('dd')).toHaveText(['3', '1']);
    expect(await page.content()).not.toContain(longDeal);
    expect(await axe(page, 'owner, English, the deliveries of a source')).toEqual([]);
  });

  await test.step('the Connections page lists the form, booking and CRM accounts apart, each with its tab (W3, D-138 4.8)', async () => {
    await page.goto(`/agencies/${agencyId}/clients/${clientId}/connections`);
    const accounts = page.getByRole('region', { name: 'Form, booking and CRM accounts' });
    for (const [label, name, tab] of [
      ['Olive calls', 'Sample Calendly', 'Bookings and CRM'],
      ['Olive forms', 'Sample Typeform', 'Forms'],
      ['Olive sales', 'Sample HighLevel', 'Bookings and CRM'],
    ] as const) {
      const row = rowWith(page, label);
      await expect(row.getByText(name, { exact: true })).toBeVisible();
      await expect(row.getByRole('link', { name: tab })).toBeVisible();
      await expect(row.getByRole('button', { name: 'Disconnect' })).toBeVisible();
      // None of them is a card of the account grid.
      await expect(page.getByRole('heading', { name, level: 2 })).toHaveCount(0);
    }
    await expect(accounts.getByRole('row')).toHaveCount(4);
    expect(await axe(page, 'owner, Connections, form, booking and CRM accounts')).toEqual([]);
    await rowWith(page, 'Olive sales').getByRole('link', { name: 'Bookings and CRM' }).click();
    await expect(page).toHaveURL(/\/integrations\?tab=bookings/);
    await expect(page.getByRole('region', { name: 'HighLevel CRM' })).toBeVisible();
  });

  await test.step('a WhatsApp number waits for the Connect operator', async () => {
    await page.getByRole('tab', { name: 'WhatsApp' }).click();
    await page.getByRole('button', { name: 'Register number' }).click();
    const dialog = page.getByRole('dialog', { name: 'Register number' });
    await dialog.getByLabel('Phone number ID').fill(`1065${String(Date.now()).slice(-10)}`);
    await dialog.getByLabel('Name').fill('Orders line');
    await dialog.getByRole('button', { name: 'Register' }).click();
    await expect(rowWith(page, 'Orders line').getByText('Waiting for verification')).toBeVisible();
    await rowWith(page, 'Orders line').getByRole('button', { name: 'Actions for Orders line' }).click();
    await expect(page.getByRole('menuitem')).toHaveText(['Rename']);
    await page.keyboard.press('Escape');
  });

  await test.step('ManyChat stays closed while its provider rule is stale, even switched on (021-A5)', async () => {
    await page.getByRole('tab', { name: 'ManyChat' }).click();
    await expect(page.getByRole('region', { name: 'Referrals from ManyChat flows' }).getByText('No ManyChat flow sent a referral in these days.')).toBeVisible();
    await page.getByRole('region', { name: 'ManyChat flows' }).getByRole('button', { name: 'Add a ManyChat source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add a ManyChat source' });
    await dialog.getByLabel('Name').fill('Instagram DMs');
    await dialog.getByRole('button', { name: 'Add source' }).click();
    await expect(dialog.getByText('ManyChat sources are not available on this workspace.')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('heading', { name: 'No ManyChat source yet' })).toBeVisible();
    // The callback answers 503 before it looks up any source.
    const callback = await fetch(`${stack.apiOrigin}/integrations/manychat/isk_${'M'.repeat(43)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Connect-Key': `mck_${'k'.repeat(43)}` },
      body: JSON.stringify({ event_key: 'journey-1' }),
    });
    expect(callback.status).toBe(503);
    expect(await axe(page, 'owner, Integrations, ManyChat')).toEqual([]);
  });

  await test.step('a Meta dataset is connected, and its destination starts off', async () => {
    const dataset = standInDataset('Olive pixel');
    await page.getByRole('tab', { name: 'Meta conversions' }).click();
    await expect(page.getByRole('heading', { name: 'No destination yet' })).toBeVisible();
    await answerAtProvider(page, dataset);
    await page.getByRole('button', { name: 'Connect a dataset' }).click();
    const dialog = page.getByRole('dialog', { name: 'Connect an account' });
    await dialog.getByRole('radio', { name: /Sample Meta conversions/ }).check();
    await dialog.getByLabel('Dataset ID').fill(dataset.account);
    await dialog.getByRole('button', { name: 'Continue to the provider' }).click();

    // The page left for the provider and came back here. The stand-in provider's approval runs a
    // Python process of its own, which can take a while on a busy machine.
    await expect(page.getByText('Add a destination for the dataset to start sending its conversions.')).toBeVisible({ timeout: 45_000 });
    await expect(page).toHaveURL(new RegExp(`${integrations}\\?tab=conversions$`));
    await page.getByRole('button', { name: 'Add destination' }).click();
    const add = page.getByRole('dialog', { name: 'Add destination' });
    await expect(add.getByRole('textbox', { name: 'Event name' })).toHaveValue('Purchase');
    await add.getByRole('button', { name: 'Add destination' }).click();
    const row = rowWith(page, 'Olive pixel');
    await expect(row.getByText('Off', { exact: true })).toBeVisible();
    await row.getByRole('button', { name: 'Actions for Olive pixel' }).click();
    await page.getByRole('menuitem', { name: 'Turn on' }).click();
    await expect(row.getByText('Sending', { exact: true })).toBeVisible();
    await expect(page.getByText('Nothing was sent yet.')).toBeVisible();
  });
});
