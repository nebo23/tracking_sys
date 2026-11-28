import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { useState } from 'react';
import { FormattedMessage, useIntl, type IntlShape } from 'react-intl';

import {
  billingKey,
  billingPaymentsQuery,
  billingPricesQuery,
  billingQuery,
  cancelSubscription,
  changePlan,
  invoiceAddress,
  keepSubscription,
  paymentMethodTransaction,
  previewChange,
  startCheckout,
  type AgencyBilling,
  type BillingChangePreview,
  type BillingPayment,
  type BillingPrice,
  type BillingPrices,
} from '@/api/billing';
import { tenantKey } from '@/api/agencies';
import { describeError, isApiError, type ErrorMessage } from '@/api/errors';
import { apiOrigin } from '@/app/config';
import { useAgency } from '@/app/tenant';
import { Badge, type BadgeTone } from '@/components/Badge';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { FormDialog } from '@/components/FormDialog';
import { QueryStates } from '@/components/ListStates';
import { ErrorNotice, Notice } from '@/components/Notice';
import { PageHeading, usePageTitle } from '@/components/PageHeading';
import { dayFormat } from '@/components/Time';
import type { MessageId } from '@/i18n';
import { openPaddle, type PaddleOutcome } from '@/lib/paddle';

// The refusals of the billing routes, each in words (017-C, design-017c.md section 7).
export const billingErrors = {
  billing_unavailable: 'billing.unavailable',
  billing_provider_unavailable: 'billing.error.billing_provider_unavailable',
  change_not_allowed: 'billing.error.change_not_allowed',
  not_subscribed: 'billing.error.not_subscribed',
  price_not_offered: 'billing.error.price_not_offered',
  already_subscribed: 'billing.error.already_subscribed',
  same_price: 'billing.error.same_price',
  no_scheduled_cancel: 'billing.error.no_scheduled_cancel',
  invoice_unavailable: 'billing.error.invoice_unavailable',
  access_denied: 'billing.error.access_denied',
} as const satisfies Record<string, MessageId>;

const standingTone: Record<AgencyBilling['standing'], BadgeTone> = {
  complimentary: 'info',
  trialing: 'brand',
  subscribed: 'success',
  past_due: 'warning',
  hold: 'danger',
};

// Why the agency stands as it does, for each reason the API names (STANDING_REASONS of 017-C).
const reasons: Record<string, MessageId> = {
  migration: 'billing.reason.migration',
  billing_disabled: 'billing.reason.billing_disabled',
  operator_grant: 'billing.reason.operator_grant',
  new_agency: 'billing.reason.new_agency',
  subscription_active: 'billing.reason.subscription_active',
  payment_recovered: 'billing.reason.payment_recovered',
  payment_failed: 'billing.reason.payment_failed',
  trial_ended: 'billing.reason.trial_ended',
  grant_ended: 'billing.reason.grant_ended',
  subscription_canceled: 'billing.reason.subscription_canceled',
  subscription_paused: 'billing.reason.subscription_paused',
};

// The limits of a plan in the order of Plan and usage (B13).
const LIMITS = ['clients', 'seats', 'connections', 'managed_links'] as const;

/** An amount in cents, in its currency and the reader's language. */
export function money(intl: IntlShape, cents: number, currency: string): string {
  return intl.formatNumber(cents / 100, { style: 'currency', currency, currencyDisplay: 'narrowSymbol' });
}

/** Whole days from now until a moment, never below zero. */
export function daysUntil(moment: string, now: Date = new Date()): number {
  return Math.max(0, Math.ceil((new Date(moment).getTime() - now.getTime()) / 86_400_000));
}

/**
 * Billing (017-C; D4 and D5 of the entry review of the remaining screens): the agency's standing,
 * its plan and subscription, the plans on offer, and its payments with their invoices. Owners act;
 * Admins read. Paddle's own window, opened with Paddle.js, takes every payment detail.
 */
export function BillingPage() {
  usePageTitle('billing.title');
  const { agencyId, role } = useAgency();
  const owner = role === 'owner';
  const billing = useQuery(billingQuery(agencyId));
  const prices = useQuery(billingPricesQuery);
  const payments = useQuery(billingPaymentsQuery(agencyId));

  if (billing.isError && isApiError(billing.error) && billing.error.code === 'billing_unavailable') {
    return (
      <>
        <BillingHead />
        <Notice tone="info">
          <FormattedMessage id="billing.unavailable" />
        </Notice>
      </>
    );
  }

  return (
    <>
      <BillingHead />
      <QueryStates query={billing} />
      {billing.data ? (
        <>
          <StandingCard billing={billing.data} prices={prices.data} owner={owner} />
          {prices.data ? <PlansCard billing={billing.data} prices={prices.data} owner={owner} /> : <QueryStates query={prices} />}
          <PaymentsCard agencyId={agencyId} payments={payments} />
        </>
      ) : null}
    </>
  );
}

