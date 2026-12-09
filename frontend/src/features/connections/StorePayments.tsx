import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl, type IntlShape } from 'react-intl';

import {
  issueStoreWebhookSecret,
  removeStoreWebhookSecret,
  setGatewayAuthority,
  storeSummaryQuery,
  type GatewayInput,
  type StoreAmount,
  type StoreGateway,
  type StoreSummary,
  type WebhookSecret,
} from '@/api/commerce';
import { connectionsKey, type Connection } from '@/api/connections';
import { describeError, isApiError, type ErrorMessage } from '@/api/errors';
import { paymentSourcesQuery, type PaymentSource } from '@/api/integrations';
import { Badge, type BadgeTone } from '@/components/Badge';
import { Checkbox, SelectField } from '@/components/Choice';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { FieldError } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import type { IconName } from '@/components/Icon';
import { ErrorNotice, Notice } from '@/components/Notice';
import { ShownOnceDialog } from '@/components/ShownOnceDialog';
import { Skeleton } from '@/components/Skeleton';
import { TableScroll } from '@/components/TableScroll';
import type { MessageId } from '@/i18n';

import { connectionErrors } from './errors';
import { isKeyStore } from './providers';

// WooCommerce's cash-on-delivery gateway: counted once the store records the collected amount as
// paid (D-141 (3)).
const CASH_ON_DELIVERY = 'cod';

type Authority = StoreGateway['authority'];

// Who records a payment method's payments (GP-04, section 5.4 of the 021-B1.1 entry review).
const authorities: Record<Authority, { message: MessageId; tone: BadgeTone; icon: IconName }> = {
  unassigned: { message: 'store.authority.unassigned', tone: 'warning', icon: 'hourglass' },
  store: { message: 'store.authority.store', tone: 'success', icon: 'circle-check' },
  other_source: { message: 'store.authority.other_source', tone: 'neutral', icon: 'circle-slash' },
};

// The outcomes of the facts Connect keeps of a store's transactions (backend/app/models/commerce.py).
// Counted and held payments have their own lines; the others say what was not counted and why.
export const storeOutcomes = [
  'posted',
  'declared',
  'held_authority',
  'covered_elsewhere',
  'stored_value',
  'test_mode',
  'not_money',
  'pending',
  'failed',
  'parent_unresolved',
  'invalid_amount',
  'unsupported_currency',
  'unsupported',
  'transactions_truncated',
  // 021-B2.1 (D-141 (4)): an order of a store whose posting is gated, recorded without counting.
  'unconfirmed',
] as const;

type Outcome = (typeof storeOutcomes)[number];

const uncounted: ReadonlySet<string> = new Set<Outcome>(storeOutcomes.filter((outcome) => !['posted', 'declared', 'held_authority'].includes(outcome)));

const isOutcome = (value: string): value is Outcome => (storeOutcomes as readonly string[]).includes(value);

/** The amounts of one block and kind, each currency apart: never added across currencies. */
const amountLines: ReadonlyArray<{ block: StoreAmount['block']; kind: StoreAmount['kind']; message: MessageId }> = [
  { block: 'verified', kind: 'sales', message: 'store.amount.verified.sales' },
  { block: 'verified', kind: 'adjustments', message: 'store.amount.verified.adjustments' },
  { block: 'declared', kind: 'sales', message: 'store.amount.declared.sales' },
  { block: 'declared', kind: 'adjustments', message: 'store.amount.declared.adjustments' },
  { block: 'held', kind: 'sales', message: 'store.amount.held.sales' },
  { block: 'held', kind: 'adjustments', message: 'store.amount.held.adjustments' },
];

/** An amount in its own currency with its own decimals, in Western digits (D-083). */
export function storeMoney(intl: IntlShape, amount: StoreAmount): string {
  try {
    return new Intl.NumberFormat(intl.locale, {
      style: 'currency',
      currency: amount.currency,
      minimumFractionDigits: amount.exponent,
      maximumFractionDigits: amount.exponent,
      numberingSystem: 'latn',
    }).format(amount.amount as unknown as number);
  } catch {
    return `${amount.amount} ${amount.currency}`;
  }
}

