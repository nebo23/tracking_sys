import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { connectionsQuery, type Connection } from '@/api/connections';
import { describeError, type ErrorMessage } from '@/api/errors';
import { createIntegrationSource, integrationSourcesQuery, integrationsKey, updateIntegrationSource, type IntegrationSource } from '@/api/integrations';
import { useClient } from '@/app/tenant';
import { SelectField } from '@/components/Choice';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { CopyField } from '@/components/CopyField';
import { EmptyState } from '@/components/EmptyState';
import { Field } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon } from '@/components/Icon';
import { QueryStates } from '@/components/ListStates';
import { ErrorNotice } from '@/components/Notice';
import { RowMenu, type RowAction } from '@/components/RowMenu';
import { ConnectDialog } from '@/features/connections/ConnectDialog';
import { isCrm } from '@/features/connections/providers';
import type { MessageId } from '@/i18n';
import { focusFirstInvalid } from '@/lib/focusFirstInvalid';

import { callbackAddress, IntegrationCard, IntegrationDeliveryCounts, NAME_MAX, NameDialog, nameError, OnOff } from './shared';

const highLevelErrors = {
  validation_failed: 'integrations.sources.error.refused',
  integration_unavailable: 'integrations.highlevel.unavailable',
  source_exists: 'integrations.highlevel.error.exists',
  connection_inactive: 'integrations.highlevel.error.reconnect',
  connection_not_found: 'integrations.highlevel.error.reconnect',
} as const;

/** The events a HighLevel app turns on for Connect (021-A4.2, fact sheet section 2). */
const EVENTS = ['OpportunityCreate', 'OpportunityStageUpdate', 'OpportunityStatusUpdate', 'AppointmentCreate', 'AppointmentUpdate', 'AppointmentDelete'];