function BillingHead() {
  return (
    <div className="c-pagehead">
      <div>
        <PageHeading>
          <FormattedMessage id="billing.title" />
        </PageHeading>
        <p className="c-pagehead__lead">
          <FormattedMessage id="billing.lead" />
        </p>
      </div>
    </div>
  );
}

/** Runs a Paddle window for a transaction the API makes, and reads the billing again when it ends. */
function usePaddleWindow(prices: BillingPrices | undefined) {
  const queryClient = useQueryClient();
  const { agencyId } = useAgency();
  const [done, setDone] = useState<PaddleOutcome | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const run = useMutation({
    mutationFn: async (transaction: () => Promise<{ transaction_id: string }>) => {
      if (!prices?.client_token) throw new Error('Paddle has no client token on this server.');
      const { transaction_id: transactionId } = await transaction();
      await openPaddle(prices.environment, prices.client_token, transactionId, (outcome) => {
        setDone(outcome);
        void queryClient.invalidateQueries({ queryKey: billingKey(agencyId) });
      });
    },
    onMutate: () => {
      setDone(null);
      setProblem(null);
    },
    onError: (error) => setProblem(isApiError(error) ? describeError(error, billingErrors) : { id: 'billing.paddle.failed' }),
  });
  return { run, done, problem };
}

