"""Provider-specific policy table (specification 003-C, D-025) as versioned code data.

Connector rows come from research checked on 2026-11-03 and are marked stale: each connector
specification (009-016) must re-verify, test, and mark its rows current before the feature
they govern is allowed. A stale or unsupported row, or one past its review date, blocks the
feature instead of defaulting to permissive. The two Google platform rows describe existing
D-022 behavior. Specification 010-C (D-055) re-verified the Meta platform data and Instagram
Login rows on 2026-11-17 against the Platform Terms and Developer Policies of 2026-02-03 and
Meta's data deletion callback documentation; they are current until their review date.
Specification 011-C (D-060) re-verified the two YouTube rows on 2026-11-18 against the YouTube
API Services Developer Policies (III.D.2, III.E.2 to III.E.4), the YouTube API Services Terms of
Service (section 24.3) and the Google API Services User Data Policy of 2024-02-15. Specification
014-D (D-064) re-verified the Meta Conversions API row and added the Meta Marketing API row on
2026-11-20 against the Business Tools Terms of 2025-11-03, the Platform Terms of 2026-02-03 and
the Conversions API, Marketing API, Login for Business and permission pages of entry review
section 2.4. Specification 015-B (D-067) re-verified the payment processor row and added the
Paymob Accept row on 2026-11-21 against Paymob's callback, HMAC, transaction, refund, void,
capture, intention, credential and security pages, Paymob's terms and PCI SSC FAQ 1154 of
entry review section 2.4, and specification 015-D (D-068) added the Cal.com webhooks row on
2026-11-21 against Cal.com's webhook pages of the second-round entry review, and 015-E the
WhatsApp Cloud API row against Meta's WhatsApp webhook pages of that review. Specification
017-C (D-103) added the Paddle Billing row on 2026-11-28 against Paddle's signature, delivery,
event, transaction, subscription, cancellation, invoice, authentication and recovery pages of
design-017c.md section 2 (V-4 to V-13). No row implies provider app approval or review access.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from app.privacy.consent import Decision


class RuleStatus(StrEnum):
    CURRENT = "current"
    STALE = "stale"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class ProviderRule:
    provider: str
    rule_id: str
    data_class: str
    retention_limit: str
    deletion_trigger: str
    callback_or_refresh: str
    use_limits: str
    source_refs: tuple[str, ...]
    reverify_in: str
    verified_at: date
    status: RuleStatus
    review_due_at: date | None = None


RESEARCHED = date(2026, 11, 3)
STALE = RuleStatus.STALE
# Specification 010-C re-verification (D-055) and the annual review it sets.
REVERIFIED_010 = date(2026, 11, 17)
REVIEW_010 = date(2027, 11, 17)
# Specification 011-C re-verification (D-060) and the annual review it sets.
REVERIFIED_011 = date(2026, 11, 18)
REVIEW_011 = date(2027, 11, 18)
# Specification 014-D re-verification (D-064) and the annual review it sets.
REVERIFIED_014 = date(2026, 11, 20)
REVIEW_014 = date(2027, 11, 20)
# Specification 015-B re-verification (D-067) and the annual review it sets.
REVERIFIED_015 = date(2026, 11, 21)
REVIEW_015 = date(2027, 11, 21)
# Specification 017-C verification (D-103) and the annual review it sets.
VERIFIED_017 = date(2026, 11, 28)
REVIEW_017 = date(2027, 11, 28)
# Specification 021-B1.1 verification (D-118). The review is due before the end of support
# of the pinned GraphQL Admin API version 2026-10 (2027-10-16), so an unreviewed adapter
# leaves the registry first.
VERIFIED_021B = date(2026, 11, 29)
REVIEW_021B = date(2027, 9, 30)
# Specification 021-IG-P verification (D-122) and the annual review it sets.
VERIFIED_021P = date(2026, 11, 30)
REVIEW_021P = date(2027, 11, 30)
# Specification 021-A3.1 verification (D-122) and the annual review it sets.
VERIFIED_021A31 = date(2026, 11, 30)
REVIEW_021A31 = date(2027, 11, 30)
# Specification 021-A3.2 verification (D-122 WA-2) and the annual review it sets.
VERIFIED_021A32 = date(2026, 12, 1)
REVIEW_021A32 = date(2027, 12, 1)
# Specification 021-A3.3 verification (D-122 WA-3) and the annual review it sets.
VERIFIED_021A33 = date(2026, 12, 1)
REVIEW_021A33 = date(2027, 12, 1)
# Specification 021-A4.1 verification (D-122 WA-4) and the annual review it sets.
VERIFIED_021A41 = date(2026, 12, 1)
REVIEW_021A41 = date(2027, 12, 1)
# 021-A4.2 (D-122 WA-5, D-133 (1)): HighLevel, read on 2026-12-01.
VERIFIED_021A42 = date(2026, 12, 1)
REVIEW_021A42 = date(2027, 12, 1)
# 021-A6.1 (D-122 WA-7): Stripe, read on 2026-12-01.
VERIFIED_021A61 = date(2026, 12, 1)
REVIEW_021A61 = date(2027, 12, 1)
# 021-A6.2 (D-122 WA-8): Whop, read on 2026-12-01 and again on 2026-12-04.
VERIFIED_021A62 = date(2026, 12, 4)
REVIEW_021A62 = date(2027, 12, 4)
# 021-A6.3 (D-122 WA-9, D-136): Kashier, read on 2026-12-05.
VERIFIED_021A63 = date(2026, 12, 5)
REVIEW_021A63 = date(2027, 12, 5)
# 021-B1.2 (D-127 WB-1, WB-2; D-141): WooCommerce, read on 2026-12-06 and again on 2026-12-08.
VERIFIED_021B12 = date(2026, 12, 8)
REVIEW_021B12 = date(2027, 6, 6)
# 021-B2.1 (D-141 (4)): Salla's pages read again on 2026-12-08.
VERIFIED_021B21 = date(2026, 12, 8)
REVIEW_021B21 = date(2027, 6, 6)
# 021-B2.2 (D-145): Zid's pages read on 2026-12-09 and again on 2026-12-12.
VERIFIED_021B22 = date(2026, 12, 12)
REVIEW_021B22 = date(2027, 6, 9)
# Specification 021-A6.4 Paymob reads (D-143) and the annual review it sets.
VERIFIED_021A64 = date(2026, 12, 11)
# 021-A5: the date the ManyChat facts were last sought; the rule stays stale (no review date)
# because the External Request article could not be read (fact sheet section 2).
READ_021A5 = date(2026, 12, 11)
REVIEW_021A64 = date(2027, 12, 11)

RULES: tuple[ProviderRule, ...] = (
    ProviderRule(
        "meta",
        "meta.platform_data",
        "provider.social_data",
        "Until no longer necessary for a legitimate business purpose",
        "User, client, or Meta request, or no longer necessary: as soon as reasonably possible",
        "Signed data deletion callback over HTTPS; annual Data Use Checkup once live or with "
        "Advanced Access",
        "Each client's Platform Data kept separate; no cross-client aggregation",
        ("S-61", "S-62", "S-66"),
        "009, 010",
        REVERIFIED_010,
        RuleStatus.CURRENT,
        REVIEW_010,
    ),
    ProviderRule(
        "instagram",
        "instagram.login_api",
        "provider.social_data",
        "Meta rule; references and metrics, never media content or backups",
        "Deauthorize or deletion request: disconnect, destroy tokens, purge (D-053 D5)",
        "Signed deauthorize and deletion callbacks; long-lived token refreshed after 24 hours "
        "and at least 7 days before its 60-day expiry",
        "Development mode: only people with a role on the app; App Review, Advanced Access, "
        "and Business Verification before customer accounts (010-D)",
        ("S-63", "S-64", "S-65"),
        "010",
        REVERIFIED_010,
        RuleStatus.CURRENT,
        REVIEW_010,
    ),
    ProviderRule(
        "meta",
        "meta.conversions_api",
        "identity.provider_match_key",
        "Events older than 7 days rejected; Meta deletes contact information after matching "
        "and may keep event data up to two years; payloads destroyed when a delivery ends",
        "Consent and tombstone checks at enqueue and at the delivery claim (E4, E5) and "
        "before any replay",
        "None documented for Login for Business; token errors require reconnection",
        "ads_read; fbc only, never hashed; no contact field, IP address or user agent; "
        "website events need client_user_agent, which is not collected; agent authority for "
        "each client; no sensitive or under-13 data; Limited Data Use not used under J1",
        ("S-67", "S-68", "S-70", "V-8", "V-9", "V-10", "V-12", "V-14", "V-16"),
        "014",
        REVERIFIED_014,
        RuleStatus.CURRENT,
        REVIEW_014,
    ),
    ProviderRule(
        "meta",
        "meta.marketing_api",
        "advertising.spend",
        "While the connection is active and at most 730 days after the spend date "
        "(D-064 D13); Platform Data deleted when no longer necessary",
        "Disconnect purge; user, client or Meta request: as soon as reasonably possible",
        "None documented for Login for Business; token errors require reconnection",
        "ads_read; Limited Access covers ad accounts of people with a role on the app until "
        "Full Access, App Review and Business Verification (014-G); each client's data kept "
        "separate",
        ("S-61", "V-1", "V-2", "V-4", "V-5", "V-6", "V-7", "V-16"),
        "014",
        REVERIFIED_014,
        RuleStatus.CURRENT,
        REVIEW_014,
    ),
    ProviderRule(
        "youtube",
        "youtube.authorized_analytics",
        "provider.social_data",
        "While necessary, at most 730 days (Q-012 proposal); authorization confirmed at least "
        "every 30 days; videos checked for deletion every 30 days",
        "In-app revocation: revoke at once, delete within 7 days; revocation in Google settings "
        "or an unrefreshable token: within 30 days; user request or account deletion: 7 days; "
        "termination: immediately",
        "No deletion callback; refresh failures detect revocation; RISC not used",
        "Limited Use; the authorizing user and expressly approved agents only; aggregation "
        "within one content owner; no derived metrics without the additional terms; "
        "non-YouTube data disclosed",
        ("S-71", "S-72", "S-73", "S-74", "S-75"),
        "011",
        REVERIFIED_011,
        RuleStatus.CURRENT,
        REVIEW_011,
    ),
    ProviderRule(
        "youtube",
        "youtube.other_data",
        "provider.social_data",
        "Labels and video attributes refreshed or deleted within 30 days; non-authorized "
        "statistics at most 30 days; none collected at launch",
        "Expiry; termination: immediately, with certification possible",
        "Refresh or purge job",
        "Shown only to the authorizing user and approved agents",
        ("S-72", "S-74"),
        "011",
        REVERIFIED_011,
        RuleStatus.CURRENT,
        REVIEW_011,
    ),
    ProviderRule(
        "linkedin",
        "linkedin.member_data",
        "provider.social_data",
        "Social activity 48 hours; other member profiles a 24-hour cache, not stored",
        "User request or account closure: immediately",
        "Token 60 days, refresh token 365 days; re-consent at expiry",
        "Not for leads, CRM enrichment, audiences, combination, or export",
        ("S-80", "S-81", "S-82", "S-84"),
        "012",
        RESEARCHED,
        STALE,
    ),
    ProviderRule(
        "linkedin",
        "linkedin.organization_data",
        "provider.social_data",
        "Social activity 6 weeks (6 months if authenticated); profile 8 weeks if "
        "authenticated; reporting 1 year",
        "Client offboarding or request: 10 days; termination: immediately for member data",
        "Incident notice within 24 hours",
        "Shortest applicable duration wins",
        ("S-80", "S-81", "S-83"),
        "012",
        RESEARCHED,
        STALE,
    ),
    ProviderRule(
        "linkedin",
        "linkedin.conversions_api",
        "identity.provider_match_key",
        "Conversions within 90 days",
        "Tombstone check before send",
        "None",
        "SHA256_EMAIL; plaintext IP subject to consent; legal basis per event; "
        "normalization unverified",
        ("S-83", "S-85"),
        "014",
        RESEARCHED,
        STALE,
    ),
    ProviderRule(
        "x",
        "x.stored_content",
        "provider.social_data",
        "Kept in sync with X",
        "Deletion, protection, suspension, or request: 24 hours; termination: delete, "
        "evidence within 10 business days",
        "Batch compliance jobs (delete, rehydrate, scrub_geo)",
        "Off-X matching needs express opt-in; no model training or off-X ad targeting; "
        "export IDs only",
        ("S-86", "S-87", "S-88"),
        "013",
        RESEARCHED,
        STALE,
    ),
    ProviderRule(
        "google_ads",
        "google_ads.enhanced_conversions",
        "identity.provider_match_key",
        "Not researched",
        "Tombstone check before upload",
        "None",
        "SHA-256 email, E.164 phone, names, street; location fields plain; ad_user_data "
        "consent per upload; no IP matching for EEA, UK, or Swiss users",
        ("S-76", "S-77", "S-78"),
        "014",
        RESEARCHED,
        STALE,
    ),
    ProviderRule(
        "payments",
        "payments.processor_records",
        "revenue.evidence",
        "Provider transaction, order and integration IDs, amounts, currencies, states and times "
        "only, for the life of the client workspace (D-067 D14); no card, billing, shipping or "
        "customer field and no raw payload",
        "Subject deletion detaches identifiers (decision 11); workspace deletion (017)",
        "Webhook signature or HMAC verification before anything is stored",
        "Never a PAN or masked PAN, brand, last four digits, expiry, CVC, token or raw card "
        "posting; no sensitive authentication data after authorization (PCI DSS 3.3.1)",
        ("S-89", "S-90", "S-91", "V-1", "V-2", "V-12", "V-13"),
        "015",
        REVERIFIED_015,
        RuleStatus.CURRENT,
        REVIEW_015,
    ),
    ProviderRule(
        "paymob",
        "paymob.accept",
        "revenue.evidence",
        "Minimized transaction evidence for the life of the client workspace; callback "
        "diagnostics 30 days; replaced HMAC secrets 24 hours (D-067 D14)",
        "Workspace deletion (017); the source is disabled to stop intake",
        "HMAC-SHA512 processed callbacks over HTTPS (020) to a per-source URL; the response "
        "redirect is never evidence; the merchant's HMAC secret is sealed and never returned",
        "Region egypt; the merchant's own HMAC secret per client; a callback makes no outbound "
        "call (lookups follow paymob.reads, 021-A6.4); whether a merchant may direct callbacks "
        "carrying the last four digits to this platform under Paymob's terms is reviewed "
        "before live intake (Q-012)",
        ("V-1", "V-2", "V-3", "V-4", "V-7", "V-8", "V-9", "V-11", "V-12", "V-13"),
        "015",
        REVERIFIED_015,
        RuleStatus.CURRENT,
        REVIEW_015,
    ),
    ProviderRule(
        "paymob",
        "paymob.reads",
        "revenue.evidence",
        "Evidence of the transactions a lookup finds, as for callbacks (D-067 D14); the sealed API "
        "key while the source exists, retired at once when replaced; the auth token is never "
        "stored; nothing of billing, card or source data is kept (021-A6.4)",
        "Workspace deletion (017); the source is disabled to stop lookups; replaced keys retire",
        "A new token from POST /api/auth/tokens for each lookup, then GET "
        "/api/acceptance/transactions/{id} or POST /api/ecommerce/orders/transaction_inquiry "
        "(the order's last transaction) on https://accept.paymob.com, over HTTPS",
        "The merchant's own API key per source; lookups of one transaction or order on an Owner "
        "or Admin's request, at most 10 per source every 10 minutes; no list, refund, void or "
        "capture; a test transaction or an undeclared integration posts nothing (D-070); only "
        "the owner's test mode is used for live checks",
        ("fact-sheet-021-a6-4-paymob-reads sections 1 to 3",),
        "021-A6.4",
        VERIFIED_021A64,
        RuleStatus.CURRENT,
        REVIEW_021A64,
    ),
    ProviderRule(
        "cal_com",
        "calcom.webhooks",
        "booking.record",
        "Booking IDs, event type, schedule and status only, 13 months after the last update "
        "(D-068 E9); no attendee, answer, note or meeting link; a lead link only through the "
        "hidden ts_ref one-time form reference (021-A3.0, D-129), never a token in a field",
        "Workspace deletion (017); the source is disabled to stop intake; subject erasure clears "
        "the link",
        "HMAC-SHA256 webhooks (x-cal-signature-256) under the client's write-only secret, over "
        "HTTPS (020)",
        "The client's own Cal.com account and webhook; no Cal.com API key and no outbound call; "
        "a booking is never revenue",
        ("W-1", "W-2", "W-3", "W-4", "fact-sheet-021-a3-0-form-references section 1"),
        "015, 021-A3.0",
        REVERIFIED_015,
        RuleStatus.CURRENT,
        REVIEW_015,
    ),
    ProviderRule(
        "tally",
        "tally.webhooks",
        "event.content",
        "One trusted lead_signal event per submission whose hidden ts_ref redeems a one-time "
        "form reference of a subject with attribution consent (021-A3.0, D-129), kept as other "
        "events (004); delivery rows 30 days (D-068 E9); no answer, file, PDF link, token or "
        "respondent detail",
        "Workspace deletion (017); the source is disabled to stop intake; subject erasure "
        "deletes the event",
        "HMAC-SHA256 base64 webhooks (Tally-Signature) under the form owner's signing secret, "
        "over the raw body or Tally's re-serialized JSON (WA-1), over HTTPS (020); one form per "
        "source",
        "The client's own Tally account and form webhook; no Tally API key and no outbound "
        "call; a submission is a lead, never revenue",
        (
            "fact-sheet-021-a3-1-tally sections 1 and 2",
            "fact-sheet-021-a3-0-form-references section 1",
        ),
        "021-A3.1, 021-A3.0, 020",
        VERIFIED_021A31,
        RuleStatus.CURRENT,
        REVIEW_021A31,
    ),
    ProviderRule(
        "typeform",
        "typeform.oauth_api",
        "credential.token",
        "Sealed access and rotating refresh tokens of the person's own Typeform account while the "
        "forms connection is active; the account ID and alias only; the form IDs and titles "
        "listed for a choice are not stored (021-A3.2)",
        "Disconnect, reconnect, agency closure or the operator purge destroy the tokens and "
        "disable the connection's Typeform sources",
        "Authorization code grant with the client secret (no PKCE stated); one-week access "
        "tokens and rotating refresh tokens (offline scope); no revocation endpoint is stated",
        "forms:read to list the person's forms; webhooks:write only to register and remove the "
        "webhook of a form the person chose, with Connect's callback and secret; no answer is "
        "read through the API; the EU Responses Data Center is not supported; a live check "
        "needs a paid Typeform plan (webhooks and hidden fields)",
        ("fact-sheet-021-a3-2-typeform section 1",),
        "021-A3.2, 020",
        VERIFIED_021A32,
        RuleStatus.CURRENT,
        REVIEW_021A32,
    ),
    ProviderRule(
        "typeform",
        "typeform.webhooks",
        "event.content",
        "One trusted lead_signal event per response whose hidden ts_ref redeems a one-time form "
        "reference of a subject with attribution consent (021-A3.0), kept as other events "
        "(004); delivery rows 30 days (D-068 E9); no answer, file, variable or respondent detail",
        "Workspace deletion (017); a disabled source answers 410 so Typeform turns the webhook "
        "off; subject erasure deletes the event",
        "Typeform-Signature (sha256= and the base64 HMAC-SHA256 of the raw body) under the "
        "secret Connect registered, over HTTPS (020); one form per source",
        "The person's own Typeform form and the webhook Connect registered on it; a response "
        "is a lead, never revenue",
        ("fact-sheet-021-a3-2-typeform sections 1 and 2", "fact-sheet-021-a3-0-form-references"),
        "021-A3.2, 020",
        VERIFIED_021A32,
        RuleStatus.CURRENT,
        REVIEW_021A32,
    ),
    ProviderRule(
        "clickfunnels",
        "clickfunnels.webhooks",
        "event.content",
        "One trusted lead_signal event per opt-in form submission whose hidden ts_ref redeems a "
        "one-time form reference of a subject with attribution consent (021-A3.0), kept as other "
        "events (004); delivery rows 30 days (D-068 E9); no contact, input value, visit or order",
        "Workspace deletion (017); the source is disabled to stop intake; subject erasure "
        "deletes the event",
        "Hex HMAC-SHA256 of the timestamp and the raw body (X-Webhook-ClickFunnels-Signature and "
        "-Timestamp, 600-second window) under the endpoint's webhook secret, over HTTPS (020); "
        "one workspace and optionally one funnel per source",
        "The client's own ClickFunnels endpoint; no API token and no outbound call; opt-ins "
        "only (orders wait for GP-04); a submission is a lead, never revenue; a live check needs "
        "a paid ClickFunnels account",
        ("fact-sheet-021-a3-3-clickfunnels sections 1 and 2",),
        "021-A3.3, 020",
        VERIFIED_021A33,
        RuleStatus.CURRENT,
        REVIEW_021A33,
    ),
    ProviderRule(
        "manychat",
        "manychat.external_request",
        "manychat.referral",
        "One referral per event_key: a keyed digest of it, the receipt time and only the flow, "
        "campaign, content and ad ID the flow sends, 395 days (WA-12); delivery rows 30 days "
        "(D-068 E9); a lead only through a one-time form reference (021-A3.0); no subscriber, "
        "contact field, message or token",
        "Workspace deletion (017); the source is disabled to stop intake; subject erasure "
        "deletes the lead event",
        "The flow's External Request (POST, JSON) with the source's key in X-Connect-Key, "
        "compared in constant time, over HTTPS (020); unsigned, so the source is a custom "
        "sender and never proof that Meta originated the event",
        "The client's own ManyChat flows; no API token and no outbound call; a referral is "
        "never revenue and never a person (D-068); External Request needs a paid ManyChat plan "
        "(spending, asked separately)",
        ("fact-sheet-021-a5-manychat sections 1 to 3",),
        "021-A5, 020",
        READ_021A5,
        STALE,
    ),
    ProviderRule(
        "calendly",
        "calendly.oauth_api",
        "credential.token",
        "Sealed access and rotating refresh tokens of the person's own Calendly user while the "
        "bookings connection is active; the user ID and name only, never an email (021-A4.1)",
        "Disconnect, reconnect, agency closure or the operator purge revoke and destroy the "
        "tokens and disable the connection's Calendly sources",
        "Authorization code with PKCE S256 (required) and the client secret by HTTP Basic; "
        "two-hour access tokens; refresh tokens revoked by their use; POST /oauth/revoke",
        "users:read for the user and organization; webhooks:write only to create and delete the "
        "user's own subscription of invitee.created and invitee.canceled with Connect's URL and "
        "key; scheduled_events:read for those events; no read of events or invitees otherwise",
        ("fact-sheet-021-a4-1-calendly section 1",),
        "021-A4.1, 020",
        VERIFIED_021A41,
        RuleStatus.CURRENT,
        REVIEW_021A41,
    ),
    ProviderRule(
        "calendly",
        "calendly.webhooks",
        "booking.record",
        "Booking IDs (the invitee UUID), event type, schedule and status only, 13 months after "
        "the last update (D-068 E9); a lead link only through the embed's continuity handoff "
        "(021-A2.2); no invitee name, email, answers, location or tracking values",
        "Workspace deletion (017); the source is disabled to stop intake; subject erasure clears "
        "the link",
        "Calendly-Webhook-Signature (t and the hex HMAC-SHA256 of t and the body) under the "
        "subscription's key or the app's key, 180-second window, over HTTPS (020); the "
        "subscription's creator must be the connected user",
        "The client's own Calendly user and the subscription Connect created; a booking is never "
        "revenue",
        ("fact-sheet-021-a4-1-calendly sections 1 and 2",),
        "021-A4.1, 020",
        VERIFIED_021A41,
        RuleStatus.CURRENT,
        REVIEW_021A41,
    ),
    ProviderRule(
        "gohighlevel",
        "gohighlevel.oauth_api",
        "credential.token",
        "Sealed access and rotating refresh tokens of one HighLevel sub-account (a location) "
        "while the CRM connection is active; the location ID and name only (021-A4.2)",
        "Disconnect, reconnect, agency closure or the operator purge destroy the tokens (no "
        "revocation endpoint is documented) and disable the connection's HighLevel source; an "
        "UNINSTALL of the location turns the source off and asks for a reconnect",
        "Authorization code without PKCE (not supported for Marketplace installs) from a "
        "Private Marketplace app; Location tokens only, a Company token is refused; tokens of "
        "about 24 hours; refresh tokens valid a year or until used",
        "locations.readonly for the location's name; opportunities.readonly and "
        "calendars/events.readonly only to read the opportunity or appointment that a signed "
        "webhook names; no contact, conversation or other read",
        ("fact-sheet-021-a4-2-gohighlevel section 1",),
        "021-A4.2, 020",
        VERIFIED_021A42,
        RuleStatus.CURRENT,
        REVIEW_021A42,
    ),
    ProviderRule(
        "gohighlevel",
        "gohighlevel.webhooks",
        "crm.deal",
        "Opportunity IDs with their pipeline, stage or won, lost or abandoned status (CRM "
        "deals) and appointment IDs with their status and schedule (bookings), 13 months "
        "after the last update (D-068 E9); delivery rows 30 days; no contact, name, note, "
        "address, assigned user or monetary value",
        "Workspace deletion (017); the source is disabled to stop intake",
        "X-GHL-Signature, HighLevel's Ed25519 signature under its published key, over the raw "
        "body or its re-serialization, over HTTPS (020); one app-level URL, routed by the "
        "event's locationId to the location's one active source; each event is read through "
        "from the API with the location's token",
        "The client's own HighLevel sub-account and the owner's Private Marketplace app; a "
        "deal is never revenue and links to a sale only through a won-stage rule and a "
        "matching verified payment; workflow webhooks are not accepted",
        ("fact-sheet-021-a4-2-gohighlevel sections 1 and 2",),
        "021-A4.2, 020",
        VERIFIED_021A42,
        RuleStatus.CURRENT,
        REVIEW_021A42,
    ),
    ProviderRule(
        "stripe",
        "stripe.payments",
        "commerce.transaction_fact",
        "Sales of captured charges, refunds of their own charge and chargebacks of lost "
        "disputes as revenue evidence (007); diagnostic rows 30 days; the sealed endpoint "
        "signing secret and read-only restricted key while the source exists; no raw body, "
        "customer, payment method, billing detail, metadata or description (021-A6.1)",
        "Workspace deletion (017); the source is disabled to stop intake; replaced secrets retire",
        "Stripe-Signature: t within 300 seconds and v1, the hex HMAC-SHA256 of t and the raw "
        "body under the endpoint's whsec_ secret, over HTTPS (020); a restricted key with Read "
        "on charges, refunds and disputes for bounded reads of at most 30 days",
        "The client's own Stripe account and endpoint pinned to 2026-11-18.endive; test-mode "
        "objects post nothing; disputes are held until they close (GP-04); only the owner's "
        "sandbox is used for live checks",
        ("fact-sheet-021-a6-1-stripe sections 1 and 2",),
        "021-A6.1, 020",
        VERIFIED_021A61,
        RuleStatus.CURRENT,
        REVIEW_021A61,
    ),
    ProviderRule(
        "whop",
        "whop.payments",
        "commerce.transaction_fact",
        "Sales of paid payments, refunds of their own payment and chargebacks of lost disputes "
        "as revenue evidence (007); diagnostic rows 30 days; the sealed webhook secret and "
        "Account API key while the source exists; no raw body, buyer, email, membership, "
        "product, plan, shipping address, payment method, fee or metadata (021-A6.2)",
        "Workspace deletion (017); the source is disabled to stop intake; replaced secrets retire",
        "Standard Webhooks: webhook-timestamp within 300 seconds and a v1 entry, the base64 "
        "HMAC-SHA256 of webhook-id, timestamp and raw body under the ws_ secret as given, over "
        "HTTPS (020); an Account API key with payment:basic:read for bounded reads of at most "
        "30 days",
        "The client's own Whop business, bound by its biz_ ID; every event of a sandbox source "
        "posts nothing; disputes are held until they close (GP-04); only the owner's sandbox is "
        "used for live checks",
        ("fact-sheet-021-a6-2-whop sections 1 and 2",),
        "021-A6.2, 020",
        VERIFIED_021A62,
        RuleStatus.CURRENT,
        REVIEW_021A62,
    ),
    ProviderRule(
        "kashier",
        "kashier.payments",
        "commerce.transaction_fact",
        "Nothing posts until the owner confirms the unit of the webhook amount (D-136 (4)); "
        "diagnostic rows 30 days; the sealed Payment API Key while the source exists; no raw "
        "body, card, customer, merchant detail or metadata (021-A6.3)",
        "Workspace deletion (017); the source is disabled to stop intake; replaced keys retire",
        "x-kashier-signature: the hex HMAC-SHA256, under the mode's Payment API Key, of the "
        "sorted signatureKeys fields of data as key=value pairs with RFC 3986 encoded values, "
        "joined by &, over HTTPS (020); no read of Kashier",
        "The client's own Kashier merchant and mode, both declared because the events carry "
        "neither; every event of a test-mode source posts nothing; the unsigned event field is "
        "never read; only the owner's test mode is used for live checks",
        ("fact-sheet-021-a6-3-kashier sections 1 and 4",),
        "021-A6.3, 020",
        VERIFIED_021A63,
        RuleStatus.CURRENT,
        REVIEW_021A63,
    ),
    ProviderRule(
        "whatsapp",
        "whatsapp.cloud_api",
        "whatsapp.referral",
        "Referral source type, ad ID and click-ID presence per inbound message, 395 days "
        "after receipt (D-068 E9); no phone number, name, sender ID, text, ad copy, media URL "
        "or click ID",
        "Workspace deletion (017); the number is disabled to stop intake",
        "Webhooks signed with the Meta app secret (X-Hub-Signature-256) over HTTPS (020); Meta "
        "retries for up to 7 days, so messages are deduplicated",
        "Messages of registered numbers only; no conversation is correlated with a person "
        "without a valid grant (006); no outbound call; Platform Terms of the Meta app apply",
        ("S-61", "W-6", "W-7"),
        "015",
        REVERIFIED_015,
        RuleStatus.CURRENT,
        REVIEW_015,
    ),
    ProviderRule(
        "paddle",
        "paddle.billing",
        "billing.subscription",
        "Paddle IDs, statuses, amounts in cents, currencies and times only; subscriptions, "
        "payments and adjustments kept as financial records, also after the purge; events "
        "13 months (provisional, Q-012); no name, email, address, card or payment-method "
        "detail (D-103 D7, D10, D11)",
        "The purge of a closed agency deletes its standing, checkouts, events and actions "
        "(D10); events after 13 months and expired checkouts after 30 days",
        "Paddle-Signature HMAC-SHA256 webhooks over HTTPS (020) within 300 seconds, stored once "
        "by event_id; subscriptions not reconciled for 24 hours are read again",
        "The platform's own subscriptions with Paddle as merchant of record; API key and "
        "webhook secret in ignored .env; never agency-client revenue (015); no live call before "
        "the owner's sandbox check",
        ("V-4", "V-5", "V-6", "V-7", "V-8", "V-9", "V-10", "V-11", "V-12", "V-13"),
        "017-C, 020",
        VERIFIED_017,
        RuleStatus.CURRENT,
        REVIEW_017,
    ),
    ProviderRule(
        "instagram",
        "instagram.business_discovery",
        "public_profile.observation",
        "Public counts of tracked Business or Creator accounts and of their 25 most recent "
        "posts, 395 days after their day (D-122 IP-4); no caption, biography, website or "
        "media file",
        "Removing the profile, the account owner's request or the agency purge: delete at "
        "once (Platform Terms 3.d)",
        "Facebook Login for Business user token (instagram_basic, pages_show_list, "
        "pages_read_engagement, instagram_manage_insights), 60 days, no refresh; Platform "
        "Rate Limiting with X-App-Usage; age-gated accounts are not returned",
        "Public data labelled public, never joined to people, consent or revenue; "
        "development mode with the owner's role; Advanced Access and Business "
        "Verification before customer agencies (owner access track)",
        ("fact-sheet-021-igp sections 1, 2, 4 and 6",),
        "021-IG-P, 020",
        VERIFIED_021P,
        RuleStatus.CURRENT,
        REVIEW_021P,
    ),
    ProviderRule(
        "shopify",
        "shopify.admin_api",
        "commerce.transaction_fact",
        "Transaction-level facts of store orders (IDs, kind, status, gateway, manual and test "
        "flags, presentment amount and currency, times, parent) while the store is connected, "
        "at most 395 days after the last read (provisional, Q-012); posted revenue evidence "
        "while the store is connected (D-118 SH-4, SH-7); protected customer data Level 1 "
        "only: no name, address, email, phone, line item or payment detail",
        "Disconnect, uninstall (app/uninstalled), agency closure or shop/redact erase the "
        "store's facts and evidence and rebuild the client's ledger (SH-7)",
        "Authorization code grant with expiring offline tokens (1 hour, 90-day rotating "
        "refresh) over the GraphQL Admin API 2026-10; a disconnect uninstalls the app "
        "(appUninstall)",
        "One Connect app with public distribution; read_orders, and read_all_orders only "
        "after Shopify approved it (D-118 A2); an IP allowlist, the app review, the protected "
        "customer data review and HTTPS hosting (020) precede live use; no live call in B1.1",
        ("fact-sheet-021-b1-1-shopify sections 1-2, 5-6",),
        "021-B1.1, 020",
        VERIFIED_021B,
        RuleStatus.CURRENT,
        REVIEW_021B,
    ),
    ProviderRule(
        "shopify",
        "shopify.privacy_webhooks",
        "commerce.privacy_request",
        "Compliance receipts 395 days (provisional, Q-012); a data request's order IDs until "
        "the operator completes it; webhook digests 7 days; no payload, customer ID, email or "
        "phone",
        "customers/redact removes the person links of the listed orders; shop/redact erases "
        "a store that is still connected; requests complete within 30 days",
        "HMAC-SHA256 of the raw body under the app's client secret (X-Shopify-Hmac-Sha256, "
        "base64), deduplicated by X-Shopify-Webhook-Id; notifications only trigger reads",
        "Mandatory for App Store apps; app-specific subscriptions in the app configuration "
        "with identifier-only payloads (include_fields); invalid signatures answer 401",
        ("fact-sheet-021-b1-1-shopify sections 3-4",),
        "021-B1.1, 020",
        VERIFIED_021B,
        RuleStatus.CURRENT,
        REVIEW_021B,
    ),
    ProviderRule(
        "woocommerce",
        "woocommerce.rest_api",
        "commerce.transaction_fact",
        "Order and refund facts (IDs, status, gateway key, amount and currency, payment, "
        "creation and modification times, parent) while the store is connected, at most 395 "
        "days after the last read (WB-10, provisional, Q-012); posted revenue evidence while "
        "the store is connected; no customer, address, email, phone, line item, transaction "
        "ID or metadata",
        "Disconnect or agency closure erase the store's facts and evidence and rebuild the "
        "client's ledger; a fact the store deletes after Connect read it is marked, and its "
        "evidence stays",
        "A read key the store posts to Connect (/wc-auth/v1/authorize, scope read), sealed "
        "and used as HTTP Basic credentials over HTTPS; no refresh; Connect cannot delete it, "
        "so the store's owner revokes it in WooCommerce",
        "HTTPS on port 443 to public addresses only, no redirects, 30-second and 4 MiB bounds "
        "per request (WB-2); hourly reads; cash on delivery posts only once completed with "
        "a payment time (D-141 (3)); no live call in B1.2",
        ("fact-sheet-021-b1-2-woocommerce sections 1-2, 4-7",),
        "021-B1.2, 020",
        VERIFIED_021B12,
        RuleStatus.CURRENT,
        REVIEW_021B12,
    ),
    ProviderRule(
        "woocommerce",
        "woocommerce.webhooks",
        "connector.sealed_token",
        "The connection's webhook secret while the webhook is on; no delivery payload is kept",
        "Turning the webhook off, a reconnect or a disconnect destroys the secret",
        "Base64 HMAC-SHA256 of the raw body under the connection's own secret "
        "(X-WC-Webhook-Signature); a verified order topic only brings the next read forward",
        "Optional: the hourly reads are the baseline and the connect completes without it "
        "(D-127 WB-1); invalid signatures answer 401",
        ("fact-sheet-021-b1-2-woocommerce sections 3-4, 7",),
        "021-B1.2, 020",
        VERIFIED_021B12,
        RuleStatus.CURRENT,
        REVIEW_021B12,
    ),
    ProviderRule(
        "salla",
        "salla.merchant_api",
        "commerce.transaction_fact",
        "Order facts (ID, status slug, payment method, currency, creation and read times) "
        "while the store is connected, at most 395 days after the last read (WB-10, "
        "provisional, Q-012); the store's ID, name and type; no amount while posting is "
        "gated (SA-2), no customer, item, note, transaction reference or owner contact",
        "Disconnect or agency closure erase the store's facts; a fact a backfill no longer "
        "lists between two listed orders is marked deleted",
        "Custom Mode authorization code with Connect's one-time state (SA-1, the owner's "
        "demo store only); single-use refresh tokens refreshed under the connection's "
        "claim; access treated as valid for 7 days; no revocation call",
        "Scopes orders.read and offline_access only; pages of 30 read in sequence within "
        "15 minutes, at most 50 a run, one second apart, Retry-After and "
        "X-RateLimit-Remaining honoured, 30-second and 4 MiB bounds, no redirects; every "
        "order unconfirmed and nothing posts until the owner approves a mapping "
        "(D-141 (4)); no live call in B2.1",
        ("fact-sheet-021-b2-1-salla sections 1-2, 4-7",),
        "021-B2.1, 020",
        VERIFIED_021B21,
        RuleStatus.CURRENT,
        REVIEW_021B21,
    ),
    ProviderRule(
        "salla",
        "salla.webhooks",
        "connector.webhook_receipt",
        "The digest of each delivery's raw body for deduplication, 7 days after receipt "
        "(D-049); no payload, customer or order detail is kept",
        "Deleted 7 days after receipt by the connector lifecycle",
        "Hex HMAC-SHA256 of the raw body under the app's webhook secret "
        "(X-Salla-Signature, Signature strategy only); a delivery names its store "
        "(merchant) and only brings that store's next read forward",
        "One app-level address, reachable only with a public HTTPS address (020); the "
        "Token strategy and invalid signatures answer 401",
        ("fact-sheet-021-b2-1-salla sections 3-4, 7",),
        "021-B2.1, 020",
        VERIFIED_021B21,
        RuleStatus.CURRENT,
        REVIEW_021B21,
    ),
    ProviderRule(
        "zid",
        "zid.merchant_api",
        "commerce.transaction_fact",
        "Order facts (ID, payment status, payment method code, currency, creation, update and "
        "read times) while the store is connected, at most 395 days after the last read "
        "(WB-10, provisional, Q-012); the store's ID and title; no amount while posting is "
        "gated (D-145), no customer, item, note, transaction reference, visit source or store "
        "contact",
        "Disconnect or agency closure erase the store's facts; Zid documents no order deletion",
        "Authorization code with Connect's one-time state (the owner's development store "
        "only); both tokens sealed together and rotated with the refresh token under the "
        "connection's claim, at 300 days or 30 days before the authorization ends; no "
        "revocation call",
        "Scopes orders.read and third_store_details_read only, proved by one read each; time "
        "windows of 100 orders, 50 reads a run, 1.2 seconds apart, Retry-After honoured, "
        "30-second and 4 MiB bounds, no redirects; every order unconfirmed and nothing posts "
        "until the owner approves a mapping (D-145); no webhook and no live call in B2.2",
        ("fact-sheet-021-b2-2-zid sections 1-2, 4-7",),
        "021-B2.2, 020",
        VERIFIED_021B22,
        RuleStatus.CURRENT,
        REVIEW_021B22,
    ),
    ProviderRule(
        "google",
        "google.sign_in",
        "identity.external_subject",
        "Issuer and subject only, while linked; no Google token or profile copy",
        "Account closure (D-024): the lifecycle runner deletes the identity",
        "None",
        "Identity scopes only; the subject, not the email, identifies the account",
        ("S-114",),
        "020",
        date(2026, 11, 4),
        RuleStatus.CURRENT,
    ),
    ProviderRule(
        "google",
        "google.gmail_sender",
        "message.transactional",
        "Sent copies remain in the sender mailbox, outside application control",
        "The owner revokes the authorization in their Google account",
        "Refresh token in ignored .env; 7-day expiry in Testing publishing status",
        "gmail.send only; no inbox read or modify",
        ("auth design",),
        "020",
        date(2026, 11, 4),
        RuleStatus.CURRENT,
    ),
)


def rule(rule_id: str) -> ProviderRule:
    for item in RULES:
        if item.rule_id == rule_id:
            return item
    raise KeyError(rule_id)


# Gate for a provider-governed feature: only a current rule within its review date allows it.
def feature_allowed(item: ProviderRule, today: date) -> Decision:
    if item.status is RuleStatus.UNSUPPORTED:
        return Decision(False, "rule_unsupported")
    if item.status is RuleStatus.STALE:
        return Decision(False, "rule_stale")
    if item.review_due_at is not None and today > item.review_due_at:
        return Decision(False, "rule_review_overdue")
    return Decision(True, "rule_current")
