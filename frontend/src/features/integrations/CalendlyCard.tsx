import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { connectionsQuery, type Connection } from '@/api/connections';
import { describeError, type ErrorMessage } from '@/api/errors';
import { createIntegrationSource, integrationSourcesQuery, integrationsKey, updateIntegrationSource, type IntegrationSource } from '@/api/integrations';
import { useClient } from '@/app/tenant';
import { SelectField } from '@/components/Choice';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { Field } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon } from '@/components/Icon';
import { QueryStates } from '@/components/ListStates';
import { ErrorNotice } from '@/components/Notice';
import { RowMenu, type RowAction } from '@/components/RowMenu';
import { ConnectDialog } from '@/features/connections/ConnectDialog';
import { isBookings } from '@/features/connections/providers';
import type { MessageId } from '@/i18n';
import { focusFirstInvalid } from '@/lib/focusFirstInvalid';

import { IntegrationCard, IntegrationDeliveryCounts, NAME_MAX, NameDialog, nameError, OnOff } from './shared';

const calendlyErrors = {
  validation_failed: 'integrations.sources.error.refused',
  integration_unavailable: 'integrations.calendly.unavailable',
  public_origin_missing: 'integrations.calendly.error.origin',
  source_exists: 'integrations.calendly.error.exists',
  subscription_exists: 'integrations.calendly.error.subscription',
  connection_reconnect_required: 'integrations.calendly.error.reconnect',
  connection_inactive: 'integrations.calendly.error.reconnect',
  provider_unavailable: 'integrations.calendly.error.provider',
  provider_refused: 'integrations.calendly.error.refused',
} as const;

/** What happens after Connect created the subscription: the embed, the tracker's continuity and what is linked (021-A4.1). */
function CalendlySetup({ source, onClose }: { source: IntegrationSource; onClose: () => void }) {
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.calendly.setup.title" values={{ name: source.name }} />}
    >
      <ol className="a-steps">
        <li>
          <FormattedMessage id="integrations.calendly.setup.subscription" />
        </li>
        <li>
          <FormattedMessage id="integrations.calendly.setup.embed" values={{ option: <span className="u-mono u-ltr">continuity: {'{ calendly: true }'}</span> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.calendly.setup.link" />
        </li>
        <li>
          <FormattedMessage id="integrations.calendly.setup.plan" />
        </li>
      </ol>
    </FormDialog>
  );
}

/** Choose a connected Calendly user without an active source; Connect creates its subscription (021-A4.1). */
function AddCalendlyDialog({ connections, onCreated, onClose }: { connections: Connection[]; onCreated: (source: IntegrationSource) => void; onClose: () => void }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [connectionId, setConnectionId] = useState(connections[0]?.id ?? '');
  const [name, setName] = useState('');
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const accountLabel = (item: Connection) => item.account?.label ?? item.account?.external_account_id ?? intl.formatMessage({ id: 'provider.calendly' });
  const request = useMutation({
    mutationFn: () => {
      const chosen = connections.find((item) => item.id === connectionId);
      const fallback = intl.formatMessage({ id: 'integrations.calendly.defaultName' }, { account: chosen ? accountLabel(chosen) : '' });
      return createIntegrationSource(agencyId, clientId, { kind: 'calendly', name: (name.trim() || fallback).slice(0, NAME_MAX), connection_id: connectionId });
    },
    gcTime: 0,
    async onSuccess(issued) {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
      onCreated(issued.source);
    },
    onError: (failure) => setProblem(describeError(failure, calendlyErrors)),
  });
  const submit = () => {
    const found = name.trim() === '' ? null : nameError(name);
    setError(found);
    setProblem(null);
    if (!focusFirstInvalid([found, nameRef])) request.mutate();
  };
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.calendly.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <p className="u-secondary">
        <FormattedMessage id="integrations.calendly.newLead" />
      </p>
      {connections.length > 1 ? (
        <SelectField
          label={<FormattedMessage id="integrations.calendly.account" />}
          value={connectionId}
          onChange={setConnectionId}
          options={connections.map((item) => ({ value: item.id, label: accountLabel(item) }))}
        />
      ) : null}
      <Field
        id="calendly-name"
        ref={nameRef}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        hint={<FormattedMessage id="integrations.calendly.nameHint" />}
        value={name}
        onChange={setName}
        error={error}
      />
    </FormDialog>
  );
}

/**
 * The Calendly bookings of the client: Connect creates, for each connected Calendly user, one
 * webhook subscription of new and cancelled bookings (021-A4.1, D-122 WA-4). Owners and admins only.
 */
