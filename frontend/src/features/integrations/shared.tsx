import { useMutation, useQuery, type UseQueryResult } from '@tanstack/react-query';
import { useRef, useState, type ReactNode } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { describeError, type ErrorMessage } from '@/api/errors';
import {
  deliveryCountsQuery,
  integrationDeliveryCountsQuery,
  type IntegrationDeliveryReason,
  type PaymentDeliveryReason,
  type ReconcileResult,
} from '@/api/integrations';
import { apiOrigin } from '@/app/config';
import { useClient } from '@/app/tenant';
import { Badge } from '@/components/Badge';
import { Field, PasswordField } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon, type IconName } from '@/components/Icon';
import { ErrorNotice } from '@/components/Notice';
import type { MessageId } from '@/i18n';
import { focusFirstInvalid } from '@/lib/focusFirstInvalid';

// What the cards of the integrations page share: the address a provider calls, the state of a
// source, the dialogs that rename a source or take a secret, the rules of those values, what a
// payment read-back did not count, and what a payment or integration source's deliveries became
// (D-138 4.4 and 4.9).

/** The address a provider sends its callbacks to: the API's own origin and the source's path. */
export const callbackAddress = (path: string): string => `${apiOrigin}${path}`;

export const NAME_MAX = 200;
/** A secret a person types: 16 to 256 printable characters without spaces (Paymob HMAC, Cal.com). */
export const SECRET = /^[!-~]{16,256}$/;

export function secretError(value: string): MessageId | null {
  if (value === '') return 'field.error.required';
  return SECRET.test(value) ? null : 'integrations.rule.secret';
}

export function nameError(value: string): MessageId | null {
  const name = value.trim();
  if (name === '') return 'field.error.required';
  return name.length > NAME_MAX ? 'links.rule.labelLong' : null;
}

export function OnOff({ on, onWord = 'integrations.state.on', offWord = 'integrations.state.off' }: { on: boolean; onWord?: MessageId; offWord?: MessageId }) {
  return on ? (
    <Badge tone="success" icon="circle-check">
      <FormattedMessage id={onWord} />
    </Badge>
  ) : (
    <Badge icon="circle-pause">
      <FormattedMessage id={offWord} />
    </Badge>
  );
}

interface CardProps {
  id: string;
  icon?: IconName;
  glyph?: 'caldotcom' | 'whatsapp' | 'meta';
  title: ReactNode;
  lead: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}

/** A card of the page with the mark of its provider, its title, what it does and its main action. */
export function IntegrationCard({ id, icon, glyph, title, lead, action, children, footer }: CardProps) {
  return (
    <section className="c-card" aria-labelledby={id}>
      <div className="c-card__header">
        <div className="l-cluster a-person">
          <span className="c-avatar c-avatar--lg c-avatar--provider" aria-hidden="true">
            {glyph ? <span className={`c-glyph c-glyph--${glyph}`} /> : <Icon name={icon ?? 'blocks'} size="md" />}
          </span>
          <div>
            <h2 className="c-card__title" id={id}>
              {title}
            </h2>
            <p className="c-card__subtitle">{lead}</p>
          </div>
        </div>
        {action}
      </div>
      <div className="c-card__body c-card__body--flush">{children}</div>
      {footer ? <div className="c-card__footer">{footer}</div> : null}
    </section>
  );
}

