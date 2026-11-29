import { queryOptions } from '@tanstack/react-query';

import { tenantKey } from './agencies';
import { api, call } from './client';
import type { components } from './schema';

export type AgencyBilling = components['schemas']['AgencyBillingView'];
export type BillingStanding = AgencyBilling['standing'];
export type BillingPrices = components['schemas']['BillingPrices'];
export type BillingPrice = components['schemas']['BillingPriceView'];
export type BillingPayment = components['schemas']['BillingPaymentView'];
export type BillingChangePreview = components['schemas']['BillingChangePreview'];

const agency = (agencyId: string) => ({ params: { path: { agency_id: agencyId } } });

export const billingKey = (agencyId: string) => tenantKey(agencyId, 'billing');

/** The agency's standing, plan, subscription and last payment (017-C; Owners and Admins read it). */
export const billingQuery = (agencyId: string) =>
  queryOptions({
    queryKey: billingKey(agencyId),
    queryFn: () => call(api.GET('/agencies/{agency_id}/billing', agency(agencyId))),
  });

/**
 * The prices on offer and Paddle's public client token. The API refuses it with 503 while billing
 * is switched off, which is how the interface knows to show nothing of billing.
 */
export const billingPricesQuery = queryOptions({
  queryKey: ['billing', 'prices'] as const,
  queryFn: () => call(api.GET('/billing/prices')),
  staleTime: 10 * 60_000,
  retry: false,
});

/** The agency's payments, newest first, with whether Paddle keeps an invoice for each. */
export const billingPaymentsQuery = (agencyId: string) =>
  queryOptions({
    queryKey: [...billingKey(agencyId), 'payments'],
    queryFn: () =>
      call(api.GET('/agencies/{agency_id}/billing/payments', { params: { path: { agency_id: agencyId }, query: { limit: 50 } } })),
  });

/** Opens a checkout for a price; Paddle.js shows it with the transaction the answer names. */
export function startCheckout(agencyId: string, priceId: string) {
  return call(api.POST('/agencies/{agency_id}/billing/checkout', { ...agency(agencyId), body: { price_id: priceId } }));
}

/** What a change of plan would cost now and later, without changing anything. */
export async function previewChange(agencyId: string, priceId: string): Promise<BillingChangePreview> {
  const answer = await call(api.POST('/agencies/{agency_id}/billing/change', { ...agency(agencyId), body: { price_id: priceId, preview: true } }));
  return answer as BillingChangePreview;
}

/** Changes the plan; Paddle confirms it through the API, which answers at once that it was asked for. */
export function changePlan(agencyId: string, priceId: string) {
  return call(api.POST('/agencies/{agency_id}/billing/change', { ...agency(agencyId), body: { price_id: priceId, preview: false } }));
}

/** Cancels the subscription at the end of the paid period. */
export function cancelSubscription(agencyId: string) {
  return call(api.POST('/agencies/{agency_id}/billing/cancel', agency(agencyId)));
}

/** Withdraws a cancellation that has not taken effect yet. */
export function keepSubscription(agencyId: string) {
  return call(api.DELETE('/agencies/{agency_id}/billing/cancel', agency(agencyId)));
}

/** A transaction with which Paddle.js lets the Owner replace the payment method. */
export function paymentMethodTransaction(agencyId: string) {
  return call(api.POST('/agencies/{agency_id}/billing/payment-method', agency(agencyId)));
}

/** The address that sends the browser on to Paddle's invoice of one payment. */
export function invoiceAddress(apiOrigin: string, agencyId: string, paymentId: string): string {
  return `${apiOrigin}/agencies/${encodeURIComponent(agencyId)}/billing/payments/${encodeURIComponent(paymentId)}/invoice`;
}
