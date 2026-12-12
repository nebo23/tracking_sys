import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type RefObject, useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { describeError, isApiError, type ErrorMessage } from '@/api/errors';
import {
  createWhopSource,
  integrationsKey,
  paymentSourcesQuery,
  reconcileWhopSource,
  replaceWhopKeys,
  updatePaymentSource,
  type PaymentSource,
  type ReconcileResult,
  type WhopEnvironment,
} from '@/api/integrations';
import { useClient } from '@/app/tenant';
import { Badge } from '@/components/Badge';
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

/** The webhook's secret, an API key and the receiving business, as Whop shows them (WhopSourceInput). */
const SECRET = /^ws_[!-~]{8,250}$/;
const KEY = /^[!-~]{16,512}$/;
const BUSINESS = /^biz_[A-Za-z0-9]{1,60}$/;
/** The events the merchant's webhook sends (021-A6.2, WA-8). */
const EVENTS = ['payment.succeeded', 'refund.created', 'refund.updated', 'dispute.created', 'dispute.updated'];
/** The dated API version Connect reads; the webhook is created with the same one (D-135). */
const VERSION = '2026-12-04-1';
/** Where the webhook is created with its version: Whop's dashboard cannot pin one (D-135). */
const WEBHOOK_APIS: Record<WhopEnvironment, string> = {
  live: 'https://api.whop.com/api/v1/webhooks',
  sandbox: 'https://sandbox-api.whop.com/api/v1/webhooks',
};

const whopErrors = {
  validation_failed: 'integrations.whop.error.refused',
  payments_unavailable: 'integrations.whop.unavailable',
  read_key_rejected: 'integrations.whop.error.key',
  provider_unavailable: 'integrations.whop.error.provider',
  rate_limited: 'integrations.whop.error.often',
  source_inactive: 'integrations.whop.error.inactive',
  source_changed: 'integrations.whop.error.changed',
  webhook_secret_required: 'integrations.whop.error.secretRequired',
} as const;

const asksOverlap = (failure: unknown): boolean => isApiError(failure) && failure.code === 'overlap_confirmation_required';
const secretError = (value: string): MessageId | null => (value === '' ? 'field.error.required' : SECRET.test(value) ? null : 'integrations.whop.secretError');
const keyError = (value: string): MessageId | null => (value === '' ? 'field.error.required' : KEY.test(value) ? null : 'integrations.whop.keyError');
const businessError = (value: string): MessageId | null => (value === '' ? 'field.error.required' : BUSINESS.test(value) ? null : 'integrations.whop.businessError');

