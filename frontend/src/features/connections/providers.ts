import type { ConnectionProviderItem, ProviderFamily } from '@/api/connections';
import { syntheticProvidersEnabled } from '@/app/config';
import type { MessageId } from '@/i18n';

type Glyph = 'instagram' | 'youtube' | 'meta';
type AccountKind = NonNullable<ConnectionProviderItem['requirements']['account']>;

/** The field a connect request names an account with: an ad account or dataset number, or a store's address. */
export interface AccountField {
  label: MessageId;
  hint: MessageId;
  pattern: RegExp;
  error: MessageId;
  text?: boolean;
  maxLength?: number;
  /** Turns what the person typed into the value the API takes; the pattern then checks it. */
  normalize?: (value: string) => string;
  /** How much the field takes while typing, when a pasted form is longer than the value it becomes. */
  typedMaxLength?: number;
}

/**
 * How Connect shows one provider: its name, what it reads in one sentence, its mark and the
 * family of its data. Which providers are offered, whether they can be connected and what a
 * connect needs come from the API's provider catalog (021-H1); this is only their presentation.
 */
export interface Presentation {
  name: MessageId;
  reads: MessageId;
  /** The provider's own mark. A provider without one is drawn with a plain icon. */
  glyph: Glyph | null;
  family: ProviderFamily;
  /** A stand-in used for development and the browser journeys. It contacts nobody. */
  synthetic: boolean;
}

const presentations: Record<string, Presentation> = {
  instagram: { name: 'provider.instagram', reads: 'provider.instagram.reads', glyph: 'instagram', family: 'social', synthetic: false },
  youtube: { name: 'provider.youtube', reads: 'provider.youtube.reads', glyph: 'youtube', family: 'social', synthetic: false },
  meta_ads: { name: 'provider.meta_ads', reads: 'provider.meta_ads.reads', glyph: 'meta', family: 'advertising', synthetic: false },
  meta_capi: { name: 'provider.meta_capi', reads: 'provider.meta_capi.reads', glyph: 'meta', family: 'conversions', synthetic: false },
  shopify: { name: 'provider.shopify', reads: 'provider.shopify.reads', glyph: null, family: 'commerce', synthetic: false },
  synthetic: { name: 'provider.synthetic', reads: 'provider.synthetic.reads', glyph: null, family: 'test', synthetic: true },
  synthetic_instagram: { name: 'provider.synthetic_instagram', reads: 'provider.synthetic.reads', glyph: 'instagram', family: 'social', synthetic: true },
  synthetic_youtube: { name: 'provider.synthetic_youtube', reads: 'provider.synthetic.reads', glyph: 'youtube', family: 'social', synthetic: true },
  synthetic_meta_ads: { name: 'provider.synthetic_meta_ads', reads: 'provider.synthetic.reads', glyph: 'meta', family: 'advertising', synthetic: true },
  synthetic_meta_capi: { name: 'provider.synthetic_meta_capi', reads: 'provider.synthetic.reads', glyph: 'meta', family: 'conversions', synthetic: true },
  synthetic_shopify: { name: 'provider.synthetic_shopify', reads: 'provider.synthetic.reads', glyph: null, family: 'commerce', synthetic: true },
  // 021-IG-P (D-122): the agency's reader of public Instagram profiles, which holds no data of its own.
  instagram_public: { name: 'provider.instagram_public', reads: 'provider.instagram_public.reads', glyph: 'instagram', family: 'public', synthetic: false },
  synthetic_instagram_public: {
    name: 'provider.synthetic_instagram_public',
    reads: 'provider.synthetic.reads',
    glyph: 'instagram',
    family: 'public',
    synthetic: true,
  },
  // 021-A3.2 (D-122 WA-2): a Typeform account, on whose chosen forms Connect registers a webhook.
  typeform: { name: 'provider.typeform', reads: 'provider.typeform.reads', glyph: null, family: 'forms', synthetic: false },
  synthetic_typeform: { name: 'provider.synthetic_typeform', reads: 'provider.synthetic.reads', glyph: null, family: 'forms', synthetic: true },
  // 021-A4.1 (D-122 WA-4): a Calendly user, on whose bookings Connect creates a webhook subscription.
  calendly: { name: 'provider.calendly', reads: 'provider.calendly.reads', glyph: null, family: 'bookings', synthetic: false },
  synthetic_calendly: { name: 'provider.synthetic_calendly', reads: 'provider.synthetic.reads', glyph: null, family: 'bookings', synthetic: true },
  // 021-A4.2 (D-122 WA-5): a HighLevel sub-account, whose opportunities and appointments Connect reads when HighLevel reports a change.
  gohighlevel: { name: 'provider.gohighlevel', reads: 'provider.gohighlevel.reads', glyph: null, family: 'crm', synthetic: false },
  synthetic_gohighlevel: { name: 'provider.synthetic_gohighlevel', reads: 'provider.synthetic.reads', glyph: null, family: 'crm', synthetic: true },
  // 021-B1.2 (D-127 WB-1): a WooCommerce store, named by its address, which posts Connect a read key.
  woocommerce: { name: 'provider.woocommerce', reads: 'provider.woocommerce.reads', glyph: null, family: 'commerce', synthetic: false },
  synthetic_woocommerce: { name: 'provider.synthetic_woocommerce', reads: 'provider.synthetic.reads', glyph: null, family: 'commerce', synthetic: true },
  // 021-B2.1 (D-141 (4)): a Salla store, named by its ID, whose orders are recorded while posting is gated.
  salla: { name: 'provider.salla', reads: 'provider.salla.reads', glyph: null, family: 'commerce', synthetic: false },
  synthetic_salla: { name: 'provider.synthetic_salla', reads: 'provider.synthetic.reads', glyph: null, family: 'commerce', synthetic: true },
  // 021-B2.2 (D-145): a Zid store, named by its ID, whose orders are recorded while posting is gated.
  zid: { name: 'provider.zid', reads: 'provider.zid.reads', glyph: null, family: 'commerce', synthetic: false },
  synthetic_zid: { name: 'provider.synthetic_zid', reads: 'provider.synthetic.reads', glyph: null, family: 'commerce', synthetic: true },
};

