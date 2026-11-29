import { infiniteQueryOptions, queryOptions } from '@tanstack/react-query';

import { api, call } from './client';
import { clientKey } from './clients';
import type { components } from './schema';

// A person's journey (006, 007-C; D6 of the entry review of the remaining screens). The API
// answers these reads without a declared shape, so the types below follow its read model
// (backend/app/services/identity_admin.py and revenue_identity.py); the journeys check them against
// the real API. Nothing here carries an identifier's value: the API returns kinds and methods only.

export const personStages = ['unlinked', 'known', 'lead', 'customer'] as const;
export type PersonStage = (typeof personStages)[number];

/** What the API says beside a stage: a lead or a purchase that only a browser reported, or a ledger it could not read. */
export type PersonFlag = 'lead_reported_unverified' | 'purchase_reported' | 'customer_status_unavailable';

export interface PersonSummary {
  id: string;
  version: number;
  stage: PersonStage;
  flags: PersonFlag[];
  journey_revision: number;
  updated_at: string;
}

export interface PeoplePage {
  items: PersonSummary[];
  next_cursor: string | null;
}

/** Where a touch came from: a managed link's campaign and content codes, and the page's path. */
export interface Provenance {
  link_id: string | null;
  campaign: string | null;
  content: string | null;
  path: string | null;
}

export interface PersonKey {
  kind: string;
  normalizer: string | null;
  method: string | null;
  verified_at: string | null;
  contested: boolean;
}

/** Whether the person bought: only with financial access, and never invented while the ledger cannot be read. */
export type CustomerQualification = 'customer' | 'not_customer' | 'permission_unavailable' | 'ledger_unavailable';

export interface PersonProfile {
  id: string;
  requested_id: string;
  status: string;
  version: number;
  stage: PersonStage;
  flags: PersonFlag[];
  customer_qualification: CustomerQualification;
  first_seen_at: string | null;
  last_seen_at: string | null;
  keys: PersonKey[];
  device_subjects: number;
  touchpoints: number;
  first_touch: Provenance | null;
  last_touch: Provenance | null;
  journey_revision: number;
  review_items: number;
}

export type JourneyEventType = 'page_view' | 'link_click' | 'form_submit' | 'lead_signal' | 'purchase_signal';

export interface JourneyEntry {
  event_id: string;
  type: JourneyEventType;
  occurred_at: string;
  received_at: string;
  late: boolean;
  trust: 'browser' | 'trusted_sender';
  revision: number;
  provenance: Provenance;
  evidence: {
    /** A label of the device within this person's journey ("device-1"), never the device's own token. */
    device_subject: string;
    assertion_id: string | null;
    keys: string[];
    methods: string[];
  };
}

export interface JourneyPage {
  subject_id: string;
  journey_revision: number;
  entries: JourneyEntry[];
  next_cursor: string | null;
}

export interface PersonSale {
  association_id: string;
  revision: number;
  sale_effective_at: string;
  currency: string;
  currency_exponent: number;
  captured_minor: number;
  net_minor: number;
}

export interface PersonRevenue {
  generation: number | null;
  financial_revision: number;
  customer_qualification: 'customer' | 'not_customer';
  sales: PersonSale[];
}

/** People and journeys are read a page at a time; the API's own most is a hundred. */
export const PEOPLE_PAGE = 50;
export const JOURNEY_PAGE = 100;

const path = (agencyId: string, clientId: string) => ({ agency_id: agencyId, client_id: clientId });
const personPath = (agencyId: string, clientId: string, personId: string) => ({ ...path(agencyId, clientId), subject_id: personId });

export const peopleKey = (agencyId: string, clientId: string) => clientKey(agencyId, clientId, 'people');

/** The client's people, newest pages on request, filtered by stage when one is chosen. */
export const peopleQuery = (agencyId: string, clientId: string, stage: PersonStage | undefined) =>
  infiniteQueryOptions({
    queryKey: [...peopleKey(agencyId, clientId), 'list', stage ?? 'all'],
    queryFn: async ({ pageParam }) =>
      (await call(
        api.GET('/agencies/{agency_id}/clients/{client_id}/identity/subjects', {
          params: { path: path(agencyId, clientId), query: { limit: PEOPLE_PAGE, ...(stage ? { stage } : {}), ...(pageParam ? { after: pageParam } : {}) } },
        }),
      )) as PeoplePage,
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
  });