export function CalendlyCard() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId, client } = useClient();
  const sources = useQuery(integrationSourcesQuery(agencyId, clientId));
  const connected = useQuery(connectionsQuery(agencyId, clientId));
  const accounts = (connected.data ?? []).filter((item) => isBookings(item.provider) && item.status === 'active');
  const rows = (sources.data ?? []).filter((source) => source.kind === 'calendly').sort((first, second) => first.created_at.localeCompare(second.created_at));
  // One active source per Calendly user: each would receive every booking of that user.
  const free = accounts.filter((account) => !rows.some((source) => source.connection_id === account.id && source.status === 'active'));
  const [connecting, setConnecting] = useState(false);
  const [adding, setAdding] = useState(false);
  const [setup, setSetup] = useState<IntegrationSource | null>(null);
  const [open, setOpen] = useState<{ source: IntegrationSource; what: 'rename' | 'off' } | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
  const turnOn = useMutation({
    mutationFn: (source: IntegrationSource) => updateIntegrationSource(agencyId, clientId, source.id, { status: 'active' }),
    onSuccess: () => {
      setProblem(null);
      return refresh();
    },
    onError: (failure) => setProblem(describeError(failure, calendlyErrors)),
  });
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  const actionsOf = (source: IntegrationSource): RowAction[] => [
    { id: 'setup', ...say('integrations.tally.setupAction'), onAction: () => setSetup(source) },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen({ source, what: 'rename' }) },
    source.status === 'active'
      ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen({ source, what: 'off' }) }
      : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate(source) },
  ];
  const accountOf = (source: IntegrationSource) => {
    const found = (connected.data ?? []).find((item) => item.id === source.connection_id);
    return found?.account?.label ?? found?.account?.external_account_id ?? null;
  };
  const ready = sources.isSuccess && connected.isSuccess;

  return (
    <IntegrationCard
      id="calendly-title"
      icon="calendar"
      title={<FormattedMessage id="integrations.calendly.title" />}
      lead={<FormattedMessage id="integrations.calendly.lead" />}
      action={
        ready ? (
          free.length > 0 ? (
            <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
              <Icon name="plus" size="sm" />
              <FormattedMessage id="integrations.calendly.new" />
            </button>
          ) : (
            <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setConnecting(true)}>
              <Icon name="plug" size="sm" />
              <FormattedMessage id="integrations.calendly.connect" />
            </button>
          )
        ) : undefined
      }
      footer={
        <>
          <Icon name="info" size="sm" />
          <FormattedMessage id="integrations.calendly.footer" />
        </>
      }
    >
      <QueryStates query={sources} />
      <div className="a-pad--x">
        <ErrorNotice message={problem} />
      </div>
      {ready && rows.length === 0 ? (
        <EmptyState icon="calendar" title={<FormattedMessage id="integrations.calendly.empty.title" />} level={3}>
          <FormattedMessage id={accounts.length > 0 ? 'integrations.calendly.empty.text' : 'integrations.calendly.empty.connect'} />
        </EmptyState>
      ) : null}
      {rows.length > 0 ? (
        <div className="c-table-wrap">
          <table className="c-table">
            <thead>
              <tr>
                <th scope="col">
                  <FormattedMessage id="integrations.name" />
                </th>
                <th scope="col">
                  <FormattedMessage id="team.column.state" />
                </th>
                <th scope="col">
                  <FormattedMessage id="integrations.calendly.account" />
                </th>
                <th scope="col">
                  <span className="u-sr">
                    <FormattedMessage id="clients.column.actions" />
                  </span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((source) => (
                <tr key={source.id}>
                  <td>
                    <span className="c-table__primary">{source.name}</span>
                    <span className="c-table__sub">
                      <FormattedMessage id="integrations.kind.calendly" />
                    </span>
                    <IntegrationDeliveryCounts sourceId={source.id} />
                  </td>
                  <td>
                    <OnOff on={source.status === 'active'} onWord="integrations.state.receiving" />
                  </td>
                  <td>{accountOf(source) ?? <FormattedMessage id="integrations.calendly.accountGone" />}</td>
                  <td className="is-num">
                    <RowMenu label={intl.formatMessage({ id: 'links.actionsForNamed' }, { name: source.name })} actions={actionsOf(source)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {connecting ? (
        <ConnectDialog agencyId={agencyId} clientId={clientId} clientName={client.name} place="integrations" offering="bookings" onClose={() => setConnecting(false)} />
      ) : null}
      {adding ? (
        <AddCalendlyDialog
          connections={free}
          onClose={() => setAdding(false)}
          onCreated={(source) => {
            setAdding(false);
            setSetup(source);
          }}
        />
      ) : null}
      {setup ? <CalendlySetup source={setup} onClose={() => setSetup(null)} /> : null}
      {open?.what === 'rename' ? (
        <NameDialog
          title={<FormattedMessage id="integrations.rename" values={{ name: open.source.name }} />}
          initial={open.source.name}
          onSave={(name) => updateIntegrationSource(agencyId, clientId, open.source.id, { name }).then(refresh)}
          onClose={() => setOpen(null)}
        />
      ) : null}
      {open?.what === 'off' ? (
        <ConfirmDialog
          title="integrations.sources.off.title"
          values={{ name: open.source.name }}
          text="integrations.calendly.off.text"
          submit="links.action.turnOff"
          keep="links.sites.off.keep"
          danger
          onConfirm={async () => {
            await updateIntegrationSource(agencyId, clientId, open.source.id, { status: 'disabled' });
            await refresh();
            setOpen(null);
          }}
          onClose={() => setOpen(null)}
        />
      ) : null}
    </IntegrationCard>
  );
}