/** A row of figures, such as the totals of bookings. A total the API did not give is never drawn as zero. */
export function Figures({ items }: { items: ReadonlyArray<{ key: string; label: MessageId; value: number | undefined }> }) {
  return (
    <dl className="a-figures">
      {items.map((item) => (
        <div key={item.key} className="a-figures__item">
          <dt>
            <FormattedMessage id={item.label} />
          </dt>
          <dd className="u-num">{item.value === undefined ? <span aria-hidden="true">—</span> : item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

// O-4 of the A6.2 review (D-136): the closed codes a Stripe or Whop read-back gives for what it did
// not count (backend/app/payments/stripe.py and whop.py). unsupported_event comes from webhooks only.
export const readReasons = [
  'authorization',
  'pending',
  'failed',
  'dispute_held',
  'dispute_closed',
  'account_mismatch',
  'invalid_parent',
  'invalid_amount',
  'unsupported_currency',
  'invalid_time',
  'unsupported_state',
] as const;

// W1 of the Wave A completion (D-138 4.4): every closed code of the payment diagnostics
// (REASONS of backend/app/models/payments.py), in its order. A delivery can carry any of them, so
// each has a sentence; the read-back codes above are among them.
export const paymentReasons = [
  'authorization',
  'failed',
  'pending',
  'card_token',
  'unsupported_state',
  'unsupported_currency',
  'invalid_time',
  'invalid_amount',
  'invalid_parent',
  'undeclared_integration',
  'unsupported_event',
  'dispute_held',
  'dispute_closed',
  'account_mismatch',
  'amount_unit_unconfirmed',
  'unsigned_field',
] as const satisfies readonly PaymentDeliveryReason[];

// Fails to compile when the API's closed set has a code this list lacks.
const everyCode: Record<PaymentDeliveryReason, true> = Object.fromEntries(paymentReasons.map((code) => [code, true])) as Record<(typeof paymentReasons)[number], true>;

const isPaymentReason = (value: string): value is PaymentDeliveryReason => Object.hasOwn(everyCode, value);

// W4 of the Wave A completion (D-138 4.9): the reasons an integration source's delivery is
// ignored or invalid (REFUSAL_REASONS of backend/app/models/integrations.py), in its order.
export const refusalReasons = [
  'unsupported_event',
  'invalid_booking',
  'invalid_deal',
  'invalid_submission',
  'form_mismatch',
  'read_failed',
  'object_missing',
  'location_mismatch',
] as const satisfies readonly IntegrationDeliveryReason[];

// Fails to compile when the API's closed set has a code this list lacks.
const everyRefusal: Record<IntegrationDeliveryReason, true> = Object.fromEntries(refusalReasons.map((code) => [code, true])) as Record<(typeof refusalReasons)[number], true>;

const isRefusalReason = (value: string): value is IntegrationDeliveryReason => Object.hasOwn(everyRefusal, value);

/** The sentence of a payment code, or null for a code without one yet. */
export const paymentSentence = (reason: string): MessageId | null => (isPaymentReason(reason) ? `integrations.read.reason.${reason}` : null);

/** The sentence of an integration refusal, or null for a code without one yet. */
const refusalSentence = (reason: string): MessageId | null => (isRefusalReason(reason) ? `integrations.received.reason.${reason}` : null);

/** A read that stopped early or met payments it could not map asks for attention; pending, failed and disputed payments are expected. */
export const readTone = (read: ReconcileResult): 'warning' | 'success' => (read.truncated || read.outcomes.unmapped > 0 ? 'warning' : 'success');

interface Reasons {
  reasons: ReadonlyArray<{ outcome: string; reason: string; count: number }>;
  title?: MessageId;
  sentence?: (reason: string) => MessageId | null;
}

/** What was not counted and why: one line per reason with its count, never an ID or an amount. A code without a sentence yet is shown as it is. */
export function NotCounted({ reasons, title = 'integrations.read.notCounted', sentence = paymentSentence }: Reasons) {
  const intl = useIntl();
  if (reasons.length === 0) return null;
  return (
    <>
      <p className="u-strong">
        <FormattedMessage id={title} />
      </p>
      <dl className="c-dl">
        {reasons.map(({ outcome, reason, count }) => {
          const id = sentence(reason);
          return (
            <div key={`${outcome}:${reason}`} className="a-contents">
              <dt>{id ? <FormattedMessage id={id} /> : <span className="u-mono">{reason}</span>}</dt>
              <dd>
                <span className="u-num">{intl.formatNumber(count)}</span>
              </dd>
            </div>
          );
        })}
      </dl>
    </>
  );
}

interface Counted {
  outcomes: Record<string, number>;
  reasons: ReadonlyArray<{ outcome: string; reason: string; count: number }>;
}

interface CountsBlockProps {
  sourceId: string;
  counts: UseQueryResult<Counted>;
  /** The outcomes listed with their count, 0 included. */
  shown: ReadonlyArray<{ outcome: string; label: MessageId }>;
  /** The outcomes whose deliveries are explained by reason; the rest of them shows on one line. */
  explained: readonly string[];
  sentence: (reason: string) => MessageId | null;
}

/**
 * What one source's verified deliveries of the last 30 days became: the counted outcomes and why
 * the rest was not counted. Nothing for an empty window; a failed read says so, so that it is never
 * taken for an empty one.
 */
function CountsBlock({ sourceId, counts, shown, explained, sentence }: CountsBlockProps) {
  const intl = useIntl();
  if (counts.isError) {
    return (
      <p className="u-secondary">
        <FormattedMessage id="integrations.received.failed" />
      </p>
    );
  }
  if (!counts.isSuccess) return null;
  const { outcomes, reasons } = counts.data;
  if (Object.values(outcomes).every((count) => count === 0)) return null;
  // A delivery of an explained outcome without a recorded reason still shows, as one line.
  const unexplained = explained.reduce((sum, outcome) => sum + (outcomes[outcome] ?? 0) - reasons.filter((item) => item.outcome === outcome).reduce((named, item) => named + item.count, 0), 0);
  const titleId = `deliveries-${sourceId}`;
  return (
    <div role="group" aria-labelledby={titleId} className="l-stack">
      <p className="u-strong" id={titleId}>
        <FormattedMessage id="integrations.received.title" />
      </p>
      <dl className="c-dl">
        {shown.map(({ outcome, label }) => (
          <div key={outcome} className="a-contents">
            <dt>
              <FormattedMessage id={label} />
            </dt>
            <dd>
              <span className="u-num">{intl.formatNumber(outcomes[outcome] ?? 0)}</span>
            </dd>
          </div>
        ))}
      </dl>
      <NotCounted reasons={reasons} title="integrations.received.notCounted" sentence={sentence} />
      {unexplained > 0 ? (
        <dl className="c-dl">
          <div className="a-contents">
            <dt>
              <FormattedMessage id="integrations.received.unexplained" />
            </dt>
            <dd>
              <span className="u-num">{intl.formatNumber(unexplained)}</span>
            </dd>
          </div>
        </dl>
      ) : null}
    </div>
  );
}

const paymentShown = [
  { outcome: 'stored', label: 'integrations.received.stored' },
  { outcome: 'duplicate', label: 'integrations.received.duplicate' },
  { outcome: 'test_mode', label: 'integrations.received.test_mode' },
] as const;
const paymentExplained = ['not_posted', 'unmapped'] as const;

/** What one payment source's verified deliveries of the last 30 days became (D-138 4.3, 4.4): counted, repeated or a test, and why the rest was not counted. */
export function DeliveryCounts({ sourceId }: { sourceId: string }) {
  const { agencyId, clientId } = useClient();
  const counts = useQuery(deliveryCountsQuery(agencyId, clientId, sourceId));
  return <CountsBlock sourceId={sourceId} counts={counts} shown={paymentShown} explained={paymentExplained} sentence={paymentSentence} />;
}

const integrationShown = [{ outcome: 'applied', label: 'integrations.received.applied' }] as const;
const integrationExplained = ['ignored', 'invalid'] as const;

/** What one booking, CRM or form source's verified deliveries of the last 30 days became (D-138 4.9): counted, and why the rest was not. A repeat leaves no row, so it is not listed. */
export function IntegrationDeliveryCounts({ sourceId }: { sourceId: string }) {
  const { agencyId, clientId } = useClient();
  const counts = useQuery(integrationDeliveryCountsQuery(agencyId, clientId, sourceId));
  return <CountsBlock sourceId={sourceId} counts={counts} shown={integrationShown} explained={integrationExplained} sentence={refusalSentence} />;
}

interface NameDialogProps {
  title: ReactNode;
  initial: string;
  onSave: (name: string) => Promise<unknown>;
  onClose: () => void;
}

/** Renames a source or a number. */
export function NameDialog({ title, initial, onSave, onClose }: NameDialogProps) {
  const [name, setName] = useState(initial);
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const request = useMutation({ mutationFn: () => onSave(name.trim()), onSuccess: onClose, onError: (failure) => setProblem(describeError(failure)) });
  const submit = () => {
    const found = nameError(name);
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
      title={title}
      submitLabel={<FormattedMessage id="common.save" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="rename-name"
        ref={field}
        size="md"
        autoComplete="off"
        maxLength={NAME_MAX}
        label={<FormattedMessage id="integrations.name" />}
        // The dialog was opened to change this name.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
        required
        value={name}
        onChange={setName}
        error={error}
      />
    </FormDialog>
  );
}

interface SecretDialogProps {
  title: ReactNode;
  label: MessageId;
  hint: MessageId;
  text?: ReactNode;
  onSave: (secret: string) => Promise<unknown>;
  onClose: () => void;
}

/** Takes a secret the client set at its provider. It is sent once and never shown again. */
export function SecretDialog({ title, label, hint, text, onSave, onClose }: SecretDialogProps) {
  const [secret, setSecret] = useState('');
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const request = useMutation({ mutationFn: () => onSave(secret), onSuccess: onClose, onError: (failure) => setProblem(describeError(failure)) });
  const submit = () => {
    const found = secretError(secret);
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
      title={title}
      submitLabel={<FormattedMessage id="integrations.secret.save" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      {text ? <p>{text}</p> : null}
      <ErrorNotice message={problem} />
      <PasswordField
        id="secret-value"
        ref={field}
        size="md"
        dir="ltr"
        autoComplete="off"
        spellCheck={false}
        maxLength={256}
        label={<FormattedMessage id={label} />}
        hint={<FormattedMessage id={hint} />}
        // The dialog was opened to enter this secret.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
        required
        value={secret}
        onChange={setSecret}
        error={error}
      />
    </FormDialog>
  );
}