export const personQuery = (agencyId: string, clientId: string, personId: string) =>
  queryOptions({
    queryKey: [...peopleKey(agencyId, clientId), 'person', personId],
    queryFn: async () =>
      (await call(api.GET('/agencies/{agency_id}/clients/{client_id}/identity/subjects/{subject_id}', { params: { path: personPath(agencyId, clientId, personId) } }))) as PersonProfile,
  });

export const journeyQuery = (agencyId: string, clientId: string, personId: string) =>
  infiniteQueryOptions({
    queryKey: [...peopleKey(agencyId, clientId), 'journey', personId],
    queryFn: async ({ pageParam }) =>
      (await call(
        api.GET('/agencies/{agency_id}/clients/{client_id}/identity/subjects/{subject_id}/timeline', {
          params: { path: personPath(agencyId, clientId, personId), query: { limit: JOURNEY_PAGE, ...(pageParam ? { after: pageParam } : {}) } },
        }),
      )) as JourneyPage,
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
  });

/** The verified sales associated with the person, for a reader with financial access (007-C, J4). */
export const personRevenueQuery = (agencyId: string, clientId: string, personId: string) =>
  queryOptions({
    queryKey: [...peopleKey(agencyId, clientId), 'revenue', personId],
    queryFn: async () =>
      (await call(api.GET('/agencies/{agency_id}/clients/{client_id}/identity/subjects/{subject_id}/revenue', { params: { path: personPath(agencyId, clientId, personId) } }))) as PersonRevenue,
  });

/** An amount in minor units as the money formatter reads it: 123456 with two decimals is "1234.56". */
export function minorAmount(minor: number, exponent: number): { minor: number; decimal: string } {
  const sign = minor < 0 ? '-' : '';
  const digits = Math.abs(Math.trunc(minor)).toString().padStart(exponent + 1, '0');
  const whole = exponent > 0 ? digits.slice(0, -exponent) : digits;
  const fraction = exponent > 0 ? `.${digits.slice(-exponent)}` : '';
  return { minor, decimal: `${sign}${whole}${fraction}` };
}

/**
 * The label a person is shown by: the first eight characters of the pseudonymous ID the API gives
 * them, in two groups. It names no one and reads the same in both languages.
 */
export function personLabel(personId: string): string {
  const code = personId.replace(/-/g, '').slice(0, 8).toUpperCase();
  return `${code.slice(0, 4)}-${code.slice(4)}`;
}

// Erasing an identified person (006; D7 of the entry review of the remaining screens). Owners and
// Admins only. The API compares a pseudonym of the value it is given with the ones it keeps; the
// value itself is never stored, and an identifier that matches no one is refused as unknown.

export const erasureKinds = ['email', 'phone', 'customer_ref'] as const;
export type ErasureKind = (typeof erasureKinds)[number];

export type PersonErasure = components['schemas']['PersonErasureResponse'];

export type ErasureTarget = { subject_id: string } | { identifier: { kind: ErasureKind; value: string } };

export function erasePerson(agencyId: string, clientId: string, target: ErasureTarget, objected: boolean): Promise<PersonErasure> {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/identity/erasures', { params: { path: path(agencyId, clientId) }, body: { ...target, objected } }));
}

/** Settles a request that waits: the person it concerns, or what becomes of the events it held back. */
export function resolveErasure(
  agencyId: string,
  clientId: string,
  requestId: string,
  decision: { subject_id: string } | { unresolved_events: 'erase' | 'retain' },
): Promise<PersonErasure> {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/identity/erasures/{request_id}/resolution', {
      params: { path: { ...path(agencyId, clientId), request_id: requestId } },
      body: decision,
    }),
  );
}

/** What waits for an Owner or Admin: contested identifiers with the people they may belong to, and erasures. */
export interface IdentityReview {
  contested_keys: Array<{ key_id: string; kind: string; reason: string | null; candidates: string[] }>;
  erasure_requests: Array<{ id: string; status: string; targets: Record<string, string> }>;
}

export const identityReviewQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: [...peopleKey(agencyId, clientId), 'review'],
    queryFn: async () =>
      (await call(api.GET('/agencies/{agency_id}/clients/{client_id}/identity/review', { params: { path: path(agencyId, clientId) } }))) as IdentityReview,
  });
