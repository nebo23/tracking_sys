import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type RefObject, useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { describeError, isApiError, type ErrorMessage } from '@/api/errors';
import {
  createStripeSource,
  integrationsKey,
  paymentSourcesQuery,
  reconcileStripeSource,
  replaceStripeKeys,
  updatePaymentSource,
  type PaymentSource,
  type ReconcileResult,
} from '@/api/integrations';
import { useClient } from '@/app/tenant';
import { Checkbox } from '@/components/Choice';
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

import { callbackAddress, DeliveryCounts, IntegrationCard, NAME_MAX, NameDialog, nameError, NotCounted, OnOff, readTone } from './shared';

/** The endpoint's signing secret and a restricted key, as Stripe shows them (StripeSourceInput). */
const SIGNING = /^whsec_[!-~]{16,250}$/;
const RESTRICTED = /^rk_(test|live)_[A-Za-z0-9]{10,240}$/;
/** The events and version the merchant's endpoint is created with (021-A6.1, WA-7). */
const EVENTS = ['charge.succeeded', 'charge.captured', 'refund.created', 'refund.updated', 'refund.failed', 'charge.dispute.created', 'charge.dispute.closed'];
const VERSION = '2026-11-18.endive';

const stripeErrors = {
  validation_failed: 'integrations.stripe.error.refused',
  payments_unavailable: 'integrations.stripe.unavailable',
  read_key_rejected: 'integrations.stripe.error.key',
  provider_unavailable: 'integrations.stripe.error.provider',
  rate_limited: 'integrations.stripe.error.often',
  source_inactive: 'integrations.stripe.error.inactive',
  source_changed: 'integrations.stripe.error.changed',
} as const;

const asksOverlap = (failure: unknown): boolean => isApiError(failure) && failure.code === 'overlap_confirmation_required';
const signingError = (value: string): MessageId | null => (value === '' ? 'field.error.required' : SIGNING.test(value) ? null : 'integrations.stripe.secretError');
const keyError = (value: string): MessageId | null => (value === '' ? 'field.error.required' : RESTRICTED.test(value) ? null : 'integrations.stripe.keyError');

function SecretFields({
  secret,
  setSecret,
  key_,
  setKey,
  errors,
  secretRef,
  keyRef,
  optional = false,
}: {
  secret: string;
  setSecret: (value: string) => void;
  key_: string;
  setKey: (value: string) => void;
  errors: { secret?: MessageId | null; key?: MessageId | null };
  secretRef: RefObject<HTMLInputElement | null>;
  keyRef: RefObject<HTMLInputElement | null>;
  optional?: boolean;
}) {
  return (
    <>
      <PasswordField
        id="stripe-secret"
        ref={secretRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={256}
        label={<FormattedMessage id="integrations.stripe.secret" />}
        hint={<FormattedMessage id="integrations.stripe.secretHint" />}
        required={!optional}
        value={secret}
        onChange={setSecret}
        error={errors.secret}
      />
      <PasswordField
        id="stripe-key"
        ref={keyRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={256}
        label={<FormattedMessage id="integrations.stripe.key" />}
        hint={<FormattedMessage id="integrations.stripe.keyHint" />}
        required={!optional}
        value={key_}
        onChange={setKey}
        error={errors.key}
      />
    </>
  );
}

function AddStripeDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (source: PaymentSource) => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [name, setName] = useState('');
  const [secret, setSecret] = useState('');
  const [key, setKey] = useState('');
  const [errors, setErrors] = useState<{ name?: MessageId | null; secret?: MessageId | null; key?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  // Asked by the API while a store of the client records payments itself (GP-04, D-118 A1).
  const [overlap, setOverlap] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [missing, setMissing] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const secretRef = useRef<HTMLInputElement>(null);
  const keyRef = useRef<HTMLInputElement>(null);
  const overlapRef = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () => createStripeSource(agencyId, clientId, { name: name.trim(), webhook_secret: secret, restricted_key: key, confirm_no_overlap: overlap }),
    // The request holds both secrets; nothing of it is kept.
    gcTime: 0,
    async onSuccess(source) {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
      onCreated(source);
    },
    onError(failure) {
      if (asksOverlap(failure)) {
        setOverlap(true);
        setMissing(true);
        requestAnimationFrame(() => overlapRef.current?.focus());
        return;
      }
      setProblem(describeError(failure, stripeErrors));
    },
  });
  const submit = () => {
    const found = { name: nameError(name), secret: signingError(secret), key: keyError(key) };
    setErrors(found);
    setProblem(null);
    if (focusFirstInvalid([found.name, nameRef], [found.secret, secretRef], [found.key, keyRef])) return;
    if (overlap && !confirmed) {
      setMissing(true);
      overlapRef.current?.focus();
      return;
    }
    request.mutate();
  };
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.stripe.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="stripe-name"
        ref={nameRef}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        // The dialog was opened to add this source.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
        required
        value={name}
        onChange={setName}
        error={errors.name}
      />
      <SecretFields secret={secret} setSecret={setSecret} key_={key} setKey={setKey} errors={errors} secretRef={secretRef} keyRef={keyRef} />
      {overlap ? (
        <div className="c-field">
          <Notice tone="warning" quiet title={<FormattedMessage id="integrations.paymob.overlap.title" />}>
            <FormattedMessage id="integrations.paymob.overlap.text" />
          </Notice>
          <Checkbox
            id="stripe-overlap"
            checked={confirmed}
            onChange={setConfirmed}
            inputRef={overlapRef}
            invalid={missing && !confirmed}
            describedBy={missing && !confirmed ? 'stripe-overlap-error' : undefined}
          >
            <FormattedMessage id="integrations.paymob.overlap.confirm" />
          </Checkbox>
          <FieldError id="stripe-overlap-error" error={missing && !confirmed ? 'integrations.paymob.overlap.error' : null} />
        </div>
      ) : null}
    </FormDialog>
  );
}

