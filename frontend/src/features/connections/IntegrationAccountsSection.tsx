import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { connectionsKey, reconnect, type Connection } from '@/api/connections';
import { describeError, type ErrorMessage } from '@/api/errors';
import { ErrorNotice } from '@/components/Notice';
import { Day } from '@/components/Time';
import { cx } from '@/lib/cx';

import { StatusBadge } from './ConnectionCard';
import { DisconnectDialog } from './DisconnectDialog';
import { connectionErrors } from './errors';
import { leaveForProvider } from './leaveForProvider';
import { ProviderMark, useProviderName } from './ProviderMark';
import { integrationTabOf } from './providers';

interface IntegrationAccountsSectionProps {
  agencyId: string;
  clientId: string;
  /** True for an owner or admin. The API's own flags decide each action in any case. */
  manager: boolean;
  /** This client's form, booking and CRM connections that are not disconnected. */
  connections: readonly Connection[];
}

/**
 * Form, booking and CRM accounts (D-138 4.8): the Typeform, Calendly and HighLevel accounts whose
 * events reach Connect through the sources of the Forms and the Bookings and CRM tabs. They have
 * no streams of their own, so they sit apart from the accounts whose data Connect reads, as the
 * reader of public profiles does. Each names the tab that uses it and keeps Reconnect and Disconnect.
 */
export function IntegrationAccountsSection({ agencyId, clientId, manager, connections }: IntegrationAccountsSectionProps) {
  if (connections.length === 0) return null;
  return (
    <section className="c-card" aria-labelledby="integration-accounts-title">
      <div className="c-card__header">
        <div>
          <h2 className="c-card__title" id="integration-accounts-title">
            <FormattedMessage id="connections.integrationAccounts.title" />
          </h2>
          <p className="c-card__subtitle">
            <FormattedMessage id="connections.integrationAccounts.lead" />
          </p>
        </div>
      </div>
      <div className="c-card__body c-card__body--flush">
        <div className="c-table-wrap">
          <table className="c-table">
            <thead>
              <tr>
                <th scope="col">
                  <FormattedMessage id="connections.integrationAccounts.account" />
                </th>
                <th scope="col">
                  <FormattedMessage id="connections.integrationAccounts.connected" />
                </th>
                <th scope="col">
                  <FormattedMessage id="connections.integrationAccounts.usedIn" />
                </th>
                <th scope="col">
                  <FormattedMessage id="connections.integrationAccounts.state" />
                </th>
                {manager ? (
                  <th scope="col">
                    <span className="u-sr">
                      <FormattedMessage id="connections.integrationAccounts.actions" />
                    </span>
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {connections.map((connection) => (
                <AccountRow key={connection.id} agencyId={agencyId} clientId={clientId} manager={manager} connection={connection} />
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

/** The tab of the Integrations page that uses the account; the Forms tab opens for owners and admins only. */
function UsedIn({ agencyId, clientId, provider, manager }: { agencyId: string; clientId: string; provider: string; manager: boolean }) {
  const tab = integrationTabOf(provider);
  if (tab === null) return null;
  const name = <FormattedMessage id={tab === 'forms' ? 'integrations.tab.forms' : 'integrations.tab.bookings'} />;
  if (tab === 'forms' && !manager) return name;
  return (
    <Link to="/agencies/$agencyId/clients/$clientId/integrations" params={{ agencyId, clientId }} search={{ tab }}>
      {name}
    </Link>
  );
}

function AccountRow({ agencyId, clientId, manager, connection }: { agencyId: string; clientId: string; manager: boolean; connection: Connection }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const providerName = useProviderName()(connection.provider);
  const [disconnecting, setDisconnecting] = useState(false);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  // These providers ask for no account holder's approval (021-H1), so a reconnect is one request.
  const again = useMutation({
    mutationFn: () => reconnect(agencyId, clientId, connection.id, null),
    onSuccess: ({ authorization_url: address }) => setProblem(leaveForProvider(address, { agencyId, clientId })),
    async onError(failure) {
      setProblem(describeError(failure, connectionErrors));
      await queryClient.invalidateQueries({ queryKey: connectionsKey(agencyId, clientId) });
    },
  });
  const account = connection.account?.label ?? connection.account?.external_account_id ?? null;
  const name = account ? `${providerName} (${account})` : providerName;
  return (
    <tr>
      <td>
        <span className="l-cluster">
          <ProviderMark provider={connection.provider} />
          <span>
            <span className="c-table__primary">{providerName}</span>
            {account ? <span className="c-table__sub u-ltr">{account}</span> : null}
          </span>
        </span>
      </td>
      <td>
        <Day value={connection.connected_at} />
      </td>
      <td>
        <UsedIn agencyId={agencyId} clientId={clientId} provider={connection.provider} manager={manager} />
      </td>
      <td>
        <StatusBadge connection={connection} />
      </td>
      {manager ? (
        <td>
          <span className="l-cluster" role="group" aria-label={intl.formatMessage({ id: 'connections.integrationAccounts.actionsFor' }, { name })}>
            {connection.actions.reconnect ? (
              <button
                type="button"
                className={cx('c-btn c-btn--primary c-btn--sm', again.isPending && 'is-loading')}
                aria-busy={again.isPending || undefined}
                onClick={() => {
                  setProblem(null);
                  if (!again.isPending) again.mutate();
                }}
              >
                {again.isPending ? <span className="c-spinner" aria-hidden="true" /> : null}
                <FormattedMessage id="connections.reconnect" />
              </button>
            ) : null}
            {connection.actions.disconnect ? (
              <button type="button" className="c-btn c-btn--ghost c-btn--sm" onClick={() => setDisconnecting(true)}>
                <FormattedMessage id="connections.disconnect" />
              </button>
            ) : null}
          </span>
          <ErrorNotice message={problem} />
          {disconnecting ? (
            <DisconnectDialog agencyId={agencyId} clientId={clientId} connection={connection} name={name} onClose={() => setDisconnecting(false)} />
          ) : null}
        </td>
      ) : null}
    </tr>
  );
}
