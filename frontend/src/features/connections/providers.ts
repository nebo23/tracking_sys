import type { ProviderId } from '@/api/connections';
import { syntheticProvidersEnabled } from '@/app/config';
import type { MessageId } from '@/i18n';

type Glyph = 'instagram' | 'youtube' | 'meta';

export interface Provider {
  id: ProviderId;
  name: MessageId;
  /** What Connect reads from the account, in one sentence. */
  reads: MessageId;
  /** The provider's own mark. A provider without one is drawn with a plain icon. */
  glyph: Glyph | null;
  /**
   * The account the connect request must name, if any: an ad account or dataset number
   * (specification 014), or a store's address (021-B1.1), typed as text.
   */
  account: { label: MessageId; hint: MessageId; pattern: RegExp; error: MessageId; text?: boolean; maxLength?: number } | null;
  /**
   * The version of the approval the account holder gives: the agency and the client's members
   * read the account as their agents (specification 011, D13). Null when none is needed.
   */
  approval: string | null;
  /** A stand-in used for development and the browser journeys. It contacts nobody. */
  synthetic: boolean;
}

// The number of a Meta ad account, with or without its "act_" prefix (contracts/openapi.json, ConnectInput).
const adAccount = /^(act_)?[1-9][0-9]{0,19}$/;
const adAccountField = {
  label: 'connections.connect.adAccount',
  hint: 'connections.connect.adAccountHint',
  pattern: adAccount,
  error: 'connections.connect.adAccountError',
} as const;

// A store's .myshopify.com address (contracts/openapi.json, ConnectInput; 021-B1.1).
const storeAddress = /^[A-Za-z0-9][A-Za-z0-9-]{0,99}\.myshopify\.com$/;
const storeField = {
  label: 'connections.connect.store',
  hint: 'connections.connect.storeHint',
  pattern: storeAddress,
  error: 'connections.connect.storeError',
  text: true,
  maxLength: 128,
} as const;

// The approval text of the development slice. The owner's wording replaces it with a new version.
const AGENT_APPROVAL = 'dev-agent-approval-1';

const product: Provider[] = [
  { id: 'instagram', name: 'provider.instagram', reads: 'provider.instagram.reads', glyph: 'instagram', account: null, approval: null, synthetic: false },
  { id: 'youtube', name: 'provider.youtube', reads: 'provider.youtube.reads', glyph: 'youtube', account: null, approval: AGENT_APPROVAL, synthetic: false },
  { id: 'meta_ads', name: 'provider.meta_ads', reads: 'provider.meta_ads.reads', glyph: 'meta', account: adAccountField, approval: null, synthetic: false },
  { id: 'shopify', name: 'provider.shopify', reads: 'provider.shopify.reads', glyph: null, account: storeField, approval: null, synthetic: false },
];

const standIns: Provider[] = [
  { id: 'synthetic', name: 'provider.synthetic', reads: 'provider.synthetic.reads', glyph: null, account: null, approval: null, synthetic: true },
  {
    id: 'synthetic_instagram',
    name: 'provider.synthetic_instagram',
    reads: 'provider.synthetic.reads',
    glyph: 'instagram',
    account: null,
    approval: null,
    synthetic: true,
  },
  {
    id: 'synthetic_youtube',
    name: 'provider.synthetic_youtube',
    reads: 'provider.synthetic.reads',
    glyph: 'youtube',
    account: null,
    approval: AGENT_APPROVAL,
    synthetic: true,
  },
  {
    id: 'synthetic_meta_ads',
    name: 'provider.synthetic_meta_ads',
    reads: 'provider.synthetic.reads',
    glyph: 'meta',
    account: adAccountField,
    approval: null,
    synthetic: true,
  },
  {
    id: 'synthetic_shopify',
    name: 'provider.synthetic_shopify',
    reads: 'provider.synthetic.reads',
    glyph: null,
    account: storeField,
    approval: null,
    synthetic: true,
  },
];

// The number of a Meta dataset (a pixel or conversions dataset), digits only (ConnectInput).
const dataset = /^[1-9][0-9]{0,19}$/;
const datasetField = {
  label: 'connections.connect.dataset',
  hint: 'connections.connect.datasetHint',
  pattern: dataset,
  error: 'connections.connect.datasetError',
} as const;

// Datasets receive verified sales for ad measurement (specification 014). They are connected from
// the integrations page, beside the destination that sends to them.
const datasets: Provider[] = [
  { id: 'meta_capi', name: 'provider.meta_capi', reads: 'provider.meta_capi.reads', glyph: 'meta', account: datasetField, approval: null, synthetic: false },
];
const datasetStandIns: Provider[] = [
  {
    id: 'synthetic_meta_capi',
    name: 'provider.synthetic_meta_capi',
    reads: 'provider.synthetic.reads',
    glyph: 'meta',
    account: datasetField,
    approval: null,
    synthetic: true,
  },
];

// Stores whose payments Connect records (021-B1.1). Their card shows the Payments panel, and
// their disconnect erases what Connect recorded from them (D-118 A4).
const storeIds = new Set<string>(['shopify', 'synthetic_shopify']);

/** True for a store connection. */
export const isStore = (provider: string): boolean => storeIds.has(provider);

// Connections of a kind this page does not start are still named when the API lists them.
const named: Record<string, { name: MessageId; glyph: Glyph | null }> = {};

const all = [...product, ...standIns, ...datasets, ...datasetStandIns];

/** The providers a person can choose when connecting an account. */
export const connectable: readonly Provider[] = syntheticProvidersEnabled ? [...product, ...standIns] : product;

/** The providers of a dataset that conversions are sent to. */
export const datasetProviders: readonly Provider[] = syntheticProvidersEnabled ? [...datasets, ...datasetStandIns] : datasets;

const datasetIds = new Set<string>([...datasets, ...datasetStandIns].map((item) => item.id));

/** True for a connection that conversion destinations can send to. */
export const isDataset = (provider: string): boolean => datasetIds.has(provider);

export const providerOf = (id: string): Provider | undefined => all.find((provider) => provider.id === id);

/** How a connection's provider is shown: its name and mark, or the API's own word for an unknown one. */
export function providerLabel(id: string): { name: MessageId | null; glyph: Glyph | null } {
  const known = providerOf(id) ?? named[id];
  return known ? { name: known.name, glyph: known.glyph } : { name: null, glyph: null };
}