function KeysDialog({ source, onClose }: { source: PaymentSource; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [secret, setSecret] = useState('');
  const [key, setKey] = useState('');
  const [errors, setErrors] = useState<{ secret?: MessageId | null; key?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const secretRef = useRef<HTMLInputElement>(null);
  const keyRef = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () => replaceStripeKeys(agencyId, clientId, source.id, { ...(secret ? { webhook_secret: secret } : {}), ...(key ? { restricted_key: key } : {}) }),
    gcTime: 0,
    async onSuccess() {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
      onClose();
    },
    onError: (failure) => setProblem(describeError(failure, stripeErrors)),
  });
  const submit = () => {
    const found = {
      secret: secret === '' ? null : signingError(secret),
      key: key === '' ? (secret === '' ? 'integrations.stripe.keysNone' : null) : keyError(key),
    } satisfies { secret: MessageId | null; key: MessageId | null };
    setErrors(found);
    setProblem(null);
    if (!focusFirstInvalid([found.secret, secretRef], [found.key, keyRef])) request.mutate();
  };
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.stripe.keys.title" values={{ name: source.name }} />}
      submitLabel={<FormattedMessage id="integrations.stripe.keys.save" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <p className="u-secondary">
        <FormattedMessage id="integrations.stripe.keys.text" />
      </p>
      <SecretFields secret={secret} setSecret={setSecret} key_={key} setKey={setKey} errors={errors} secretRef={secretRef} keyRef={keyRef} optional />
    </FormDialog>
  );
}

