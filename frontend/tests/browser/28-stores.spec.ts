import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { newPerson, registered, signedIn, signedInBrowser, withAgency } from './support/people.ts';
import {
  answerAtProvider,
  changeStandInWooOrder,
  defineStandInSallaStore,
  defineStandInStore,
  defineStandInWooStore,
  defineStandInZidStore,
  standInSallaStore,
  standInStore,
  standInWooStore,
  standInWooWebhook,
  standInZidStore,
  withClient,
  withPaymobSource,
  workerPass,
} from './support/tenants.ts';

// A store (specification 021-B1.1, D-118) on the real API of the disposable stack: an owner
// connects a stand-in Shopify store by its address, chooses who records each payment method
// (with the overlap question of A1 in both orders), reads the counted, declared and held
// amounts, sees that the store's history is limited (A2), and disconnects it with the erasure
// wording of A4. A second journey connects a stand-in WooCommerce store by its HTTPS address
// (021-B1.2, D-127 WB-1 and WB-2), counts cash on delivery once paid (D-141 (3)) and uses the
// optional order webhook. A third connects a stand-in Salla store, which needs no address, and
// reads that its orders are recorded without counting while posting is gated (021-B2.1,
// D-141 (4)). A fourth does the same with a stand-in Zid store, whose type Zid does not state
// (021-B2.2, D-145). The stand-in stores contact nobody, and every value is synthetic.

const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]['page'];

async function axe(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).withTags(rules).analyze();
  return violations.map((violation) => `${violation.impact ?? 'unknown'} ${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`);
}

/** Runs worker passes until one finds nothing to read, at most ten. */
function drainWorker(): void {
  for (let pass = 0; pass < 10; pass += 1) {
    if (Object.keys(workerPass().sync ?? {}).length === 0) return;
  }
}

