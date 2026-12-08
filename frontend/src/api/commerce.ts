import { queryOptions } from '@tanstack/react-query';

import { api, call } from './client';
import { connectionsKey } from './connections';
import type { components } from './schema';

export type StoreSummary = components['schemas']['StoreSummary'];
export type StoreGateway = components['schemas']['StoreGateway'];
export type StoreAmount = components['schemas']['StoreAmount'];
export type GatewayInput = components['schemas']['GatewayInput'];

const one = (agencyId: string, clientId: string, connectionId: string) => ({
  params: { path: { agency_id: agencyId, client_id: clientId, connection_id: connectionId } },
});

/**
 * A store's payments as Connect records them (specification 021-B1.1): each payment gateway with
 * who records it, the held, posted and declared amounts per currency, and the store's history
 * limit. The API asks for financial access.
 */
export const storeSummaryQuery = (agencyId: string, clientId: string, connectionId: string) =>
  queryOptions({
    queryKey: [...connectionsKey(agencyId, clientId), connectionId, 'commerce'] as const,
    queryFn: () =>
      call(
        api.GET('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/commerce', one(agencyId, clientId, connectionId)),
      ),
    retry: false,
  });

/**
 * Says who records a gateway's payments: the store, or another connected source. The choice is
 * final once a payment posts. While the client has an active payment source, choosing the store
 * needs the confirmation that the same payments do not also reach that source (D-118 A1).
 */
export function setGatewayAuthority(agencyId: string, clientId: string, connectionId: string, input: GatewayInput) {
  return call(
    api.PUT('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/commerce/gateways', {
      ...one(agencyId, clientId, connectionId),
      body: input,
    }),
  );
}

export type WebhookSecret = components['schemas']['WebhookSecretResponse'];

/**
 * Issues a WooCommerce store's webhook secret (021-B1.2, WB-1), replacing the previous one at
 * once. The answer holds the secret, shown only now, with the delivery address and the order
 * topics to enter in WooCommerce. Owners and admins only.
 */
export function issueStoreWebhookSecret(agencyId: string, clientId: string, connectionId: string) {
  return call(api.PUT('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/woocommerce/webhook-secret', one(agencyId, clientId, connectionId)));
}

/** Turns a WooCommerce store's webhook off: its secret is destroyed and the hourly reads continue. */
export function removeStoreWebhookSecret(agencyId: string, clientId: string, connectionId: string) {
  return call(api.DELETE('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/woocommerce/webhook-secret', one(agencyId, clientId, connectionId)));
}
