import type { MessageId } from '@/i18n';

// The sentences for the refusals of the connection operations (docs/engineering/connectors.md).
// A unit test compares these codes with the ones the API can raise.
export const connectionErrors: Partial<Record<string, MessageId>> = {
  provider_unavailable: 'connections.error.provider_unavailable',
  connector_not_configured: 'connections.error.provider_unavailable',
  agent_approval_required: 'connections.error.agent_approval_required',
  invalid_account: 'connections.error.invalid_account',
  account_unavailable: 'connections.error.account_unavailable',
  account_mismatch: 'connections.error.account_mismatch',
  account_already_connected: 'connections.error.account_already_connected',
  connection_failed: 'connections.error.connection_failed',
  // 021-B1.2: the store's owner declined the read key in WordPress.
  connection_cancelled: 'connections.error.connection_cancelled',
  connection_denied: 'connections.error.connection_denied',
  connection_changed: 'connections.error.connection_changed',
  connection_not_active: 'connections.error.connection_not_active',
  reconnect_not_available: 'connections.error.reconnect_not_available',
  scopes_missing: 'connections.error.scopes_missing',
  sync_in_progress: 'connections.error.sync_in_progress',
  sync_required: 'connections.error.sync_required',
  invalid_stream: 'connections.error.invalid_stream',
  invalid_backfill: 'connections.error.invalid_backfill',
  // 021-B1.1 (D-118 A2): a store without read_all_orders reads no history beyond 60 days.
  history_limited: 'connections.error.history_limited',
  // 017-A: the plan of the agency allows no more connections (named when the API names it).
  plan_limit_reached: 'connections.error.plan_limit_reached',
  // In these operations a refusal means the role, and a conflict means the state moved on.
  access_denied: 'connections.error.access_denied',
};