function SecretFields({
  secret,
  setSecret,
  key_,
  setKey,
  errors,
  secretRef,
  keyRef,
  optional = false,
  creating = false,
}: {
  secret: string;
  setSecret: (value: string) => void;
  key_: string;
  setKey: (value: string) => void;
  errors: { secret?: MessageId | null; key?: MessageId | null };
  secretRef: RefObject<HTMLInputElement | null>;
  keyRef: RefObject<HTMLInputElement | null>;
  optional?: boolean;
  creating?: boolean;
}) {
  return (
    <>
      <PasswordField
        id="whop-secret"
        ref={secretRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={253}
        label={<FormattedMessage id="integrations.whop.secret" />}
        hint={<FormattedMessage id={creating ? 'integrations.whop.secretCreateHint' : 'integrations.whop.secretHint'} />}
        required={!optional && !creating}
        value={secret}
        onChange={setSecret}
        error={errors.secret}
      />
      <PasswordField
        id="whop-key"
        ref={keyRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={512}
        label={<FormattedMessage id="integrations.whop.key" />}
        hint={<FormattedMessage id="integrations.whop.keyHint" />}
        required={!optional}
        value={key_}
        onChange={setKey}
        error={errors.key}
      />
    </>
  );
}

/** A Whop source is bound to live or sandbox (0045); the shared response type also names Kashier's test mode. */
const environmentOf = (source: PaymentSource): WhopEnvironment => (source.environment === 'sandbox' ? 'sandbox' : 'live');

/** Live or sandbox, chosen once: every event of a sandbox source is a test (WA-8). */
function EnvironmentLabel({ environment }: { environment: WhopEnvironment }) {
  return environment === 'sandbox' ? (
    <Badge tone="warning" icon="circle-dashed">
      <FormattedMessage id="integrations.whop.environment.sandbox" />
    </Badge>
  ) : (
    <Badge tone="info" icon="circle-check">
      <FormattedMessage id="integrations.whop.environment.live" />
    </Badge>
  );
}

function AddWhopDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (source: PaymentSource) => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [name, setName] = useState('');
  const [business, setBusiness] = useState('');
  const [environment, setEnvironment] = useState<WhopEnvironment>('sandbox');
  const [secret, setSecret] = useState('');
  const [key, setKey] = useState('');
  const [errors, setErrors] = useState<{ name?: MessageId | null; business?: MessageId | null; secret?: MessageId | null; key?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  // Asked by the API while a store of the client records payments itself (GP-04, D-118 A1).
  const [overlap, setOverlap] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [missing, setMissing] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const businessRef = useRef<HTMLInputElement>(null);
  const secretRef = useRef<HTMLInputElement>(null);
  const keyRef = useRef<HTMLInputElement>(null);
  const overlapRef = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () =>
      createWhopSource(agencyId, clientId, {
        name: name.trim(),
        business_id: business.trim(),
        environment,
        ...(secret ? { webhook_secret: secret } : {}),
        api_key: key,
        confirm_no_overlap: overlap,
      }),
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
      setProblem(describeError(failure, whopErrors));
    },
  });
  const submit = () => {
    const found = { name: nameError(name), business: businessError(business.trim()), secret: secret ? secretError(secret) : null, key: keyError(key) };
    setErrors(found);
    setProblem(null);
    if (focusFirstInvalid([found.name, nameRef], [found.business, businessRef], [found.secret, secretRef], [found.key, keyRef])) return;
    if (overlap && !confirmed) {
      setMissing(true);
      overlapRef.current?.focus();
      return;
    }
    request.mutate();
  };
  const choice = (value: WhopEnvironment) => (
    <label className="c-choice a-choice--card">
      <input className="c-radio" type="radio" name="whop-environment" value={value} checked={environment === value} onChange={() => setEnvironment(value)} />
      <Icon name={value === 'sandbox' ? 'circle-dashed' : 'circle-check'} />
      <span className="u-strong">
        <FormattedMessage id={`integrations.whop.environment.${value}`} />
      </span>
      <span className="u-secondary a-choice__more">
        <FormattedMessage id={`integrations.whop.environment.${value}Hint`} />
      </span>
    </label>
  );
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.whop.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="whop-name"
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
      <Field
        id="whop-business"
        ref={businessRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={64}
        label={<FormattedMessage id="integrations.whop.business" />}
        hint={<FormattedMessage id="integrations.whop.businessHint" />}
        required
        value={business}
        onChange={setBusiness}
        error={errors.business}
      />
      <fieldset className="a-fieldset">
        <legend className="c-field__label">
          <FormattedMessage id="integrations.whop.environment" />
        </legend>
        <div className="l-stack l-stack--tight">
          {choice('live')}
          {choice('sandbox')}
        </div>
        <p className="c-field__hint">
          <FormattedMessage id="integrations.whop.environment.fixed" />
        </p>
      </fieldset>
      <SecretFields secret={secret} setSecret={setSecret} key_={key} setKey={setKey} errors={errors} secretRef={secretRef} keyRef={keyRef} creating />
      {overlap ? (
        <div className="c-field">
          <Notice tone="warning" quiet title={<FormattedMessage id="integrations.paymob.overlap.title" />}>
            <FormattedMessage id="integrations.paymob.overlap.text" />
          </Notice>
          <Checkbox
            id="whop-overlap"
            checked={confirmed}
            onChange={setConfirmed}
            inputRef={overlapRef}
            invalid={missing && !confirmed}
            describedBy={missing && !confirmed ? 'whop-overlap-error' : undefined}
          >
            <FormattedMessage id="integrations.paymob.overlap.confirm" />
          </Checkbox>
          <FieldError id="whop-overlap-error" error={missing && !confirmed ? 'integrations.paymob.overlap.error' : null} />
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
    mutationFn: () => replaceWhopKeys(agencyId, clientId, source.id, { ...(secret ? { webhook_secret: secret } : {}), ...(key ? { api_key: key } : {}) }),
    gcTime: 0,
    async onSuccess() {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
      onClose();
    },
    onError: (failure) => setProblem(describeError(failure, whopErrors)),
  });
  const submit = () => {
    const found = {
      secret: secret === '' ? null : secretError(secret),
      key: key === '' ? (secret === '' ? 'integrations.whop.keysNone' : null) : keyError(key),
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
      title={<FormattedMessage id="integrations.whop.keys.title" values={{ name: source.name }} />}
      submitLabel={<FormattedMessage id="integrations.whop.keys.save" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <p className="u-secondary">
        <FormattedMessage id="integrations.whop.keys.text" />
      </p>
      <SecretFields secret={secret} setSecret={setSecret} key_={key} setKey={setKey} errors={errors} secretRef={secretRef} keyRef={keyRef} optional />
    </FormDialog>
  );
}

/** What to set in Whop: the webhook, its events and the API key's permission (021-A6.2). */
function WhopSetup({ source, onClose }: { source: PaymentSource; onClose: () => void }) {
  const mono = (text: string) => <span className="u-mono u-ltr a-break">{text}</span>;
  const environment = environmentOf(source);
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.whop.setup.title" values={{ name: source.name }} />}
    >
      <CopyField id={`whop-setup-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} />
      <ol className="a-steps">
        <li>
          <FormattedMessage
            id="integrations.whop.setup.webhook"
            values={{ business: mono(source.account_ref ?? ''), api: mono(WEBHOOK_APIS[environment]), version: mono(VERSION) }}
          />
        </li>
        <li>
          <FormattedMessage id="integrations.whop.setup.events" values={{ events: mono(EVENTS.join(', ')) }} />
        </li>
        <li>
          {/* A source added without its secret stays off until the secret is saved (D-135). */}
          <FormattedMessage id={source.status === 'active' ? 'integrations.whop.setup.secret' : 'integrations.whop.setup.secretPending'} />
        </li>
        <li>
          <FormattedMessage id="integrations.whop.setup.key" values={{ version: mono(VERSION) }} />
        </li>
        <li>
          <FormattedMessage id="integrations.whop.setup.test" />
        </li>
      </ol>
    </FormDialog>
  );
}

function WhopSourceCard({ source, onSetup }: { source: PaymentSource; onSetup: (source: PaymentSource) => void }) {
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
      setProblem(describeError(failure, whopErrors));
    },
  });
  const reconcile = useMutation({
    mutationFn: () => reconcileWhopSource(agencyId, clientId, source.id),
    onSuccess: (result) => {
      setProblem(null);
      setRead(result);
    },
    onError: (failure) => {
      setRead(null);
      setProblem(describeError(failure, whopErrors));
    },
  });
  const active = source.status === 'active';
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  const actions: RowAction[] = [
    { id: 'setup', ...say('integrations.tally.setupAction'), onAction: () => onSetup(source) },
    ...(active ? [{ id: 'read', ...say('integrations.whop.readAction'), onAction: () => reconcile.mutate() }] : []),
    { id: 'keys', ...say('integrations.whop.keysAction'), onAction: () => setOpen('keys') },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen('rename') },
    active ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen('off') } : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate() },
  ];
  const titleId = `whop-${source.id}`;
  return (
    <article className="c-card" aria-labelledby={titleId}>
      <div className="c-card__header">
        <div className="l-cluster a-person">
          <span className="c-avatar c-avatar--lg c-avatar--provider" aria-hidden="true">
            <Icon name="wallet" size="md" />
          </span>
          <div>
            <h3 className="c-card__title" id={titleId}>
              {source.name}
            </h3>
            <p className="c-card__subtitle">
              <FormattedMessage id="integrations.whop.subtitle" values={{ business: <span className="u-mono u-ltr">{source.account_ref}</span> }} />
            </p>
          </div>
        </div>
        <div className="l-cluster">
          <EnvironmentLabel environment={environmentOf(source)} />
          <OnOff on={active} onWord="integrations.state.receiving" />
          <RowMenu label={intl.formatMessage({ id: 'links.actionsForNamed' }, { name: source.name })} actions={actions} />
        </div>
      </div>
      <div className="c-card__body l-stack">
        <ErrorNotice message={problem} />
        {reconcile.isPending ? (
          <p className="u-secondary" role="status">
            <FormattedMessage id="integrations.whop.reading" />
          </p>
        ) : null}
        {read ? (
          <Notice tone={readTone(read)} quiet title={<FormattedMessage id="integrations.whop.read.title" />}>
            <FormattedMessage
              id="integrations.whop.read.text"
              values={{
                payments: read.payments ?? 0,
                stored: read.outcomes.stored,
                duplicate: read.outcomes.duplicate,
                test: read.outcomes.test_mode,
              }}
            />
            {read.truncated ? (
              <>
                {' '}
                <FormattedMessage id="integrations.whop.read.truncated" />
              </>
            ) : null}
          </Notice>
        ) : null}
        {read ? <NotCounted reasons={read.reasons} /> : null}
        <CopyField id={`whop-callback-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} hint={<FormattedMessage id="integrations.whop.callbackHint" />} />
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
          text="integrations.whop.off.text"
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
 * The client's Whop payments (021-A6.2, D-122 GP-04 and WA-8): a source is bound to one business and
 * one environment; the business's webhook signs each event, and an API key reads back the last 30 days.
 * Every event of a sandbox source posts nothing.
 */
export function WhopCard() {
  const { agencyId, clientId } = useClient();
  const sources = useQuery(paymentSourcesQuery(agencyId, clientId));
  const [adding, setAdding] = useState(false);
  const [setup, setSetup] = useState<PaymentSource | null>(null);
  const rows = (sources.data ?? []).filter((source) => source.provider === 'whop').sort((first, second) => first.created_at.localeCompare(second.created_at));
  return (
    <IntegrationCard
      id="whop-title"
      icon="wallet"
      title={<FormattedMessage id="integrations.whop.title" />}
      lead={<FormattedMessage id="integrations.whop.lead" />}
      action={
        sources.isSuccess ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size="sm" />
            <FormattedMessage id="integrations.whop.new" />
          </button>
        ) : undefined
      }
      footer={
        <>
          <Icon name="lock" size="sm" />
          <FormattedMessage id="integrations.whop.footer" />
        </>
      }
    >
      {/* The Paymob card above shows a failure of the shared list once. */}
      {sources.isError ? null : <QueryStates query={sources} />}
      {sources.isSuccess && rows.length === 0 ? (
        <EmptyState icon="wallet" title={<FormattedMessage id="integrations.whop.empty.title" />} level={3}>
          <FormattedMessage id="integrations.whop.empty.text" />
        </EmptyState>
      ) : null}
      {rows.length > 0 ? (
        <div className="l-grid l-grid--2 a-pad">
          {rows.map((source) => (
            <WhopSourceCard key={source.id} source={source} onSetup={setSetup} />
          ))}
        </div>
      ) : null}
      {adding ? (
        <AddWhopDialog
          onClose={() => setAdding(false)}
          onCreated={(source) => {
            setAdding(false);
            setSetup(source);
          }}
        />
      ) : null}
      {setup ? <WhopSetup source={setup} onClose={() => setSetup(null)} /> : null}
    </IntegrationCard>
  );
}