test('an owner connects a store, chooses who records its payments, and disconnects it', async ({ page }, testInfo) => {
  test.setTimeout(240_000);
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  // The client already receives Paymob payments: giving a method to the store asks first (A1).
  await withPaymobSource(session, agencyId, clientId, 'Online shop');
  const store = standInStore('Olive & Thyme Store');
  // Unique numbers for this run: the stand-in keeps every order it was given.
  const at = `1${String(Date.now()).slice(-9)}`;
  defineStandInStore(store, [
    { id: `${at}01`, transactions: [{ id: `${at}11`, gateway: 'shopify_payments', amount: '1500.00', hours: 96 }] },
    {
      id: `${at}02`,
      transactions: [
        { id: `${at}12`, gateway: 'shopify_payments', amount: '500.00', hours: 72 },
        { id: `${at}13`, gateway: 'shopify_payments', amount: '200.00', kind: 'REFUND', parent: `${at}12`, hours: 60 },
      ],
    },
    { id: `${at}03`, transactions: [{ id: `${at}14`, gateway: 'cash_on_delivery', amount: '300.00', manual: true, hours: 50 }] },
    { id: `${at}04`, transactions: [{ id: `${at}15`, gateway: 'shopify_payments', amount: '999.00', test: true, hours: 48 }] },
  ]);
  await signedInBrowser(page.context(), owner);
  const client = `/agencies/${agencyId}/clients/${clientId}`;
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Sample Shopify store' }) });
  const payments = card.getByRole('region', { name: 'Payments' });
  const row = (method: string) => payments.getByRole('row').filter({ has: page.getByText(method, { exact: true }) });

  await test.step('the store is named by its address, and the browser comes back connected', async () => {
    await page.goto(`${client}/connections`);
    await answerAtProvider(page, store);
    await page.getByRole('button', { name: 'Connect account' }).click();
    const dialog = page.getByRole('dialog', { name: 'Connect an account' });
    await dialog.getByRole('radio', { name: /^Sample Shopify store/ }).check();
    const address = dialog.getByRole('textbox', { name: 'Store address' });
    await address.fill('olive-thyme.example');
    await dialog.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(
      dialog.getByText("Enter the store's myshopify address, such as your-store.myshopify.com, shown in Shopify under Settings, Domains. A custom domain cannot be used here."),
    ).toBeVisible();
    // D-124: the admin address of the store is taken as its myshopify address.
    await address.fill(`https://admin.shopify.com/store/${store.account.replace('.myshopify.com', '').toUpperCase()}/orders`);
    await dialog.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(page.getByText('The account is connected.')).toBeVisible({ timeout: 30_000 });
    await expect(card.getByText('For testing', { exact: true })).toBeVisible();
    await expect(card.getByText('Olive & Thyme Store')).toBeVisible();
  });

  await test.step('the first read keeps every payment, and counts none until a method is chosen', async () => {
    drainWorker();
    await page.reload();
    await expect(payments.getByText('4 payments wait for a choice')).toBeVisible({ timeout: 20_000 });
    // Shopify grants only the recent orders without its approval of read_all_orders (A2).
    await expect(card.getByText('History limited to 60 days')).toBeVisible();
    await expect(payments.getByText('Sales waiting for a choice').locator('xpath=following-sibling::dd[1]')).toContainText('2,300.00');
    await expect(payments.getByText('Refunds waiting for a choice').locator('xpath=following-sibling::dd[1]')).toContainText('200.00');
    await expect(payments.getByText('Test payments').locator('xpath=following-sibling::dd[1]')).toHaveText('1');
    await expect(row('cash_on_delivery')).toContainText('Manual method, such as cash on delivery');
  });

  await test.step('giving the store its own payments asks whether they also reach Paymob (A1)', async () => {
    await row('shopify_payments').getByRole('button', { name: 'Choose who records shopify_payments' }).click();
    const dialog = page.getByRole('dialog', { name: 'Who records shopify_payments?' });
    await expect(dialog.getByRole('radio', { name: /^Shopify records these payments/ })).toBeChecked();
    await expect(dialog.getByText('Once a payment of this method is counted, this choice can no longer be changed.')).toBeVisible();
    expect(await axe(page)).toEqual([]);
    await dialog.getByRole('button', { name: 'Save choice' }).click();
    await expect(dialog.getByText('Tick the box to confirm.')).toBeVisible();
    await dialog.getByRole('checkbox', { name: "The payments of this method do not also reach the client's payment source" }).check();
    await dialog.getByRole('button', { name: 'Save choice' }).click();
    await expect(dialog).toBeHidden();

    drainWorker();
    await page.reload();
    await expect(payments.getByText('Counted sales').locator('xpath=following-sibling::dd[1]')).toContainText('2,000.00', { timeout: 20_000 });
    await expect(payments.getByText('Counted refunds and voids').locator('xpath=following-sibling::dd[1]')).toContainText('200.00');
    await expect(row('shopify_payments')).toContainText('Final');
    await expect(row('shopify_payments').getByRole('button')).toHaveCount(0);
    await expect(payments.getByText('1 payment waits for a choice')).toBeVisible();
  });

  await test.step('cash on delivery is declared, not verified', async () => {
    await row('cash_on_delivery').getByRole('button', { name: 'Choose who records cash_on_delivery' }).click();
    const dialog = page.getByRole('dialog', { name: 'Who records cash_on_delivery?' });
    await dialog.getByRole('checkbox', { name: "The payments of this method do not also reach the client's payment source" }).check();
    await dialog.getByRole('button', { name: 'Save choice' }).click();
    await expect(dialog).toBeHidden();
    drainWorker();
    await page.reload();
    await expect(payments.getByText('Declared sales').locator('xpath=following-sibling::dd[1]')).toContainText('300.00', { timeout: 20_000 });
    await expect(payments.getByText(/waits? for a choice/)).toHaveCount(0);
  });

  await test.step('a payment source added later asks the same question in the other order (A1)', async () => {
    await page.goto(`${client}/integrations?tab=payments`);
    await page.getByRole('button', { name: 'Add Paymob source' }).click();
    const dialog = page.getByRole('dialog', { name: 'Add Paymob source' });
    await dialog.getByLabel('Name').fill('Second shop');
    await dialog.getByLabel('HMAC secret').fill(`hmac-${at}-synthetic-secret`);
    await dialog.getByLabel('Live integration IDs').fill('4567891');
    await dialog.getByRole('button', { name: 'Add source' }).click();
    const box = dialog.getByRole('checkbox', { name: 'The payments this source receives are not also recorded by the store' });
    await expect(box).toBeVisible();
    await expect(dialog.getByText(/If this source receives the same payments, each sale would be counted twice/)).toBeVisible();
    await box.check();
    await dialog.getByRole('button', { name: 'Add source' }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByRole('heading', { name: 'Second shop', level: 3 })).toBeVisible();
  });

  await test.step('revenue counts the store once, and says that its history is limited (A2)', async () => {
    await page.goto(`${client}/revenue`);
    await expect(page.getByText("A store's history is limited")).toBeVisible({ timeout: 20_000 });
    // The note names the store as Shopify names it.
    await expect(page.getByText('Shopify lets Connect read only the last 60 days of Olive & Thyme Store. Refunds or captures of older orders may be missing from these figures.')).toBeVisible();
    const verified = page.getByRole('region', { name: 'Revenue blocks' }).getByRole('article').filter({ has: page.getByRole('heading', { name: 'Verified payments' }) });
    await expect(verified).toContainText('1,800.00');
  });

  await test.step('the store card has no accessibility finding, in light, dark and Arabic', async () => {
    await page.goto(`${client}/connections`);
    await expect(payments.getByText('Counted sales')).toBeVisible({ timeout: 20_000 });
    const found: string[] = [...(await axe(page))];
    for (const [language, theme] of [
      ['en', 'dark'],
      ['ar', 'light'],
    ] as const) {
      await page.evaluate((chosen) => {
        window.localStorage.setItem('connect.language', chosen.language);
        window.localStorage.setItem('connect.theme', chosen.theme);
      }, { language, theme });
      await page.reload();
      await expect(page.locator('main table').first()).toBeVisible({ timeout: 20_000 });
      found.push(...(await axe(page)));
    }
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    await page.reload();
    expect(found).toEqual([]);
  });

  await test.step('disconnecting says that the sales and refunds are erased, and they are (A4)', async () => {
    await card.getByRole('button', { name: 'Disconnect' }).click();
    const dialog = page.getByRole('alertdialog', { name: 'Disconnect Sample Shopify store (Olive & Thyme Store)?' });
    await expect(
      dialog.getByText(
        "Connect stops reading this store now and erases the store's sales and refunds from Connect, then recalculates attribution without them. Reports will no longer include them. This cannot be undone.",
      ),
    ).toBeVisible();
    await dialog.getByRole('checkbox', { name: 'I understand that this cannot be undone' }).check();
    await dialog.getByRole('button', { name: 'Disconnect' }).click();
    await expect(card.getByText('Disconnecting', { exact: true })).toBeVisible();
    expect(workerPass().teardown).toMatchObject({ disconnected: 1 });

    await page.goto(`${client}/revenue`);
    await expect(page.getByRole('heading', { name: 'Revenue', level: 1 })).toBeVisible();
    const verified = page.getByRole('region', { name: 'Revenue blocks' }).getByRole('article').filter({ has: page.getByRole('heading', { name: 'Verified payments' }) });
    await expect(verified).toBeVisible({ timeout: 20_000 });
    await expect(verified).not.toContainText('1,800.00');
    await expect(page.getByText("A store's history is limited")).toHaveCount(0);
  });
});

