import type { MessageId } from '@/i18n';

import type { ExactShare } from '@/api/reports';

// The closed codes of the 016-B reports (backend/app/reporting/credit.py, funnel.py and roas.py,
// and the shared freshness of the attribution store). A unit test reads them there and fails when
// one has no sentence here, or when this list names one the API never sends.

/** Why credit, a reconciliation or a whole report has no value yet, or why its values may be behind. */
export const attributionReasons = {
  attribution_not_ready: 'attribution.reason.attribution_not_ready',
  attribution_behind: 'attribution.reason.attribution_behind',
  attribution_rebuilding: 'attribution.reason.attribution_rebuilding',
  attribution_failed: 'attribution.reason.attribution_failed',
  unexplained_difference: 'attribution.reason.unexplained_difference',
  ledger_unavailable: 'attribution.reason.ledger_unavailable',
} as const satisfies Record<string, MessageId>;

/** Why a return on ad spend or a cost per lead is not worked out. */
export const roasReasons = {
  zero_spend: 'attribution.roas.reason.zero_spend',
  zero_leads: 'attribution.roas.reason.zero_leads',
  currency_mismatch: 'attribution.roas.reason.currency_mismatch',
} as const satisfies Record<string, MessageId>;

/** The state of the attribution store that a banner names; caught up needs none. */
export const freshnessBanners = {
  behind: 'attribution.freshness.behind',
  rebuilding: 'attribution.freshness.rebuilding',
  failed: 'attribution.freshness.failed',
} as const satisfies Record<string, MessageId>;

// The closed codes of Content to sale (021-A7): the steps it does not count and the check it
// cannot make (backend/app/reporting/content_funnel.py), and why a form submission did not link to
// a visitor (backend/app/services/integrations.py and continuity.py). A unit test reads them there.

/** Why a step of Content to sale is not counted, or a check is not made. */
export const contentReasons = {
  bookings_not_credited: 'attribution.content.reason.bookings_not_credited',
  qualification_not_available: 'attribution.content.reason.qualification_not_available',
  redirect_clicks_not_stored: 'attribution.content.reason.redirect_clicks_not_stored',
} as const satisfies Record<string, MessageId>;

/** Why a form submission did not link to a visitor (021-A3.0, D-129). */
export const deliveryReasons = {
  reference_missing: 'attribution.content.delivery.reference_missing',
  reference_unknown: 'attribution.content.delivery.reference_unknown',
  reference_used: 'attribution.content.delivery.reference_used',
  reference_expired: 'attribution.content.delivery.reference_expired',
  consent_missing: 'attribution.content.delivery.consent_missing',
  subject_unknown: 'attribution.content.delivery.subject_unknown',
  form_mismatch: 'attribution.content.delivery.form_mismatch',
  invalid_submission: 'attribution.content.delivery.invalid_submission',
} as const satisfies Record<string, MessageId>;

export function contentStageReason(code: string | null | undefined): MessageId {
  return code && Object.hasOwn(contentReasons, code) ? contentReasons[code as keyof typeof contentReasons] : 'attribution.content.reason.other';
}

export function deliveryReason(code: string | null | undefined): MessageId {
  return code && Object.hasOwn(deliveryReasons, code) ? deliveryReasons[code as keyof typeof deliveryReasons] : 'attribution.content.delivery.other';
}

export function attributionReason(code: string | null | undefined): MessageId {
  return code && Object.hasOwn(attributionReasons, code) ? attributionReasons[code as keyof typeof attributionReasons] : 'attribution.reason.other';
}

export function roasReason(code: string | null | undefined): MessageId {
  return code && Object.hasOwn(roasReasons, code) ? roasReasons[code as keyof typeof roasReasons] : 'attribution.roas.reason.other';
}

/**
 * A share of credit as the API states it, exactly: under Linear a sale can be shared, so counts
 * have decimals. The decimal text is formatted, never recomputed from the fraction.
 */
export function shareText(locale: string, share: ExactShare | null | undefined): string | null {
  if (!share) return null;
  try {
    return new Intl.NumberFormat(locale, { maximumFractionDigits: 2, numberingSystem: 'latn' }).format(share.decimal as unknown as number);
  } catch {
    return share.decimal;
  }
}
