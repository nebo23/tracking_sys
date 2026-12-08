import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { describeError, isApiError, type ErrorMessage } from '@/api/errors';
import {
  createKashierSource,
  integrationsKey,
  paymentSourcesQuery,
  replaceKashierKey,
  updatePaymentSource,
  type KashierMode,
  type PaymentSource,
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

import { callbackAddress, DeliveryCounts, IntegrationCard, NAME_MAX, NameDialog, nameError, OnOff } from './shared';

/** The mode's Payment API Key and the merchant ID in the shape of Kashier's example (KashierSourceInput). */
const KEY = /^[!-~]{8,256}$/;
const MERCHANT = /^MID-[A-Za-z0-9]+(-[A-Za-z0-9]+)*$/;
/** The webhook events the merchant subscribes; a partial refund matches no subscription (021-A6.3). */
const EVENTS = ['pay', 'refund'];

const kashierErrors = {
  validation_failed: 'integrations.kashier.error.refused',
  payments_unavailable: 'integrations.kashier.unavailable',
} as const;

const asksOverlap = (failure: unknown): boolean => isApiError(failure) && failure.code === 'overlap_confirmation_required';
const keyError = (value: string): MessageId | null => (value === '' ? 'field.error.required' : KEY.test(value) ? null : 'integrations.kashier.keyError');
const merchantError = (value: string): MessageId | null =>
  value === '' ? 'field.error.required' : value.length <= 64 && MERCHANT.test(value) ? null : 'integrations.kashier.merchantError';

/** Live or test, chosen once and declared: Kashier's events carry no mode (WA-9). */
function ModeLabel({ mode }: { mode: KashierMode }) {
  return mode === 'test' ? (
    <Badge tone="warning" icon="circle-dashed">
      <FormattedMessage id="integrations.kashier.mode.test" />
    </Badge>
  ) : (
    <Badge tone="info" icon="circle-check">
      <FormattedMessage id="integrations.kashier.mode.live" />
    </Badge>
  );
}

/** Says, on every Kashier card, that no amount counts until its unit is confirmed (D-136 (4)). */
function Gate() {
  return (
    <Notice tone="warning" quiet title={<FormattedMessage id="integrations.kashier.gate.title" />}>
      <FormattedMessage id="integrations.kashier.gate.text" />
    </Notice>
  );
}

function AddKashierDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (source: PaymentSource) => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [name, setName] = useState('');
  const [merchant, setMerchant] = useState('');
  const [mode, setMode] = useState<KashierMode>('test');
  const [key, setKey] = useState('');
  const [errors, setErrors] = useState<{ name?: MessageId | null; merchant?: MessageId | null; key?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  // Asked by the API while a store of the client records payments itself (GP-04, D-118 A1).
  const [overlap, setOverlap] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [missing, setMissing] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const merchantRef = useRef<HTMLInputElement>(null);
  const keyRef = useRef<HTMLInputElement>(null);
  const overlapRef = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () =>
      createKashierSource(agencyId, clientId, {
        name: name.trim(),
        merchant_id: merchant.trim(),
        mode,
        payment_api_key: key,
        confirm_no_overlap: overlap,
      }),
    // The request holds the key; nothing of it is kept.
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
      setProblem(describeError(failure, kashierErrors));
    },
  });
  const submit = () => {
    const found = { name: nameError(name), merchant: merchantError(merchant.trim()), key: keyError(key) };
    setErrors(found);
    setProblem(null);
    if (focusFirstInvalid([found.name, nameRef], [found.merchant, merchantRef], [found.key, keyRef])) return;
    if (overlap && !confirmed) {
      setMissing(true);
      overlapRef.current?.focus();
      return;
    }
    request.mutate();
  };
  const choice = (value: KashierMode) => (
    <label className="c-choice a-choice--card">
      <input className="c-radio" type="radio" name="kashier-mode" value={value} checked={mode === value} onChange={() => setMode(value)} />
      <Icon name={value === 'test' ? 'circle-dashed' : 'circle-check'} />
      <span className="u-strong">
        <FormattedMessage id={`integrations.kashier.mode.${value}`} />
      </span>
      <span className="u-secondary a-choice__more">
        <FormattedMessage id={`integrations.kashier.mode.${value}Hint`} />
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
      title={<FormattedMessage id="integrations.kashier.new" />}
      submitLabel={<FormattedMessage id="integrations.sources.create" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Gate />
      <Field
        id="kashier-name"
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
        id="kashier-merchant"
        ref={merchantRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={64}
        label={<FormattedMessage id="integrations.kashier.merchant" />}
        hint={<FormattedMessage id="integrations.kashier.merchantHint" />}
        required
        value={merchant}
        onChange={setMerchant}
        error={errors.merchant}
      />
      <fieldset className="a-fieldset">
        <legend className="c-field__label">
          <FormattedMessage id="integrations.kashier.mode" />
        </legend>
        <div className="l-stack l-stack--tight">
          {choice('test')}
          {choice('live')}
        </div>
        <p className="c-field__hint">
          <FormattedMessage id="integrations.kashier.mode.fixed" />
        </p>
      </fieldset>
      <PasswordField
        id="kashier-key"
        ref={keyRef}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={256}
        label={<FormattedMessage id="integrations.kashier.key" />}
        hint={<FormattedMessage id="integrations.kashier.keyHint" />}
        required
        value={key}
        onChange={setKey}
        error={errors.key}
      />
      {overlap ? (
        <div className="c-field">
          <Notice tone="warning" quiet title={<FormattedMessage id="integrations.paymob.overlap.title" />}>
            <FormattedMessage id="integrations.paymob.overlap.text" />
          </Notice>
          <Checkbox
            id="kashier-overlap"
            checked={confirmed}
            onChange={setConfirmed}
            inputRef={overlapRef}
            invalid={missing && !confirmed}
            describedBy={missing && !confirmed ? 'kashier-overlap-error' : undefined}
          >
            <FormattedMessage id="integrations.paymob.overlap.confirm" />
          </Checkbox>
          <FieldError id="kashier-overlap-error" error={missing && !confirmed ? 'integrations.paymob.overlap.error' : null} />
        </div>
      ) : null}
    </FormDialog>
  );
}

function KeyDialog({ source, onClose }: { source: PaymentSource; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [key, setKey] = useState('');
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const request = useMutation({
    mutationFn: () => replaceKashierKey(agencyId, clientId, source.id, key),
    gcTime: 0,
    async onSuccess() {
      await queryClient.invalidateQueries({ queryKey: integrationsKey(agencyId, clientId, 'payment-sources') });
      onClose();
    },
    onError: (failure) => setProblem(describeError(failure, kashierErrors)),
  });
  const submit = () => {
    const found = keyError(key);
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
      title={<FormattedMessage id="integrations.kashier.keyTitle" values={{ name: source.name }} />}
      submitLabel={<FormattedMessage id="integrations.kashier.keyAction" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <p>
        <FormattedMessage id="integrations.kashier.keyText" />
      </p>
      <ErrorNotice message={problem} />
      <PasswordField
        id="kashier-key-new"
        ref={field}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={256}
        label={<FormattedMessage id="integrations.kashier.key" />}
        hint={<FormattedMessage id="integrations.kashier.keyHint" />}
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

/** What to set in Kashier: the webhook of the same mode, its events and the key (021-A6.3). */
function KashierSetup({ source, onClose }: { source: PaymentSource; onClose: () => void }) {
  const mono = (text: string) => <span className="u-mono u-ltr a-break">{text}</span>;
  const mode = source.environment === 'test' ? 'test' : 'live';
  return (
    <FormDialog
      isOpen
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="integrations.kashier.setup.title" values={{ name: source.name }} />}
    >
      <CopyField id={`kashier-setup-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} />
      <ol className="a-steps">
        <li>
          <FormattedMessage id={`integrations.kashier.setup.webhook.${mode}`} values={{ events: mono(EVENTS.join(', ')) }} />
        </li>
        <li>
          <FormattedMessage id="integrations.kashier.setup.key" />
        </li>
        <li>
          <FormattedMessage id="integrations.kashier.setup.gate" />
        </li>
      </ol>
    </FormDialog>
  );
}

function KashierSourceCard({ source, onSetup }: { source: PaymentSource; onSetup: (source: PaymentSource) => void }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [open, setOpen] = useState<'key' | 'rename' | 'off' | 'overlap' | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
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
      setProblem(describeError(failure, kashierErrors));
    },
  });
  const active = source.status === 'active';
  const say = (id: MessageId) => ({ label: <FormattedMessage id={id} />, text: intl.formatMessage({ id }) });
  // No read-back: nothing in this unit reads Kashier (fact sheet section 4).
  const actions: RowAction[] = [
    { id: 'setup', ...say('integrations.tally.setupAction'), onAction: () => onSetup(source) },
    { id: 'key', ...say('integrations.kashier.keyAction'), onAction: () => setOpen('key') },
    { id: 'rename', ...say('links.action.rename'), onAction: () => setOpen('rename') },
    active ? { id: 'off', ...say('links.action.turnOff'), danger: true, onAction: () => setOpen('off') } : { id: 'on', ...say('links.action.turnOn'), onAction: () => turnOn.mutate() },
  ];
  const titleId = `kashier-${source.id}`;
  return (
    <article className="c-card" aria-labelledby={titleId}>
      <div className="c-card__header">
        <div className="l-cluster a-person">
          <span className="c-avatar c-avatar--lg c-avatar--provider" aria-hidden="true">
            <Icon name="banknote" size="md" />
          </span>
          <div>
            <h3 className="c-card__title" id={titleId}>
              {source.name}
            </h3>
            <p className="c-card__subtitle">
              <FormattedMessage id="integrations.kashier.subtitle" values={{ merchant: <span className="u-mono u-ltr">{source.account_ref}</span> }} />
            </p>
          </div>
        </div>
        <div className="l-cluster">
          <ModeLabel mode={source.environment === 'test' ? 'test' : 'live'} />
          <OnOff on={active} onWord="integrations.state.receiving" />
          <RowMenu label={intl.formatMessage({ id: 'links.actionsForNamed' }, { name: source.name })} actions={actions} />
        </div>
      </div>
      <div className="c-card__body l-stack">
        <ErrorNotice message={problem} />
        <CopyField id={`kashier-callback-${source.id}`} label={<FormattedMessage id="integrations.callback" />} value={callbackAddress(source.callback_path)} hint={<FormattedMessage id="integrations.kashier.callbackHint" />} />
        <DeliveryCounts sourceId={source.id} />
      </div>
      {open === 'key' ? <KeyDialog source={source} onClose={() => setOpen(null)} /> : null}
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
          text="integrations.kashier.off.text"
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
 * The client's Kashier payments (021-A6.3, D-122 GP-04 and WA-9, D-136): a source is bound to a declared
 * merchant and mode, and the mode's Payment API Key verifies each event. No Kashier amount counts until
 * its unit is confirmed, and every event of a test-mode source is a test.
 */
export function KashierCard() {
  const { agencyId, clientId } = useClient();
  const sources = useQuery(paymentSourcesQuery(agencyId, clientId));
  const [adding, setAdding] = useState(false);
  const [setup, setSetup] = useState<PaymentSource | null>(null);
  const rows = (sources.data ?? []).filter((source) => source.provider === 'kashier').sort((first, second) => first.created_at.localeCompare(second.created_at));
  return (
    <IntegrationCard
      id="kashier-title"
      icon="banknote"
      title={<FormattedMessage id="integrations.kashier.title" />}
      lead={<FormattedMessage id="integrations.kashier.lead" />}
      action={
        sources.isSuccess ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size="sm" />
            <FormattedMessage id="integrations.kashier.new" />
          </button>
        ) : undefined
      }
      footer={
        <>
          <Icon name="lock" size="sm" />
          <FormattedMessage id="integrations.kashier.footer" />
        </>
      }
    >
      {/* The Paymob card above shows a failure of the shared list once. */}
      {sources.isError ? null : <QueryStates query={sources} />}
      {sources.isSuccess ? (
        <div className="a-pad">
          <Gate />
        </div>
      ) : null}
      {sources.isSuccess && rows.length === 0 ? (
        <EmptyState icon="banknote" title={<FormattedMessage id="integrations.kashier.empty.title" />} level={3}>
          <FormattedMessage id="integrations.kashier.empty.text" />
        </EmptyState>
      ) : null}
      {rows.length > 0 ? (
        <div className="l-grid l-grid--2 a-pad">
          {rows.map((source) => (
            <KashierSourceCard key={source.id} source={source} onSetup={setSetup} />
          ))}
        </div>
      ) : null}
      {adding ? (
        <AddKashierDialog
          onClose={() => setAdding(false)}
          onCreated={(source) => {
            setAdding(false);
            setSetup(source);
          }}
        />
      ) : null}
      {setup ? <KashierSetup source={setup} onClose={() => setSetup(null)} /> : null}
    </IntegrationCard>
  );
}
