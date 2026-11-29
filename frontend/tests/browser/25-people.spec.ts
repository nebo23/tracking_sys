import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { linkIn } from './support/mail.ts';
import { newPerson, registered, signedIn, signedInBrowser, withAgency } from './support/people.ts';
import { stack } from './support/stack.ts';
import { acceptInvitation, inviteAs, withClient, withCreditedLead } from './support/tenants.ts';

// A person's journey (C11; D6 of the entry review of the remaining screens) on the real API of the
// disposable stack: a visitor who agreed, was identified by a verified email, came through a
// campaign link and became a lead. The People tab lists them by a label; their page tells the
// journey without the email address; a member without access to people is refused.

const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];
const card = (page: Page, title: string) => page.locator('article').filter({ has: page.getByRole('heading', { name: title, exact: true }) });

async function axe(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => `${violation.impact ?? 'unknown'} ${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`);
}

test('an owner finds a lead among the client\'s people and reads their journey, without their email', async ({ page, browser }, testInfo) => {
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  // The API limits sign-ins per account and minute: the preparation signs in once.
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  await withCreditedLead(session, agencyId, clientId);
  await signedInBrowser(page.context(), owner);
  const people = page.getByRole('region', { name: 'People' });

  await test.step('the People tab lists the lead by a label, and filters by stage', async () => {
    await page.goto(`/agencies/${agencyId}/clients/${clientId}/attribution`);
    await page.getByRole('tab', { name: 'People' }).click();
    await expect(page).toHaveURL(/tab=people/);
    // The tab reads no days and no model.
    await expect(page.getByRole('checkbox', { name: 'Compare with the previous period' })).toHaveCount(0);
    const row = people.getByRole('row').filter({ has: page.getByRole('link', { name: /^Person [0-9A-F]{4}-[0-9A-F]{4}$/ }) });
    await expect(row).toHaveCount(1);
    await expect(row).toContainText('Lead');
    await page.getByRole('button', { name: /All stages/ }).click();
    await page.getByRole('option', { name: 'Customer' }).click();
    await expect(page).toHaveURL(/stage=customer/);
    // The owner has financial access, so an empty list of customers means that no one bought yet.
    await expect(page.getByText(/^No customer is listed\./)).toBeVisible();
    await page.getByRole('button', { name: /Customer/ }).click();
    await page.getByRole('option', { name: 'All stages' }).click();
    await expect(row).toHaveCount(1);
  });

  await test.step('the person\'s page tells the journey through the campaign, and never the email', async () => {
    await people.getByRole('link', { name: /^Person / }).click();
    await expect(page).toHaveURL(new RegExp(`/attribution/people/[0-9a-f-]{36}$`));
    await expect(page.getByRole('heading', { name: /^Person [0-9A-F]{4}-[0-9A-F]{4}$/, level: 1 })).toBeVisible();
    const summary = card(page, 'Summary');
    await expect(summary).toContainText('Lead');
    await expect(summary).toContainText('Campaign ramadan-2026.');
    const keys = card(page, 'How they were identified');
    await expect(keys).toContainText('Email address');
    await expect(keys).toContainText('Confirmed with a code sent by email.');
    const journey = card(page, 'Journey').getByRole('listitem');
    await expect(journey).toHaveCount(2);
    await expect(journey.nth(0)).toContainText('Viewed a page');
    await expect(journey.nth(0)).toContainText('Campaign ramadan-2026.');
    await expect(journey.nth(0)).toContainText('From the browser.');
    await expect(journey.nth(1)).toContainText('Became a lead');
    await expect(journey.nth(1)).toContainText('From the client\'s server.');
    await expect(card(page, 'Verified sales')).toContainText('No verified sale is associated with this person.');
    expect(await page.locator('main').textContent()).not.toMatch(/buyer-|@example\.test/);
  });

  await test.step('the tab and the person\'s page have no accessibility finding, in light, dark, Arabic and on a phone', async () => {
    const person = page.url();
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
      await expect(page.locator('.c-timeline__item').first()).toBeVisible();
      found.push(...(await axe(page)));
      await page.goto(`/agencies/${agencyId}/clients/${clientId}/attribution?tab=people`);
      await expect(page.locator('main table')).toBeVisible();
      found.push(...(await axe(page)));
      await page.goto(person);
    }
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.reload();
    await expect(page.locator('.c-timeline__item').first()).toBeVisible();
    found.push(...(await axe(page)));
    await testInfo.attach('axe-people.json', { body: JSON.stringify(found, null, 2), contentType: 'application/json' });
    expect(found).toEqual([]);
  });

  await test.step('an analyst without access to people is told so, and the person\'s address is not found', async () => {
    const person = new URL(page.url()).pathname;
    const analyst = await registered({ ...newPerson(testInfo, 'Karim Adel'), email: `karim-${Date.now()}@lumen.test` });
    await inviteAs(session, agencyId, analyst.email, 'analyst', [{ client_id: clientId, can_view_financials: true }]);
    await acceptInvitation(analyst, linkIn(analyst.email, 'Agency invitation').split('#token=')[1] ?? '');
    const context = await browser.newContext({ baseURL: stack.webOrigin });
    await signedInBrowser(context, analyst);
    const visit = await context.newPage();
    await visit.goto(`/agencies/${agencyId}/clients/${clientId}/attribution?tab=people`);
    await expect(visit.getByText('Your access to this client does not include its people. Owners and admins of the agency see them.')).toBeVisible();
    await visit.goto(person);
    await expect(visit.getByRole('heading', { name: 'Page not found', level: 1 })).toBeVisible();
    await context.close();
  });
});