test('an owner connects a WooCommerce store by its address, uses its order webhook, and disconnects it', async ({ page }, testInfo) => {
  test.setTimeout(240_000);
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  const store = standInWooStore('Olive & Thyme Shop');
  defineStandInWooStore(store, [
    { id: 101, status: 'completed', total: '1000.00', gateway: 'stripe', paid: true, hours: 30 },
    { id: 102, status: 'completed', total: '300.00', gateway: 'cod', paid: true, hours: 28 },
    // Cash on delivery not collected yet: nothing counts until the store records it as paid.
    { id: 103, status: 'processing', total: '250.00', gateway: 'cod', hours: 26 },
    { id: 104, status: 'processing', total: '150.00', gateway: 'bacs', paid: true, hours: 24 },
  ]);
  await signedInBrowser(page.context(), owner);
  const client = `/agencies/${agencyId}/clients/${clientId}`;
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Sample WooCommerce store' }) });
  const payments = card.getByRole('region', { name: 'Payments' });
  const webhook = payments.getByRole('region', { name: 'Order webhook (optional)' });
  const row = (method: string) => payments.getByRole('row').filter({ has: page.getByText(method, { exact: true }) });
  let delivery = '';
  let secret = '';

  await test.step('the store is named by its HTTPS address, and the browser comes back connected', async () => {
    await page.goto(`${client}/connections`);
    await answerAtProvider(page, store);
    await page.getByRole('button', { name: 'Connect account' }).click();
    const dialog = page.getByRole('dialog', { name: 'Connect an account' });
    await dialog.getByRole('radio', { name: /^Sample WooCommerce store/ }).check();
    const address = dialog.getByRole('textbox', { name: 'Store address' });
    await address.fill(store.account.replace('https://', 'http://'));
    await dialog.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(dialog.getByText(/Enter the store's address starting with https:/)).toBeVisible();
    // The address as a person may paste it: the scheme and host in capitals, the default port and a final slash.
    const { host, pathname } = new URL(store.account);
    await address.fill(`HTTPS://${host.toUpperCase()}:443${pathname}/`);
    await dialog.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(page.getByText('The account is connected.')).toBeVisible({ timeout: 30_000 });
    await expect(card.getByText('Olive & Thyme Shop')).toBeVisible();
  });

  await test.step('cash on delivery counts once paid, and a bank transfer is declared', async () => {
    drainWorker();
    await page.reload();
    await expect(payments.getByText(/wait for a choice/)).toBeVisible({ timeout: 20_000 });
    for (const method of ['stripe', 'cod', 'bacs']) {
      await row(method).getByRole('button', { name: `Choose who records ${method}` }).click();
      const dialog = page.getByRole('dialog', { name: `Who records ${method}?` });
      await dialog.getByRole('button', { name: 'Save choice' }).click();
      await expect(dialog).toBeHidden();
    }
    drainWorker();
    await page.reload();
    await expect(payments.getByText('Counted sales').locator('xpath=following-sibling::dd[1]')).toContainText('1,300.00', { timeout: 20_000 });
    await expect(payments.getByText('Declared sales').locator('xpath=following-sibling::dd[1]')).toContainText('150.00');
    await expect(row('cod')).toContainText('Cash on delivery: counted once the order is completed and the store records it as paid');
    await expect(row('bacs')).toContainText('Manual method, such as a bank transfer or a cheque: declared, not verified');
    await expect(webhook.getByText('Off', { exact: true })).toBeVisible();
  });

  await test.step('the webhook secret is shown once, with the delivery URL and the four topics', async () => {
    await webhook.getByRole('button', { name: 'Set up the webhook' }).click();
    const dialog = page.getByRole('dialog', { name: 'Set up the order webhook in WooCommerce' });
    secret = await dialog.getByRole('textbox', { name: 'Secret' }).inputValue();
    delivery = await dialog.getByRole('textbox', { name: 'Delivery URL' }).inputValue();
    expect(secret.length).toBeGreaterThanOrEqual(32);
    expect(delivery).toMatch(/\/connectors\/webhooks\/woocommerce\/[0-9a-f-]{36}$/);
    for (const topic of ['order.created', 'order.deleted', 'order.restored', 'order.updated']) await expect(dialog.getByText(topic, { exact: true })).toBeVisible();
    expect(await axe(page)).toEqual([]);
    await dialog.getByRole('button', { name: 'I have copied it' }).click();
    await expect(dialog).toBeHidden();
    await expect(webhook.getByText('On', { exact: true })).toBeVisible();
  });

  await test.step('a signed delivery brings the collected cash-on-delivery order in without waiting for the hourly read', async () => {
    changeStandInWooOrder(store, 103, { status: 'completed', paid: true });
    expect(standInWooWebhook(store, delivery, 'order.updated', 103, secret)).toBe(200);
    drainWorker();
    await page.reload();
    await expect(payments.getByText('Counted sales').locator('xpath=following-sibling::dd[1]')).toContainText('1,550.00', { timeout: 20_000 });
  });

  await test.step('the store card has no accessibility finding, in light and in Arabic dark', async () => {
    const found: string[] = [...(await axe(page))];
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'ar');
      window.localStorage.setItem('connect.theme', 'dark');
    });
    await page.reload();
    await expect(page.locator('main table').first()).toBeVisible({ timeout: 20_000 });
    found.push(...(await axe(page)));
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    await page.reload();
    expect(found).toEqual([]);
  });

  await test.step('turning the webhook off refuses the old secret, and the hourly reads continue', async () => {
    await webhook.getByRole('button', { name: 'Turn off the webhook' }).click();
    const dialog = page.getByRole('alertdialog', { name: 'Turn off the order webhook?' });
    await dialog.getByRole('button', { name: 'Turn off the webhook' }).click();
    await expect(dialog).toBeHidden();
    await expect(webhook.getByText('Off', { exact: true })).toBeVisible();
    expect(standInWooWebhook(store, delivery, 'order.updated', 103, secret)).toBe(401);
  });

  await test.step('disconnecting says where to revoke the read key, and erases the store', async () => {
    await card.getByRole('button', { name: 'Disconnect' }).click();
    const dialog = page.getByRole('alertdialog', { name: 'Disconnect Sample WooCommerce store (Olive & Thyme Shop)?' });
    await expect(dialog.getByText(/Revoke it in WordPress under WooCommerce, Settings, Advanced, REST API/)).toBeVisible();
    await dialog.getByRole('checkbox', { name: 'I understand that this cannot be undone' }).check();
    await dialog.getByRole('button', { name: 'Disconnect' }).click();
    await expect(card.getByText('Disconnecting', { exact: true })).toBeVisible();
    expect(workerPass().teardown).toMatchObject({ disconnected: 1 });
  });
});

