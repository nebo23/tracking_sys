import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { describeError, type ErrorMessage } from '@/api/errors';
import { createIntegrationSource, integrationSourcesQuery, integrationsKey, replaceIntegrationSecret, updateIntegrationSource, type IntegrationSource } from '@/api/integrations';
import { useClient } from '@/app/tenant';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { CopyField } from '@/components/CopyField';
import { EmptyState } from '@/components/EmptyState';
import { Field, PasswordField } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon } from '@/components/Icon';
import { QueryStates } from '@/components/ListStates';
import { ErrorNotice } from '@/components/Notice';
import { RowMenu, type RowAction } from '@/components/RowMenu';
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

/** Form tools whose submissions become leads (specification 021, Wave A). */
export function FormsTab() {
  return (
    <div className="l-stack">
      <TallyCard />
    </div>
  );
}
