import { queryOptions } from '@tanstack/react-query';

import { api, call } from './client';
import { clientKey } from './clients';
import type { components } from './schema';

export type PaymentSource = components['schemas']['PaymentSourceResponse'];
export type PaymentSourceInput = components['schemas']['PaymentSourceInput'];
export type IntegrationSource = components['schemas']['SourceView'];
export type IssuedIntegrationSource = components['schemas']['app__api__integrations__IssuedSource'];
export type IntegrationKind = components['schemas']['app__api__integrations__SourceInput']['kind'];
export type BookingReport = components['schemas']['BookingReport'];
export type StageRule = components['schemas']['RuleView'];
export type DealReport = components['schemas']['DealReport'];
export type WhatsappNumber = components['schemas']['NumberView'];
export type ReferralReport = components['schemas']['ReferralReport'];
export type ManychatReferralReport = components['schemas']['ManychatReferralReport'];
export type ConversionDestination = components['schemas']['DestinationResponse'];
export type ConversionDelivery = components['schemas']['DeliveryResponse'];

const scope = (agencyId: string, clientId: string) => ({ agency_id: agencyId, client_id: clientId });

// Every list of the integrations of a client has a key under that client (acceptance criterion 2).
export const integrationsKey = (agencyId: string, clientId: string, list?: string) =>
  list ? clientKey(agencyId, clientId, 'integrations', list) : clientKey(agencyId, clientId, 'integrations');

// ---------------------------------------------------------------- Payments --
/** The Paymob sources of a client. Owners and admins only, as the API allows. */
export const paymentSourcesQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'payment-sources'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/payment-sources', { params: { path: scope(agencyId, clientId) } })),
  });

/** The merchant's HMAC secret is sent once and never returned. */
export function createPaymentSource(agencyId: string, clientId: string, input: PaymentSourceInput) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/payment-sources', { params: { path: scope(agencyId, clientId) }, body: input }));
}

export function updatePaymentSource(
  agencyId: string,
  clientId: string,
  sourceId: string,
  // confirm_no_overlap answers the question a reactivation asks while a store of the client
  // records payments itself (021-B1.1, D-118 A1).
  change: { name?: string; status?: 'active' | 'disabled'; live_integration_ids?: number[]; confirm_no_overlap?: boolean },
) {
  return call(
    api.PATCH('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: { confirm_no_overlap: false, ...change },
    }),
  );
}

/** Replaces the HMAC secret. The previous one keeps working for 24 hours. */
export function replacePaymentSecret(agencyId: string, clientId: string, sourceId: string, hmacSecret: string) {
  return call(
    api.PUT('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/secret', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: { hmac_secret: hmacSecret },
    }),
  );
}

// 021-A6.4 (D-138 (3), D-143): a Paymob source's read key and its lookups by transaction or order ID.
export type PaymobLookupResult = components['schemas']['PaymobLookupResult'];
export type PaymobLookupIds = { transaction_id: string } | { order_id: string };

/** Saves or replaces the read key (the merchant's API key), sealed apart from the HMAC secret. A replaced key stops at once. */
export function replacePaymobReadKey(agencyId: string, clientId: string, sourceId: string, apiKey: string) {
  return call(
    api.PUT('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/paymob-read-key', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: { api_key: apiKey },
    }),
  );
}

/** Looks up one transaction by its ID, or an order's last transaction, and records it as its callback would be. */
export function lookupPaymob(agencyId: string, clientId: string, sourceId: string, ids: PaymobLookupIds) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/paymob-lookup', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: ids,
    }),
  );
}

// W1 of the Wave A completion (D-138 4.4): what one source's verified deliveries of the last 30
// days became, by outcome and closed reason; never an amount, an identifier or a delivery.
export type PaymentDeliveryCounts = components['schemas']['PaymentDeliveryCounts'];
export type PaymentDeliveryReason = PaymentDeliveryCounts['reasons'][number]['reason'];

/** The delivery counts of any payment source. Owners and admins only, as the API allows. */
export const deliveryCountsQuery = (agencyId: string, clientId: string, sourceId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, `delivery-counts-${sourceId}`),
    queryFn: () =>
      call(
        api.GET('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/delivery-counts', {
          params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
        }),
      ),
  });

// 021-A6.1 (D-122 WA-7): Stripe sources, their keys and the bounded read-back.
export type StripeSourceInput = components['schemas']['StripeSourceInput'];
export type ReconcileResult = components['schemas']['ReconcileResult'];

/** Adds a Stripe source; the signing secret and the restricted key are sealed and never shown again. */
export function createStripeSource(agencyId: string, clientId: string, input: StripeSourceInput) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/payment-sources/stripe', { params: { path: scope(agencyId, clientId) }, body: input }));
}