// The stores whose read key the store itself posts to Connect (021-B1.2): their card offers the
// optional order webhook, and their disconnect cannot delete the key in the store.
const keyStores: ReadonlySet<string> = new Set(['woocommerce', 'synthetic_woocommerce']);

// The stores in which Connect's app stays installed after a disconnect, each with the platform in
// which the store's owner removes it: Salla (021-B2.1) and Zid (021-B2.2) document no revocation.
const appStores: ReadonlyMap<string, MessageId> = new Map([
  ['salla', 'provider.salla'],
  ['synthetic_salla', 'provider.salla'],
  ['zid', 'provider.zid'],
  ['synthetic_zid', 'provider.zid'],
]);

const STORE = /^[a-z0-9][a-z0-9-]{0,99}\.myshopify\.com$/;
const ADMIN = /^admin\.shopify\.com\/store\/([a-z0-9][a-z0-9-]{0,99})(\/.*)?$/;

/**
 * A Shopify store's address as the API takes it, <name>.myshopify.com, from what a person may paste
 * (D-124): the address itself, a full address with http:// or https:// and a trailing slash, or the
 * admin address admin.shopify.com/store/<name>, whose name is the store's myshopify name. Anything
 * else, a custom domain included, is null: Connect never looks a custom domain up.
 */
