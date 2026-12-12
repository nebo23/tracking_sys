import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedDate, FormattedMessage, useIntl } from 'react-intl';

import { describeError, type ErrorMessage } from '@/api/errors';
import {
  createIntegrationSource,
  integrationSourcesQuery,
  integrationsKey,
  manychatReferralsQuery,
  replaceIntegrationSecret,
  updateIntegrationSource,
  type IntegrationSource,
} from '@/api/integrations';
import { useClient } from '@/app/tenant';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { CopyField } from '@/components/CopyField';
import { EmptyState } from '@/components/EmptyState';
import { Field } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon } from '@/components/Icon';
import { ListNone, QueryStates } from '@/components/ListStates';
import { ErrorNotice, Notice } from '@/components/Notice';
import { RowMenu, type RowAction } from '@/components/RowMenu';
import { ShownOnceDialog } from '@/components/ShownOnceDialog';
import { dayFormat } from '@/components/Time';
import type { MessageId } from '@/i18n';
import { focusFirstInvalid } from '@/lib/focusFirstInvalid';

import { callbackAddress, Figures, IntegrationCard, IntegrationDeliveryCounts, NAME_MAX, NameDialog, nameError, OnOff } from './shared';

/** The header that carries a ManyChat source's key (021-A5). */
export const MANYCHAT_HEADER = 'X-Connect-Key';

/**
 * The body a flow's External Request sends. Only these fields are read; the placeholders are
 * replaced in the flow. ManyChat's variable syntax is not written here: its documentation is
 * not verified yet (fact sheet section 2).
 */
export const MANYCHAT_BODY = JSON.stringify(
  {
    event_key: '<the same value on every retry of one referral>',
    flow: '<flow name>',
    campaign: '<campaign>',
    content: '<content>',
    ad_id: '<ad ID, digits>',
    ts_ref: '<one-time reference from the Connect tracker>',
  },
  null,
  2,
);

const unavailable = { integration_unavailable: 'integrations.manychat.unavailable' } as const;

function AddManychatDialog({ onCreated, onClose }: { onCreated: (source: IntegrationSource, key: string | null) => void; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [name, setName] = useState('');
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () => createIntegrationSource(agencyId, clientId, { kind: 'manychat', name: name.trim() }),
    // The answer holds the issued key. It is handed on and not kept.
    gcTime: 0,
    async onSuccess(issued) {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
      onCreated(issued.source, issued.signing_secret ?? null);
    },
    onError: (failure) => setProblem(describeError(failure, { validation_failed: 'integrations.sources.error.refused', ...unavailable })),
  });
  const submit = () => {
    const found = nameError(name);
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
      title={<FormattedMessage id="integrations.manychat.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="manychat-name"
        ref={nameRef}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        hint={<FormattedMessage id="integrations.manychat.nameHint" />}
        // The dialog was opened to add this source.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
        required
        value={name}
        onChange={setName}
        error={error}
      />
      <Notice tone="info" quiet>
        <FormattedMessage id="integrations.manychat.keyIssued" />
      </Notice>
    </FormDialog>
  );
}

/** What to set in the flow's External Request: the address, the key's header and the body (021-A5). Never the key itself. */
function ManychatSteps() {
  return (
    <>
      <CopyField id="manychat-body" label={<FormattedMessage id="integrations.manychat.body" />} value={MANYCHAT_BODY} multiline />
      <ol className="a-steps">
        <li>
          <FormattedMessage id="integrations.manychat.setup.request" values={{ method: <span className="u-mono u-ltr">POST</span> }} />
        </li>
        <li>
          <FormattedMessage
            id="integrations.manychat.setup.header"
            values={{ header: <span className="u-mono u-ltr">{MANYCHAT_HEADER}</span>, action: <strong><FormattedMessage id="integrations.manychat.replaceKey" /></strong> }}
          />
        </li>
        <li>
          <FormattedMessage id="integrations.manychat.setup.event" values={{ field: <span className="u-mono u-ltr">event_key</span> }} />
        </li>
        <li>
          <FormattedMessage id="integrations.manychat.setup.labels" />
        </li>
        <li>
          <FormattedMessage
            id="integrations.manychat.setup.reference"
            values={{ field: <span className="u-mono u-ltr">ts_ref</span>, method: <span className="u-mono u-ltr">continuityReference("manychat")</span> }}
          />
        </li>
        <li>
          <FormattedMessage id="integrations.manychat.setup.plan" />
        </li>
      </ol>
    </>
  );
}

