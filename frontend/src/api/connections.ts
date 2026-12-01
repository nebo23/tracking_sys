import { queryOptions } from '@tanstack/react-query';

import { tenantKey } from './agencies';
import { api, call } from './client';
import { clientKey } from './clients';
import type { components } from './schema';

export type Connection = components['schemas']['ConnectionResponse'];
export type Coverage = components['schemas']['CoverageResponse'];
export type StreamCoverage = components['schemas']['StreamCoverage'];
export type SyncState = components['schemas']['SyncState'];
export type SyncInput = components['schemas']['SyncInput'];
export type SyncRequest = components['schemas']['SyncRequestResponse'];
export type CostState = components['schemas']['CostState'];
export type ConnectInput = components['schemas']['ConnectInput'];
export type ProviderId = ConnectInput['provider'];
export type ConnectionProviderItem = components['schemas']['ConnectionProviderItem'];
export type ProviderFamily = ConnectionProviderItem['family'];
export type AgentApproval = components['schemas']['AgentApproval'];

const scope = (agencyId: string, clientId: string) => ({ params: { path: { agency_id: agencyId, client_id: clientId } } });
const one = (agencyId: string, clientId: string, connectionId: string) => ({
  params: { path: { agency_id: agencyId, client_id: clientId, connection_id: connectionId } },
});

export const connectionsKey = (agencyId: string, clientId: string) => clientKey(agencyId, clientId, 'connections');

/** The accounts a client has connected, as the person may see them. */
export const connectionsQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: connectionsKey(agencyId, clientId),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/connections', scope(agencyId, clientId))),
  });

/**
 * The same list as the clients page reads it, once per client, for the state of each row. It has
 * a key of its own under the agency: leaving a client removes that client's workspace data and
 * leaves the agency's list as it is.
 */
export const clientSummaryQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: tenantKey(agencyId, 'clients', 'connections', clientId),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/connections', scope(agencyId, clientId))),
    staleTime: 60_000,
  });

/**
 * The providers a person may be offered for this client (021-H1): each one's family, how it
 * connects, whether it can be connected now and what a connect needs. A provider the API has not
 * registered is listed with the reason; nothing here is a secret or a setting value.
 */
export const connectionProvidersQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: clientKey(agencyId, clientId, 'connection-providers'),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/connection-providers', scope(agencyId, clientId))),
    staleTime: 60_000,
  });

/** Freshness, the latest run, each stream's covered range and the cost of the day. */
export const coverageQuery = (agencyId: string, clientId: string, connectionId: string) =>
  queryOptions({
    queryKey: [...connectionsKey(agencyId, clientId), connectionId, 'coverage'] as const,
    queryFn: () =>
      call(
        api.GET('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/coverage', one(agencyId, clientId, connectionId)),
      ),
  });

/** Starts an authorization at the provider. The answer is the address the browser goes to. */
export function connect(agencyId: string, clientId: string, input: ConnectInput) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/connections', { ...scope(agencyId, clientId), body: input }));
}

export function reconnect(agencyId: string, clientId: string, connectionId: string, approval: AgentApproval | null) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/reconnect', {
      ...one(agencyId, clientId, connectionId),
      body: approval ? { agent_approval: approval } : null,
    }),
  );
}

/**
 * Queues a read of one stream: its newest data (incremental), or `days` of history before the
 * oldest stored day (backfill). Without an input the API reads the newest data of the provider's
 * first stream. An open run of the same kind on the stream is returned as it is; an open run of
 * the other kind is refused with sync_in_progress.
 */
export function requestSync(agencyId: string, clientId: string, connectionId: string, input: SyncInput | null = null) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/sync', {
      ...one(agencyId, clientId, connectionId),
      body: input,
    }),
  );
}

export function disconnect(agencyId: string, clientId: string, connectionId: string) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/disconnect', one(agencyId, clientId, connectionId)),
  );
}