/** What to set in the HighLevel app: the one app-level address and the six events (021-A4.2). */
function HighLevelSetup({ source, onClose }: { source: IntegrationSource; onClose: () => void }) {
  const mono = (text: string) => <span className="u-mono u-ltr">{text}</span>;
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.highlevel.setup.title" values={{ name: source.name }} />}
    >
      <CopyField id={`highlevel-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} />
      <ol className="a-steps">
        <li>
          <FormattedMessage id="integrations.highlevel.setup.address" />
        </li>
        <li>
          <FormattedMessage id="integrations.highlevel.setup.events" values={{ events: <span className="u-mono u-ltr a-break">{EVENTS.join(', ')}</span> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.highlevel.setup.read" />
        </li>
        <li>
          <FormattedMessage id="integrations.highlevel.setup.won" values={{ stage: mono('won') }} />
        </li>
        <li>
          <FormattedMessage id="integrations.highlevel.setup.uninstall" />
        </li>
      </ol>
    </FormDialog>
  );
}

/** Choose a connected sub-account without an active source here; its events then reach it (021-A4.2). */
function AddHighLevelDialog({ connections, onCreated, onClose }: { connections: Connection[]; onCreated: (source: IntegrationSource) => void; onClose: () => void }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [connectionId, setConnectionId] = useState(connections[0]?.id ?? '');
  const [name, setName] = useState('');
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const accountLabel = (item: Connection) => item.account?.label ?? item.account?.external_account_id ?? intl.formatMessage({ id: 'provider.gohighlevel' });
  const request = useMutation({
    mutationFn: () => {
      const chosen = connections.find((item) => item.id === connectionId);
      const fallback = intl.formatMessage({ id: 'integrations.highlevel.defaultName' }, { account: chosen ? accountLabel(chosen) : '' });
      return createIntegrationSource(agencyId, clientId, { kind: 'gohighlevel', name: (name.trim() || fallback).slice(0, NAME_MAX), connection_id: connectionId });
    },
    gcTime: 0,
    async onSuccess(issued) {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
      onCreated(issued.source);
    },
    onError: (failure) => setProblem(describeError(failure, highLevelErrors)),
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
      title={<FormattedMessage id="integrations.highlevel.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <p className="u-secondary">
        <FormattedMessage id="integrations.highlevel.newLead" />
      </p>
      {connections.length > 1 ? (
        <SelectField
          label={<FormattedMessage id="integrations.highlevel.account" />}
          value={connectionId}
          onChange={setConnectionId}
          options={connections.map((item) => ({ value: item.id, label: accountLabel(item) }))}
        />
      ) : null}
      <Field
        id="highlevel-name"
        ref={nameRef}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        hint={<FormattedMessage id="integrations.highlevel.nameHint" />}
        value={name}
        onChange={setName}
        error={error}
      />
    </FormDialog>
  );
}

/**
 * The HighLevel CRM of the client (021-A4.2, D-122 WA-5, D-133 (1)): a connected sub-account's
 * opportunities become deals and its appointments bookings. Every sub-account that installed the
 * app delivers to one app-level address, and Connect reads each opportunity or appointment when
 * HighLevel reports a change. Owners and admins only.
 */
export function HighLevelCard() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId, client } = useClient();
  const sources = useQuery(integrationSourcesQuery(agencyId, clientId));
  const connected = useQuery(connectionsQuery(agencyId, clientId));
  const accounts = (connected.data ?? []).filter((item) => isCrm(item.provider) && item.status === 'active');
  const rows = (sources.data ?? []).filter((source) => source.kind === 'gohighlevel').sort((first, second) => first.created_at.localeCompare(second.created_at));
  // One active source per sub-account: every event of a sub-account reaches one source.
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
    onError: (failure) => setProblem(describeError(failure, highLevelErrors)),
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
      id="highlevel-title"
      icon="route"
      title={<FormattedMessage id="integrations.highlevel.title" />}
      lead={<FormattedMessage id="integrations.highlevel.lead" />}
      action={
        ready ? (
          free.length > 0 ? (
            <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
              <Icon name="plus" size="sm" />
              <FormattedMessage id="integrations.highlevel.new" />
            </button>
          ) : (
            <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setConnecting(true)}>
              <Icon name="plug" size="sm" />
              <FormattedMessage id="integrations.highlevel.connect" />
            </button>
          )
        ) : undefined
      }
      footer={
        <>
          <Icon name="info" size="sm" />
          <FormattedMessage id="integrations.highlevel.footer" />
        </>
      }
    >
      <QueryStates query={sources} />
      <div className="a-pad--x">
        <ErrorNotice message={problem} />
      </div>
      {ready && rows.length === 0 ? (
        <EmptyState icon="route" title={<FormattedMessage id="integrations.highlevel.empty.title" />} level={3}>
          <FormattedMessage id={accounts.length > 0 ? 'integrations.highlevel.empty.text' : 'integrations.highlevel.empty.connect'} />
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
                  <FormattedMessage id="integrations.highlevel.account" />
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
                      <FormattedMessage id="integrations.kind.gohighlevel" />
                    </span>
                    <IntegrationDeliveryCounts sourceId={source.id} />
                  </td>
                  <td>
                    <OnOff on={source.status === 'active'} onWord="integrations.state.receiving" />
                  </td>
                  <td>{accountOf(source) ?? <FormattedMessage id="integrations.highlevel.accountGone" />}</td>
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
        <ConnectDialog agencyId={agencyId} clientId={clientId} clientName={client.name} place="integrations" offering="crm" onClose={() => setConnecting(false)} />
      ) : null}
      {adding ? (
        <AddHighLevelDialog
          connections={free}
          onClose={() => setAdding(false)}
          onCreated={(source) => {
            setAdding(false);
            setSetup(source);
          }}
        />
      ) : null}
      {setup ? <HighLevelSetup source={setup} onClose={() => setSetup(null)} /> : null}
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
          text="integrations.highlevel.off.text"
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