/** Replaces the signing secret (the previous one works 24 hours more), the restricted key, or both. */
export function replaceStripeKeys(agencyId: string, clientId: string, sourceId: string, keys: { webhook_secret?: string; restricted_key?: string }) {
  return call(
    api.PUT('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/stripe-keys', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: keys,
    }),
  );
}

/** Reads back the last days of charges, refunds and disputes with the restricted key. */
export function reconcileStripeSource(agencyId: string, clientId: string, sourceId: string, days = 30) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/reconcile', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: { days },
    }),
  );
}

// 021-A6.2 (D-122 WA-8): Whop sources bound to a business and an environment, their keys and the read-back.
export type WhopSourceInput = components['schemas']['WhopSourceInput'];
export type WhopEnvironment = WhopSourceInput['environment'];

/** Adds a Whop source; the webhook secret and the API key are sealed and never shown again. */
export function createWhopSource(agencyId: string, clientId: string, input: WhopSourceInput) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/payment-sources/whop', { params: { path: scope(agencyId, clientId) }, body: input }));
}

/** Replaces the webhook secret (the previous one works 24 hours more), the API key, or both. */
export function replaceWhopKeys(agencyId: string, clientId: string, sourceId: string, keys: { webhook_secret?: string; api_key?: string }) {
  return call(
    api.PUT('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/whop-keys', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: keys,
    }),
  );
}

/** Reads back the payments of the last days with the source's API key (the same route as Stripe's). */
export const reconcileWhopSource = reconcileStripeSource;

// 021-A6.3 (D-122 WA-9, D-136): Kashier sources bound to a declared merchant and mode, and their key.
export type KashierSourceInput = components['schemas']['KashierSourceInput'];
export type KashierMode = KashierSourceInput['mode'];

/** Adds a Kashier source; the Payment API Key is sealed and never shown again. */
export function createKashierSource(agencyId: string, clientId: string, input: KashierSourceInput) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/payment-sources/kashier', { params: { path: scope(agencyId, clientId) }, body: input }));
}

/** Replaces the Payment API Key; the previous one works 24 hours more. */
export function replaceKashierKey(agencyId: string, clientId: string, sourceId: string, paymentApiKey: string) {
  return call(
    api.PUT('/agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/kashier-key', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: { payment_api_key: paymentApiKey },
    }),
  );
}

// ------------------------------------------------------ Bookings and the CRM --
export const integrationSourcesQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'integration-sources'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/integration-sources', { params: { path: scope(agencyId, clientId) } })),
  });

// W4 of the Wave A completion (D-138 4.9): what one integration source's verified deliveries of
// the last 30 days became, by outcome and refusal reason; never an identifier or a delivery.
export type IntegrationDeliveryCounts = components['schemas']['IntegrationDeliveryCounts'];
export type IntegrationDeliveryReason = IntegrationDeliveryCounts['reasons'][number]['reason'];

/** The delivery counts of any integration source. Owners and admins only, as the API allows. */
export const integrationDeliveryCountsQuery = (agencyId: string, clientId: string, sourceId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, `integration-delivery-counts-${sourceId}`),
    queryFn: () =>
      call(
        api.GET('/agencies/{agency_id}/clients/{client_id}/integration-sources/{source_id}/delivery-counts', {
          params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
        }),
      ),
  });

/** A Cal.com source takes the client's own secret; a signed webhook source is issued one, returned once. */
export function createIntegrationSource(
  agencyId: string,
  clientId: string,
  input: { kind: IntegrationKind; name: string; secret?: string; form_id?: string; connection_id?: string; funnel_id?: string },
) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/integration-sources', { params: { path: scope(agencyId, clientId) }, body: input }));
}

/** The forms of a client's Typeform connection, to choose the one a source accepts (021-A3.2). Read on demand, not kept. */
export const connectionFormsQuery = (agencyId: string, clientId: string, connectionId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, `connection-forms-${connectionId}`),
    queryFn: () =>
      call(
        api.GET('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/forms', {
          params: { path: { ...scope(agencyId, clientId), connection_id: connectionId } },
        }),
      ),
    gcTime: 0,
    staleTime: 0,
    retry: false,
  });

export function updateIntegrationSource(agencyId: string, clientId: string, sourceId: string, change: { name?: string; status?: 'active' | 'disabled' }) {
  return call(
    api.PATCH('/agencies/{agency_id}/clients/{client_id}/integration-sources/{source_id}', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: change,
    }),
  );
}

