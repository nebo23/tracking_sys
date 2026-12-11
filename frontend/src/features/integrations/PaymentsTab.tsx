import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { clientKey } from '@/api/clients';
import { describeError, isApiError, type ErrorMessage } from '@/api/errors';
import {
  createPaymentSource,
  integrationsKey,
  lookupPaymob,
  paymentSourcesQuery,
  replacePaymentSecret,
  replacePaymobReadKey,
  updatePaymentSource,
  type PaymentSource,
  type PaymobLookupResult,
} from '@/api/integrations';
import { useClient } from '@/app/tenant';
import { Checkbox, SelectField, type Option } from '@/components/Choice';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { CopyField } from '@/components/CopyField';
import { EmptyState } from '@/components/EmptyState';
import { Field, FieldError, PasswordField } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon } from '@/components/Icon';
import { QueryStates } from '@/components/ListStates';
import { ErrorNotice, Notice } from '@/components/Notice';
import { RowMenu, type RowAction } from '@/components/RowMenu';
import type { MessageId } from '@/i18n';
import { focusFirstInvalid } from '@/lib/focusFirstInvalid';

import { KashierCard } from './KashierCard';
import { callbackAddress, DeliveryCounts, IntegrationCard, NAME_MAX, NameDialog, nameError, OnOff, paymentSentence, SecretDialog, secretError } from './shared';
import { StripeCard } from './StripeCard';
import { WhopCard } from './WhopCard';

/** Paymob integration identifiers: 1 to 20 positive whole numbers (PaymentSourceInput). */
export function integrationIds(text: string): { ids: number[]; error: MessageId | null } {
  const parts = text
    .split(/[\s,]+/)
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length === 0) return { ids: [], error: 'integrations.paymob.error.idsNone' };
  if (parts.length > 20) return { ids: [], error: 'integrations.paymob.error.idsMany' };
  if (!parts.every((part) => /^[1-9][0-9]{0,17}$/.test(part))) return { ids: [], error: 'integrations.paymob.error.ids' };
  const ids = parts.map(Number);
  if (new Set(ids).size !== ids.length) return { ids: [], error: 'integrations.paymob.error.idsTwice' };
  return { ids, error: null };
}

/** True for the API's question whether a store of the client records the same payments (D-118 A1). */
const asksOverlap = (failure: unknown): boolean => isApiError(failure) && failure.code === 'overlap_confirmation_required';

function AddDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [name, setName] = useState('');
  const [secret, setSecret] = useState('');
  const [ids, setIds] = useState('');
  const [errors, setErrors] = useState<{ name?: MessageId | null; secret?: MessageId | null; ids?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  // Asked by the API while a store of the client records payments itself (D-118 A1).
  const [overlap, setOverlap] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [missing, setMissing] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const secretRef = useRef<HTMLInputElement>(null);
  const idsRef = useRef<HTMLInputElement>(null);
  const overlapRef = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: (live: number[]) =>
      createPaymentSource(agencyId, clientId, {
        provider: 'paymob',
        region: 'egypt',
        name: name.trim(),
        hmac_secret: secret,
        live_integration_ids: live,
        confirm_no_overlap: overlap,
      }),
    async onSuccess() {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
      onClose();
    },
    onError(failure) {
      if (asksOverlap(failure)) {
        setOverlap(true);
        setMissing(true);
        requestAnimationFrame(() => overlapRef.current?.focus());
        return;
      }
      setProblem(describeError(failure, { validation_failed: 'integrations.paymob.error.refused' }));
    },
  });
  const submit = () => {
    const live = integrationIds(ids);
    const found = { name: nameError(name), secret: secretError(secret), ids: live.error };
    setErrors(found);
    setProblem(null);
    if (focusFirstInvalid([found.name, nameRef], [found.secret, secretRef], [found.ids, idsRef])) return;
    if (overlap && !confirmed) {
      setMissing(true);
      overlapRef.current?.focus();
      return;
    }
    request.mutate(live.ids);
  };
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.paymob.new" />}
      submitLabel={<FormattedMessage id="integrations.paymob.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="paymob-name"
        ref={nameRef}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        hint={<FormattedMessage id="integrations.paymob.nameHint" />}
        // The dialog was opened to add this source.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
        required
        value={name}
        onChange={setName}
        error={errors.name}
      />
      <PasswordField
        id="paymob-secret"
        ref={secretRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={256}
        label={<FormattedMessage id="integrations.paymob.secret" />}
        hint={<FormattedMessage id="integrations.paymob.secretHint" />}
        required
        value={secret}
        onChange={setSecret}
        error={errors.secret}
      />
      <Field
        id="paymob-ids"
        ref={idsRef}
        size="md"
        dir="ltr"
        inputMode="numeric"
        autoComplete="off"
        label={<FormattedMessage id="integrations.paymob.ids" />}
        hint={<FormattedMessage id="integrations.paymob.idsHint" />}
        required
        value={ids}
        onChange={setIds}
        error={errors.ids}
      />
      <Notice tone="warning" quiet>
        <FormattedMessage id="integrations.paymob.idsWarning" />
      </Notice>
      {overlap ? (
        <div className="c-field">
          <Notice tone="warning" quiet title={<FormattedMessage id="integrations.paymob.overlap.title" />}>
            <FormattedMessage id="integrations.paymob.overlap.text" />
          </Notice>
          <Checkbox
            id="paymob-overlap"
            checked={confirmed}
            onChange={setConfirmed}
            inputRef={overlapRef}
            invalid={missing && !confirmed}
            describedBy={missing && !confirmed ? 'paymob-overlap-error' : undefined}
          >
            <FormattedMessage id="integrations.paymob.overlap.confirm" />
          </Checkbox>
          <FieldError id="paymob-overlap-error" error={missing && !confirmed ? 'integrations.paymob.overlap.error' : null} />
        </div>
      ) : null}
    </FormDialog>
  );
}

