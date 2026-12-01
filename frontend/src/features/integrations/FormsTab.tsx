import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { describeError, type ErrorMessage } from '@/api/errors';
import { connectionsQuery, type Connection } from '@/api/connections';
import { connectionFormsQuery, createIntegrationSource, integrationSourcesQuery, integrationsKey, replaceIntegrationSecret, updateIntegrationSource, type IntegrationSource } from '@/api/integrations';
import { useClient } from '@/app/tenant';
import { SelectField } from '@/components/Choice';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { CopyField } from '@/components/CopyField';
import { EmptyState } from '@/components/EmptyState';
import { Field, PasswordField } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon } from '@/components/Icon';
import { QueryStates } from '@/components/ListStates';
import { ErrorNotice, Notice } from '@/components/Notice';
import { RowMenu, type RowAction } from '@/components/RowMenu';
import { ConnectDialog } from '@/features/connections/ConnectDialog';
import { isForms } from '@/features/connections/providers';
import type { MessageId } from '@/i18n';
import { focusFirstInvalid } from '@/lib/focusFirstInvalid';

import { callbackAddress, IntegrationCard, NAME_MAX, NameDialog, nameError, OnOff, SecretDialog, secretError } from './shared';

/** A Tally form ID: the letters and digits after /r/ or /forms/ in the form's address. */
export const TALLY_FORM = /^[A-Za-z0-9]{3,32}$/;

export function formIdError(value: string): MessageId | null {
  if (value.trim() === '') return 'field.error.required';
  return TALLY_FORM.test(value.trim()) ? null : 'integrations.tally.formRule';
}