// The store's type as the provider states it (021-B2.1); a demo or development store posts nothing.
const kinds: Partial<Record<string, MessageId>> = {
  demo: 'store.kind.demo',
  development: 'store.kind.development',
  live: 'store.kind.live',
};
const TEST_KINDS: ReadonlySet<string> = new Set(['demo', 'development']);

/** The count of payments a fact outcome holds for a gateway, or for the store. */
const count = (outcomes: Record<string, number>, outcome: Outcome): number => outcomes[outcome] ?? 0;

// The refusals of a choice (backend/app/services/commerce.py).
export const gatewayErrors: Partial<Record<string, MessageId>> = {
  authority_locked: 'store.gateway.error.authority_locked',
  gateway_not_found: 'store.gateway.error.gateway_not_found',
  invalid_payment_source: 'store.gateway.error.invalid_payment_source',
  invalid_authority: 'error.validation_failed',
  connection_not_active: 'connections.error.connection_not_active',
  access_denied: 'connections.error.access_denied',
};

const NONE = 'none';

interface GatewayDialogProps {
  agencyId: string;
  clientId: string;
  connectionId: string;
  gateway: StoreGateway;
  /** The client's active payment sources, as the summary counted them. */
  activeSources: number;
  sources: readonly PaymentSource[];
  onClose: () => void;
}

/**
 * Chooses who records one payment method: the store, or another connected source such as the
 * client's Paymob source. The choice is final once a payment posts. Choosing the store while the
 * client has an active payment source asks for the confirmation that the same payments do not
 * also reach that source (D-118 A1).
 */