function IdsDialog({ source, onClose }: { source: PaymentSource; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [ids, setIds] = useState(source.live_integration_ids.join(', '));
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: (live: number[]) => updatePaymentSource(agencyId, clientId, source.id, { live_integration_ids: live }),
    async onSuccess() {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
      onClose();
    },
    onError: (failure) => setProblem(describeError(failure)),
  });
  const submit = () => {
    const live = integrationIds(ids);
    setError(live.error);
    setProblem(null);
    if (!focusFirstInvalid([live.error, field])) request.mutate(live.ids);
  };
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.paymob.changeIds" values={{ name: source.name }} />}
      submitLabel={<FormattedMessage id="common.save" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="paymob-ids-change"
        ref={field}
        size="md"
        dir="ltr"
        inputMode="numeric"
        autoComplete="off"
        label={<FormattedMessage id="integrations.paymob.ids" />}
        hint={<FormattedMessage id="integrations.paymob.idsHint" />}
        // The dialog was opened to change these numbers.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
        required
        value={ids}
        onChange={setIds}
        error={error}
      />
      <Notice tone="warning" quiet>
        <FormattedMessage id="integrations.paymob.idsWarning" />
      </Notice>
    </FormDialog>
  );
}

// 021-A6.4 (D-138 (3), D-143): the merchant's API key as the dashboard shows it, and a Paymob
// transaction or order ID (backend/app/payments/paymob_reads.py, API_KEY and IDENTIFIER).
const READ_KEY = /^[!-~]{16,2048}$/;
const PAYMOB_ID = /^[1-9][0-9]{0,18}$/;

const readKeyError = (value: string): MessageId | null => (value === '' ? 'field.error.required' : READ_KEY.test(value) ? null : 'integrations.paymob.readKey.error');
const lookupIdError = (value: string): MessageId | null => (value === '' ? 'field.error.required' : PAYMOB_ID.test(value) ? null : 'integrations.paymob.lookup.error.id');

const lookupErrors = {
  validation_failed: 'integrations.paymob.lookup.error.id',
  payments_unavailable: 'integrations.paymob.lookup.unavailable',
  read_key_required: 'integrations.paymob.lookup.error.noKey',
  read_key_rejected: 'integrations.paymob.lookup.error.key',
  provider_unavailable: 'integrations.paymob.lookup.error.provider',
  rate_limited: 'integrations.paymob.lookup.error.often',
  source_inactive: 'integrations.paymob.lookup.error.inactive',
  source_changed: 'integrations.paymob.lookup.error.changed',
} as const;