/** A Cal.com source takes its new secret; a signed webhook source sends none and is issued one. */
export function replaceIntegrationSecret(agencyId: string, clientId: string, sourceId: string, secret: string | null) {
  return call(
    api.PUT('/agencies/{agency_id}/clients/{client_id}/integration-sources/{source_id}/secret', {
      params: { path: { ...scope(agencyId, clientId), source_id: sourceId } },
      body: secret === null ? {} : { secret },
    }),
  );
}

/** The booking totals of a client, for every reader. No personal field is part of them. */
export const bookingsQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'bookings'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/bookings', { params: { path: scope(agencyId, clientId) } })),
  });

export const stageRulesQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'stage-rules'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/crm/stage-rules', { params: { path: scope(agencyId, clientId) } })),
  });

export function createStageRule(agencyId: string, clientId: string, input: { pipeline: string; stage: string; outcome: 'won' | 'lost' }) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/crm/stage-rules', { params: { path: scope(agencyId, clientId) }, body: input }));
}

export function updateStageRule(agencyId: string, clientId: string, ruleId: string, change: { outcome?: 'won' | 'lost'; status?: 'active' | 'disabled' }) {
  return call(
    api.PATCH('/agencies/{agency_id}/clients/{client_id}/crm/stage-rules/{rule_id}', {
      params: { path: { ...scope(agencyId, clientId), rule_id: ruleId } },
      body: change,
    }),
  );
}

/** The deal totals of a client, without amounts, for every reader. */
export const dealsQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'deals'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/crm/deals', { params: { path: scope(agencyId, clientId) } })),
  });

// ---------------------------------------------------------------- WhatsApp --
export const numbersQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'whatsapp-numbers'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/whatsapp-numbers', { params: { path: scope(agencyId, clientId) } })),
  });

/** Registers a claim on a number. It routes nothing until the platform operator verifies it. */
export function registerNumber(agencyId: string, clientId: string, input: { phone_number_id: string; name: string }) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/whatsapp-numbers', { params: { path: scope(agencyId, clientId) }, body: input }));
}

export function updateNumber(agencyId: string, clientId: string, numberId: string, change: { name?: string; status?: 'active' | 'disabled' }) {
  return call(
    api.PATCH('/agencies/{agency_id}/clients/{client_id}/whatsapp-numbers/{number_id}', {
      params: { path: { ...scope(agencyId, clientId), number_id: numberId } },
      body: change,
    }),
  );
}

/** Messages by the ad or post that started them, over UTC days (the last 30 when none are given). */
export const referralsQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'referrals'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/whatsapp/referrals', { params: { path: scope(agencyId, clientId) } })),
  });

/** The referrals that ManyChat flows sent over the last 30 UTC days, grouped by their labels (021-A5), for every reader. A referral never names a person. */
export const manychatReferralsQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'manychat-referrals'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/manychat/referrals', { params: { path: scope(agencyId, clientId) } })),
  });

// -------------------------------------------------------- Meta conversions --
export const destinationsQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'destinations'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/conversion-destinations', { params: { path: scope(agencyId, clientId) } })),
  });

/** A destination is created off; turning it on starts deliveries of verified sales with consent. */
export function createDestination(agencyId: string, clientId: string, input: { connection_id: string; event_name: string; test_event_code: string | null }) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/conversion-destinations', { params: { path: scope(agencyId, clientId) }, body: input }),
  );
}

export function updateDestination(
  agencyId: string,
  clientId: string,
  destinationId: string,
  change: { enabled?: boolean; event_name?: string; test_event_code?: string; clear_test_event_code?: boolean },
) {
  return call(
    api.PATCH('/agencies/{agency_id}/clients/{client_id}/conversion-destinations/{destination_id}', {
      params: { path: { ...scope(agencyId, clientId), destination_id: destinationId } },
      // The API reads a missing clear_test_event_code as false; the contract lists it as present.
      body: { clear_test_event_code: false, ...change },
    }),
  );
}

/** The newest deliveries with their values. The API asks for financial access. */
export const deliveriesQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: integrationsKey(agencyId, clientId, 'deliveries'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/conversion-deliveries', { params: { path: scope(agencyId, clientId) } })),
  });

export function requeueDelivery(agencyId: string, clientId: string, deliveryId: string) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/conversion-deliveries/{delivery_id}/requeue', {
      params: { path: { ...scope(agencyId, clientId), delivery_id: deliveryId } },
    }),
  );
}

export function dismissDelivery(agencyId: string, clientId: string, deliveryId: string) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/conversion-deliveries/{delivery_id}/dismiss', {
      params: { path: { ...scope(agencyId, clientId), delivery_id: deliveryId } },
    }),
  );
}