test('an owner connects a Salla store, whose orders are recorded and not counted, and disconnects it', async ({ page }, testInfo) => {
  test.setTimeout(240_000);
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  const store = standInSallaStore('Olive & Thyme Salla');
  defineStandInSallaStore(store, 'live', [
    { id: 101, hours: 30 },
    { id: 102, hours: 20, method: 'cod' },
    { id: 103, hours: 10, method: 'tabby_installment' },
  ]);
  await signedInBrowser(page.context(), owner);
  const client = `/agencies/${agencyId}/clients/${clientId}`;
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Sample Salla store' }) });
  const payments = card.getByRole('region', { name: 'Payments' });
  const term = (name: string) => payments.getByText(name, { exact: true }).locator('xpath=following-sibling::dd[1]');

  await test.step('the store needs no address, and the browser comes back connected', async () => {
    await page.goto(`${client}/connections`);
    await answerAtProvider(page, store);
    await page.getByRole('button', { name: 'Connect account' }).click();
    const dialog = page.getByRole('dialog', { name: 'Connect an account' });
    await dialog.getByRole('radio', { name: /^Sample Salla store/ }).check();
    await expect(dialog.getByRole('textbox')).toHaveCount(0);
    await dialog.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(page.getByText('The account is connected.')).toBeVisible({ timeout: 30_000 });
    await expect(card.getByText('Olive & Thyme Salla')).toBeVisible();
  });

  await test.step('the orders are recorded without counting, and the store is named by its ID and type', async () => {
    drainWorker();
    await page.reload();
    await expect(payments.getByText("This store's orders are not counted yet")).toBeVisible({ timeout: 20_000 });
    await expect(term('Store ID')).toHaveText(store.account);
    await expect(term('Store type')).toHaveText('Live store');
    await expect(term('Orders recorded while counting is on hold')).toHaveText('2');
    await expect(term('Not supported yet')).toHaveText('1');
    await expect(payments.getByRole('table')).toHaveCount(0);
    await expect(payments.getByText('Counted sales')).toHaveCount(0);
  });

  await test.step('the store card has no accessibility finding, in light and in Arabic dark', async () => {
    const found: string[] = [...(await axe(page))];
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'ar');
      window.localStorage.setItem('connect.theme', 'dark');
    });
    await page.reload();
    await expect(page.getByText('طلبات هذا المتجر لا تُحتسب بعد')).toBeVisible({ timeout: 20_000 });
    found.push(...(await axe(page)));
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    await page.reload();
    expect(found).toEqual([]);
  });

  await test.step('disconnecting says to remove the app in Salla, and erases the store', async () => {
    // The panel and the coverage load after the reload and move the card's buttons: wait for both first.
    await expect(term('Store type')).toHaveText('Live store', { timeout: 20_000 });
    await expect(card.getByText('Fresh', { exact: true })).toBeVisible();
    await card.getByRole('button', { name: 'Disconnect' }).click();
    const dialog = page.getByRole('alertdialog', { name: 'Disconnect Sample Salla store (Olive & Thyme Salla)?' });
    await expect(dialog.getByText("Connect's app stays installed in the store. Remove it in Salla to end its access.")).toBeVisible();
    await dialog.getByRole('checkbox', { name: 'I understand that this cannot be undone' }).check();
    await dialog.getByRole('button', { name: 'Disconnect' }).click();
    await expect(card.getByText('Disconnecting', { exact: true })).toBeVisible();
    expect(workerPass().teardown).toMatchObject({ disconnected: 1 });
  });
});

