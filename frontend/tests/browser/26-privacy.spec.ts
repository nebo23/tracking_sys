import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { newPerson, registered, signedIn, signedInBrowser, withAgency } from './support/people.ts';
import { withClient, withCreditedLead } from './support/tenants.ts';

// Privacy and data (B12; D7 of the entry review of the remaining screens) on the real API of the
// disposable stack: an owner erases an identified person by their email, at their request and
// with their objection, and the person is gone from People while Website tracking lists the
// erasure. Every value is synthetic.

const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];

async function axe(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => `${violation.impact ?? 'unknown'} ${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`);
}

test('an owner erases an identified person by their email, and the person is gone', async ({ page }, testInfo) => {
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  const { email } = await withCreditedLead(session, agencyId, clientId);
  await signedInBrowser(page.context(), owner);
  const client = `/agencies/${agencyId}/clients/${clientId}`;
  const erase = async (kind: string, value: string, objected: boolean) => {
    await page.getByRole('button', { name: 'Erase a person' }).click();
    const dialog = page.getByRole('alertdialog');
    await dialog.getByRole('radio', { name: kind }).check();
    await dialog.getByRole('textbox', { name: kind }).fill(value);
    if (objected) await dialog.getByRole('checkbox', { name: 'The person also objects to any further use of their data' }).check();
    await dialog.getByRole('button', { name: 'Erase person' }).click();
    return dialog;
  };

  await test.step('Privacy and data is in the client menu, with what Connect keeps', async () => {
    await page.goto(`${client}/attribution?tab=people`);
    await expect(page.getByRole('region', { name: 'People' }).getByRole('link', { name: /^Person / })).toHaveCount(1);
    await page.getByRole('complementary').getByRole('link', { name: 'Privacy and data' }).click();
    await expect(page).toHaveURL(new RegExp(`${client}/privacy$`));
    await expect(page.getByRole('heading', { name: 'Privacy and data', level: 1 })).toBeVisible();
    const kept = page.getByRole('region', { name: 'What Connect keeps, and for how long' });
    await expect(kept.getByRole('row').filter({ hasText: 'Website events and link visits' })).toContainText('13 months');
  });

  await test.step('an address that matches no one erases nothing', async () => {
    const dialog = await erase('Email address', `nobody-${Date.now()}@example.test`, false);
    await expect(dialog.getByText('No person of this client matches what you entered. Nothing was erased.')).toBeVisible();
    await dialog.getByRole('button', { name: 'Cancel' }).click();
  });

  await test.step('the person is erased by their email, with their objection', async () => {
    await erase('Email address', email, true);
    await expect(page.getByText(/^The person's data was erased: .*identity records/)).toBeVisible();
  });

  await test.step('the page has no accessibility finding, in light, dark, Arabic and on a phone', async () => {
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
      await expect(page.locator('main table')).toBeVisible();
      found.push(...(await axe(page)));
    }
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Privacy and data', level: 1 })).toBeVisible();
    found.push(...(await axe(page)));
    await page.getByRole('button', { name: 'Erase a person' }).click();
    await expect(page.getByRole('alertdialog')).toBeVisible();
    found.push(...(await axe(page)));
    await page.getByRole('alertdialog').getByRole('button', { name: 'Cancel' }).click();
    await page.setViewportSize({ width: 1280, height: 900 });
    await testInfo.attach('axe-privacy.json', { body: JSON.stringify(found, null, 2), contentType: 'application/json' });
    expect(found).toEqual([]);
  });

  await test.step('the person is gone from People, and Website tracking lists the erasure', async () => {
    await page.goto(`${client}/attribution?tab=people`);
    await expect(page.getByText(/No one has been identified yet\./)).toBeVisible();
    await page.goto(`${client}/tracking`);
    const row = page.getByRole('row').filter({ hasText: 'An owner or admin of the agency' });
    await expect(row).toHaveCount(1);
    await expect(row).toContainText('With an objection to further use');
    await expect(row).toContainText('identity records');
    expect(await page.locator('main').textContent()).not.toContain(email);
  });
});
