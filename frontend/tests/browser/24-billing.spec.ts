import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page, type Route } from '@playwright/test';

import { linkIn } from './support/mail.ts';
import { newPerson, registered, signedIn, signedInBrowser, withAgency } from './support/people.ts';
import { offerBillingPrices, stack, type BackendEnvironment } from './support/stack.ts';
import { acceptInvitation, inviteAs } from './support/tenants.ts';

// Billing (017-C; D4 and D5 of the entry review of the remaining screens) on the real API, which the
// journeys run with billing on and synthetic Paddle keys. Nothing reaches Paddle: Paddle.js is a
// stand-in served here, and the one route that would ask Paddle for a transaction is answered here.

const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];

/** The interpreter and the settings of the disposable stack that the global setup started. */
function runningStack(): { python: string; backend: BackendEnvironment } {
  const python = process.env.CONNECT_E2E_PYTHON;
  const backend = process.env.CONNECT_E2E_BACKEND;
  if (!python || !backend) throw new Error('The disposable stack is not running.');
  return { python, backend: JSON.parse(backend) as BackendEnvironment };
}

// Paddle.js as a stand-in: it records the transaction it opens and reports at once that it was paid.
const paddleStandIn = `
window.paddleOpened = [];
window.Paddle = {
  Environment: { set: function () {} },
  Initialize: function (options) { window.paddleEvents = options.eventCallback; },
  Checkout: {
    open: function (options) {
      window.paddleOpened.push(options.transactionId);
      setTimeout(function () { window.paddleEvents({ name: 'checkout.completed' }); }, 50);
    },
  },
};
`;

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

async function axe(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => `${violation.impact ?? 'unknown'} ${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`);
}

test('an owner reads the trial and pays in Paddle\'s window; an admin reads billing and changes nothing', async ({ page, browser }, testInfo) => {
  const { python, backend } = runningStack();
  offerBillingPrices(python, backend);
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const billing = `/agencies/${agencyId}/billing`;

  await page.route('https://cdn.paddle.com/**', (route) => route.fulfill({ contentType: 'text/javascript', body: paddleStandIn }));
  await page.route(`${stack.apiOrigin}${billing}/checkout`, (route) =>
    answer(route, 201, { checkout_id: 'b7f0f7c2-1111-4111-8111-111111111111', transaction_id: 'txn_stand_in', status: 'open', expires_at: '2099-12-01T10:00:00Z' }),
  );
  await signedInBrowser(page.context(), owner);

  await test.step('a new agency is on a trial, and Billing is in its menu', async () => {
    await page.goto(`/agencies/${agencyId}/clients`);
    await page.getByRole('complementary').getByRole('link', { name: 'Billing' }).click();
    await expect(page).toHaveURL(new RegExp(`${billing}$`));
    await expect(page.getByRole('heading', { name: 'Billing', level: 1 })).toBeVisible();
    await expect(page.getByText('Trial', { exact: true })).toBeVisible();
    await expect(page.getByText(/The trial ends on .+: 14 days left\./)).toBeVisible();
    await expect(page.getByText('No payment yet.')).toBeVisible();
  });

  await test.step('choosing a plan opens Paddle\'s window with the transaction the API made', async () => {
    await page.getByRole('button', { name: 'Choose Development, billed monthly' }).click();
    await expect(page.getByText('Thank you. The page shows the subscription as soon as Paddle confirms it.').first()).toBeVisible();
    expect(await page.evaluate(() => (window as unknown as { paddleOpened: string[] }).paddleOpened)).toEqual(['txn_stand_in']);
  });

  await test.step('the billing page has no accessibility finding, in light, dark, Arabic and on a phone', async () => {
    const found: string[] = [];
    found.push(...(await axe(page)));
    for (const [language, theme] of [
      ['en', 'dark'],
      ['ar', 'light'],
    ] as const) {
      await page.evaluate((chosen) => {
        window.localStorage.setItem('connect.language', chosen.language);
        window.localStorage.setItem('connect.theme', chosen.theme);
      }, { language, theme });
      await page.reload();
      await expect(page.locator('h1')).toBeVisible();
      await expect(page.locator('.c-card').nth(1)).toBeVisible();
      found.push(...(await axe(page)));
    }
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Billing', level: 1 })).toBeVisible();
    found.push(...(await axe(page)));
    await testInfo.attach('axe-billing.json', { body: JSON.stringify(found, null, 2), contentType: 'application/json' });
    expect(found).toEqual([]);
  });

  await test.step('an admin reads the billing, and only owners change it', async () => {
    const admin = await registered({ ...newPerson(testInfo, 'Karim Adel'), email: `karim-${Date.now()}@lumen.test` });
    await inviteAs(await signedIn(owner), agencyId, admin.email, 'admin');
    await acceptInvitation(admin, linkIn(admin.email, 'Agency invitation').split('#token=')[1] ?? '');
    const context = await browser.newContext({ baseURL: stack.webOrigin });
    await signedInBrowser(context, admin);
    const visit = await context.newPage();
    await visit.goto(billing);
    await expect(visit.getByText('Only owners change the subscription.')).toBeVisible();
    await expect(visit.getByText('Trial', { exact: true })).toBeVisible();
    await expect(visit.getByRole('button', { name: /^Choose / })).toHaveCount(0);
    await context.close();
  });
});