/** Saves or replaces the read key that lookups use; it is sealed apart from the HMAC secret and never shown again. */
function ReadKeyDialog({ source, onClose }: { source: PaymentSource; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [key, setKey] = useState('');
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () => replacePaymobReadKey(agencyId, clientId, source.id, key),
    gcTime: 0,
    async onSuccess() {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
      onClose();
    },
    onError: (failure) => setProblem(describeError(failure, { validation_failed: 'integrations.paymob.readKey.error' })),
  });
  const submit = () => {
    const found = readKeyError(key);
    setError(found);
    setProblem(null);
    if (!focusFirstInvalid([found, field])) request.mutate();
  };
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id={source.read_key_saved ? 'integrations.paymob.readKey.replaceTitle' : 'integrations.paymob.readKey.title'} values={{ name: source.name }} />}
      submitLabel={<FormattedMessage id="integrations.secret.save" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <p>
        <FormattedMessage id="integrations.paymob.readKey.text" />
      </p>
      <ErrorNotice message={problem} />
      <PasswordField
        id="paymob-read-key"
        ref={field}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={2048}
        label={<FormattedMessage id="integrations.paymob.readKey.label" />}
        hint={<FormattedMessage id="integrations.paymob.readKey.hint" />}
        // The dialog was opened to enter this key.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
        required
        value={key}
        onChange={setKey}
        error={error}
      />
    </FormDialog>
  );
}

type LookupBy = 'transaction' | 'order';

/** Looks up one payment or refund by its transaction ID, or an order's last transaction, with the read key. */
function LookupDialog({ source, onDone, onClose }: { source: PaymentSource; onDone: (result: PaymobLookupResult) => void; onClose: () => void }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [by, setBy] = useState<LookupBy>('transaction');
  const [value, setValue] = useState('');
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () => lookupPaymob(agencyId, clientId, source.id, by === 'transaction' ? { transaction_id: value } : { order_id: value }),
    async onSuccess(result) {
      // A recorded payment changes the client's revenue and this source's counts.
      await queryClient.invalidateQueries({ queryKey: clientKey(agencyId, clientId) });
      onDone(result);
      onClose();
    },
    onError: (failure) => setProblem(describeError(failure, lookupErrors)),
  });
  const options: ReadonlyArray<Option<LookupBy>> = [
    { value: 'transaction', label: intl.formatMessage({ id: 'integrations.paymob.lookup.byTransaction' }) },
    { value: 'order', label: intl.formatMessage({ id: 'integrations.paymob.lookup.byOrder' }), hint: intl.formatMessage({ id: 'integrations.paymob.lookup.byOrderHint' }) },
  ];
  const submit = () => {
    const found = lookupIdError(value);
    setError(found);
    setProblem(null);
    if (!focusFirstInvalid([found, field])) request.mutate();
  };
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.paymob.lookup.title" values={{ name: source.name }} />}
      submitLabel={<FormattedMessage id="integrations.paymob.lookup.submit" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <p className="u-secondary">
        <FormattedMessage id="integrations.paymob.lookup.text" />
      </p>
      <ErrorNotice message={problem} />
      <SelectField label={<FormattedMessage id="integrations.paymob.lookup.by" />} value={by} onChange={setBy} options={options} />
      <Field
        id="paymob-lookup-id"
        ref={field}
        size="md"
        dir="ltr"
        inputMode="numeric"
        autoComplete="off"
        maxLength={19}
        label={<FormattedMessage id={by === 'transaction' ? 'integrations.paymob.lookup.transactionId' : 'integrations.paymob.lookup.orderId'} />}
        hint={<FormattedMessage id="integrations.paymob.lookup.idHint" />}
        required
        value={value}
        onChange={setValue}
        error={error}
      />
    </FormDialog>
  );
}

