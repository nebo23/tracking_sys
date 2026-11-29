import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { linkIn } from './support/mail.ts';
import { expectStatus, newPerson, registered, send, signedIn, signedInBrowser, withAgency, type Signed } from './support/people.ts';
import { png } from './support/png.ts';
import { stack } from './support/stack.ts';
import { acceptInvitation, inviteAs, withClient } from './support/tenants.ts';

// The agency's brand for its client viewers (D8 of the entry review of the remaining screens) on the
// real API: the owner saves a branding profile with a PNG logo, and a client viewer sees the agency's
// name and logo in place of Connect's, in Connect's colours. The owner keeps seeing Connect's.

const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];

async function axe(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => `${violation.impact ?? 'unknown'} ${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`);
}

/** The branding profile and its logo, saved through the API as the owner. */
async function brand(signed: Signed, agencyId: string): Promise<void> {
  await expectStatus(await send(`PUT /agencies/${agencyId}/branding`, { display_name: 'Lumen Studio', accent_color: '#0F766E' }, signed), 200, 'The branding profile');
  const response = await fetch(`${stack.apiOrigin}/agencies/${agencyId}/branding/logo`, {
    method: 'PUT',
    headers: { Origin: stack.webOrigin, Cookie: signed.cookie, 'X-CSRF-Token': signed.token, 'Content-Type': 'image/png' },
    body: new Uint8Array(png(48, 32)),
  });
  await expectStatus(response, 200, 'The logo');
}

test('a client viewer sees the agency\'s name and logo in place of Connect\'s', async ({ page, browser }, testInfo) => {
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio LLC');
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  await brand(session, agencyId);
  const viewer = await registered({ ...newPerson(testInfo, 'Salma Fathy'), email: `salma-${Date.now()}@olive.test` });
  await inviteAs(session, agencyId, viewer.email, 'client_viewer', [{ client_id: clientId }]);
  await acceptInvitation(viewer, linkIn(viewer.email, 'Agency invitation').split('#token=')[1] ?? '');
  const context = await browser.newContext({ baseURL: stack.webOrigin });
  await signedInBrowser(context, viewer);
  const visit = await context.newPage();

  await test.step('the viewer\'s sidebar names the agency, with its logo, and not Connect', async () => {
    await visit.goto(`/agencies/${agencyId}/clients/${clientId}`);
    const sidebar = visit.getByRole('complementary', { name: 'Sidebar' });
    const home = sidebar.getByRole('link', { name: 'Lumen Studio' });
    await expect(home).toBeVisible();
    await expect(home.locator('img')).toHaveAttribute('src', /^blob:/);
    await expect(sidebar.getByRole('img', { name: 'Connect' })).toHaveCount(0);
    // The image is the very logo the API keeps, drawn at its own proportions.
    expect(await home.locator('img').evaluate((image: HTMLImageElement) => image.naturalWidth / image.naturalHeight)).toBe(1.5);
  });

  await test.step('the brand has no accessibility finding, in light, dark, Arabic and on a phone', async () => {
    const found: string[] = [];
    found.push(...(await axe(visit)));
    for (const [language, theme] of [
      ['en', 'dark'],
      ['ar', 'light'],
    ] as const) {
      await visit.evaluate((chosen) => {
        window.localStorage.setItem('connect.language', chosen.language);
        window.localStorage.setItem('connect.theme', chosen.theme);
      }, { language, theme });
      await visit.reload();
      await expect(visit.getByRole('complementary').getByRole('link', { name: 'Lumen Studio' })).toBeVisible();
      found.push(...(await axe(visit)));
    }
    await visit.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    await visit.setViewportSize({ width: 390, height: 844 });
    await visit.reload();
    // On a phone the logo alone stands in the top bar, named by the agency.
    await expect(visit.locator('.l-topbar').getByRole('img', { name: 'Lumen Studio' })).toBeVisible();
    found.push(...(await axe(visit)));
    await testInfo.attach('axe-brand.json', { body: JSON.stringify(found, null, 2), contentType: 'application/json' });
    expect(found).toEqual([]);
  });
  await context.close();

  await test.step('the owner keeps seeing Connect\'s logo', async () => {
    await signedInBrowser(page.context(), owner);
    await page.goto(`/agencies/${agencyId}/clients/${clientId}`);
    await expect(page.getByRole('complementary', { name: 'Sidebar' }).getByRole('img', { name: 'Connect' })).toBeVisible();
  });
});