/** What to set in Stripe: the endpoint, its version and events, and the restricted key (021-A6.1). */
function StripeSetup({ source, onClose }: { source: PaymentSource; onClose: () => void }) {
  const mono = (text: string) => <span className="u-mono u-ltr a-break">{text}</span>;
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.stripe.setup.title" values={{ name: source.name }} />}
    >
      <CopyField id={`stripe-setup-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} />
      <ol className="a-steps">
        <li>
          <FormattedMessage id="integrations.stripe.setup.endpoint" values={{ version: mono(VERSION) }} />
        </li>
        <li>
          <FormattedMessage id="integrations.stripe.setup.events" values={{ events: mono(EVENTS.join(', ')) }} />
        </li>
        <li>
          <FormattedMessage id="integrations.stripe.setup.secret" />
        </li>
        <li>
          <FormattedMessage id="integrations.stripe.setup.key" />
        </li>
        <li>
          <FormattedMessage id="integrations.stripe.setup.test" />
        </li>
      </ol>
    </FormDialog>
  );
}

function StripeSourceCard({ source, onSetup }: { source: PaymentSource; onSetup: (source: PaymentSource) => void }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [open, setOpen] = useState<'keys' | 'rename' | 'off' | 'overlap' | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const [read, setRead] = useState<ReconcileResult | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
  const turnOn = useMutation({
    mutationFn: () => updatePaymentSource(agencyId, clientId, source.id, { status: 'active' }),
    onSuccess: () => {
      setProblem(null);
      return refresh();
    },
    onError(failure) {
      if (asksOverlap(failure)) {
        setProblem(null);
        setOpen('overlap');
        return;
      }
      setProblem(describeError(failure, stripeErrors));
    },
  });
  const reconcile = useMutation({
    mutationFn: () => reconcileStripeSource(agencyId, clientId, source.id),
    onSuccess: (result) => {
      setProblem(null);
      setRead(result);
    },
    onError: (failure) => {
      setRead(null);
      setProblem(describeError(failure, stripeErrors));
    },
  });
  const active = source.status === 'active';
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  const actions: RowAction[] = [
    { id: 'setup', ...say('integrations.tally.setupAction'), onAction: () => onSetup(source) },
    ...(active ? [{ id: 'read', ...say('integrations.stripe.readAction'), onAction: () => reconcile.mutate() }] : []),
    { id: 'keys', ...say('integrations.stripe.keysAction'), onAction: () => setOpen('keys') },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen('rename') },
    active ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen('off') } : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate() },
  ];
  const titleId = `stripe-${source.id}`;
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
              <FormattedMessage id="integrations.stripe.subtitle" />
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
        {reconcile.isPending ? (
          <p className="u-secondary" role="status">
            <FormattedMessage id="integrations.stripe.reading" />
          </p>
        ) : null}
        {read ? (
          <Notice tone={readTone(read)} quiet title={<FormattedMessage id="integrations.stripe.read.title" />}>
            <FormattedMessage
              id="integrations.stripe.read.text"
              values={{
                charges: read.charges,
                refunds: read.refunds,
                disputes: read.disputes,
                stored: read.outcomes.stored,
                duplicate: read.outcomes.duplicate,
                test: read.outcomes.test_mode,
              }}
            />
            {read.truncated ? (
              <>
                {' '}
                <FormattedMessage id="integrations.stripe.read.truncated" />
              </>
            ) : null}
          </Notice>
        ) : null}
        {read ? <NotCounted reasons={read.reasons} /> : null}
        <CopyField id={`stripe-callback-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} hint={<FormattedMessage id="integrations.stripe.callbackHint" />} />
        <DeliveryCounts sourceId={source.id} />
      </div>
      {open === 'keys' ? <KeysDialog source={source} onClose={() => setOpen(null)} /> : null}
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
          text="integrations.stripe.off.text"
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

/**
 * The client's Stripe payments (021-A6.1, D-122 GP-04 and WA-7): the merchant's endpoint signs each
 * event, and a read-only restricted key reads back the last 30 days. Test-mode payments post nothing.
 */
export function StripeCard() {
  const { agencyId, clientId } = useClient();
  const sources = useQuery(paymentSourcesQuery(agencyId, clientId));
  const [adding, setAdding] = useState(false);
  const [setup, setSetup] = useState<PaymentSource | null>(null);
  const rows = (sources.data ?? []).filter((source) => source.provider === 'stripe').sort((first, second) => first.created_at.localeCompare(second.created_at));
  return (
    <IntegrationCard
      id="stripe-title"
      icon="credit-card"
      title={<FormattedMessage id="integrations.stripe.title" />}
      lead={<FormattedMessage id="integrations.stripe.lead" />}
      action={
        sources.isSuccess ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size="sm" />
            <FormattedMessage id="integrations.stripe.new" />
          </button>
        ) : undefined
      }
      footer={
        <>
          <Icon name="lock" size="sm" />
          <FormattedMessage id="integrations.stripe.footer" />
        </>
      }
    >
      {/* The Paymob card above shows a failure of the shared list once. */}
      {sources.isError ? null : <QueryStates query={sources} />}
      {sources.isSuccess && rows.length === 0 ? (
        <EmptyState icon="credit-card" title={<FormattedMessage id="integrations.stripe.empty.title" />} level={3}>
          <FormattedMessage id="integrations.stripe.empty.text" />
        </EmptyState>
      ) : null}
      {rows.length > 0 ? (
        <div className="l-grid l-grid--2 a-pad">
          {rows.map((source) => (
            <StripeSourceCard key={source.id} source={source} onSetup={setSetup} />
          ))}
        </div>
      ) : null}
      {adding ? (
        <AddStripeDialog
          onClose={() => setAdding(false)}
          onCreated={(source) => {
            setAdding(false);
            setSetup(source);
          }}
        />
      ) : null}
      {setup ? <StripeSetup source={setup} onClose={() => setSetup(null)} /> : null}
    </IntegrationCard>
  );
}