/** What one lookup found and what became of it, never an ID or an amount. */
function LookupNotice({ result }: { result: PaymobLookupResult }) {
  const kind = result.kind ?? 'other';
  const counted = result.outcome === 'stored' || result.outcome === 'duplicate';
  // Paymob has no business ID to check: a mismatch means the answer named another transaction or order.
  const reason: MessageId | null = result.reason === 'account_mismatch' ? 'integrations.paymob.lookup.result.mismatch' : result.reason ? paymentSentence(result.reason) : null;
  const title: MessageId = !result.found
    ? 'integrations.paymob.lookup.result.missingTitle'
    : result.outcome === 'stored'
      ? 'integrations.paymob.lookup.result.storedTitle'
      : result.outcome === 'duplicate'
        ? 'integrations.paymob.lookup.result.duplicateTitle'
        : 'integrations.paymob.lookup.result.notCountedTitle';
  return (
    <Notice tone={counted ? 'success' : 'warning'} quiet title={<FormattedMessage id={title} />}>
      {!result.found ? <FormattedMessage id="integrations.paymob.lookup.result.missing" /> : null}
      {result.outcome === 'stored' ? <FormattedMessage id="integrations.paymob.lookup.result.stored" values={{ kind }} /> : null}
      {result.outcome === 'duplicate' ? <FormattedMessage id="integrations.paymob.lookup.result.duplicate" values={{ kind }} /> : null}
      {result.outcome === 'test_mode' && result.reason === null ? <FormattedMessage id="integrations.paymob.lookup.result.testMode" /> : null}
      {result.found && !counted && result.reason !== null ? reason ? <FormattedMessage id={reason} /> : <span className="u-mono">{result.reason}</span> : null}
      {result.deferred ? (
        <>
          {' '}
          <FormattedMessage id="integrations.paymob.lookup.result.deferred" />
        </>
      ) : null}
    </Notice>
  );
}

