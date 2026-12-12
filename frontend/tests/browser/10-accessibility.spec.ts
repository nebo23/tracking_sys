import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page, type TestInfo } from '@playwright/test';

import { newPerson, registered, send, signedIn, signedInBrowser, withAgency } from './support/people.ts';
import { stack } from './support/stack.ts';
import { linkIn } from './support/mail.ts';
import {
  acceptInvitation,
  analyzeDays,
  attributionPass,
  inviteAs,
  standInAccount,
  withAnalyzeData,
  withCreditedLead,
  withClient,
  withCollectSetup,
  withConnection,
  workerPass,
} from './support/tenants.ts';

// axe-core on every screen of the slice, in both languages and both themes (D12: WCAG 2.2 AA).
// It finds what a machine can find. Screen readers, real phones and people stay to be checked.

const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

// A token of the right shape that no API ever issued, to draw the screens a mail link opens.
const syntheticToken = 'Zm9yLXRlc3RzLW9ubHktbm90LWEtcmVhbC10b2tlbi0x';

type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];

interface Found {
  screen: string;
  rule: string;
  impact: string;
  where: string;
}

async function findings(page: Page, screen: string): Promise<Found[]> {
  // The checker is typed against its own copy of playwright-core; the page object is the same at run time.
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => ({
    screen,
    rule: violation.id,
    impact: violation.impact ?? 'unknown',
    where: violation.nodes.map((node) => node.target.join(' ')).join(' | '),
  }));
}

/** The first heading is drawn once the page has loaded what it needs. */
const ready = (page: Page) => expect(page.locator('h1')).toBeVisible();

// Locators by structure, so the same steps work in both languages.
const submit = (page: Page) => page.locator('main form button[type="submit"]');
const accountMenu = (page: Page) => page.locator('.l-topbar .c-btn--icon');
const switcher = (page: Page) => page.locator('.l-sidebar .c-switcher');
const pageAction = (page: Page) => page.locator('.c-pagehead .c-btn--primary');
const dialog = (page: Page) => page.locator('[role="dialog"], [role="alertdialog"]');
const dialogSubmit = (page: Page) => dialog(page).locator('button[type="submit"]');

/** An agency with two clients, one of them with a connected and synchronized stand-in account, and an invitation. */
async function agencyInUse(testInfo: TestInfo) {
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  // One sign-in for the whole preparation: the API limits how often an account signs in.
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  await withClient(session, agencyId, 'Nile Home');
  await withConnection(session, agencyId, clientId, standInAccount('@olive.thyme'));
  workerPass();
  // A member who accepted, so the members list has a row with actions, and one invitation still waiting.
  const analyst = await registered(newPerson(testInfo, 'Youssef Salah'));
  await inviteAs(session, agencyId, analyst.email, 'analyst', [{ client_id: clientId }]);
  await inviteAs(session, agencyId, newPerson(testInfo, 'Sara Fouad').email, 'client_viewer', [{ client_id: clientId }]);
  await send('POST /auth/logout', undefined, session);
  await acceptInvitation(analyst, linkIn(analyst.email, 'Agency invitation').split('#token=')[1] ?? '');
  return { owner, agencyId, clientId, connections: `/agencies/${agencyId}/clients/${clientId}/connections` };
}

/** A client whose Analyze pages have synthetic facts to show (018-C), with the days that hold them. */
async function clientWithFacts(testInfo: TestInfo) {
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  await withAnalyzeData(session, agencyId, clientId);
  await withCreditedLead(session, agencyId, clientId);
  attributionPass();
  await send('POST /auth/logout', undefined, session);
  return { owner, base: `/agencies/${agencyId}/clients/${clientId}`, days: `from=${analyzeDays.from}&to=${analyzeDays.to}&compare=true` };
}

// The pages of Analyze (018-C) and the report tabs of Attribution (018-E, and Content to sale of
// 021-A7), with the days that hold the facts.
const analyzePages = [
  ['', 'overview'],
  ['/content', 'content'],
  ['/revenue', 'revenue'],
  ['/ad-spend', 'ad spend'],
  ['/attribution', 'attribution credit'],
  ['/attribution?tab=funnel', 'attribution funnel'],
  ['/attribution?tab=content', 'attribution content to sale'],
  ['/attribution?tab=roas', 'attribution return on ad spend'],
] as const;