function StandingCard({ billing, prices, owner }: { billing: AgencyBilling; prices: BillingPrices | undefined; owner: boolean }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId } = useAgency();
  const [cancelling, setCancelling] = useState(false);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const paddle = usePaddleWindow(prices);
  const refresh = () => queryClient.invalidateQueries({ queryKey: billingKey(agencyId) });
  const keep = useMutation({
    mutationFn: () => keepSubscription(agencyId),
    onMutate: () => setProblem(null),
    onSuccess: refresh,
    onError: (error) => setProblem(describeError(error, billingErrors)),
  });
  const day = (value: string) => intl.formatDate(new Date(value), dayFormat);
  const subscription = billing.subscription;
  const price = subscription?.price ?? null;
  const scheduled = subscription?.scheduled_change ?? null;
  const live = subscription !== null && subscription.status !== 'canceled';

  return (
    <article className="c-card" aria-labelledby="billing-standing">
      <div className="c-card__header">
        <div>
          <h2 className="c-card__title" id="billing-standing">
            <FormattedMessage id="billing.standing.title" />
          </h2>
          {owner ? null : (
            <p className="c-card__subtitle">
              <FormattedMessage id="billing.ownersAct" />
            </p>
          )}
        </div>
        <Badge tone={standingTone[billing.standing]}>
          <FormattedMessage id={`billing.standing.${billing.standing}`} />
        </Badge>
      </div>
      <div className="c-card__body l-stack">
        <p>
          <strong>{billing.plan.name}</strong>
          {price ? (
            <>
              {' '}
              <FormattedMessage id="billing.price" values={{ price: money(intl, price.amount_cents, price.currency), interval: price.interval }} />
            </>
          ) : null}
        </p>
        {billing.standing === 'trialing' && billing.trial_ends_at ? (
          <p>
            <FormattedMessage id="billing.trial" values={{ day: <strong>{day(billing.trial_ends_at)}</strong>, days: daysUntil(billing.trial_ends_at) }} />
          </p>
        ) : null}
        <p className="u-secondary">
          {reasons[billing.reason] ? <FormattedMessage id={reasons[billing.reason]} /> : null}
          {billing.grant_ends_at ? (
            <>
              {' '}
              <FormattedMessage id="billing.grantUntil" values={{ day: day(billing.grant_ends_at) }} />
            </>
          ) : null}
        </p>
        {billing.standing === 'hold' ? (
          <Notice tone="warning">
            <FormattedMessage id="billing.hold" />
          </Notice>
        ) : null}
        {live && scheduled?.action === 'cancel' ? (
          <p>
            <FormattedMessage id="billing.cancels" values={{ day: <strong>{day(scheduled.effective_at)}</strong> }} />
          </p>
        ) : live && subscription.next_billed_at ? (
          <p>
            <FormattedMessage id="billing.next" values={{ day: <strong>{day(subscription.next_billed_at)}</strong> }} />
          </p>
        ) : null}
        {billing.last_payment ? (
          <p className="u-secondary">
            <FormattedMessage
              id="billing.lastPayment"
              values={{
                amount: money(intl, billing.last_payment.total_cents, billing.last_payment.currency),
                day: billing.last_payment.billed_at ? day(billing.last_payment.billed_at) : '',
                status: intl.formatMessage({ id: `billing.payment.${billing.last_payment.status}` as MessageId }),
              }}
            />
          </p>
        ) : null}
        {paddle.done === 'completed' ? (
          <Notice tone="success">
            <FormattedMessage id="billing.paddle.done" />
          </Notice>
        ) : null}
        <ErrorNotice message={problem ?? paddle.problem} />
        {owner && live ? (
          <div className="l-cluster">
            {scheduled?.action === 'cancel' ? (
              <button type="button" className="c-btn c-btn--primary" disabled={keep.isPending} onClick={() => keep.mutate()}>
                <FormattedMessage id="billing.keep" />
              </button>
            ) : null}
            {billing.standing === 'past_due' || billing.standing === 'subscribed' ? (
              <button
                type="button"
                className={billing.standing === 'past_due' ? 'c-btn c-btn--primary' : 'c-btn c-btn--secondary'}
                disabled={paddle.run.isPending || !prices?.client_token}
                onClick={() => paddle.run.mutate(() => paymentMethodTransaction(agencyId))}
              >
                <FormattedMessage id="billing.paymentMethod" />
              </button>
            ) : null}
            {scheduled?.action !== 'cancel' ? (
              <button type="button" className="c-btn c-btn--danger-quiet" onClick={() => setCancelling(true)}>
                <FormattedMessage id="billing.cancel" />
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
      {cancelling ? (
        <ConfirmDialog
          title="billing.cancel.title"
          text="billing.cancel.text"
          submit="billing.cancel.submit"
          keep="billing.cancel.keep"
          danger
          errors={billingErrors}
          onConfirm={async () => {
            await cancelSubscription(agencyId);
            await refresh();
            setCancelling(false);
          }}
          onClose={() => setCancelling(false)}
        />
      ) : null}
    </article>
  );
}

function PlansCard({ billing, prices, owner }: { billing: AgencyBilling; prices: BillingPrices; owner: boolean }) {
  const intl = useIntl();
  const { agencyId } = useAgency();
  const paddle = usePaddleWindow(prices);
  const [switching, setSwitching] = useState<BillingPrice | null>(null);
  const [requested, setRequested] = useState(false);
  const current = billing.subscription && billing.subscription.status !== 'canceled' ? billing.subscription.price?.id ?? null : null;
  const subscribed = current !== null;

  return (
    <article className="c-card" aria-labelledby="billing-plans">
      <div className="c-card__header">
        <div>
          <h2 className="c-card__title" id="billing-plans">
            <FormattedMessage id="billing.plans.title" />
          </h2>
          <p className="c-card__subtitle">
            <FormattedMessage id="billing.plans.lead" />
          </p>
        </div>
      </div>
      <div className="c-card__body l-stack">
        {prices.prices.length === 0 ? (
          <p className="a-none" role="status">
            <FormattedMessage id="billing.plans.none" />
          </p>
        ) : (
          <ul className="a-plans" aria-labelledby="billing-plans">
            {prices.prices.map((price) => (
              <li key={price.id} className="a-plans__item l-stack l-stack--tight">
                <div className="l-spread">
                  <h3 className="c-card__title">{price.plan.name}</h3>
                  {price.id === current ? (
                    <Badge tone="success">
                      <FormattedMessage id="billing.plans.current" />
                    </Badge>
                  ) : null}
                </div>
                <p>
                  <strong className="u-num">{money(intl, price.amount_cents, price.currency)}</strong>{' '}
                  <FormattedMessage id="billing.plans.per" values={{ interval: price.interval }} />
                </p>
                <ul className="a-plans__limits u-secondary">
                  {LIMITS.map((name) => (
                    <li key={name}>
                      {price.plan.limits[name] === null || price.plan.limits[name] === undefined ? (
                        <FormattedMessage id="billing.plans.unlimited" values={{ limit: intl.formatMessage({ id: `settings.plan.limit.${name}` }) }} />
                      ) : (
                        <FormattedMessage
                          id="billing.plans.limit"
                          values={{ value: price.plan.limits[name] ?? 0, limit: intl.formatMessage({ id: `settings.plan.limit.${name}` }) }}
                        />
                      )}
                    </li>
                  ))}
                </ul>
                {owner && price.id !== current ? (
                  <div>
                    <button
                      type="button"
                      className="c-btn c-btn--secondary"
                      disabled={paddle.run.isPending || (!subscribed && !prices.client_token)}
                      onClick={() => {
                        setRequested(false);
                        if (subscribed) setSwitching(price);
                        else paddle.run.mutate(() => startCheckout(agencyId, price.id));
                      }}
                    >
                      <FormattedMessage id={subscribed ? 'billing.plans.switch' : 'billing.plans.choose'} values={{ plan: price.plan.name, interval: price.interval }} />
                    </button>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {paddle.done === 'completed' ? (
          <Notice tone="success">
            <FormattedMessage id="billing.paddle.done" />
          </Notice>
        ) : null}
        {requested ? (
          <Notice tone="info">
            <FormattedMessage id="billing.change.requested" />
          </Notice>
        ) : null}
        <ErrorNotice message={paddle.problem} />
      </div>
      {switching ? (
        <ChangeDialog
          price={switching}
          onClose={() => setSwitching(null)}
          onRequested={() => {
            setSwitching(null);
            setRequested(true);
          }}
        />
      ) : null}
    </article>
  );
}

/** Shows what a change of plan costs now and later (the API's preview), then asks for it. */
function ChangeDialog({ price, onClose, onRequested }: { price: BillingPrice; onClose: () => void; onRequested: () => void }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId } = useAgency();
  const preview = useQuery({
    // Outside the billing key, so that reading the billing again does not ask for another preview.
    queryKey: tenantKey(agencyId, 'billing-preview', price.id),
    queryFn: () => previewChange(agencyId, price.id),
    retry: false,
    staleTime: 0,
  });
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const change = useMutation({
    mutationFn: () => changePlan(agencyId, price.id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: billingKey(agencyId) });
      onRequested();
    },
    onError: (error) => setProblem(describeError(error, billingErrors)),
  });
  const shown: BillingChangePreview | undefined = preview.data;
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="billing.change.title" values={{ plan: price.plan.name }} />}
      submitLabel={<FormattedMessage id="billing.change.submit" />}
      busy={change.isPending}
      onSubmit={() => {
        if (change.isPending || !shown) return;
        setProblem(null);
        change.mutate();
      }}
    >
      {preview.isError ? <ErrorNotice message={describeError(preview.error, billingErrors)} /> : <QueryStates query={preview} lines={2} />}
      {shown ? (
        <div className="l-stack l-stack--tight">
          <p>
            <FormattedMessage id={`billing.change.${shown.proration}`} />
          </p>
          {shown.immediate ? (
            <p>
              <FormattedMessage id="billing.change.now" values={{ amount: <strong>{money(intl, shown.immediate.total_cents, shown.immediate.currency)}</strong> }} />
            </p>
          ) : null}
          {shown.credit_cents ? (
            <p>
              <FormattedMessage id="billing.change.credit" values={{ amount: <strong>{money(intl, shown.credit_cents, price.currency)}</strong> }} />
            </p>
          ) : null}
          {shown.next ? (
            <p>
              <FormattedMessage id="billing.change.next" values={{ amount: <strong>{money(intl, shown.next.total_cents, shown.next.currency)}</strong> }} />
            </p>
          ) : null}
        </div>
      ) : null}
      <ErrorNotice message={problem} />
    </FormDialog>
  );
}

function PaymentsCard({ agencyId, payments }: { agencyId: string; payments: UseQueryResult<BillingPayment[]> }) {
  const intl = useIntl();
  const items = payments.data;
  return (
    <article className="c-card" aria-labelledby="billing-payments">
      <div className="c-card__header">
        <h2 className="c-card__title" id="billing-payments">
          <FormattedMessage id="billing.payments.title" />
        </h2>
      </div>
      {!items ? (
        <QueryStates query={payments} />
      ) : items.length === 0 ? (
        <p className="a-none" role="status">
          <FormattedMessage id="billing.payments.none" />
        </p>
      ) : (
        <div className="c-table-wrap">
          <table className="c-table">
            <caption className="u-sr">
              <FormattedMessage id="billing.payments.title" />
            </caption>
            <thead>
              <tr>
                <th scope="col">
                  <FormattedMessage id="billing.payments.day" />
                </th>
                <th scope="col" className="is-num">
                  <FormattedMessage id="billing.payments.total" />
                </th>
                <th scope="col">
                  <FormattedMessage id="billing.payments.status" />
                </th>
                <th scope="col">
                  <FormattedMessage id="billing.payments.invoice" />
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((payment) => (
                <tr key={payment.id}>
                  <th scope="row">{payment.billed_at ? intl.formatDate(new Date(payment.billed_at), dayFormat) : '—'}</th>
                  <td className="is-num">
                    <span className="u-num">{money(intl, payment.total_cents, payment.currency)}</span>
                  </td>
                  <td>
                    <FormattedMessage id={`billing.payment.${payment.status}` as MessageId} />
                  </td>
                  <td>
                    {payment.invoice_available ? (
                      <a href={invoiceAddress(apiOrigin, agencyId, payment.id)} target="_blank" rel="noopener noreferrer">
                        <FormattedMessage id="billing.payments.open" values={{ number: payment.invoice_number ?? '' }} />
                      </a>
                    ) : (
                      <span className="u-secondary">
                        <FormattedMessage id="billing.payments.noInvoice" />
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}