test('an owner connects a Zid store, whose orders are recorded and not counted, and disconnects it', async ({ page }, testInfo) => {
  test.setTimeout(240_000);
  const owner = await registered(newPerson(testInfo));
  const agencyId = await withAgency(owner, 'Lumen Studio');
  const session = await signedIn(owner);
  const clientId = await withClient(session, agencyId, 'Olive & Thyme');
  const store = standInZidStore('Olive & Thyme Zid');
  defineStandInZidStore(store, [
    { id: 201, hours: 20 },
    { id: 202, hours: 12, method: 'zid_cod', status: 'pending' },
    { id: 203, hours: 6, method: 'a_new_gateway' },
  ]);
  await signedInBrowser(page.context(), owner);
  const client = `/agencies/${agencyId}/clients/${clientId}`;
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Sample Zid store' }) });
  const payments = card.getByRole('region', { name: 'Payments' });
  const term = (name: string) => payments.getByText(name, { exact: true }).locator('xpath=following-sibling::dd[1]');

  await test.step('the store needs no address, and the browser comes back connected', async () => {
    await page.goto(`${client}/connections`);
    await answerAtProvider(page, store);
    await page.getByRole('button', { name: 'Connect account' }).click();
    const dialog = page.getByRole('dialog', { name: 'Connect an account' });
    await dialog.getByRole('radio', { name: /^Sample Zid store/ }).check();
    await expect(dialog.getByRole('textbox')).toHaveCount(0);
    await dialog.getByRole('button', { name: 'Continue to the provider' }).click();
    await expect(page.getByText('The account is connected.')).toBeVisible({ timeout: 30_000 });
    await expect(card.getByText('Olive & Thyme Zid')).toBeVisible();
  });

  await test.step('the orders are recorded without counting, and the type is not stated', async () => {
    drainWorker();
    await page.reload();
    await expect(payments.getByText("This store's orders are not counted yet")).toBeVisible({ timeout: 20_000 });
    await expect(term('Store ID')).toHaveText(store.account);
    await expect(term('Store type')).toHaveText('Not stated');
    await expect(term('Orders recorded while counting is on hold')).toHaveText('2');
    await expect(term('Not supported yet')).toHaveText('1');
    await expect(payments.getByRole('table')).toHaveCount(0);
    await expect(payments.getByText('Counted sales')).toHaveCount(0);
  });

  await test.step('the store card has no accessibility finding, in light and in Arabic dark', async () => {
    await expect(card.getByText('Fresh', { exact: true })).toBeVisible({ timeout: 20_000 });
    const found: string[] = [...(await axe(page))];
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'ar');
      window.localStorage.setItem('connect.theme', 'dark');
    });
    await page.reload();
    await expect(page.getByText('طلبات هذا المتجر لا تُحتسب بعد')).toBeVisible({ timeout: 20_000 });
    found.push(...(await axe(page)));
    await page.evaluate(() => {
      window.localStorage.setItem('connect.language', 'en');
      window.localStorage.setItem('connect.theme', 'light');
    });
    await page.reload();
    expect(found).toEqual([]);
  });

  await test.step('disconnecting says to remove the app in Zid, and erases the store', async () => {
    await expect(term('Store type')).toHaveText('Not stated', { timeout: 20_000 });
    await expect(card.getByText('Fresh', { exact: true })).toBeVisible();
    await card.getByRole('button', { name: 'Disconnect' }).click();
    const dialog = page.getByRole('alertdialog', { name: 'Disconnect Sample Zid store (Olive & Thyme Zid)?' });
    await expect(dialog.getByText("Connect's app stays installed in the store. Remove it in Zid to end its access.")).toBeVisible();
    await dialog.getByRole('checkbox', { name: 'I understand that this cannot be undone' }).check();
    await dialog.getByRole('button', { name: 'Disconnect' }).click();
    await expect(card.getByText('Disconnecting', { exact: true })).toBeVisible();
    expect(workerPass().teardown).toMatchObject({ disconnected: 1 });
  });
});