export function storeAddress(typed: string): string | null {
  const text = typed
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, '')
    .replace(/[?#].*$/, '');
  const admin = ADMIN.exec(text);
  if (admin) return `${admin[1]}.myshopify.com`;
  const host = text.replace(/\/+$/, '');
  return STORE.test(host) ? host : null;
}

const LABEL = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;
const SEGMENT = /^[A-Za-z0-9._~-]{1,64}$/;

/**
 * A WooCommerce store's address as the API takes it, https://host[/path] with the host in lowercase
 * (021-B1.2, WB-2), or null. It follows the API's rules (contracts/woocommerce-store-addresses.json):
 * HTTPS on the default port, a DNS name of two labels or more whose last label is not all digits,
 * no user name, query or fragment, and a path of plain segments, at most 128 characters in all.
 */
export function storeUrl(typed: string): string | null {
  // eslint-disable-next-line no-control-regex -- the API refuses anything but ASCII
  if (typed.length > 256 || !/^[\x00-\x7f]*$/.test(typed)) return null;
  // Python's str.strip also removes the separators 0x1c to 0x1f, which String.trim keeps.
  // eslint-disable-next-line no-control-regex -- the separators that Python counts as spaces
  const text = typed.replace(/^[\s\x1c-\x1f]+|[\s\x1c-\x1f]+$/g, '');
  // eslint-disable-next-line no-control-regex -- control characters and spaces
  if (/[?#@\\%]/.test(text) || /[\x00-\x20\x7f]/.test(text)) return null;
  const parts = /^https:\/\/([^/:]+)(?::(\d*))?(\/.*)?$/i.exec(text);
  if (!parts) return null;
  const [, written = '', port, path = ''] = parts;
  if (port && Number(port) !== 443) return null;
  const host = written.toLowerCase().replace(/\.+$/, '');
  const labels = host.split('.');
  if (labels.length < 2 || !labels.every((label) => LABEL.test(label)) || /^[0-9]+$/.test(labels[labels.length - 1] ?? '')) return null;
  const segments = path.split('/').filter(Boolean);
  if (segments.some((segment) => segment === '.' || segment === '..' || !SEGMENT.test(segment))) return null;
  const address = `https://${host}${segments.map((segment) => `/${segment}`).join('')}`;
  return address.length <= 128 ? address : null;
}

// The fields of the named accounts (contracts/openapi.json, ConnectInput): a Meta ad account with or
// without its "act_" prefix, a Meta dataset (a pixel or conversions dataset), digits only, a
// store's .myshopify.com address (021-B1.1), typed as text in any of the forms of storeAddress, and
// a WooCommerce store's HTTPS address (021-B1.2).
const accountFields: Record<AccountKind, AccountField> = {
  ad_account: {
    label: 'connections.connect.adAccount',
    hint: 'connections.connect.adAccountHint',
    pattern: /^(act_)?[1-9][0-9]{0,19}$/,
    error: 'connections.connect.adAccountError',
  },
  dataset: {
    label: 'connections.connect.dataset',
    hint: 'connections.connect.datasetHint',
    pattern: /^[1-9][0-9]{0,19}$/,
    error: 'connections.connect.datasetError',
  },
  shop: {
    label: 'connections.connect.store',
    hint: 'connections.connect.storeHint',
    pattern: /^[A-Za-z0-9][A-Za-z0-9-]{0,99}\.myshopify\.com$/,
    error: 'connections.connect.storeError',
    text: true,
    maxLength: 128,
    // Room for a pasted admin address such as https://admin.shopify.com/store/<name>/orders.
    typedMaxLength: 256,
    normalize: (typed) => storeAddress(typed) ?? typed.trim().toLowerCase(),
  },
  store_url: {
    label: 'connections.connect.storeUrl',
    hint: 'connections.connect.storeUrlHint',
    // The API's shape (contracts/openapi.json, ConnectInput); storeUrl has already applied its rules.
    pattern: /^https:\/\/[!-~]{1,120}$/,
    error: 'connections.connect.storeUrlError',
    text: true,
    maxLength: 128,
    typedMaxLength: 256,
    normalize: (typed) => storeUrl(typed) ?? '',
  },
};

/** A provider as a connect dialog offers it: the catalog's entry with its presentation. */
export interface Offer {
  id: string;
  item: ConnectionProviderItem;
  /** Null for a provider this build has no words for: the API's own word is shown. */
  name: MessageId | null;
  reads: MessageId | null;
  glyph: Glyph | null;
  account: AccountField | null;
  /** The version of the approval the account holder gives (specification 011, D13), or null. */
  approval: string | null;
  synthetic: boolean;
  /** Whether the person can choose it now: available, or open to the provider's test accounts. */
  connectable: boolean;
}

export function offerOf(item: ConnectionProviderItem): Offer {
  const shown = presentations[item.provider];
  return {
    id: item.provider,
    item,
    name: shown?.name ?? null,
    reads: shown?.reads ?? null,
    glyph: shown?.glyph ?? null,
    account: item.requirements.account ? accountFields[item.requirements.account] : null,
    approval: item.requirements.approval,
    synthetic: item.synthetic,
    connectable: item.availability === 'available' || item.availability === 'test_accounts_only',
  };
}

// A stand-in is offered only by a build made for development and the browser journeys, even when
// the API has registered it.
const shown = (item: ConnectionProviderItem) => syntheticProvidersEnabled || !item.synthetic;

/** What the Connections page offers: the accounts whose data Connect reads, connectable ones first. */
export const accountOffers = (catalog: readonly ConnectionProviderItem[]): Offer[] =>
  ordered(catalog.filter((item) => shown(item) && item.family !== 'conversions' && item.family !== 'public' && item.family !== 'forms' && item.family !== 'bookings' && item.family !== 'crm').map(offerOf));

/** What the Forms tab offers: the form tools whose forms Connect registers a webhook on (021-A3.2). */
export const formsOffers = (catalog: readonly ConnectionProviderItem[]): Offer[] =>
  ordered(catalog.filter((item) => shown(item) && item.family === 'forms').map(offerOf));

/** What the Bookings tab offers: the booking tools on whose user Connect creates a webhook subscription (021-A4.1). */
export const bookingsOffers = (catalog: readonly ConnectionProviderItem[]): Offer[] =>
  ordered(catalog.filter((item) => shown(item) && item.family === 'bookings').map(offerOf));

/** What the HighLevel card of the Bookings tab offers: the CRM accounts whose events Connect reads through (021-A4.2). */
export const crmOffers = (catalog: readonly ConnectionProviderItem[]): Offer[] =>
  ordered(catalog.filter((item) => shown(item) && item.family === 'crm').map(offerOf));

/** What the Public profiles section offers: the readers of public profiles (021-IG-P). */
export const readerOffers = (catalog: readonly ConnectionProviderItem[]): Offer[] =>
  ordered(catalog.filter((item) => shown(item) && item.family === 'public').map(offerOf));

/** What the conversions page offers: the datasets that Connect sends verified sales to. */
export const datasetOffers = (catalog: readonly ConnectionProviderItem[]): Offer[] =>
  ordered(catalog.filter((item) => shown(item) && item.family === 'conversions').map(offerOf));

const ordered = (offers: Offer[]) => [...offers.filter((offer) => offer.connectable), ...offers.filter((offer) => !offer.connectable)];

/**
 * The family of a provider's data: the catalog's word when the API lists it, otherwise this
 * build's presentation, otherwise unknown.
 */
export function familyOf(provider: string, catalog?: readonly ConnectionProviderItem[]): ProviderFamily | null {
  return catalog?.find((item) => item.provider === provider)?.family ?? presentations[provider]?.family ?? null;
}

/** True for a store connection, whose card shows the Payments panel and whose disconnect erases what Connect recorded (D-118 A4). */
export const isStore = (provider: string): boolean => presentations[provider]?.family === 'commerce';

/** True for a store whose read key the store posted (021-B1.2): its card offers the order webhook, and Connect cannot delete its key. */
export const isKeyStore = (provider: string): boolean => keyStores.has(provider);

/** The platform in which the store's owner removes Connect's app after a disconnect (021-B2.1, 021-B2.2), or null for a provider that keeps no app. */
export const appPlatformOf = (provider: string): MessageId | null => appStores.get(provider) ?? null;

/** True for the agency's reader of public profiles, shown in the Public profiles section rather than with the accounts (021-IG-P). */
export const isReader = (provider: string): boolean => presentations[provider]?.family === 'public';

/** True for a forms account (021-A3.2), whose forms the Forms tab binds to Typeform sources. */
export const isForms = (provider: string): boolean => presentations[provider]?.family === 'forms';

/** True for a bookings account (021-A4.1), whose bookings the Bookings tab receives through a Calendly source. */
export const isBookings = (provider: string): boolean => presentations[provider]?.family === 'bookings';

/** True for a CRM account (021-A4.2), whose events the Bookings tab receives through a HighLevel source. */
export const isCrm = (provider: string): boolean => presentations[provider]?.family === 'crm';

/**
 * True for a form, booking or CRM account. Its events reach Connect through the sources of the
 * Integrations page, so the Connections page shows it in a section of its own (D-138 4.8).
 */
export const isIntegrationAccount = (provider: string): boolean => isForms(provider) || isBookings(provider) || isCrm(provider);

/** The tab of the Integrations page that uses a form, booking or CRM account, or null for any other. */
export function integrationTabOf(provider: string): 'forms' | 'bookings' | null {
  if (isForms(provider)) return 'forms';
  return isBookings(provider) || isCrm(provider) ? 'bookings' : null;
}

/** True for a connection that conversion destinations can send to. */
export const isDataset = (provider: string): boolean => presentations[provider]?.family === 'conversions';

export const providerOf = (id: string): Presentation | undefined => presentations[id];

/** How a connection's provider is shown: its name and mark, or the API's own word for an unknown one. */
export function providerLabel(id: string): { name: MessageId | null; glyph: Glyph | null } {
  const known = presentations[id];
  return known ? { name: known.name, glyph: known.glyph } : { name: null, glyph: null };
}
