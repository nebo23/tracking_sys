import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { newPerson, registered, signedIn, signedInBrowser, withAgency } from './support/people.ts';
import { answerAtProvider, defineStandInPublicProfile, standInReader, withClient, workerPass } from './support/tenants.ts';

// Instagram public profiles (specification 021-IG-P, D-122) on the real API of the disposable
// stack: an owner connects the agency's reader, follows a public account by its username, has it
// read by the connector worker, asks for one more read, finds its counts and recent posts on
// Analyze, Content with every hidden or missing value named, and removes it. The stand-in reader
// contacts nobody, and every value is synthetic.

const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];

async function axe(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => `${violation.impact ?? 'unknown'} ${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`);
}

test('an owner connects the reader, follows a public profile, reads it and removes it', async ({ page }, testInfo) => {
  test.setTimeout(240_000);
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  const reader = standInReader('connect.reader');
  // A username of this run only: the stand-in keeps every account it was given.
  const username = `olive.${Date.now().toString(36)}`;
  defineStandInPublicProfile(username, {
    account: `1784141${String(Date.now()).slice(-10)}`,
    followers: 1200,
    follows: null,
    media: 48,
    posts: [
      { id: `1800${String(Date.now()).slice(-11)}1`, product: 'REELS', type: 'VIDEO', likes: 75, comments: 5, views: 900, hours: 30 },
      { id: `1800${String(Date.now()).slice(-11)}2`, product: 'FEED', type: 'IMAGE', likes: null, comments: 3, hours: 6 },
    ],
  });
  await signedInBrowser(page.context(), owner);
  const client = `/agencies/${agencyId}/clients/${clientId}`;
  const section = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Public profiles', level: 2 }) });
  const row = section.getByRole('row').filter({ hasText: `@${username}` });

  await test.step('the agency reader is connected from the section, not as an account', async () => {
    await page.goto(`${client}/connections`);
    await answerAtProvider(page, reader);
    await expect(section.getByText('No reader is connected')).toBeVisible();
    await expect(section.getByText(/Public data from Instagram, not insights of a connected account/)).toBeVisible();
    await section.getByRole('button', { name: 'Connect a reader' }).click();
    const dialog = page.getByRole('dialog', { name: 'Connect a reader of public profiles' });
    await dialog.getByRole('radio', { name: /^Sample Instagram public profiles/ }).check();
    await dialog.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(page.getByText('The account is connected.')).toBeVisible({ timeout: 30_000 });
    await expect(section.getByText("Read with the agency's reader @connect.reader, connected for this client.")).toBeVisible();
    // The reader is not one of the client's accounts.
    await expect(page.getByText('Connect the first account')).toBeVisible();
  });

  await test.step('a username typed with an @ is followed, then read by the worker', async () => {
    await section.getByRole('button', { name: 'Add a profile' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add a public profile' });
    await dialog.getByLabel('Instagram username').fill(`@${username.toUpperCase()}`);
    await dialog.getByRole('button', { name: 'Add the profile' }).click();
    await expect(dialog).toBeHidden();
    await expect(row).toContainText('Not read yet');
    expect(workerPass().public).toMatchObject({ observed: 1 });
    await page.reload();
    await expect(row).toContainText('1,200', { timeout: 20_000 });
    await expect(row).toContainText('48');
    await expect(row.getByText('Read', { exact: true })).toBeVisible();
  });

  await test.step('one more read can be asked, once per hour', async () => {
    await row.getByRole('button', { name: `Read now, @${username}` }).click();
    await expect(section.getByText(`@${username} will be read within a few minutes.`)).toBeVisible();
    await expect(row.getByRole('button', { name: `Read now, @${username}` })).toBeDisabled();
    await expect(row.getByText(/Can be read again/)).toBeVisible();
    expect(workerPass().public).toMatchObject({ observed: 1 });
  });

  await test.step('Analyze, Content shows the public counts and posts, naming what is hidden', async () => {
    await page.goto(`${client}/content`);
    const panel = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Public profiles' }) });
    await expect(panel.getByText('1,200')).toBeVisible({ timeout: 20_000 });
    await expect(panel.getByText('Following').locator('xpath=following-sibling::dd[1]')).toHaveText('Not returned by Instagram');
    const posts = panel.getByRole('table', { name: 'Recent posts' });
    await expect(posts.getByRole('row').filter({ hasText: 'Reel' })).toContainText('900');
    const photo = posts.getByRole('row').filter({ hasText: 'Photo' });
    await expect(photo).toContainText('Hidden by the account');
    await expect(photo).toContainText('Not returned by Instagram');
  });

  await test.step('the section and the panel have no accessibility finding, in light, dark and Arabic', async () => {
    const found: string[] = [];
    for (const path of ['connections', 'content']) {
      for (const [language, theme] of [
        ['en', 'light'],
        ['en', 'dark'],
        ['ar', 'light'],
      ] as const) {
        await page.evaluate((chosen) => {
          window.localStorage.setItem('connect.language', chosen.language);
          window.localStorage.setItem('connect.theme', chosen.theme);
        }, { language, theme });
        await page.goto(`${client}/${path}`);
        await expect(page.locator('main table').last()).toBeVisible({ timeout: 20_000 });
        found.push(...(await axe(page)).map((finding) => `${path} ${language} ${theme}: ${finding}`));
      }
    }
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    expect(found).toEqual([]);
  });

  await test.step('removing the profile deletes it after a confirmation', async () => {
    await page.goto(`${client}/connections`);
    await row.getByRole('button', { name: `Remove @${username}` }).click();
    const ask = page.getByRole('alertdialog', { name: `Remove @${username}?` });
    await expect(ask.getByText('Connect deletes this profile and everything read for it at once. This cannot be undone.')).toBeVisible();
    await ask.getByRole('button', { name: 'Remove the profile' }).click();
    await expect(section.getByText('No public profiles yet')).toBeVisible();
    expect(workerPass().public ?? {}).toEqual({});
  });
});