const at = (base: string, path: string, days: string) => `${base}${path}${path.includes('?') ? '&' : '?'}${days}`;

/** An Analyze page has drawn what its reports answered. */
const settled = async (page: Page) => {
  await ready(page);
  await expect(page.locator('main .c-card').first()).toBeVisible();
  await expect(page.locator('main .c-skel')).toHaveCount(0);
};

const looks = [
  { language: 'en', theme: 'light' },
  { language: 'en', theme: 'dark' },
  { language: 'ar', theme: 'light' },
  { language: 'ar', theme: 'dark' },
] as const;

async function report(testInfo: TestInfo, found: Found[]): Promise<void> {
  await testInfo.attach('axe-findings.json', { body: JSON.stringify(found, null, 2), contentType: 'application/json' });
  const blocking = found.filter((finding) => finding.impact === 'serious' || finding.impact === 'critical');
  const other = found.length - blocking.length;
  console.log(`[axe] ${testInfo.title}: ${blocking.length} serious or critical, ${other} moderate or minor`);
  for (const finding of found) console.log(`[axe]   ${finding.impact} ${finding.rule} on ${finding.screen}: ${finding.where}`);
  expect(blocking).toEqual([]);
}

for (const look of looks) {
  test.describe(`${look.language}, ${look.theme}`, () => {
    test.beforeEach(async ({ context }) => {
      await context.addInitScript((chosen) => {
        window.localStorage.setItem('connect.language', chosen.language);
        window.localStorage.setItem('connect.theme', chosen.theme);
      }, look);
    });

    test('the screens before sign-in have no serious accessibility finding', async ({ page }, testInfo) => {
      const found: Found[] = [];

      await page.goto('/sign-in');
      await ready(page);
      found.push(...(await findings(page, 'sign-in')));
      await submit(page).click();
      await expect(page.locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'sign-in with errors')));

      await page.goto('/register');
      await ready(page);
      await submit(page).click();
      await expect(page.locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'register with errors')));

      // Each screen with the part that shows it reached the state that is meant.
      for (const [screen, address, shows] of [
        ['verify', '/verify-email', '.c-otp'],
        ['forgot password', '/forgot-password', '#forgot-email'],
        ['reset without token', '/auth/reset-password', '.c-banner'],
        ['reset form', '/auth/reset-password#token=' + syntheticToken, '#reset-password'],
        ['invitation without token', '/auth/accept-invitation', '.c-banner'],
        ['invitation signed out', '/auth/accept-invitation#token=' + syntheticToken, 'main a.c-btn--primary'],
        ['google failure', '/auth/google/complete?error=google_link_required', '.c-banner--danger'],
        ['terms', '/terms', '.c-banner'],
        ['not found', '/nowhere', '.c-empty'],
      ] as const) {
        await page.goto('about:blank');
        await page.goto(address);
        await ready(page);
        await expect(page.locator(shows).first()).toBeVisible();
        found.push(...(await findings(page, screen)));
      }

      // The API cannot be reached: the page says so inside the same frame.
      await page.goto('about:blank');
      await page.route(stack.apiOrigin + '/**', (route) => route.abort());
      await page.goto('/sign-in');
      await expect(page.locator('.c-empty')).toBeVisible();
      found.push(...(await findings(page, 'server unreachable')));
      await page.unroute(stack.apiOrigin + '/**');

      await report(testInfo, found);
    });

    test('the workspace has no serious accessibility finding', async ({ page, context }, testInfo) => {
      const found: Found[] = [];
      const { owner, agencyId, connections } = await agencyInUse(testInfo);
      await signedInBrowser(context, owner);

      await page.goto('/');
      await ready(page);
      // The list is drawn with the state of each client: one connected, one with nothing yet.
      await expect(page.locator('main table .c-badge--success')).toBeVisible();
      found.push(...(await findings(page, 'clients')));

      await accountMenu(page).click();
      await expect(page.getByRole('menu')).toBeVisible();
      found.push(...(await findings(page, 'account menu')));
      await page.keyboard.press('Escape');

      await switcher(page).click();
      await expect(page.getByRole('menu')).toBeVisible();
      found.push(...(await findings(page, 'client and agency menu')));
      await page.keyboard.press('Escape');

      await pageAction(page).click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error')).toBeVisible();
      found.push(...(await findings(page, 'add-client dialog with an error')));
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();

      await page.goto(connections);
      await ready(page);
      await expect(page.locator('main .c-coverage')).toBeVisible();
      found.push(...(await findings(page, 'connections')));

      // The dialog with everything a provider may need: here the account holder's approval.
      await pageAction(page).click();
      await dialog(page).locator('input[type="radio"][value="synthetic_youtube"]').check();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error')).toBeVisible();
      found.push(...(await findings(page, 'connect dialog with an error')));
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();

      await page.locator('main .c-card__footer .c-btn--ghost').click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error')).toBeVisible();
      found.push(...(await findings(page, 'disconnect dialog with an error')));
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();

      // The sync dialog with older history chosen and no days typed (021-A1).
      await page.locator('main .c-card__footer .c-btn--secondary').click();
      await dialog(page).locator('input[type="radio"][value="backfill"]').check();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error')).toBeVisible();
      found.push(...(await findings(page, 'sync dialog with an error')));
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();

      await page.goto(`/agencies/${agencyId}/team`);
      await ready(page);
      await expect(page.locator('main table .c-btn--icon')).toBeVisible();
      found.push(...(await findings(page, 'members')));
      await page.locator('main table .c-btn--icon').click();
      await expect(page.getByRole('menu')).toBeVisible();
      found.push(...(await findings(page, 'member menu')));
      await page.getByRole('menuitem').first().click();
      await expect(dialog(page).locator('.a-grants')).toBeVisible();
      found.push(...(await findings(page, 'member access dialog')));
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();
      await page.locator('main table .c-btn--icon').click();
      await page.getByRole('menuitem').last().click();
      await expect(page.getByRole('alertdialog')).toBeVisible();
      found.push(...(await findings(page, 'pause dialog')));
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();
      await page.getByRole('tab').last().click();
      await expect(page.locator('main table .c-badge--info')).toBeVisible();
      found.push(...(await findings(page, 'invitations')));
      await pageAction(page).click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'invite dialog with errors')));
      await dialog(page).locator('.c-select').click();
      await expect(page.getByRole('listbox')).toBeVisible();
      found.push(...(await findings(page, 'role list')));
      await page.keyboard.press('Escape');
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();

      await page.goto(`/agencies/${agencyId}/keys`);
      await ready(page);
      await expect(page.locator('main .c-empty')).toBeVisible();
      found.push(...(await findings(page, 'keys, none yet')));
      await page.locator('main .c-empty .c-btn--primary').click();
      await dialog(page).locator('#key-name').fill('Reporting sheet');
      await dialog(page).locator('.a-grants input[type="checkbox"]').first().check();
      found.push(...(await findings(page, 'key dialog')));
      await dialogSubmit(page).click();
      await expect(page.locator('#issued-key')).toBeVisible();
      found.push(...(await findings(page, 'key shown once')));
      await dialog(page).locator('.c-dialog__footer .c-btn').click();
      await expect(page.locator('main table')).toBeVisible();
      found.push(...(await findings(page, 'keys')));

      await page.goto(`/agencies/${agencyId}/audit`);
      await ready(page);
      await expect(page.locator('main table tbody tr').first()).toBeVisible();
      found.push(...(await findings(page, 'audit log')));

      // The archived clients, with the dialog that archives one.
      await page.goto(`/agencies/${agencyId}/clients`);
      await ready(page);
      await page.locator('main .c-card__header .c-seg__item').last().click();
      await expect(page.locator('main .a-none')).toBeVisible();
      found.push(...(await findings(page, 'archived clients, none')));
      await page.locator('main .c-card__header .c-seg__item').first().click();
      await page.locator('main table .c-btn--icon').first().click();
      await page.getByRole('menuitem').last().click();
      await expect(page.getByRole('alertdialog')).toBeVisible();
      found.push(...(await findings(page, 'archive dialog')));
      await dialogSubmit(page).click();
      await expect(page.getByRole('alertdialog')).toBeHidden();
      await page.locator('main .c-card__header .c-seg__item').last().click();
      await expect(page.locator('main table tbody tr')).toHaveCount(1);
      found.push(...(await findings(page, 'archived clients')));

      // A page that does not exist for this person, inside the frame of the workspace.
      await page.goto(`/agencies/${agencyId}/clients/00000000-0000-4000-8000-000000000000/connections`);
      await expect(page.locator('main .c-empty')).toBeVisible();
      found.push(...(await findings(page, 'not found in the workspace')));

      // Agency settings (018-F): the plan, the branding profile with an error, and the closure dialog with an error.
      await page.goto(`/agencies/${agencyId}/settings`);
      await settled(page);
      await expect(page.locator('main table tbody tr')).toHaveCount(4);
      found.push(...(await findings(page, 'plan and usage')));
      await page.goto(`/agencies/${agencyId}/settings?tab=branding`);
      await settled(page);
      await submit(page).click();
      await expect(page.locator('main .c-field__error')).toBeVisible();
      found.push(...(await findings(page, 'branding with an error')));
      await page.goto(`/agencies/${agencyId}/settings?tab=closure`);
      await settled(page);
      found.push(...(await findings(page, 'close the agency')));
      await page.locator('main .c-btn--danger').click();
      await expect(page.getByRole('alertdialog')).toBeVisible();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error')).toBeVisible();
      found.push(...(await findings(page, 'close-agency dialog with an error')));
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();

      await page.goto('/account');
      await ready(page);
      found.push(...(await findings(page, 'account')));
      await page.locator('main .a-form button[type="submit"]').click();
      await expect(page.locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'account with errors')));

      await page.locator('.c-btn--danger-quiet').click();
      await expect(page.getByRole('alertdialog')).toBeVisible();
      found.push(...(await findings(page, 'close-account dialog')));
      await page.keyboard.press('Escape');
      await expect(dialog(page)).toBeHidden();

      // The page of a closing agency (B15), after a real closure request.
      await page.goto(`/agencies/${agencyId}/settings?tab=closure`);
      await settled(page);
      await page.locator('main .c-btn--danger').click();
      await dialog(page).locator('#closure-name').fill('Lumen Studio');
      await dialog(page).locator('#closure-password').fill(owner.password);
      await dialogSubmit(page).click();
      await expect(page.locator('.a-closing')).toBeVisible();
      await expect(page.locator('.a-closing .c-skel')).toHaveCount(0);
      found.push(...(await findings(page, 'closing agency')));

      await report(testInfo, found);
    });

    test('the collect pages have no serious accessibility finding', async ({ page, context }, testInfo) => {
      const found: Found[] = [];
      const owner = await registered(newPerson(testInfo));
      const agencyId = await withAgency(owner, 'Lumen Studio');
      const session = await signedIn(owner);
      const clientId = await withClient(session, agencyId, 'Olive & Thyme');
      await withCollectSetup(session, agencyId, clientId);
      await send('POST /auth/logout', undefined, session);
      await signedInBrowser(context, owner);
      const client = `/agencies/${agencyId}/clients/${clientId}`;
      const tab = (index: number) => page.getByRole('tab').nth(index);
      const cardAction = page.locator('main .c-card__header .c-btn--secondary');
      const rowMenu = page.locator('main table .c-btn--icon');
      const leave = async () => {
        await page.keyboard.press('Escape');
        await expect(dialog(page)).toBeHidden();
      };

      // Links, each tab, the panel that creates a link and the dialogs of its settings.
      await page.goto(`${client}/links`);
      await ready(page);
      await expect(page.locator('main table tbody tr')).toHaveCount(1);
      found.push(...(await findings(page, 'links')));
      await rowMenu.first().click();
      await expect(page.getByRole('menu')).toBeVisible();
      found.push(...(await findings(page, 'link menu')));
      await page.keyboard.press('Escape');
      await pageAction(page).click();
      await page.locator('main form button[type="submit"]').click();
      await expect(page.locator('main form .c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'new link panel with errors')));
      for (const [index, name] of [
        [1, 'campaigns'],
        [2, 'content'],
        [3, 'UTM templates'],
        [4, 'destination sites'],
      ] as const) {
        await tab(index).click();
        await expect(page.locator('main table tbody tr').first()).toBeVisible();
        found.push(...(await findings(page, name)));
      }
      await cardAction.click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'site dialog with an error')));
      await leave();
      await tab(5).click();
      await expect(page.locator('main table tbody tr').first()).toBeVisible();
      found.push(...(await findings(page, 'domains')));
      await rowMenu.first().click();
      await page.getByRole('menuitem').first().click();
      await expect(dialog(page).locator('#record-value')).toBeVisible();
      found.push(...(await findings(page, 'DNS record shown once')));
      await dialog(page).locator('.c-dialog__footer .c-btn').click();
      await expect(dialog(page)).toBeHidden();

      // Website tracking, with the dialogs of a source, a form and an erasure.
      await page.goto(`${client}/tracking`);
      await ready(page);
      await expect(page.locator('main table tbody tr').first()).toBeVisible();
      await expect(page.locator('main .a-figures')).toBeVisible();
      found.push(...(await findings(page, 'website tracking')));
      await cardAction.first().click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'new source dialog with errors')));
      await leave();
      await rowMenu.first().click();
      await page.getByRole('menuitem').first().click();
      await expect(dialog(page).locator('#install-code')).toBeVisible();
      found.push(...(await findings(page, 'install code')));
      await leave();
      await cardAction.nth(1).click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'form dialog with errors')));
      await leave();
      await cardAction.nth(2).click();
      await dialogSubmit(page).click();
      await expect(page.getByRole('alertdialog').locator('.c-field__error')).toBeVisible();
      found.push(...(await findings(page, 'erase dialog with an error')));
      await leave();

      // Integrations, each tab, with the dialogs that add something.
      await page.goto(`${client}/integrations`);
      await ready(page);
      await expect(page.locator('main article.c-card')).toBeVisible();
      found.push(...(await findings(page, 'payments')));
      await cardAction.first().click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'Paymob dialog with errors')));
      await leave();
      await tab(1).click();
      await expect(page.locator('main table tbody tr').first()).toBeVisible();
      await expect(page.locator('main .a-figures').first()).toBeVisible();
      found.push(...(await findings(page, 'bookings and CRM')));
      // 021-A4.1: the Calendly card comes first; its connect dialog is checked without leaving.
      await page.locator('section[aria-labelledby="calendly-title"] .c-card__header .c-btn--secondary').click();
      await expect(dialog(page)).toBeVisible();
      found.push(...(await findings(page, 'connect Calendly dialog')));
      await leave();
      await page.locator('section[aria-labelledby="integration-sources-title"] .c-card__header .c-btn--secondary').click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'source dialog with errors')));
      await leave();
      // 021-A3.1: the Forms tab and its Tally dialog.
      await tab(2).click();
      await expect(page.locator('main .c-card').first()).toBeVisible();
      found.push(...(await findings(page, 'forms')));
      await cardAction.first().click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'Tally dialog with errors')));
      await leave();
      await tab(3).click();
      await expect(page.locator('main table tbody tr').first()).toBeVisible();
      found.push(...(await findings(page, 'WhatsApp')));
      await cardAction.first().click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'number dialog with errors')));
      await leave();
      // 021-A5: the ManyChat tab, with no source and no referral, and its add dialog with errors.
      await tab(4).click();
      await expect(page.locator('main .a-figures').first()).toBeVisible();
      found.push(...(await findings(page, 'ManyChat')));
      await cardAction.first().click();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'ManyChat dialog with errors')));
      await leave();
      await tab(5).click();
      await expect(page.locator('main table tbody tr').first()).toBeVisible();
      found.push(...(await findings(page, 'Meta conversions')));
      await page.locator('main .c-card__header .c-btn--ghost').first().click();
      await expect(dialog(page)).toBeVisible();
      found.push(...(await findings(page, 'connect a dataset dialog')));
      await leave();

      await report(testInfo, found);
    });

    test('the analyze pages have no serious accessibility finding', async ({ page, context }, testInfo) => {
      const found: Found[] = [];
      const { owner, base, days } = await clientWithFacts(testInfo);
      await signedInBrowser(context, owner);
      for (const [path, name] of analyzePages) {
        await page.goto(at(base, path, days));
        await settled(page);
        found.push(...(await findings(page, name)));
      }

      // A chart read as a table, and its time running left to right in both languages (D-083).
      await page.goto(`${base}/content?${days}`);
      await settled(page);
      await expect(page.locator('main .c-chart-wrap').first()).toHaveAttribute('dir', 'ltr');
      await page.locator('main .a-series__head button').first().click();
      await expect(page.locator('main .a-series__table table')).toBeVisible();
      found.push(...(await findings(page, 'content chart as a table')));

      // The range choice, open, and the custom range with a problem.
      await page.locator('main .a-range .c-select').click();
      await expect(page.locator('[role="listbox"]')).toBeVisible();
      found.push(...(await findings(page, 'range choice')));
      await page.locator('[role="listbox"] [role="option"]').last().click();
      await page.locator('main .a-range input[type="date"]').first().fill('2026-09-01');
      await expect(page.locator('main .a-range .c-field__error')).toBeVisible();
      found.push(...(await findings(page, 'custom range with a problem')));

      // Reports (018-G): saving a report as an export, the export, the list of exports, the one that
      // is gone, the schedules and the schedule form with a problem.
      await page.goto(`${base}/revenue?${days}`);
      await settled(page);
      await page.locator('main .c-pagehead .c-btn--secondary').last().click();
      await expect(dialog(page)).toBeVisible();
      found.push(...(await findings(page, 'save-as-export dialog')));
      await dialogSubmit(page).click();
      await expect(dialog(page)).toBeHidden();
      await page.locator('main .c-banner--success a').click();
      await expect(page.locator('main .c-dl')).toBeVisible();
      found.push(...(await findings(page, 'export')));
      await page.goto(`${base}/reports`);
      await settled(page);
      await expect(page.locator('main table tbody tr')).toHaveCount(1);
      found.push(...(await findings(page, 'exports')));
      await page.locator('main table .c-btn--icon').last().click();
      await page.getByRole('menuitem').last().click();
      await expect(page.getByRole('alertdialog')).toBeVisible();
      found.push(...(await findings(page, 'revoke dialog')));
      await dialogSubmit(page).click();
      await expect(page.getByRole('alertdialog')).toBeHidden();
      await page.locator('main table .c-btn--icon').last().click();
      await page.getByRole('menuitem').first().click();
      await expect(page.locator('main .a-gone')).toBeVisible();
      found.push(...(await findings(page, 'export that is gone')));
      await page.goto(`${base}/reports?tab=schedules`);
      await settled(page);
      found.push(...(await findings(page, 'schedules, none')));
      await pageAction(page).click();
      await expect(dialog(page)).toBeVisible();
      await dialogSubmit(page).click();
      await expect(dialog(page).locator('.c-field__error').first()).toBeVisible();
      found.push(...(await findings(page, 'schedule form with a problem')));
      await report(testInfo, found);
    });

    test('the first-agency screen has no serious accessibility finding', async ({ page, context }, testInfo) => {
      const newcomer = await registered(newPerson(testInfo));
      await signedInBrowser(context, newcomer);
      await page.goto('/welcome');
      await ready(page);
      const found = await findings(page, 'first agency');
      await page.goto('/account');
      await ready(page);
      found.push(...(await findings(page, 'account without an agency')));
      await report(testInfo, found);
    });
  });
}

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('sign-in and the workspace have no serious accessibility finding', async ({ page, context }, testInfo) => {
    const found: Found[] = [];
    await page.goto('/sign-in');
    await ready(page);
    found.push(...(await findings(page, 'sign-in at 390')));

    const { owner, connections } = await agencyInUse(testInfo);
    await signedInBrowser(context, owner);
    await page.goto('/');
    await ready(page);
    await expect(page.locator('.c-tabbar')).toBeVisible();
    await expect(page.locator('main table .c-badge--success')).toBeVisible();
    found.push(...(await findings(page, 'clients at 390')));
    const overflowing = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(await overflowing()).toBeLessThanOrEqual(0);

    await page.goto(connections);
    await ready(page);
    await expect(page.locator('main .c-coverage')).toBeVisible();
    found.push(...(await findings(page, 'connections at 390')));
    expect(await overflowing()).toBeLessThanOrEqual(0);
    await pageAction(page).click();
    await expect(dialog(page)).toBeVisible();
    found.push(...(await findings(page, 'connect dialog at 390')));
    await page.keyboard.press('Escape');
    await expect(dialog(page)).toBeHidden();
    await page.locator('main .c-card__footer .c-btn--secondary').click();
    await dialog(page).locator('input[type="radio"][value="backfill"]').check();
    await expect(dialog(page).locator('input#sync-days')).toBeVisible();
    found.push(...(await findings(page, 'sync dialog at 390')));
    expect(await overflowing(), 'sync dialog at 390').toBeLessThanOrEqual(0);
    await page.keyboard.press('Escape');

    // The pages of the Collect group fit a phone as well.
    const clientPath = connections.replace(/\/connections$/, '');
    for (const [path, name] of [
      ['/links', 'links at 390'],
      ['/tracking', 'website tracking at 390'],
      ['/integrations', 'integrations at 390'],
    ] as const) {
      await page.goto(clientPath + path);
      await ready(page);
      await expect(page.locator('main .c-card').first()).toBeVisible();
      found.push(...(await findings(page, name)));
      expect(await overflowing(), name).toBeLessThanOrEqual(0);
    }

    // 021-A2: the installation dialog with its checks and guides fits a phone.
    await page.goto(clientPath + '/tracking');
    await ready(page);
    await page.getByRole('button', { name: 'New source' }).click();
    await dialog(page).locator('#source-name').fill('Phone site');
    await dialog(page).locator('#source-sites').fill('https://phone.example.test');
    await dialog(page).locator('#source-notice').fill('A synthetic notice for a phone check.');
    await dialogSubmit(page).click();
    await expect(dialog(page).locator('#install-code')).toBeVisible();
    found.push(...(await findings(page, 'install checks at 390')));
    expect(await overflowing(), 'install checks at 390').toBeLessThanOrEqual(0);
    expect(
      await dialog(page).evaluate((element) => element.scrollWidth - element.clientWidth),
      'install checks dialog at 390',
    ).toBeLessThanOrEqual(0);
    await page.keyboard.press('Escape');
    await expect(dialog(page)).toBeHidden();
    await page.goto('/account');
    await ready(page);
    found.push(...(await findings(page, 'account at 390')));

    // Nothing spills past the edge of a narrow screen.
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await report(testInfo, found);
  });

  test('the analyze pages fit a phone, and More opens the rest of the client', async ({ page, context }, testInfo) => {
    const found: Found[] = [];
    const { owner, base, days } = await clientWithFacts(testInfo);
    await signedInBrowser(context, owner);
    const overflowing = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    for (const [path, name] of analyzePages) {
      await page.goto(at(base, path, days));
      await settled(page);
      found.push(...(await findings(page, `${name} at 390`)));
      expect(await overflowing(), name).toBeLessThanOrEqual(0);
    }
    await page.locator('.c-tabbar button').click();
    await expect(page.locator('[role="menu"]')).toBeVisible();
    found.push(...(await findings(page, 'more menu at 390')));
    await page.keyboard.press('Escape');
    // Reports (018-G) and Agency settings (018-F) fit a phone too.
    await page.goto(`${base}/reports`);
    await settled(page);
    found.push(...(await findings(page, 'reports at 390')));
    expect(await overflowing(), 'reports').toBeLessThanOrEqual(0);
    const settings = `${base.split('/clients/')[0]}/settings`;
    for (const [query, name] of [['', 'plan and usage'], ['?tab=branding', 'branding'], ['?tab=closure', 'close the agency']] as const) {
      await page.goto(`${settings}${query}`);
      await settled(page);
      found.push(...(await findings(page, `${name} at 390`)));
      expect(await overflowing(), name).toBeLessThanOrEqual(0);
    }
    await report(testInfo, found);
  });
});