function GatewayDialog({ agencyId, clientId, connectionId, gateway, activeSources, sources, onClose }: GatewayDialogProps) {
  const queryClient = useQueryClient();
  const intl = useIntl();
  const [authority, setAuthority] = useState<GatewayInput['authority']>(gateway.authority === 'other_source' ? 'other_source' : 'store');
  const [source, setSource] = useState<string>(gateway.payment_source_id ?? NONE);
  const [confirmed, setConfirmed] = useState(false);
  // The API can know of a source that the summary did not count yet; its answer asks the same question.
  const [asked, setAsked] = useState(false);
  const [missing, setMissing] = useState(false);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const boxRef = useRef<HTMLInputElement>(null);
  const overlap = authority === 'store' && (activeSources > 0 || asked);
  const active = sources.filter((item) => item.status === 'active');

  const request = useMutation({
    mutationFn: (input: GatewayInput) => setGatewayAuthority(agencyId, clientId, connectionId, input),
    async onSuccess() {
      // The summary, the coverage (a read of the held payments is queued) and the list.
      await queryClient.invalidateQueries({ queryKey: connectionsKey(agencyId, clientId) });
      onClose();
    },
    onError(failure) {
      if (isApiError(failure) && failure.code === 'overlap_confirmation_required') {
        setAsked(true);
        setMissing(true);
        requestAnimationFrame(() => boxRef.current?.focus());
        return;
      }
      setProblem(describeError(failure, gatewayErrors));
    },
  });

  const submit = () => {
    setProblem(null);
    if (overlap && !confirmed) {
      setMissing(true);
      boxRef.current?.focus();
      return;
    }
    request.mutate({
      gateway: gateway.gateway,
      authority,
      ...(authority === 'other_source' && source !== NONE ? { payment_source_id: source } : {}),
      confirm_no_overlap: overlap,
    });
  };

  const choice = (value: GatewayInput['authority'], label: MessageId, hint: MessageId) => (
    <label className="c-choice a-choice--card">
      <input className="c-radio" type="radio" name="store-authority" value={value} checked={authority === value} onChange={() => setAuthority(value)} />
      <span className="u-strong">
        <FormattedMessage id={label} />
      </span>
      <span className="u-secondary a-choice__more">
        <FormattedMessage id={hint} />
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
      title={<FormattedMessage id="store.gateway.title" values={{ gateway: gateway.gateway }} />}
      submitLabel={<FormattedMessage id="store.gateway.save" />}
      busy={request.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <fieldset className="a-fieldset">
        <legend className="c-field__label">
          <FormattedMessage id="store.gateway.legend" />
        </legend>
        <div className="l-stack l-stack--tight">
          {choice('store', 'store.gateway.store', 'store.gateway.storeHint')}
          {choice('other_source', 'store.gateway.other', 'store.gateway.otherHint')}
        </div>
      </fieldset>
      {authority === 'other_source' && active.length > 0 ? (
        <SelectField
          label={<FormattedMessage id="store.gateway.source" />}
          value={active.some((item) => item.id === source) ? source : NONE}
          onChange={setSource}
          options={[
            { value: NONE, label: intl.formatMessage({ id: 'store.gateway.sourceNone' }) },
            ...active.map((item) => ({ value: item.id, label: item.name })),
          ]}
        />
      ) : null}
      {authority === 'store' ? (
        <Notice tone="info" quiet>
          <FormattedMessage id="store.gateway.giftCard" />
        </Notice>
      ) : null}
      {overlap ? (
        <div className="c-field">
          <Notice tone="warning" quiet title={<FormattedMessage id="store.gateway.overlapTitle" />}>
            <FormattedMessage id="store.gateway.overlap" />
          </Notice>
          <Checkbox
            id="store-overlap"
            checked={confirmed}
            onChange={setConfirmed}
            inputRef={boxRef}
            invalid={missing && !confirmed}
            describedBy={missing && !confirmed ? 'store-overlap-error' : undefined}
          >
            <FormattedMessage id="store.gateway.overlapConfirm" />
          </Checkbox>
          <FieldError id="store-overlap-error" error={missing && !confirmed ? 'store.gateway.overlapError' : null} />
        </div>
      ) : null}
      <Notice tone="warning" quiet>
        <FormattedMessage id="store.gateway.final" />
      </Notice>
    </FormDialog>
  );
}

function Amounts({ summary }: { summary: StoreSummary }) {
  const intl = useIntl();
  const lines = amountLines
    .map((line) => ({ ...line, amounts: summary.amounts.filter((amount) => amount.block === line.block && amount.kind === line.kind) }))
    .filter((line) => line.amounts.length > 0);
  if (lines.length === 0) return null;
  return (
    <dl className="c-dl">
      {lines.map((line) => (
        <div key={line.message} className="a-contents">
          <dt>
            <FormattedMessage id={line.message} />
          </dt>
          <dd>
            <span className="l-cluster">
              {line.amounts.map((amount) => (
                <span key={amount.currency} className="u-num u-ltr">
                  {storeMoney(intl, amount)}
                </span>
              ))}
            </span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

interface GatewaysProps {
  summary: StoreSummary;
  sources: readonly PaymentSource[];
  /** True when the person may choose and the connection is active. */
  choosing: boolean;
  onChoose: (gateway: StoreGateway) => void;
}

function Gateways({ summary, sources, choosing, onChoose }: GatewaysProps) {
  const intl = useIntl();
  const keyStore = isKeyStore(summary.provider);
  return (
    <TableScroll label={intl.formatMessage({ id: 'store.payments.gateways' })}>
      <table className="c-table">
        <thead>
          <tr>
            <th scope="col">
              <FormattedMessage id="store.payments.gateway" />
            </th>
            <th scope="col">
              <FormattedMessage id="store.payments.authority" />
            </th>
            <th scope="col" className="is-num">
              <FormattedMessage id="store.payments.counted" />
            </th>
            <th scope="col" className="is-num">
              <FormattedMessage id="store.payments.waiting" />
            </th>
            {choosing ? (
              <th scope="col">
                <span className="u-sr">
                  <FormattedMessage id="clients.column.actions" />
                </span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {summary.gateways.map((gateway) => {
            const look = authorities[gateway.authority];
            const named = gateway.payment_source_id ? sources.find((item) => item.id === gateway.payment_source_id) : undefined;
            return (
              <tr key={gateway.gateway}>
                <td>
                  <span className="c-table__primary u-mono u-ltr">{gateway.gateway}</span>
                  {gateway.manual ? (
                    <span className="c-table__sub">
                      <FormattedMessage id={keyStore ? 'store.payments.manualTransfer' : 'store.payments.manual'} />
                    </span>
                  ) : keyStore && gateway.gateway === CASH_ON_DELIVERY ? (
                    <span className="c-table__sub">
                      <FormattedMessage id="store.payments.cod" />
                    </span>
                  ) : null}
                </td>
                <td>
                  <Badge tone={look.tone} icon={look.icon}>
                    <FormattedMessage id={look.message} />
                  </Badge>
                  {named || gateway.locked ? (
                    <span className="c-table__sub">
                      {named ? named.name : null}
                      {named && gateway.locked ? ' · ' : null}
                      {gateway.locked ? <FormattedMessage id="store.payments.locked" /> : null}
                    </span>
                  ) : null}
                </td>
                <td className="is-num">
                  <span className="u-num">{intl.formatNumber(count(gateway.outcomes, 'posted') + count(gateway.outcomes, 'declared'))}</span>
                </td>
                <td className="is-num">
                  <span className="u-num">{intl.formatNumber(count(gateway.outcomes, 'held_authority'))}</span>
                </td>
                {choosing ? (
                  <td className="is-num">
                    {gateway.locked ? null : (
                      <button
                        type="button"
                        className="c-btn c-btn--secondary c-btn--sm"
                        aria-label={intl.formatMessage({ id: 'store.payments.chooseFor' }, { gateway: gateway.gateway })}
                        onClick={() => onChoose(gateway)}
                      >
                        <FormattedMessage id="store.payments.choose" />
                      </button>
                    )}
                  </td>
                ) : null}
              </tr>
            );
          })}
        </tbody>
      </table>
    </TableScroll>
  );
}

/** What was kept and not counted, and why: test orders, failed payments, gift cards and the rest. */
function Uncounted({ summary }: { summary: StoreSummary }) {
  const intl = useIntl();
  const rows = Object.entries(summary.outcomes).filter(([outcome, number]) => uncounted.has(outcome) && number > 0);
  if (rows.length === 0) return null;
  return (
    <>
      <p className="u-strong">
        <FormattedMessage id="store.payments.uncounted" />
      </p>
      <dl className="c-dl">
        {rows.map(([outcome, number]) => (
          <div key={outcome} className="a-contents">
            <dt>{isOutcome(outcome) ? <FormattedMessage id={`store.outcome.${outcome}`} /> : <span className="u-mono">{outcome}</span>}</dt>
            <dd>
              <span className="u-num">{intl.formatNumber(number)}</span>
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}

/**
 * A store whose posting is gated (021-B2.1, D-141 (4)): Connect records each order without
 * counting it until the owner approves how the provider's payments map to revenue. It names the
 * store by its ID and type, says that a demo store's orders are test orders, and lists what was
 * kept. A gated store has no payment methods to choose.
 */
function GatedStore({ summary }: { summary: StoreSummary }) {
  const kind = summary.store.kind;
  const kept = Object.values(summary.outcomes).some((number) => number > 0);
  return (
    <>
      <Notice tone="warning" quiet title={<FormattedMessage id="store.gated.title" />}>
        <FormattedMessage id="store.gated.text" />
      </Notice>
      {kind !== null && TEST_KINDS.has(kind) ? (
        <Notice tone="info" quiet>
          <FormattedMessage id="store.demo" />
        </Notice>
      ) : null}
      <dl className="c-dl">
        {summary.store.store_id ? (
          <div className="a-contents">
            <dt>
              <FormattedMessage id="store.id" />
            </dt>
            <dd>
              <span className="u-mono u-ltr">{summary.store.store_id}</span>
            </dd>
          </div>
        ) : null}
        <div className="a-contents">
          <dt>
            <FormattedMessage id="store.kind" />
          </dt>
          <dd>
            <FormattedMessage id={(kind !== null ? kinds[kind] : undefined) ?? 'store.kind.unknown'} />
          </dd>
        </div>
      </dl>
      {kept ? (
        <Uncounted summary={summary} />
      ) : (
        <p className="u-secondary">
          <FormattedMessage id="store.gated.none" />
        </p>
      )}
    </>
  );
}

interface StoreWebhookProps {
  agencyId: string;
  clientId: string;
  connection: Connection;
  /** True while the store's webhook secret is set. */
  on: boolean;
  manager: boolean;
}

/**
 * The optional order webhook of a WooCommerce store (021-B1.2, WB-1). Connect reads the store's
 * orders every hour without it; with it, changes arrive within minutes. An owner or admin issues
 * the secret, which is shown once with the delivery address and the four order topics to enter in
 * WooCommerce, issues a new one, or turns the webhook off.
 */
function StoreWebhook({ agencyId, clientId, connection, on, manager }: StoreWebhookProps) {
  const queryClient = useQueryClient();
  const [shown, setShown] = useState<{ answer: WebhookSecret; replaced: boolean } | null>(null);
  const [turningOff, setTurningOff] = useState(false);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const titleId = `store-webhook-${connection.id}`;
  const changing = manager && connection.status === 'active';
  const refresh = () => queryClient.invalidateQueries({ queryKey: storeSummaryQuery(agencyId, clientId, connection.id).queryKey });

  const issue = useMutation({
    mutationFn: () => issueStoreWebhookSecret(agencyId, clientId, connection.id),
    onSuccess(answer) {
      setShown({ answer, replaced: on });
      void refresh();
    },
    onError: (failure) => setProblem(describeError(failure, connectionErrors)),
  });

  return (
    <section className="l-stack l-stack--tight" aria-labelledby={titleId}>
      <h4 className="c-field__label" id={titleId}>
        <FormattedMessage id="store.webhook.title" />
      </h4>
      <p className="u-secondary">
        <FormattedMessage id="store.webhook.lead" />
      </p>
      <div className="l-cluster">
        {on ? (
          <Badge tone="success" icon="circle-check">
            <FormattedMessage id="store.webhook.on" />
          </Badge>
        ) : (
          <Badge icon="circle-pause">
            <FormattedMessage id="store.webhook.off" />
          </Badge>
        )}
        {changing ? (
          <>
            <button
              type="button"
              className="c-btn c-btn--secondary c-btn--sm"
              disabled={issue.isPending}
              onClick={() => {
                setProblem(null);
                issue.mutate();
              }}
            >
              <FormattedMessage id={on ? 'store.webhook.replace' : 'store.webhook.issue'} />
            </button>
            {on ? (
              <button type="button" className="c-btn c-btn--ghost c-btn--sm" onClick={() => setTurningOff(true)}>
                <FormattedMessage id="store.webhook.turnOff" />
              </button>
            ) : null}
          </>
        ) : null}
      </div>
      <ErrorNotice message={problem} />
      {shown ? (
        <ShownOnceDialog
          title={<FormattedMessage id={shown.replaced ? 'store.webhook.replacedTitle' : 'store.webhook.issuedTitle'} />}
          notice={<FormattedMessage id={shown.replaced ? 'store.webhook.onceReplaced' : 'store.webhook.once'} />}
          values={[
            { id: `${titleId}-secret`, label: <FormattedMessage id="store.webhook.secret" />, value: shown.answer.secret },
            { id: `${titleId}-address`, label: <FormattedMessage id="store.webhook.address" />, value: shown.answer.delivery_url },
          ]}
          onClose={() => setShown(null)}
        >
          <p>
            <FormattedMessage id="store.webhook.steps" />
          </p>
          <ul className="l-stack l-stack--tight">
            {shown.answer.topics.map((topic) => (
              <li key={topic}>
                <span className="u-mono u-ltr">{topic}</span>
              </li>
            ))}
          </ul>
        </ShownOnceDialog>
      ) : null}
      {turningOff ? (
        <ConfirmDialog
          title="store.webhook.turnOffTitle"
          text="store.webhook.turnOffText"
          submit="store.webhook.turnOff"
          keep="store.webhook.keep"
          danger
          errors={connectionErrors}
          onConfirm={async () => {
            await removeStoreWebhookSecret(agencyId, clientId, connection.id);
            await refresh();
            setTurningOff(false);
          }}
          onClose={() => setTurningOff(false)}
        />
      ) : null}
    </section>
  );
}

interface StorePaymentsProps {
  agencyId: string;
  clientId: string;
  connection: Connection;
  /** True for an owner or admin, who chooses who records each payment method. */
  manager: boolean;
}

/**
 * The Payments panel of a store's card (021-B1.1, SH-9): who records each payment method, the
 * amounts Connect counted, declared or holds, and what it kept without counting. It needs
 * financial access; without it the panel says so and shows no amount.
 */
export function StorePayments({ agencyId, clientId, connection, manager }: StorePaymentsProps) {
  const summary = useQuery(storeSummaryQuery(agencyId, clientId, connection.id));
  // Only an owner or admin may list the client's payment sources, to name the one a method follows.
  const sources = useQuery({ ...paymentSourcesQuery(agencyId, clientId), enabled: manager });
  const [chosen, setChosen] = useState<StoreGateway | null>(null);
  const titleId = `store-payments-${connection.id}`;
  const refused = summary.isError && isApiError(summary.error) && summary.error.status === 403;
  const choosing = manager && connection.status === 'active';
  const known = sources.data ?? [];

  return (
    <section className="l-stack l-stack--tight" aria-labelledby={titleId}>
      <h3 className="c-section-title" id={titleId}>
        <FormattedMessage id="store.payments.title" />
      </h3>
      {summary.isPending ? <Skeleton /> : null}
      {refused ? (
        <Notice tone="info" quiet>
          <FormattedMessage id="store.payments.financial" />
        </Notice>
      ) : null}
      {summary.isError && !refused ? (
        <ErrorNotice
          message={describeError(summary.error, connectionErrors)}
          action={
            <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => void summary.refetch()}>
              <FormattedMessage id="common.retry" />
            </button>
          }
        />
      ) : null}
      {summary.isSuccess ? (
        <>
          {summary.data.gated ? null : (
            <p className="u-secondary">
              <FormattedMessage id="store.payments.lead" />
            </p>
          )}
          {count(summary.data.outcomes, 'held_authority') > 0 ? (
            <Notice
              tone="warning"
              quiet
              title={<FormattedMessage id="store.payments.held" values={{ count: count(summary.data.outcomes, 'held_authority') }} />}
            >
              <FormattedMessage id={manager ? 'store.payments.held.manager' : 'store.payments.held.member'} />
            </Notice>
          ) : null}
          {summary.data.deleted_at_source > 0 ? (
            <Notice tone="info" quiet>
              <FormattedMessage id="store.payments.deleted" values={{ count: summary.data.deleted_at_source }} />
            </Notice>
          ) : null}
          {summary.data.gated ? (
            <GatedStore summary={summary.data} />
          ) : summary.data.gateways.length === 0 ? (
            <p className="u-secondary">
              <FormattedMessage id="store.payments.none" />
            </p>
          ) : (
            <>
              <Amounts summary={summary.data} />
              <Gateways summary={summary.data} sources={known} choosing={choosing} onChoose={setChosen} />
              <Uncounted summary={summary.data} />
            </>
          )}
          {summary.data.webhook ? (
            <StoreWebhook agencyId={agencyId} clientId={clientId} connection={connection} on={summary.data.webhook.secret_set} manager={manager} />
          ) : null}
        </>
      ) : null}
      {chosen && summary.isSuccess ? (
        <GatewayDialog
          agencyId={agencyId}
          clientId={clientId}
          connectionId={connection.id}
          gateway={chosen}
          activeSources={summary.data.active_payment_sources}
          sources={known}
          onClose={() => setChosen(null)}
        />
      ) : null}
    </section>
  );
}