function ManychatSetup({ source, onClose }: { source: IntegrationSource; onClose: () => void }) {
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.manychat.setup.title" values={{ name: source.name }} />}
    >
      <CopyField id={`manychat-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} />
      <ManychatSteps />
    </FormDialog>
  );
}

/** The client's ManyChat sources, each a custom sender with a key Connect issues (021-A5). Owners and admins only. */
function ManychatSourcesCard() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const sources = useQuery(integrationSourcesQuery(agencyId, clientId));
  const [adding, setAdding] = useState(false);
  const [setup, setSetup] = useState<IntegrationSource | null>(null);
  const [key, setKey] = useState<{ source: IntegrationSource; value: string; replaced: boolean } | null>(null);
  const [open, setOpen] = useState<{ source: IntegrationSource; what: 'key' | 'rename' | 'off' } | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'integration-sources') });
  const turnOn = useMutation({
    mutationFn: (source: IntegrationSource) => updateIntegrationSource(agencyId, clientId, source.id, { status: 'active' }),
    onSuccess: () => {
      setProblem(null);
      return refresh();
    },
    onError: (failure) => setProblem(describeError(failure, unavailable)),
  });
  const rows = (sources.data ?? []).filter((source) => source.kind === 'manychat').sort((first, second) => first.created_at.localeCompare(second.created_at));
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  const actionsOf = (source: IntegrationSource): RowAction[] => [
    { id: 'setup', ...say('integrations.tally.setupAction'), onAction: () => setSetup(source) },
    { id: 'key', ...say('integrations.manychat.replaceKey'), onAction: () => setOpen({ source, what: 'key' }) },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen({ source, what: 'rename' }) },
    source.status === 'active'
      ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen({ source, what: 'off' }) }
      : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate(source) },
  ];

  return (
    <IntegrationCard
      id="manychat-sources-title"
      icon="message-circle"
      title={<FormattedMessage id="integrations.manychat.title" />}
      lead={<FormattedMessage id="integrations.manychat.lead" />}
      action={
        sources.isSuccess ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size="sm" />
            <FormattedMessage id="integrations.manychat.new" />
          </button>
        ) : undefined
      }
      footer={
        <>
          <Icon name="info" size="sm" />
          <FormattedMessage id="integrations.manychat.footer" />
        </>
      }
    >
      <QueryStates query={sources} />
      <div className="a-pad--x">
        <ErrorNotice message={problem} />
      </div>
      {sources.isSuccess && rows.length === 0 ? (
        <EmptyState icon="message-circle" title={<FormattedMessage id="integrations.manychat.empty.title" />} level={3}>
          <FormattedMessage id="integrations.manychat.empty.text" />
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
                  <FormattedMessage id="integrations.callback" />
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
                      <FormattedMessage id="integrations.kind.manychat" />
                    </span>
                    <IntegrationDeliveryCounts sourceId={source.id} />
                  </td>
                  <td>
                    <OnOff on={source.status === 'active'} onWord="integrations.state.receiving" />
                  </td>
                  <td>
                    <span className="u-mono u-ltr a-break">{callbackAddress(source.callback_path)}</span>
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
        <AddManychatDialog
          onClose={() => setAdding(false)}
          onCreated={(source, value) => {
            setAdding(false);
            if (value) setKey({ source, value, replaced: false });
            else setSetup(source);
          }}
        />
      ) : null}
      {setup ? <ManychatSetup source={setup} onClose={() => setSetup(null)} /> : null}
      {key ? (
        <ShownOnceDialog
          title={<FormattedMessage id={key.replaced ? 'integrations.manychat.key.rotated' : 'integrations.manychat.key.title'} values={{ name: key.source.name }} />}
          notice={<FormattedMessage id={key.replaced ? 'integrations.manychat.key.onceRotated' : 'integrations.manychat.key.once'} />}
          values={[
            { id: 'manychat-key-value', label: <FormattedMessage id="integrations.manychat.key.label" />, value: key.value },
            { id: 'manychat-key-address', label: <FormattedMessage id="integrations.callback" />, value: callbackAddress(key.source.callback_path) },
          ]}
          onClose={() => setKey(null)}
        >
          {key.replaced ? null : <ManychatSteps />}
        </ShownOnceDialog>
      ) : null}
      {open?.what === 'key' ? (
        <ConfirmDialog
          title="integrations.manychat.rotate.title"
          values={{ name: open.source.name }}
          text="integrations.manychat.rotate.text"
          submit="integrations.manychat.replaceKey"
          keep="integrations.manychat.rotate.keep"
          errors={unavailable}
          onConfirm={async () => {
            const issued = await replaceIntegrationSecret(agencyId, clientId, open.source.id, null);
            setOpen(null);
            if (issued.signing_secret) setKey({ source: issued.source, value: issued.signing_secret, replaced: true });
          }}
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
          text="integrations.manychat.off.text"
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

/** A label of a group, or a dash when the flow did not send it. */
function Label({ value, mono }: { value: string | null; mono?: boolean }) {
  if (value === null) return <>—</>;
  return <span className={mono ? 'u-mono u-ltr' : undefined}>{value}</span>;
}

/** The referrals that ManyChat flows sent, grouped by flow, campaign, content and ad ID, for every reader (021-A5). */
function ManychatReferralsCard() {
  const intl = useIntl();
  const { agencyId, clientId } = useClient();
  const referrals = useQuery(manychatReferralsQuery(agencyId, clientId));
  const report = referrals.data;
  const day = (value: string) => <FormattedDate value={`${value}T00:00:00Z`} {...dayFormat} timeZone="UTC" />;
  // The API counts up to its until day without it: the last day counted is the one before.
  const dayBefore = (value: string) => new Date(Date.parse(`${value}T00:00:00Z`) - 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  return (
    <IntegrationCard
      id="manychat-referrals-title"
      icon="megaphone"
      title={<FormattedMessage id="integrations.manychat.referrals.title" />}
      lead={
        report ? (
          <FormattedMessage id="integrations.referrals.range" values={{ from: day(report.since), through: day(dayBefore(report.until)) }} />
        ) : (
          <FormattedMessage id="integrations.referrals.lead" />
        )
      }
      footer={
        <>
          <Icon name="lock" size="sm" />
          <FormattedMessage id="integrations.manychat.referrals.footer" />
        </>
      }
    >
      <QueryStates query={referrals} lines={2} />
      {report ? <Figures items={[{ key: 'total', label: 'integrations.manychat.referrals.total', value: report.total }]} /> : null}
      {report && report.groups.length === 0 ? (
        <ListNone>
          <FormattedMessage id="integrations.manychat.referrals.none" />
        </ListNone>
      ) : null}
      {report && report.groups.length > 0 ? (
        <div className="c-table-wrap">
          <table className="c-table">
            <thead>
              <tr>
                <th scope="col">
                  <FormattedMessage id="integrations.manychat.referrals.flow" />
                </th>
                <th scope="col">
                  <FormattedMessage id="integrations.manychat.referrals.campaign" />
                </th>
                <th scope="col">
                  <FormattedMessage id="integrations.manychat.referrals.content" />
                </th>
                <th scope="col">
                  <FormattedMessage id="integrations.manychat.referrals.adId" />
                </th>
                <th scope="col" className="is-num">
                  <FormattedMessage id="integrations.manychat.referrals.count" />
                </th>
              </tr>
            </thead>
            <tbody>
              {report.groups.map((group) => (
                <tr key={JSON.stringify([group.flow, group.campaign, group.content, group.ad_id])}>
                  <td>
                    <Label value={group.flow} />
                  </td>
                  <td>
                    <Label value={group.campaign} />
                  </td>
                  <td>
                    <Label value={group.content} />
                  </td>
                  <td>
                    <Label value={group.ad_id} mono />
                  </td>
                  <td className="is-num">
                    <span className="u-num">{intl.formatNumber(group.referrals)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {report?.truncated ? (
        <div className="a-pad--x">
          <Notice tone="info" quiet>
            <FormattedMessage id="integrations.manychat.referrals.truncated" />
          </Notice>
        </div>
      ) : null}
    </IntegrationCard>
  );
}

/** ManyChat flows that report referrals through a configured sender (specification 021-A5). */
export function ManychatTab() {
  const { manager } = useClient();
  return (
    <div className="l-stack l-stack--loose">
      {manager ? <ManychatSourcesCard /> : null}
      <ManychatReferralsCard />
    </div>
  );
}