/** One Paymob source: where Paymob sends its callbacks, which integrations count as live, its secret and its read key. */
function SourceCard({ source }: { source: PaymentSource }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [open, setOpen] = useState<'secret' | 'ids' | 'rename' | 'off' | 'overlap' | 'readKey' | 'lookup' | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const [looked, setLooked] = useState<PaymobLookupResult | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
  const turnOn = useMutation({
    mutationFn: () => updatePaymentSource(agencyId, clientId, source.id, { status: 'active' }),
    onSuccess: () => {
      setProblem(null);
      return refresh();
    },
    onError(failure) {
      // Turning a source on while a store of the client records payments asks first (D-118 A1).
      if (asksOverlap(failure)) {
        setProblem(null);
        setOpen('overlap');
        return;
      }
      setProblem(describeError(failure));
    },
  });
  const active = source.status === 'active';
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  const actions: RowAction[] = [
    // 021-A6.4: a lookup needs an active source with a read key.
    ...(active && source.read_key_saved
      ? [
          {
            id: 'lookup',
            ...say('integrations.paymob.lookup.action'),
            onAction: () => {
              setLooked(null);
              setOpen('lookup');
            },
          },
        ]
      : []),
    { id: 'secret', ...say('integrations.action.replaceSecret'), onAction: () => setOpen('secret') },
    { id: 'readKey', ...say(source.read_key_saved ? 'integrations.paymob.readKey.replaceAction' : 'integrations.paymob.readKey.action'), onAction: () => setOpen('readKey') },
    { id: 'ids', ...say('integrations.paymob.changeIdsAction'), onAction: () => setOpen('ids') },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen('rename') },
    active ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen('off') } : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate() },
  ];
  const titleId = `paymob-${source.id}`;
  return (
    <article className="c-card" aria-labelledby={titleId}>
      <div className="c-card__header">
        <div className="l-cluster a-person">
          <span className="c-avatar c-avatar--lg c-avatar--provider" aria-hidden="true">
            <Icon name="credit-card" size="md" />
          </span>
          <div>
            <h3 className="c-card__title" id={titleId}>
              {source.name}
            </h3>
            <p className="c-card__subtitle">
              <FormattedMessage id="integrations.paymob.subtitle" values={{ count: source.live_integration_ids.length }} />
            </p>
          </div>
        </div>
        <div className="l-cluster">
          <OnOff on={active} onWord="integrations.state.receiving" />
          <RowMenu label={intl.formatMessage({ id: 'links.actionsForNamed' }, { name: source.name })} actions={actions} />
        </div>
      </div>
      <div className="c-card__body l-stack">
        <ErrorNotice message={problem} />
        {looked ? <LookupNotice result={looked} /> : null}
        <CopyField id={`paymob-callback-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} hint={<FormattedMessage id="integrations.paymob.callbackHint" />} />
        <dl className="c-dl">
          <dt>
            <FormattedMessage id="integrations.paymob.ids" />
          </dt>
          <dd>
            <span className="l-cluster a-chips">
              {source.live_integration_ids.map((id) => (
                <span key={id} className="c-chip u-mono u-ltr">
                  {id}
                </span>
              ))}
            </span>
          </dd>
          <dt>
            <FormattedMessage id="integrations.paymob.readKey.label" />
          </dt>
          <dd>
            <FormattedMessage id={source.read_key_saved ? 'integrations.paymob.readKey.saved' : 'integrations.paymob.readKey.none'} />
          </dd>
        </dl>
        <DeliveryCounts sourceId={source.id} />
      </div>
      {open === 'secret' ? (
        <SecretDialog
          title={<FormattedMessage id="integrations.paymob.replaceSecret" values={{ name: source.name }} />}
          label="integrations.paymob.secret"
          hint="integrations.paymob.secretHint"
          text={<FormattedMessage id="integrations.secret.overlap" />}
          onSave={(secret) => replacePaymentSecret(agencyId, clientId, source.id, secret).then(refresh)}
          onClose={() => setOpen(null)}
        />
      ) : null}
      {open === 'ids' ? <IdsDialog source={source} onClose={() => setOpen(null)} /> : null}
      {open === 'readKey' ? <ReadKeyDialog source={source} onClose={() => setOpen(null)} /> : null}
      {open === 'lookup' ? <LookupDialog source={source} onDone={setLooked} onClose={() => setOpen(null)} /> : null}
      {open === 'rename' ? (
        <NameDialog
          title={<FormattedMessage id="integrations.rename" values={{ name: source.name }} />}
          initial={source.name}
          onSave={(name) => updatePaymentSource(agencyId, clientId, source.id, { name }).then(refresh)}
          onClose={() => setOpen(null)}
        />
      ) : null}
      {open === 'off' ? (
        <ConfirmDialog
          title="integrations.paymob.off.title"
          values={{ name: source.name }}
          text="integrations.paymob.off.text"
          submit="links.action.turnOff"
          keep="links.sites.off.keep"
          danger
          onConfirm={async () => {
            await updatePaymentSource(agencyId, clientId, source.id, { status: 'disabled' });
            await refresh();
            setOpen(null);
          }}
          onClose={() => setOpen(null)}
        />
      ) : null}
      {open === 'overlap' ? (
        <ConfirmDialog
          title="integrations.paymob.on.title"
          values={{ name: source.name }}
          text="integrations.paymob.on.text"
          submit="integrations.paymob.on.confirm"
          keep="common.cancel"
          onConfirm={async () => {
            await updatePaymentSource(agencyId, clientId, source.id, { status: 'active', confirm_no_overlap: true });
            await refresh();
            setOpen(null);
          }}
          onClose={() => setOpen(null)}
        />
      ) : null}
    </article>
  );
}

/** Payments the client receives through Paymob, recorded as verified revenue once Paymob confirms them. */
function PaymobCard() {
  const { agencyId, clientId } = useClient();
  const sources = useQuery(paymentSourcesQuery(agencyId, clientId));
  const [adding, setAdding] = useState(false);
  // Stripe and Whop sources have their own cards (021-A6.1, 021-A6.2).
  const rows = (sources.data ?? []).filter((source) => source.provider === 'paymob').sort((first, second) => first.created_at.localeCompare(second.created_at));
  return (
    <IntegrationCard
      id="payments-title"
      icon="credit-card"
      title={<FormattedMessage id="integrations.paymob.title" />}
      lead={<FormattedMessage id="integrations.paymob.lead" />}
      action={
        sources.isSuccess ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size="sm" />
            <FormattedMessage id="integrations.paymob.new" />
          </button>
        ) : undefined
      }
      footer={
        <>
          <Icon name="lock" size="sm" />
          <FormattedMessage id="integrations.paymob.footer" />
        </>
      }
    >
      <QueryStates query={sources} />
      {sources.isSuccess && rows.length === 0 ? (
        <EmptyState icon="credit-card" title={<FormattedMessage id="integrations.paymob.empty.title" />} level={3}>
          <FormattedMessage id="integrations.paymob.empty.text" />
        </EmptyState>
      ) : null}
      {rows.length > 0 ? (
        <div className="l-grid l-grid--2 a-pad">
          {rows.map((source) => (
            <SourceCard key={source.id} source={source} />
          ))}
        </div>
      ) : null}
      {adding ? <AddDialog onClose={() => setAdding(false)} /> : null}
    </IntegrationCard>
  );
}

/** The client's payment processors: Paymob, Stripe (021-A6.1), Whop (021-A6.2) and Kashier (021-A6.3). */
export function PaymentsTab() {
  return (
    <div className="l-stack l-stack--loose">
      <PaymobCard />
      <StripeCard />
      <WhopCard />
      <KashierCard />
    </div>
  );
}