function AddFormDialog({ onCreated, onClose }: { onCreated: (source: IntegrationSource) => void; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [name, setName] = useState('');
  const [formId, setFormId] = useState('');
  const [secret, setSecret] = useState('');
  const [errors, setErrors] = useState<{ name?: MessageId | null; form?: MessageId | null; secret?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const formRef = useRef<HTMLInputElement>(null);
  const secretRef = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () => createIntegrationSource(agencyId, clientId, { kind: 'tally', name: name.trim(), form_id: formId.trim(), secret }),
    gcTime: 0,
    async onSuccess(issued) {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
      onCreated(issued.source);
    },
    onError: (failure) =>
      setProblem(describeError(failure, { validation_failed: 'integrations.sources.error.refused', integration_unavailable: 'integrations.tally.unavailable' })),
  });
  const submit = () => {
    const found = { name: nameError(name), form: formIdError(formId), secret: secretError(secret) };
    setErrors(found);
    setProblem(null);
    if (!focusFirstInvalid([found.name, nameRef], [found.form, formRef], [found.secret, secretRef])) request.mutate();
  };
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.tally.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="tally-name"
        ref={nameRef}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        required
        value={name}
        onChange={setName}
        error={errors.name}
      />
      <Field
        id="tally-form"
        ref={formRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={32}
        label={<FormattedMessage id="integrations.tally.form" />}
        hint={<FormattedMessage id="integrations.tally.formHint" />}
        required
        value={formId}
        onChange={setFormId}
        error={errors.form}
      />
      <PasswordField
        id="tally-secret"
        ref={secretRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={256}
        label={<FormattedMessage id="integrations.tally.secret" />}
        hint={<FormattedMessage id="integrations.tally.secretHint" />}
        required
        value={secret}
        onChange={setSecret}
        error={errors.secret}
      />
    </FormDialog>
  );
}

/** What to set in Tally: the webhook address, the same signing secret and the hidden ts_ref field, which carries only the tracker's one-time reference (021-A3.0, D-129). */
function TallySetup({ source, onClose }: { source: IntegrationSource; onClose: () => void }) {
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.tally.setup.title" values={{ name: source.name }} />}
    >
      <CopyField id={`tally-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} />
      <ol className="a-steps">
        <li>
          <FormattedMessage id="integrations.tally.setup.webhook" values={{ form: <span className="u-mono u-ltr">{source.form_id ?? ''}</span> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.tally.setup.secret" />
        </li>
        <li>
          <FormattedMessage id="integrations.tally.setup.field" values={{ field: <span className="u-mono u-ltr">ts_ref</span> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.tally.setup.reference" values={{ method: <span className="u-mono u-ltr">continuityReference("tally")</span> }} />
        </li>
      </ol>
    </FormDialog>
  );
}

/** The Tally forms of the client, each bound to one form and signed with its owner's secret (021-A3.1). Owners and admins only. */
function TallyCard() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const sources = useQuery(integrationSourcesQuery(agencyId, clientId));
  const [adding, setAdding] = useState(false);
  const [setup, setSetup] = useState<IntegrationSource | null>(null);
  const [open, setOpen] = useState<{ source: IntegrationSource; what: 'secret' | 'rename' | 'off' } | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
  const turnOn = useMutation({
    mutationFn: (source: IntegrationSource) => updateIntegrationSource(agencyId, clientId, source.id, { status: 'active' }),
    onSuccess: () => {
      setProblem(null);
      return refresh();
    },
    onError: (failure) => setProblem(describeError(failure, { integration_unavailable: 'integrations.tally.unavailable' })),
  });
  const rows = (sources.data ?? []).filter((source) => source.kind === 'tally').sort((first, second) => first.created_at.localeCompare(second.created_at));
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  const actionsOf = (source: IntegrationSource): RowAction[] => [
    { id: 'setup', ...say('integrations.tally.setupAction'), onAction: () => setSetup(source) },
    { id: 'secret', ...say('integrations.action.replaceSecret'), onAction: () => setOpen({ source, what: 'secret' }) },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen({ source, what: 'rename' }) },
    source.status === 'active'
      ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen({ source, what: 'off' }) }
      : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate(source) },
  ];

  return (
    <IntegrationCard
      id="tally-title"
      icon="file-text"
      title={<FormattedMessage id="integrations.tally.title" />}
      lead={<FormattedMessage id="integrations.tally.lead" />}
      action={
        sources.isSuccess ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size="sm" />
            <FormattedMessage id="integrations.tally.new" />
          </button>
        ) : undefined
      }
      footer={
        <>
          <Icon name="info" size="sm" />
          <FormattedMessage id="integrations.tally.footer" />
        </>
      }
    >
      <QueryStates query={sources} />
      <div className="a-pad--x">
        <ErrorNotice message={problem} />
      </div>
      {sources.isSuccess && rows.length === 0 ? (
        <EmptyState icon="file-text" title={<FormattedMessage id="integrations.tally.empty.title" />} level={3}>
          <FormattedMessage id="integrations.tally.empty.text" />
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
                  <FormattedMessage id="integrations.tally.form" />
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
                      <FormattedMessage id="integrations.kind.tally" />
                    </span>
                  </td>
                  <td>
                    <OnOff on={source.status === 'active'} onWord="integrations.state.receiving" />
                  </td>
                  <td>
                    <span className="u-mono u-ltr">{source.form_id}</span>
                  </td>
                  <td className="is-num">
                    <RowMenu label={intl.formatMessage({ id: 'links.actionsForNamed' }, { name: source.name })} actions={actionsOf(source)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {adding ? (
        <AddFormDialog
          onClose={() => setAdding(false)}
          onCreated={(source) => {
            setAdding(false);
            setSetup(source);
          }}
        />
      ) : null}
      {setup ? <TallySetup source={setup} onClose={() => setSetup(null)} /> : null}
      {open?.what === 'secret' ? (
        <SecretDialog
          title={<FormattedMessage id="integrations.tally.replaceSecret" values={{ name: open.source.name }} />}
          label="integrations.tally.secret"
          hint="integrations.tally.secretHint"
          text={<FormattedMessage id="integrations.secret.overlap" />}
          onSave={(value) => replaceIntegrationSecret(agencyId, clientId, open.source.id, value).then(refresh)}
          onClose={() => setOpen(null)}
        />
      ) : null}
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
          text="integrations.tally.off.text"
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

/** What to know after Connect registered the webhook: the hidden field, the tracker's reference and the plan Typeform requires (021-A3.2). */
function TypeformSetup({ source, missing, onClose }: { source: IntegrationSource; missing: boolean; onClose: () => void }) {
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.typeform.setup.title" values={{ name: source.name }} />}
    >
      {missing ? (
        <Notice tone="warning">
          <FormattedMessage id="integrations.typeform.setup.missing" values={{ field: <span className="u-mono u-ltr">ts_ref</span> }} />
        </Notice>
      ) : null}
      <ol className="a-steps">
        <li>
          <FormattedMessage id="integrations.typeform.setup.webhook" values={{ form: <span className="u-mono u-ltr">{source.form_id ?? ''}</span> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.typeform.setup.field" values={{ field: <span className="u-mono u-ltr">ts_ref</span> }} />
        </li>
        <li>
          <FormattedMessage
            id="integrations.typeform.setup.reference"
            values={{ method: <span className="u-mono u-ltr">continuityReference("typeform")</span>, option: <span className="u-mono u-ltr">hidden</span> }}
          />
        </li>
        <li>
          <FormattedMessage id="integrations.typeform.setup.plan" />
        </li>
      </ol>
    </FormDialog>
  );
}

/** Choose a form of a connected Typeform account; Connect registers its webhook (021-A3.2). */
function AddTypeformDialog({
  connections,
  onCreated,
  onClose,
}: {
  connections: Connection[];
  onCreated: (source: IntegrationSource, missing: boolean) => void;
  onClose: () => void;
}) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [connectionId, setConnectionId] = useState(connections[0]?.id ?? '');
  const forms = useQuery({ ...connectionFormsQuery(agencyId, clientId, connectionId), enabled: connectionId !== '' });
  const [formId, setFormId] = useState('');
  const [name, setName] = useState('');
  const [errors, setErrors] = useState<{ name?: MessageId | null; form?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const chosen = forms.data?.forms.find((item) => item.id === formId);
  const request = useMutation({
    mutationFn: () =>
      createIntegrationSource(agencyId, clientId, {
        kind: 'typeform',
        name: (name.trim() || chosen?.title || formId).slice(0, NAME_MAX),
        form_id: formId,
        connection_id: connectionId,
      }),
    gcTime: 0,
    async onSuccess(issued) {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
      onCreated(issued.source, (issued.warnings ?? []).includes('hidden_field_missing'));
    },
    onError: (failure) => setProblem(describeError(failure, typeformErrors)),
  });
  const submit = () => {
    const found = { name: name.trim() === '' ? null : nameError(name), form: formId === '' ? ('integrations.typeform.formRequired' as const) : null };
    setErrors(found);
    setProblem(null);
    if (found.form) return;
    if (!focusFirstInvalid([found.name, nameRef])) request.mutate();
  };
  const accountLabel = (item: Connection) => item.account?.label ?? item.account?.external_account_id ?? intl.formatMessage({ id: 'provider.typeform' });
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.typeform.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      {connections.length > 1 ? (
        <SelectField
          label={<FormattedMessage id="integrations.typeform.account" />}
          value={connectionId}
          onChange={(value) => {
            setConnectionId(value);
            setFormId('');
          }}
          options={connections.map((item) => ({ value: item.id, label: accountLabel(item) }))}
        />
      ) : null}
      <QueryStates query={forms} />
      {forms.isError ? <ErrorNotice message={describeError(forms.error, typeformErrors)} /> : null}
      {forms.isSuccess && forms.data.forms.length === 0 ? (
        <p className="c-help">
          <FormattedMessage id="integrations.typeform.noForms" />
        </p>
      ) : null}
      {forms.isSuccess && forms.data.forms.length > 0 ? (
        <SelectField
          label={<FormattedMessage id="integrations.typeform.form" />}
          value={formId}
          onChange={setFormId}
          hint={errors.form ? <FormattedMessage id={errors.form} /> : <FormattedMessage id="integrations.typeform.formHint" />}
          options={[
            { value: '', label: intl.formatMessage({ id: 'integrations.typeform.formPlaceholder' }) },
            ...forms.data.forms.map((item) => ({ value: item.id, label: item.title ?? item.id, hint: item.id })),
          ]}
        />
      ) : null}
      <Field
        id="typeform-name"
        ref={nameRef}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        hint={<FormattedMessage id="integrations.typeform.nameHint" />}
        value={name}
        onChange={setName}
        error={errors.name}
      />
    </FormDialog>
  );
}

const typeformErrors = {
  validation_failed: 'integrations.sources.error.refused',
  integration_unavailable: 'integrations.typeform.unavailable',
  public_origin_missing: 'integrations.typeform.error.origin',
  region_unsupported: 'integrations.typeform.error.region',
  form_not_found: 'integrations.typeform.error.form',
  connection_reconnect_required: 'integrations.typeform.error.reconnect',
  connection_inactive: 'integrations.typeform.error.reconnect',
  provider_unavailable: 'integrations.typeform.error.provider',
  provider_refused: 'integrations.typeform.error.refused',
} as const;

/** The Typeform forms of the client: Connect registers each form's webhook through the client's Typeform connection (021-A3.2). Owners and admins only. */
function TypeformCard() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId, client } = useClient();
  const sources = useQuery(integrationSourcesQuery(agencyId, clientId));
  const connected = useQuery(connectionsQuery(agencyId, clientId));
  const accounts = (connected.data ?? []).filter((item) => isForms(item.provider) && item.status === 'active');
  const [connecting, setConnecting] = useState(false);
  const [adding, setAdding] = useState(false);
  const [setup, setSetup] = useState<{ source: IntegrationSource; missing: boolean } | null>(null);
  const [open, setOpen] = useState<{ source: IntegrationSource; what: 'rename' | 'off' } | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
  const turnOn = useMutation({
    mutationFn: (source: IntegrationSource) => updateIntegrationSource(agencyId, clientId, source.id, { status: 'active' }),
    onSuccess: () => {
      setProblem(null);
      return refresh();
    },
    onError: (failure) => setProblem(describeError(failure, typeformErrors)),
  });
  const rows = (sources.data ?? []).filter((source) => source.kind === 'typeform').sort((first, second) => first.created_at.localeCompare(second.created_at));
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  const actionsOf = (source: IntegrationSource): RowAction[] => [
    { id: 'setup', ...say('integrations.tally.setupAction'), onAction: () => setSetup({ source, missing: false }) },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen({ source, what: 'rename' }) },
    source.status === 'active'
      ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen({ source, what: 'off' }) }
      : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate(source) },
  ];
  const ready = sources.isSuccess && connected.isSuccess;

  return (
    <IntegrationCard
      id="typeform-title"
      icon="file-text"
      title={<FormattedMessage id="integrations.typeform.title" />}
      lead={<FormattedMessage id="integrations.typeform.lead" />}
      action={
        ready ? (
          accounts.length > 0 ? (
            <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
              <Icon name="plus" size="sm" />
              <FormattedMessage id="integrations.typeform.new" />
            </button>
          ) : (
            <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setConnecting(true)}>
              <Icon name="plug" size="sm" />
              <FormattedMessage id="integrations.typeform.connect" />
            </button>
          )
        ) : undefined
      }
      footer={
        <>
          <Icon name="info" size="sm" />
          <FormattedMessage id="integrations.typeform.footer" />
        </>
      }
    >
      <QueryStates query={sources} />
      <div className="a-pad--x">
        <ErrorNotice message={problem} />
      </div>
      {ready && rows.length === 0 ? (
        <EmptyState icon="file-text" title={<FormattedMessage id="integrations.typeform.empty.title" />} level={3}>
          <FormattedMessage id={accounts.length > 0 ? 'integrations.typeform.empty.text' : 'integrations.typeform.empty.connect'} />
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
                  <FormattedMessage id="integrations.typeform.form" />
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
                      <FormattedMessage id="integrations.kind.typeform" />
                    </span>
                  </td>
                  <td>
                    <OnOff on={source.status === 'active'} onWord="integrations.state.receiving" />
                  </td>
                  <td>
                    <span className="u-mono u-ltr">{source.form_id}</span>
                  </td>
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
        <ConnectDialog agencyId={agencyId} clientId={clientId} clientName={client.name} place="integrations" offering="forms" onClose={() => setConnecting(false)} />
      ) : null}
      {adding ? (
        <AddTypeformDialog
          connections={accounts}
          onClose={() => setAdding(false)}
          onCreated={(source, missing) => {
            setAdding(false);
            setSetup({ source, missing });
          }}
        />
      ) : null}
      {setup ? <TypeformSetup source={setup.source} missing={setup.missing} onClose={() => setSetup(null)} /> : null}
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
          text="integrations.typeform.off.text"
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

/** A ClickFunnels workspace or funnel ID: digits only (021-A3.3). */
export const CLICKFUNNELS_ID = /^[0-9]{1,19}$/;

function workspaceError(value: string): MessageId | null {
  if (value.trim() === '') return 'field.error.required';
  return CLICKFUNNELS_ID.test(value.trim()) ? null : 'integrations.clickfunnels.idRule';
}

function funnelError(value: string): MessageId | null {
  if (value.trim() === '') return null;
  return CLICKFUNNELS_ID.test(value.trim()) ? null : 'integrations.clickfunnels.idRule';
}

function AddClickFunnelsDialog({ onCreated, onClose }: { onCreated: (source: IntegrationSource) => void; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [name, setName] = useState('');
  const [workspace, setWorkspace] = useState('');
  const [funnel, setFunnel] = useState('');
  const [secret, setSecret] = useState('');
  const [errors, setErrors] = useState<{ name?: MessageId | null; workspace?: MessageId | null; funnel?: MessageId | null; secret?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const workspaceRef = useRef<HTMLInputElement>(null);
  const funnelRef = useRef<HTMLInputElement>(null);
  const secretRef = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () =>
      createIntegrationSource(agencyId, clientId, {
        kind: 'clickfunnels',
        name: name.trim(),
        form_id: workspace.trim(),
        ...(funnel.trim() ? { funnel_id: funnel.trim() } : {}),
        secret,
      }),
    gcTime: 0,
    async onSuccess(issued) {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
      onCreated(issued.source);
    },
    onError: (failure) =>
      setProblem(describeError(failure, { validation_failed: 'integrations.sources.error.refused', integration_unavailable: 'integrations.clickfunnels.unavailable' })),
  });
  const submit = () => {
    const found = { name: nameError(name), workspace: workspaceError(workspace), funnel: funnelError(funnel), secret: secretError(secret) };
    setErrors(found);
    setProblem(null);
    if (!focusFirstInvalid([found.name, nameRef], [found.workspace, workspaceRef], [found.funnel, funnelRef], [found.secret, secretRef])) request.mutate();
  };
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.clickfunnels.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="clickfunnels-name"
        ref={nameRef}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        required
        value={name}
        onChange={setName}
        error={errors.name}
      />
      <Field
        id="clickfunnels-workspace"
        ref={workspaceRef}
        size="md"
        dir="ltr"
        inputMode="numeric"
        autoComplete="off"
        maxLength={19}
        label={<FormattedMessage id="integrations.clickfunnels.workspace" />}
        hint={<FormattedMessage id="integrations.clickfunnels.workspaceHint" />}
        required
        value={workspace}
        onChange={setWorkspace}
        error={errors.workspace}
      />
      <Field
        id="clickfunnels-funnel"
        ref={funnelRef}
        size="md"
        dir="ltr"
        inputMode="numeric"
        autoComplete="off"
        maxLength={19}
        label={<FormattedMessage id="integrations.clickfunnels.funnel" />}
        hint={<FormattedMessage id="integrations.clickfunnels.funnelHint" />}
        value={funnel}
        onChange={setFunnel}
        error={errors.funnel}
      />
      <PasswordField
        id="clickfunnels-secret"
        ref={secretRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={256}
        label={<FormattedMessage id="integrations.clickfunnels.secret" />}
        hint={<FormattedMessage id="integrations.clickfunnels.secretHint" />}
        required
        value={secret}
        onChange={setSecret}
        error={errors.secret}
      />
    </FormDialog>
  );
}

/** What to set in ClickFunnels: the endpoint with this address and the form_submission.created event, its secret, and the hidden input ts_ref that carries only the tracker's one-time reference (021-A3.3, D-129). */
function ClickFunnelsSetup({ source, onClose }: { source: IntegrationSource; onClose: () => void }) {
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.clickfunnels.setup.title" values={{ name: source.name }} />}
    >
      <CopyField id={`clickfunnels-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} />
      <ol className="a-steps">
        <li>
          <FormattedMessage id="integrations.clickfunnels.setup.endpoint" values={{ event: <span className="u-mono u-ltr">form_submission.created</span> }} />
        </li>
        <li>
          {/* 021-A3.3 review O-1: the step names the action that takes the secret. */}
          <FormattedMessage id="integrations.clickfunnels.setup.secret" values={{ action: <strong><FormattedMessage id="integrations.action.replaceSecret" /></strong> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.clickfunnels.setup.field" values={{ field: <span className="u-mono u-ltr">ts_ref</span> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.clickfunnels.setup.reference" values={{ method: <span className="u-mono u-ltr">continuityReference("clickfunnels")</span> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.clickfunnels.setup.plan" />
        </li>
      </ol>
    </FormDialog>
  );
}

/** The ClickFunnels opt-in sources of the client, each bound to a workspace and optionally a funnel (021-A3.3). Owners and admins only. */
function ClickFunnelsCard() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const sources = useQuery(integrationSourcesQuery(agencyId, clientId));
  const [adding, setAdding] = useState(false);
  const [setup, setSetup] = useState<IntegrationSource | null>(null);
  const [open, setOpen] = useState<{ source: IntegrationSource; what: 'secret' | 'rename' | 'off' } | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
  const turnOn = useMutation({
    mutationFn: (source: IntegrationSource) => updateIntegrationSource(agencyId, clientId, source.id, { status: 'active' }),
    onSuccess: () => {
      setProblem(null);
      return refresh();
    },
    onError: (failure) => setProblem(describeError(failure, { integration_unavailable: 'integrations.clickfunnels.unavailable' })),
  });
  const rows = (sources.data ?? []).filter((source) => source.kind === 'clickfunnels').sort((first, second) => first.created_at.localeCompare(second.created_at));
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  const actionsOf = (source: IntegrationSource): RowAction[] => [
    { id: 'setup', ...say('integrations.tally.setupAction'), onAction: () => setSetup(source) },
    { id: 'secret', ...say('integrations.action.replaceSecret'), onAction: () => setOpen({ source, what: 'secret' }) },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen({ source, what: 'rename' }) },
    source.status === 'active'
      ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen({ source, what: 'off' }) }
      : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate(source) },
  ];

  return (
    <IntegrationCard
      id="clickfunnels-title"
      icon="file-text"
      title={<FormattedMessage id="integrations.clickfunnels.title" />}
      lead={<FormattedMessage id="integrations.clickfunnels.lead" />}
      action={
        sources.isSuccess ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size="sm" />
            <FormattedMessage id="integrations.clickfunnels.new" />
          </button>
        ) : undefined
      }
      footer={
        <>
          <Icon name="info" size="sm" />
          <FormattedMessage id="integrations.clickfunnels.footer" />
        </>
      }
    >
      <QueryStates query={sources} />
      <div className="a-pad--x">
        <ErrorNotice message={problem} />
      </div>
      {sources.isSuccess && rows.length === 0 ? (
        <EmptyState icon="file-text" title={<FormattedMessage id="integrations.clickfunnels.empty.title" />} level={3}>
          <FormattedMessage id="integrations.clickfunnels.empty.text" />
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
                  <FormattedMessage id="integrations.clickfunnels.workspace" />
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
                      {source.funnel_id ? (
                        <FormattedMessage id="integrations.clickfunnels.funnelNamed" values={{ funnel: <span className="u-mono u-ltr">{source.funnel_id}</span> }} />
                      ) : (
                        <FormattedMessage id="integrations.kind.clickfunnels" />
                      )}
                    </span>
                  </td>
                  <td>
                    <OnOff on={source.status === 'active'} onWord="integrations.state.receiving" />
                  </td>
                  <td>
                    <span className="u-mono u-ltr">{source.form_id}</span>
                  </td>
                  <td className="is-num">
                    <RowMenu label={intl.formatMessage({ id: 'links.actionsForNamed' }, { name: source.name })} actions={actionsOf(source)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {adding ? (
        <AddClickFunnelsDialog
          onClose={() => setAdding(false)}
          onCreated={(source) => {
            setAdding(false);
            setSetup(source);
          }}
        />
      ) : null}
      {setup ? <ClickFunnelsSetup source={setup} onClose={() => setSetup(null)} /> : null}
      {open?.what === 'secret' ? (
        <SecretDialog
          title={<FormattedMessage id="integrations.clickfunnels.replaceSecret" values={{ name: open.source.name }} />}
          label="integrations.clickfunnels.secret"
          hint="integrations.clickfunnels.secretHint"
          text={<FormattedMessage id="integrations.secret.overlap" />}
          onSave={(value) => replaceIntegrationSecret(agencyId, clientId, open.source.id, value).then(refresh)}
          onClose={() => setOpen(null)}
        />
      ) : null}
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
          text="integrations.clickfunnels.off.text"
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

/** Form tools whose submissions become leads (specification 021, Wave A). */
export function FormsTab() {
  return (
    <div className="l-stack">
      <TallyCard />
      <TypeformCard />
      <ClickFunnelsCard />
    </div>
  );
}
