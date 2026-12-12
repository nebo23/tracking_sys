"""Paymob payment sources and callback intake (specification 015-B, D-067 D3, D4, D10 and D12).

Owner and Admin administration creates, lists, renames, disables and re-activates a client's
Paymob sources and replaces their merchant HMAC secret, each with an audit event in the caller's
transaction. The secret is sealed under the D-025 keyring at once and is never returned or
logged; a replaced version stays valid for SECRET_OVERLAP. The Paymob source type is off unless
TRACKING_PAYMENTS_PAYMOB_ENABLED is set and both provider rules are current (gate).

receive_callback records one verified callback: it maps the minimized transaction (app.payments
.paymob), appends the evidence under the client's revenue lock, and leaves one diagnostic row.

021-A6.1 (D-122 GP-04, WA-7): a Stripe source holds the endpoint's signing secret and a read-only
restricted key, sealed apart by purpose; receive_stripe records one verified Stripe event the same
way (app.payments.stripe), and reconcile reads back the charges, refunds and disputes of a bounded
window with the restricted key and maps them exactly as their events.

021-A6.2 (D-122 GP-04, WA-8): a Whop source is bound to one business (biz_) and one environment
(live or sandbox) and holds the webhook's ws_ secret and an Account API key, sealed apart by
purpose; receive_whop records one verified Whop event (app.payments.whop), and the read-back of a
Whop source lists its payments of a bounded window with the key and maps each as
payment.succeeded. Every event of a sandbox source is test_mode and posts nothing.

021-A6.3 (D-122 GP-04, WA-9, D-136): a Kashier source is bound to a declared merchant ID
and a declared mode (test or live) and holds the mode's Payment API Key, sealed;
receive_kashier records one verified Kashier event (app.payments.kashier) with one diagnostic
row. No Kashier amount posts until the owner confirms its unit, and nothing reads Kashier.
Each source names the merchant's live integration IDs (D-070), and only a callback whose signed
integration_id is among them can post. A refund or void whose parent sale is already stored
posts only when both carry the same signed order ID; otherwise it is unmapped (invalid_parent)
and stores nothing. Nothing here calls Paymob.

W1 of the Wave A completion (D-138 4.4): delivery_counts reads the counts of one source's
diagnostic rows over their 30-day retention for Owners and Admins, by outcome and reason.

021-A6.4 (D-138 (3), D-143): a Paymob source may also hold the merchant's API key, sealed apart
from its HMAC secret with the purpose read; PaymobLookup reads one transaction by its ID, or an
order's last transaction, with that key (app.payments.paymob_reads) and records it exactly as a
verified callback of the same transaction: one mapping, one evidence key, the D-070 rules.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.ledger import Evidence, OperationKind
from app.models import (
    Agency,
    ClientWorkspace,
    PaymentCallbackDiagnostic,
    PaymentSource,
    PaymentSourceSecret,
    RevenueEvidence,
)
from app.models.payments import MAX_LIVE_INTEGRATIONS, OUTCOMES
from app.payments import kashier, paymob_reads, stripe, whop
from app.payments.paymob import (
    REGIONS,
    Mapped,
    Posting,
    Verified,
    map_transaction,
    minimize,
    same_order,
)
from app.privacy.providers import feature_allowed, rule
from app.privacy.token_secrets import LocalKeyring, SealedSecret, SecretContext, open_secret, seal
from app.security import new_token
from app.services.collection import require_token_keys
from app.services.revenue import append_evidence, lock_revenue
from app.services.tenancy import AccessDenied, TenancyService

SECRET_OVERLAP = timedelta(hours=24)
# Provider rules that must be current before Paymob sources are created or callbacks accepted.
RULES = ("payments.processor_records", "paymob.accept")
STRIPE_RULES = ("payments.processor_records", "stripe.payments")
WHOP_RULES = ("payments.processor_records", "whop.payments")
KASHIER_RULES = ("payments.processor_records", "kashier.payments")
# 021-A6.4: a Paymob lookup also needs the paymob.reads rule and its own setting.
PAYMOB_READ_RULES = RULES + ("paymob.reads",)
HMAC_SECRET = re.compile(r"[!-~]{16,256}")
PUBLIC_KEY = re.compile(r"ppk_[A-Za-z0-9_-]{43}")
CALLBACK_PATH = "/payments/paymob/callback/{public_key}"
STRIPE_CALLBACK_PATH = "/payments/stripe/callback/{public_key}"
WHOP_CALLBACK_PATH = "/payments/whop/callback/{public_key}"
KASHIER_CALLBACK_PATH = "/payments/kashier/callback/{public_key}"
# 021-A6.1: the reconciliation window and how often one source may be read back.
RECONCILE_DAYS = 30
RECONCILE_EVERY_SECONDS = 600
# W1 (D-138 4.4): the delivery counts cover the diagnostics' retention (015 D14).
DIAGNOSTIC_DAYS = 30
# 021-A6.4: how many Paymob lookups one source may make in LOOKUP_PERIOD seconds.
LOOKUP_LIMIT = 10
LOOKUP_PERIOD = 600


@dataclass(frozen=True)
class DeliveryCounts:
    # Every outcome of OUTCOMES with its count, 0 included.
    counts: dict[str, int]
    # (outcome, reason, count) for every pair with a closed reason, sorted by outcome, then reason.
    reasons: tuple[tuple[str, str, int], ...]


class PaymentError(Exception):
    """A payment failure with a fixed public code; it never carries a secret or payload."""

    def __init__(self, code: str, status: int) -> None:
        self.code, self.status = code, status
        super().__init__(code)


# Whether the Paymob source type may be used today: the setting is on and every rule it
# depends on is current and within its review date (D12).
def paymob_allowed(settings: Settings, today: date) -> bool:
    return settings.payments_paymob_enabled and all(
        feature_allowed(rule(name), today).allowed for name in RULES
    )


def require_paymob(settings: Settings, today: date) -> None:
    if not paymob_allowed(settings, today):
        raise PaymentError("payments_unavailable", 503)


# 021-A6.1: whether Stripe sources may be used today, as for Paymob.
def stripe_allowed(settings: Settings, today: date) -> bool:
    return settings.payments_stripe_enabled and all(
        feature_allowed(rule(name), today).allowed for name in STRIPE_RULES
    )


def require_stripe(settings: Settings, today: date) -> None:
    if not stripe_allowed(settings, today):
        raise PaymentError("payments_unavailable", 503)


# 021-A6.2: whether Whop sources may be used today, as for Stripe.
def whop_allowed(settings: Settings, today: date) -> bool:
    return settings.payments_whop_enabled and all(
        feature_allowed(rule(name), today).allowed for name in WHOP_RULES
    )


def require_whop(settings: Settings, today: date) -> None:
    if not whop_allowed(settings, today):
        raise PaymentError("payments_unavailable", 503)


# 021-A6.3: whether Kashier sources may be used today, as for Whop.
def kashier_allowed(settings: Settings, today: date) -> bool:
    return settings.payments_kashier_enabled and all(
        feature_allowed(rule(name), today).allowed for name in KASHIER_RULES
    )


def require_kashier(settings: Settings, today: date) -> None:
    if not kashier_allowed(settings, today):
        raise PaymentError("payments_unavailable", 503)


# 021-A6.4 (D-143): whether Paymob lookups may be made today: Paymob sources are allowed, the
# lookup setting is on and the paymob.reads rule is current.
def paymob_reads_allowed(settings: Settings, today: date) -> bool:
    return (
        settings.payments_paymob_enabled
        and settings.payments_paymob_reads_enabled
        and all(feature_allowed(rule(name), today).allowed for name in PAYMOB_READ_RULES)
    )


def require_paymob_reads(settings: Settings, today: date) -> None:
    if not paymob_reads_allowed(settings, today):
        raise PaymentError("payments_unavailable", 503)


def require_provider(settings: Settings, provider: str, today: date) -> None:
    gates = {"stripe": require_stripe, "whop": require_whop, "kashier": require_kashier}
    gates.get(provider, require_paymob)(settings, today)


def callback_path(source: PaymentSource) -> str:
    templates = {
        "stripe": STRIPE_CALLBACK_PATH,
        "whop": WHOP_CALLBACK_PATH,
        "kashier": KASHIER_CALLBACK_PATH,
    }
    return templates.get(source.provider, CALLBACK_PATH).format(public_key=source.public_key)


# The sealed context of one secret version: Paymob's HMAC secret or the merchant's API key
# (021-A6.4), a Stripe source's signing secret or read key (021-A6.1), a Whop source's webhook
# secret or API key (021-A6.2), or a Kashier source's Payment API Key (021-A6.3), the only secret
# it holds. The kind is bound into the sealed envelope, so a read key never opens as an HMAC
# secret.
def _kind(source: PaymentSource, purpose: str) -> str:
    if source.provider == "kashier":
        return "kashier_signing"
    if source.provider not in ("stripe", "whop"):
        return "paymob_read_key" if purpose == "read" else "paymob_hmac"
    return f"{source.provider}_read_key" if purpose == "read" else f"{source.provider}_signing"


def _context(
    source: PaymentSource, secret_id: UUID, version: int, purpose: str = "signing"
) -> SecretContext:
    return SecretContext(
        source.agency_id,
        source.client_id,
        source.id,
        secret_id,
        _kind(source, purpose),  # type: ignore[arg-type]
        version,
    )


def _hmac_secret(value: str) -> str:
    if not isinstance(value, str) or not HMAC_SECRET.fullmatch(value):
        raise ValueError("The HMAC secret must be 16-256 printable characters without spaces.")
    return value


# The merchant's live integration IDs (D-070): 1 to 20 positive integers that fit a bigint,
# kept sorted without repetition. Paymob shows them on the dashboard in live mode.
def _live_integrations(values: Sequence[int]) -> list[int]:
    # Every element is checked before the set is built, so a mixed or unhashable list is a
    # validation error, never a TypeError.
    if not isinstance(values, Sequence) or isinstance(values, str | bytes):
        raise ValueError("Give 1 to 20 live integration IDs.")
    if not all(
        isinstance(item, int) and not isinstance(item, bool) and 0 < item < 2**63 for item in values
    ):
        raise ValueError("Give 1 to 20 live integration IDs.")
    items = sorted(set(values))
    if not 1 <= len(items) <= MAX_LIVE_INTEGRATIONS:
        raise ValueError("Give 1 to 20 live integration IDs.")
    return items


def _store_secret(
    session: Session,
    keyring: LocalKeyring,
    source: PaymentSource,
    raw: str,
    version: int,
    purpose: str = "signing",
) -> None:
    secret_id = uuid4()
    sealed = seal(keyring, raw, _context(source, secret_id, version, purpose))
    session.add(
        PaymentSourceSecret(
            id=secret_id,
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            version=version,
            purpose=purpose,
            kek_id=sealed.kek_id,
            wrap_nonce=sealed.wrap_nonce,
            wrapped_dek=sealed.wrapped_dek,
            nonce=sealed.nonce,
            ciphertext=sealed.ciphertext,
        )
    )


# 021-A6.1: the endpoint's signing secret and the read-only restricted key, as Stripe shows them.
def _stripe_secret(value: str) -> str:
    if not isinstance(value, str) or not stripe.SIGNING_SECRET.fullmatch(value):
        raise ValueError("The signing secret starts with whsec_.")
    return value


def _stripe_key(value: str) -> str:
    if not isinstance(value, str) or not stripe.READ_KEY.fullmatch(value):
        raise ValueError("The restricted key starts with rk_test_ or rk_live_.")
    return value


# 021-A6.2: the webhook's ws_ secret as Whop shows it, an Account API key, the receiving business
# and the environment the source is bound to.
def _whop_secret(value: str) -> str:
    if not isinstance(value, str) or not whop.SIGNING_SECRET.fullmatch(value):
        raise ValueError("The webhook secret starts with ws_.")
    return value


def _whop_key(value: str) -> str:
    if not isinstance(value, str) or not whop.API_KEY.fullmatch(value):
        raise ValueError("The API key must be 16-512 printable characters without spaces.")
    return value


def _whop_binding(business_id: str, environment: str) -> tuple[str, str]:
    if not isinstance(business_id, str) or not whop.BUSINESS.fullmatch(business_id):
        raise ValueError("The business ID starts with biz_.")
    if environment not in whop.ENVIRONMENTS:
        raise ValueError("The environment is live or sandbox.")
    return business_id, environment


# 021-A6.3: the mode's Payment API Key as Kashier shows it, and the merchant ID and mode the
# source is bound to. Both are declared: Kashier's events carry neither.
def _kashier_key(value: str) -> str:
    if not isinstance(value, str) or not kashier.PAYMENT_KEY.fullmatch(value):
        raise ValueError("The Payment API Key must be 8-256 printable characters without spaces.")
    return value


def _kashier_binding(merchant_id: str, mode: str) -> tuple[str, str]:
    if (
        not isinstance(merchant_id, str)
        or len(merchant_id) > kashier.MAX_MERCHANT
        or not kashier.MERCHANT.fullmatch(merchant_id)
    ):
        raise ValueError("The merchant ID starts with MID-.")
    if mode not in kashier.MODES:
        raise ValueError("The mode is test or live.")
    return merchant_id, mode


# Owner/Admin administration of payment sources (D3, D10); audited in the caller's transaction.
class PaymentSourceAdmin(TenancyService):
    def __init__(self, session: Session, actor_user_id: UUID, settings: Settings) -> None:
        super().__init__(session, actor_user_id)
        self.settings = settings

    def _today(self) -> date:
        return self.session.scalar(select(func.clock_timestamp())).date()

    def _source(self, agency_id: UUID, client_id: UUID, source_id: UUID) -> PaymentSource:
        item = self.session.scalar(
            select(PaymentSource)
            .where(
                PaymentSource.agency_id == agency_id,
                PaymentSource.client_id == client_id,
                PaymentSource.id == source_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if item is None:
            raise AccessDenied()
        return item

    def create(
        self,
        agency_id: UUID,
        client_id: UUID,
        *,
        provider: Literal["paymob"],
        region: str,
        name: str,
        hmac_secret: str,
        live_integration_ids: Sequence[int],
        confirm_no_overlap: bool = False,
    ) -> PaymentSource:
        actor = self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        overlap = self._overlap(agency_id, client_id, confirm_no_overlap)
        if provider != "paymob" or region not in REGIONS:
            raise ValueError("Unsupported provider or region.")
        secret = _hmac_secret(hmac_secret)
        live = _live_integrations(live_integration_ids)
        require_paymob(self.settings, self._today())
        keyring = require_token_keys(self.settings)
        source = PaymentSource(
            id=uuid4(),
            agency_id=agency_id,
            client_id=client_id,
            provider=provider,
            region=region,
            name=self._name(name),
            status="active",
            public_key="ppk_" + new_token(),
            live_integration_ids=live,
            created_by_membership_id=actor.id,
        )
        self.session.add(source)
        self.session.flush()
        _store_secret(self.session, keyring, source, secret, 1)
        self._audit(agency_id, "payment_source.created", "payment_source", source.id, client_id)
        if overlap:
            self._audit(
                agency_id,
                "payment_source.overlap_confirmed",
                "payment_source",
                source.id,
                client_id,
            )
        return source

    # 021-B1.1 (D-118 A1, the reverse order): a payment source added or reactivated while a
    # store of the client has a gateway with store authority needs the confirmation that the
    # same payments do not also reach that store. Returns whether a confirmation was given.
    def _overlap(self, agency_id: UUID, client_id: UUID, confirmed: bool) -> bool:
        from app.services.commerce import store_authority_present

        if not store_authority_present(self.session, agency_id, client_id):
            return False
        if not confirmed:
            raise PaymentError("overlap_confirmation_required", 409)
        return True

    def list(self, agency_id: UUID, client_id: UUID) -> list[PaymentSource]:
        self._manager(agency_id)
        self.get_client(agency_id, client_id)
        return list(
            self.session.scalars(
                select(PaymentSource)
                .where(PaymentSource.agency_id == agency_id, PaymentSource.client_id == client_id)
                .order_by(PaymentSource.created_at, PaymentSource.id)
                .limit(100)
            )
        )

    # W1 of the Wave A completion (D-138 4.4): the counts of one source's verified deliveries
    # over the diagnostics' retention, by outcome and by outcome and reason. A read: no write
    # path, no row lock and no audit. The cutoff is bound from one reading of the clock, so the
    # received_at index can serve it. Never an amount, an identifier or a single delivery.
    def delivery_counts(self, agency_id: UUID, client_id: UUID, source_id: UUID) -> DeliveryCounts:
        self._manager(agency_id)
        self.get_client(agency_id, client_id)
        source = self.session.scalar(
            select(PaymentSource.id).where(
                PaymentSource.agency_id == agency_id,
                PaymentSource.client_id == client_id,
                PaymentSource.id == source_id,
            )
        )
        if source is None:
            raise AccessDenied()
        cutoff = self.session.scalar(select(func.clock_timestamp())) - timedelta(
            days=DIAGNOSTIC_DAYS
        )
        rows = self.session.execute(
            select(
                PaymentCallbackDiagnostic.outcome,
                PaymentCallbackDiagnostic.reason,
                func.count(),
            )
            .where(
                PaymentCallbackDiagnostic.agency_id == agency_id,
                PaymentCallbackDiagnostic.client_id == client_id,
                PaymentCallbackDiagnostic.source_id == source_id,
                PaymentCallbackDiagnostic.received_at >= cutoff,
            )
            .group_by(PaymentCallbackDiagnostic.outcome, PaymentCallbackDiagnostic.reason)
        ).all()
        counts = dict.fromkeys(OUTCOMES, 0)
        reasons: list[tuple[str, str, int]] = []
        for outcome, reason, count in rows:
            counts[outcome] += count
            if reason is not None:
                reasons.append((outcome, reason, count))
        return DeliveryCounts(counts, tuple(sorted(reasons)))

    # A new merchant secret version; the previous versions stay valid for SECRET_OVERLAP.
    def replace_secret(
        self, agency_id: UUID, client_id: UUID, source_id: UUID, hmac_secret: str
    ) -> PaymentSource:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self._source(agency_id, client_id, source_id)
        if source.provider != "paymob":
            # 021-A6.1 and 021-A6.2: a Stripe or Whop source's keys are replaced through
            # replace_stripe_keys or replace_whop_keys.
            raise PaymentError("provider_mismatch", 409)
        secret = _hmac_secret(hmac_secret)
        keyring = require_token_keys(self.settings)
        now = self.session.scalar(select(func.clock_timestamp()))
        self._next_secret(keyring, source, secret, "signing", now + SECRET_OVERLAP)
        source.updated_at = now
        self._audit(
            agency_id, "payment_source.secret_replaced", "payment_source", source.id, client_id
        )
        return source

    # The next version of one purpose's secret; earlier versions of that purpose retire at
    # retires_at (the signing overlap, or at once for a replaced read key).
    def _next_secret(
        self,
        keyring: LocalKeyring,
        source: PaymentSource,
        raw: str,
        purpose: str,
        retires_at: datetime,
    ) -> None:
        versions = list(
            self.session.scalars(
                select(PaymentSourceSecret).where(
                    PaymentSourceSecret.source_id == source.id,
                    PaymentSourceSecret.purpose == purpose,
                )
            )
        )
        for item in versions:
            if item.retires_at is None or item.retires_at > retires_at:
                item.retires_at = retires_at
        latest = max((item.version for item in versions), default=0)
        _store_secret(self.session, keyring, source, raw, latest + 1, purpose)

    # 021-A6.1 (WA-7): a Stripe source with the endpoint's signing secret and a read-only
    # restricted key, both sealed at once and never returned.
    def create_stripe(
        self,
        agency_id: UUID,
        client_id: UUID,
        *,
        name: str,
        webhook_secret: str,
        restricted_key: str,
        confirm_no_overlap: bool = False,
    ) -> PaymentSource:
        actor = self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        overlap = self._overlap(agency_id, client_id, confirm_no_overlap)
        signing, read = _stripe_secret(webhook_secret), _stripe_key(restricted_key)
        require_stripe(self.settings, self._today())
        keyring = require_token_keys(self.settings)
        source = PaymentSource(
            id=uuid4(),
            agency_id=agency_id,
            client_id=client_id,
            provider="stripe",
            region="global",
            name=self._name(name),
            status="active",
            public_key="ppk_" + new_token(),
            live_integration_ids=[],
            created_by_membership_id=actor.id,
        )
        self.session.add(source)
        self.session.flush()
        _store_secret(self.session, keyring, source, signing, 1, "signing")
        _store_secret(self.session, keyring, source, read, 1, "read")
        self._audit(agency_id, "payment_source.created", "payment_source", source.id, client_id)
        if overlap:
            self._audit(
                agency_id,
                "payment_source.overlap_confirmed",
                "payment_source",
                source.id,
                client_id,
            )
        return source

    # 021-A6.2 (WA-8): a Whop source bound to its business and environment, with the
    # webhook's ws_ secret and an Account API key, both sealed at once and never returned.
    def create_whop(
        self,
        agency_id: UUID,
        client_id: UUID,
        *,
        name: str,
        business_id: str,
        environment: str,
        webhook_secret: str | None,
        api_key: str,
        confirm_no_overlap: bool = False,
    ) -> PaymentSource:
        actor = self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        overlap = self._overlap(agency_id, client_id, confirm_no_overlap)
        business, bound = _whop_binding(business_id, environment)
        signing = _whop_secret(webhook_secret) if webhook_secret is not None else None
        read = _whop_key(api_key)
        require_whop(self.settings, self._today())
        keyring = require_token_keys(self.settings)
        source = PaymentSource(
            id=uuid4(),
            agency_id=agency_id,
            client_id=client_id,
            provider="whop",
            region="global",
            name=self._name(name),
            status="active" if signing else "disabled",
            public_key="ppk_" + new_token(),
            live_integration_ids=[],
            account_ref=business,
            environment=bound,
            created_by_membership_id=actor.id,
        )
        self.session.add(source)
        self.session.flush()
        if signing is not None:
            _store_secret(self.session, keyring, source, signing, 1, "signing")
        _store_secret(self.session, keyring, source, read, 1, "read")
        self._audit(agency_id, "payment_source.created", "payment_source", source.id, client_id)
        if overlap:
            self._audit(
                agency_id,
                "payment_source.overlap_confirmed",
                "payment_source",
                source.id,
                client_id,
            )
        return source

    # 021-A6.3 (WA-9): a Kashier source bound to its declared merchant ID and mode, with the
    # mode's Payment API Key, sealed at once and never returned.
    def create_kashier(
        self,
        agency_id: UUID,
        client_id: UUID,
        *,
        name: str,
        merchant_id: str,
        mode: str,
        payment_api_key: str,
        confirm_no_overlap: bool = False,
    ) -> PaymentSource:
        actor = self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        overlap = self._overlap(agency_id, client_id, confirm_no_overlap)
        merchant, bound = _kashier_binding(merchant_id, mode)
        signing = _kashier_key(payment_api_key)
        require_kashier(self.settings, self._today())
        keyring = require_token_keys(self.settings)
        source = PaymentSource(
            id=uuid4(),
            agency_id=agency_id,
            client_id=client_id,
            provider="kashier",
            region="egypt",
            name=self._name(name),
            status="active",
            public_key="ppk_" + new_token(),
            live_integration_ids=[],
            account_ref=merchant,
            environment=bound,
            created_by_membership_id=actor.id,
        )
        self.session.add(source)
        self.session.flush()
        _store_secret(self.session, keyring, source, signing, 1, "signing")
        self._audit(agency_id, "payment_source.created", "payment_source", source.id, client_id)
        if overlap:
            self._audit(
                agency_id,
                "payment_source.overlap_confirmed",
                "payment_source",
                source.id,
                client_id,
            )
        return source

    # 021-A6.1: replace a Stripe source's signing secret (the previous one stays valid for
    # SECRET_OVERLAP while Stripe rolls it), its read key (retired at once), or both.
    def replace_stripe_keys(
        self,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        *,
        webhook_secret: str | None,
        restricted_key: str | None,
    ) -> PaymentSource:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self._source(agency_id, client_id, source_id)
        if source.provider != "stripe":
            raise PaymentError("provider_mismatch", 409)
        if webhook_secret is None and restricted_key is None:
            raise ValueError("Give a new signing secret, a new restricted key or both.")
        signing = None if webhook_secret is None else _stripe_secret(webhook_secret)
        read = None if restricted_key is None else _stripe_key(restricted_key)
        return self._replace_keys(agency_id, client_id, source, signing, read)

    # 021-A6.2: replace a Whop source's webhook secret (the previous one stays valid for
    # SECRET_OVERLAP), its API key (retired at once), or both, as for Stripe.
    def replace_whop_keys(
        self,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        *,
        webhook_secret: str | None,
        api_key: str | None,
    ) -> PaymentSource:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self._source(agency_id, client_id, source_id)
        if source.provider != "whop":
            raise PaymentError("provider_mismatch", 409)
        if webhook_secret is None and api_key is None:
            raise ValueError("Give a new webhook secret, a new API key or both.")
        signing = None if webhook_secret is None else _whop_secret(webhook_secret)
        read = None if api_key is None else _whop_key(api_key)
        return self._replace_keys(agency_id, client_id, source, signing, read)

    # 021-A6.3: replace a Kashier source's Payment API Key; the previous one stays valid for
    # SECRET_OVERLAP, as a Paymob secret does.
    def replace_kashier_key(
        self, agency_id: UUID, client_id: UUID, source_id: UUID, payment_api_key: str
    ) -> PaymentSource:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self._source(agency_id, client_id, source_id)
        if source.provider != "kashier":
            raise PaymentError("provider_mismatch", 409)
        signing = _kashier_key(payment_api_key)
        return self._replace_keys(agency_id, client_id, source, signing, None)

    # 021-A6.4 (D-143): save or replace a Paymob source's API key (its read key), which retires
    # the previous one at once. It never verifies a callback. Saving it needs Paymob sources to
    # be allowed; looking up needs the lookup gate as well.
    def replace_paymob_read_key(
        self, agency_id: UUID, client_id: UUID, source_id: UUID, api_key: str
    ) -> PaymentSource:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self._source(agency_id, client_id, source_id)
        if source.provider != "paymob":
            raise PaymentError("provider_mismatch", 409)
        if not isinstance(api_key, str) or not paymob_reads.API_KEY.fullmatch(api_key):
            raise ValueError("The API key must be 16-2048 printable characters without spaces.")
        require_paymob(self.settings, self._today())
        return self._replace_keys(agency_id, client_id, source, None, api_key)

    def _replace_keys(
        self,
        agency_id: UUID,
        client_id: UUID,
        source: PaymentSource,
        signing: str | None,
        read: str | None,
    ) -> PaymentSource:
        keyring = require_token_keys(self.settings)
        now = self.session.scalar(select(func.clock_timestamp()))
        if signing is not None:
            self._next_secret(keyring, source, signing, "signing", now + SECRET_OVERLAP)
        if read is not None:
            self._next_secret(keyring, source, read, "read", now)
        source.updated_at = now
        self._audit(
            agency_id, "payment_source.secret_replaced", "payment_source", source.id, client_id
        )
        return source

    def update(
        self,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        *,
        name: str | None = None,
        status: str | None = None,
        live_integration_ids: Sequence[int] | None = None,
        confirm_no_overlap: bool = False,
    ) -> PaymentSource:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self._source(agency_id, client_id, source_id)
        if status is not None and status not in {"active", "disabled"}:
            raise ValueError("Invalid source status.")
        if live_integration_ids is not None and source.provider != "paymob":
            raise ValueError("Only a Paymob source declares live integration IDs.")
        live = None if live_integration_ids is None else _live_integrations(live_integration_ids)
        overlap = False
        if status == "active" and source.status != "active":
            require_provider(self.settings, source.provider, self._today())
            if source.provider == "whop" and not live_secrets(
                self.session,
                self.settings,
                source,
                self.session.scalar(select(func.clock_timestamp())),
            ):
                raise PaymentError("webhook_secret_required", 409)
            # 021-B1.1 (D-118 A1): reactivating a source starts posting again.
            overlap = self._overlap(agency_id, client_id, confirm_no_overlap)
        elif (
            live is not None
            and source.status == "active"
            and status != "disabled"
            and set(live) - set(source.live_integration_ids)
        ):
            # Merge review R021B11-03: a newly declared live integration of an active source
            # starts posting payments that a store gateway may also record.
            overlap = self._overlap(agency_id, client_id, confirm_no_overlap)
        if name is not None:
            source.name = self._name(name)
        if status is not None:
            source.status = status
        if live is not None:
            source.live_integration_ids = live
        source.updated_at = self.session.scalar(select(func.clock_timestamp()))
        self._audit(agency_id, "payment_source.updated", "payment_source", source.id, client_id)
        if overlap:
            self._audit(
                agency_id,
                "payment_source.overlap_confirmed",
                "payment_source",
                source.id,
                client_id,
            )
        return source


# The active source of an active client and agency behind a public key, or None. A malformed key
# is looked up by nobody.
def live_source(
    session: Session, public_key: str, provider: str = "paymob"
) -> PaymentSource | None:
    if not PUBLIC_KEY.fullmatch(public_key):
        return None
    return session.scalar(
        select(PaymentSource)
        .join(
            ClientWorkspace,
            (ClientWorkspace.agency_id == PaymentSource.agency_id)
            & (ClientWorkspace.id == PaymentSource.client_id),
        )
        .join(Agency, Agency.id == PaymentSource.agency_id)
        .where(
            PaymentSource.public_key == public_key,
            PaymentSource.provider == provider,
            PaymentSource.status == "active",
            ClientWorkspace.status == "active",
            Agency.status == "active",
        )
        .execution_options(populate_existing=True)
    )


# Every secret version of a source still valid at now: the current one and those replaced less
# than SECRET_OVERLAP ago. No version is dropped by a count limit.
def live_secrets(
    session: Session,
    settings: Settings,
    source: PaymentSource,
    now: datetime,
    purpose: str = "signing",
) -> list[str]:
    keyring = require_token_keys(settings)
    rows = session.scalars(
        select(PaymentSourceSecret)
        .where(
            PaymentSourceSecret.source_id == source.id,
            PaymentSourceSecret.purpose == purpose,
            (PaymentSourceSecret.retires_at.is_(None)) | (PaymentSourceSecret.retires_at > now),
        )
        .order_by(PaymentSourceSecret.version.desc())
    )
    return [
        open_secret(
            keyring,
            SealedSecret(row.kek_id, row.wrap_nonce, row.wrapped_dek, row.nonce, row.ciphertext),
            _context(source, row.id, row.version, purpose),
        )
        for row in rows
    ]


# 021-A6.4: the IDs among source_ids whose source holds a read key that has not retired.
def sources_with_read_key(session: Session, source_ids: Sequence[UUID]) -> set[UUID]:
    if not source_ids:
        return set()
    now = session.scalar(select(func.clock_timestamp()))
    return set(
        session.scalars(
            select(PaymentSourceSecret.source_id)
            .where(
                PaymentSourceSecret.source_id.in_(list(source_ids)),
                PaymentSourceSecret.purpose == "read",
                (PaymentSourceSecret.retires_at.is_(None)) | (PaymentSourceSecret.retires_at > now),
            )
            .distinct()
        )
    )


# Whether a refund or void may be stored against its named parent (D-070): when a Paymob sale of
# that operation is already stored for the client, one of them must carry the refund's signed
# order ID. A parent not yet stored is checked on every ledger read instead (app.services.revenue).
def _parent_bound(session: Session, source: PaymentSource, posting: Posting) -> bool:
    parents = list(
        session.scalars(
            select(RevenueEvidence.source_reference).where(
                RevenueEvidence.agency_id == source.agency_id,
                RevenueEvidence.client_id == source.client_id,
                RevenueEvidence.source_account_id == posting.source_account_id,
                RevenueEvidence.operation_id == posting.parent_operation_id,
                RevenueEvidence.kind == OperationKind.SALE.value,
                RevenueEvidence.intake == "paymob",
            )
        )
    )
    return not parents or any(same_order(posting.source_reference, item) for item in parents)


# Record one verified callback of a source (D4, D5, D7): map it, append the evidence under the
# client's revenue lock, and add one diagnostic row. Returns the closed outcome.
def receive_callback(session: Session, source: PaymentSource, verified: Verified) -> Mapped:
    received = lock_revenue(session, source.client_id)
    if verified.kind == "TOKEN" or verified.transaction is None:
        mapped = Mapped("unmapped", "card_token")
    else:
        mapped = map_transaction(
            verified.transaction, source.region, live_integrations=source.live_integration_ids
        )
    mapped = _record_paymob(session, source, mapped, received)
    session.add(
        PaymentCallbackDiagnostic(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            delivery_digest=verified.delivery_digest,
            received_at=received,
            outcome=mapped.outcome,
            reason=mapped.reason,
        )
    )
    session.flush()
    return mapped


# The D-070 parent check and the evidence of one mapped Paymob transaction, under the client's
# revenue lock that the caller holds: shared by callbacks and lookups (021-A6.4), so a callback
# and a read of the same transaction state store one evidence row.
def _record_paymob(
    session: Session, source: PaymentSource, mapped: Mapped, received: datetime
) -> Mapped:
    posting = mapped.posting
    if (
        posting is not None
        and posting.kind is OperationKind.REFUND
        and not _parent_bound(session, source, posting)
    ):
        return Mapped("unmapped", "invalid_parent")
    if posting is None:
        return mapped
    outcome = append_evidence(
        session,
        Evidence(
            delivery_id=posting.delivery_id,
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_account_id=posting.source_account_id,
            operation_id=posting.operation_id,
            kind=posting.kind,
            classification=posting.classification,
            amount=posting.amount,
            effective_at=posting.effective_at,
            received_at=received,
            parent_operation_id=posting.parent_operation_id,
            reason=posting.reason,
            source_reference=posting.source_reference,
        ),
        "paymob",
        source.id,
    )
    return Mapped(outcome, None, posting)


# The intake of a posting is the source's provider (stripe or whop).
def _post(
    session: Session, source: PaymentSource, mapped: Mapped, received: datetime, project: bool
) -> Mapped:
    if mapped.posting is None:
        return mapped
    posting = mapped.posting
    outcome = append_evidence(
        session,
        Evidence(
            delivery_id=posting.delivery_id,
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_account_id=posting.source_account_id,
            operation_id=posting.operation_id,
            kind=posting.kind,
            classification=posting.classification,
            amount=posting.amount,
            effective_at=posting.effective_at,
            received_at=received,
            parent_operation_id=posting.parent_operation_id,
            reason=posting.reason,
            source_reference=posting.source_reference,
        ),
        source.provider,  # type: ignore[arg-type]
        source.id,
        project=project,
    )
    return Mapped(outcome, None, posting)


# 021-A6.1: record one verified Stripe event of a source: map it (app.payments.stripe), append the
# evidence under the client's revenue lock, and add one diagnostic row keyed by the event ID.
def receive_stripe(session: Session, source: PaymentSource, event: stripe.StripeEvent) -> Mapped:
    return _receive(session, source, stripe.map_event(event), event.delivery_digest)


@dataclass(frozen=True)
class _Confirmation:
    """The live Whop event to confirm, and the source state its confirmation was read with."""

    event: whop.WhopEvent
    target: str
    business: str
    environment: str
    read_key_id: UUID
    key: str = field(repr=False)


# 021-A6.2 (WA-8, D-135): verify and record one Whop event of the source behind a public key,
# mapped with the source's business and environment (app.payments.whop), with one diagnostic row
# keyed by the webhook-id. Returns the source. An unknown or inactive source and an invalid
# signature answer 401 and store nothing.
#
# A live event that would post is first confirmed by Whop's production API with the source's key;
# a sandbox event never calls it. No transaction is open while Whop answers (D-145): the event is
# verified in a first transaction, which ends; the confirmation is read; a second transaction
# reads the source again and records. A source turned off meanwhile answers 401, as its next
# delivery will; a read key replaced meanwhile answers 503. A 404 or another business's copy is a
# final outcome that posts nothing (account_mismatch). A failure of the API or a refused key
# answers 503 and stores nothing, so that Whop delivers the event again and the retry posts once.
def receive_whop(
    engine: Engine,
    settings: Settings,
    public_key: str,
    body: bytes,
    headers: Mapping[str, str | None],
    now: datetime,
    transport: stripe.Transport | None = None,
) -> PaymentSource:
    with Session(engine, expire_on_commit=False) as session, session.begin():
        source, pending = _verify_whop(session, settings, public_key, body, headers, now)
    if pending is None:
        return source
    reader = whop.WhopReader(
        pending.key, pending.environment, transport=transport, timeout=whop.CONFIRM_TIMEOUT
    )
    try:
        found = reader.payment(pending.target)
    except stripe.ReadRefused:
        raise PaymentError("read_key_rejected", 503) from None
    except stripe.ReadUnavailable:
        raise PaymentError("provider_unavailable", 503) from None
    mapped = whop.confirm(pending.event, pending.business, pending.environment, found)
    with Session(engine, expire_on_commit=False) as session, session.begin():
        current = live_source(session, public_key, "whop")
        if current is None:
            raise PaymentError("invalid_signature", 401)
        key = _read_key(session, settings, current, now, open_key=False)
        if key is None or key[0] != pending.read_key_id:
            raise PaymentError("source_changed", 503)
        _receive(session, current, mapped, pending.event.delivery_digest)
    return source


# The first transaction of a Whop delivery: an event that needs no confirmation is recorded here.
def _verify_whop(
    session: Session,
    settings: Settings,
    public_key: str,
    body: bytes,
    headers: Mapping[str, str | None],
    now: datetime,
) -> tuple[PaymentSource, _Confirmation | None]:
    source = live_source(session, public_key, "whop")
    if source is None:
        raise PaymentError("invalid_signature", 401)
    try:
        event = whop.verify(body, headers, live_secrets(session, settings, source, now), now)
    except whop.Unverifiable as error:
        raise PaymentError("invalid_signature", 401) from error
    business, environment = source.account_ref or "", source.environment or ""
    target = whop.confirmation_target(event, business, environment)
    if target is None:
        mapped = whop.map_event(event, business, environment)
        _receive(session, source, mapped, event.delivery_digest)
        return source, None
    key = _read_key(session, settings, source, now, open_key=True)
    if key is None:
        raise PaymentError("read_key_rejected", 503)
    return source, _Confirmation(event, target, business, environment, key[0], key[1])


# 021-A6.3 (WA-9, D-136): record one verified Kashier event of a source, decided from its signed
# fields and the source's declared mode (app.payments.kashier), with one diagnostic row keyed by
# a digest of the received signature. Nothing posts until the owner confirms the unit of the
# webhook amount, and nothing reads Kashier.
def receive_kashier(session: Session, source: PaymentSource, event: kashier.KashierEvent) -> Mapped:
    mapped = kashier.map_event(event, source.environment or "")
    return _receive(session, source, mapped, event.delivery_digest)


def _receive(session: Session, source: PaymentSource, mapped: Mapped, digest: str) -> Mapped:
    received = lock_revenue(session, source.client_id)
    mapped = _post(session, source, mapped, received, True)
    session.add(
        PaymentCallbackDiagnostic(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            delivery_digest=digest,
            received_at=received,
            outcome=mapped.outcome,
            reason=mapped.reason,
        )
    )
    session.flush()
    return mapped


# The current read key of a source: its secret row ID and, with `open_key`, the key itself.
# A replaced read key retires at once, so at most one is live.
def _read_key(
    session: Session, settings: Settings, source: PaymentSource, now: datetime, open_key: bool
) -> tuple[UUID, str] | None:
    row = session.scalar(
        select(PaymentSourceSecret)
        .where(
            PaymentSourceSecret.source_id == source.id,
            PaymentSourceSecret.purpose == "read",
            (PaymentSourceSecret.retires_at.is_(None)) | (PaymentSourceSecret.retires_at > now),
        )
        .order_by(PaymentSourceSecret.version.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )
    if row is None:
        return None
    if not open_key:
        return row.id, ""
    sealed = SealedSecret(row.kek_id, row.wrap_nonce, row.wrapped_dek, row.nonce, row.ciphertext)
    return row.id, open_secret(
        require_token_keys(settings), sealed, _context(source, row.id, row.version, "read")
    )


# A client's payment source as it is now, not as this session may have loaded it before.
def _current_source(
    session: Session, agency_id: UUID, client_id: UUID, source_id: UUID
) -> PaymentSource:
    source = session.scalar(
        select(PaymentSource)
        .where(
            PaymentSource.agency_id == agency_id,
            PaymentSource.client_id == client_id,
            PaymentSource.id == source_id,
        )
        .execution_options(populate_existing=True)
    )
    if source is None:
        raise AccessDenied()
    return source


# The second transaction of a provider read: authenticate the browser session again and take the
# agency lock, for the same user with the same membership, still an Owner or Admin.
def _same_manager(
    session: Session,
    settings: Settings,
    session_token: str,
    agency_id: UUID,
    user_id: UUID,
    membership_id: UUID,
) -> TenancyService:
    from app.services.auth import AuthService

    user, _ = AuthService(session, settings).authenticate(session_token)
    if user.id != user_id:
        raise AccessDenied()
    tenancy = TenancyService(session, user.id)
    if tenancy._manager(agency_id, write=True).id != membership_id:
        raise AccessDenied()
    return tenancy


@dataclass(frozen=True)
class Reconciled:
    charges: int
    refunds: int
    disputes: int
    counts: dict[str, int]
    truncated: bool
    deferred: bool
    # 021-A6.2: the payments a Whop source read back; None for a Stripe source.
    payments: int | None = None
    # O-4 of the A6.2 review (D-136): (outcome, reason, count) for every object that was not
    # counted and carries a closed reason code, sorted by outcome, then reason.
    reasons: tuple[tuple[str, str, int], ...] = ()


@dataclass(frozen=True)
class _ReadBackPlan:
    """What a read-back was authorized against in its first transaction. The second transaction
    compares it with the current state before anything is recorded."""

    user_id: UUID
    membership_id: UUID
    provider: str
    account_ref: str | None
    environment: str | None
    read_key_id: UUID
    since: datetime
    key: str = field(repr=False)


@dataclass(frozen=True)
class _ReadBack:
    """What the provider answered, mapped, before anything is recorded."""

    mapped: list[Mapped]
    charges: int = 0
    refunds: int = 0
    disputes: int = 0
    payments: int | None = None
    truncated: bool = False


# 021-A6.1 (WA-7): read back the charges, refunds and disputes created in the last `days` days
# with a Stripe source's sealed restricted key and map each exactly as its event; 021-A6.2 (WA-8):
# read back a Whop source's payments with its sealed API key and map each as payment.succeeded.
# Every posting is appended under the client's revenue lock. A large read leaves the ledger
# projection to catch up after the commit, as a CSV import does.
#
# No transaction is open and no lock is held while the provider answers (D-145), as for
# PaymobLookup (D-144): the browser session and the read are authorized in a first transaction,
# which commits; the provider is read and its answer mapped outside any transaction; a second
# transaction authenticates the session again, takes the agency lock that every change of a
# membership, client, source or key takes, and requires the same actor and membership with the
# Owner or Admin role, the active client and source, and the same read key and binding. Otherwise
# the answer is discarded: a lost permission answers 403, a disabled source 409 source_inactive
# and any other change 409 source_changed, and nothing is recorded or audited. A read counts
# against the source's limit when it starts, whatever its end.
class PaymentReconciler:
    def __init__(
        self,
        engine: Engine,
        settings: Settings,
        security_engine: Engine,
        transport: stripe.Transport | None = None,
        whop_transport: stripe.Transport | None = None,
    ) -> None:
        self.engine, self.settings, self.security_engine = engine, settings, security_engine
        self.transport, self.whop_transport = transport, whop_transport

    def run(
        self, session_token: str, agency_id: UUID, client_id: UUID, source_id: UUID, days: int
    ) -> Reconciled:
        with Session(self.engine, expire_on_commit=False) as session, session.begin():
            plan = self._authorize(session, session_token, agency_id, client_id, source_id, days)
        try:
            read = self._whop(plan) if plan.provider == "whop" else self._stripe(plan)
        except stripe.ReadRefused:
            raise PaymentError("read_key_rejected", 409) from None
        except stripe.ReadUnavailable:
            raise PaymentError("provider_unavailable", 503) from None
        with Session(self.engine, expire_on_commit=False) as session, session.begin():
            return self._record(session, session_token, plan, agency_id, client_id, source_id, read)

    # The first transaction: every refusal that needs no call to the provider, in the documented
    # order, and the rate limit (once per source every RECONCILE_EVERY_SECONDS, whatever the
    # provider). It takes no agency, source or revenue lock and writes nothing.
    def _authorize(
        self,
        session: Session,
        session_token: str,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        days: int,
    ) -> _ReadBackPlan:
        from app.services.auth import AuthService, enforce_rate_limit

        user, _ = AuthService(session, self.settings).authenticate(session_token)
        tenancy = TenancyService(session, user.id)
        member = tenancy._manager(agency_id)
        tenancy.get_client(agency_id, client_id)
        if not 1 <= days <= RECONCILE_DAYS:
            raise ValueError("Read 1 to 30 days.")
        source = _current_source(session, agency_id, client_id, source_id)
        if source.provider not in ("stripe", "whop"):
            raise PaymentError("provider_mismatch", 409)
        if source.status != "active":
            raise PaymentError("source_inactive", 409)
        now = session.scalar(select(func.clock_timestamp()))
        require_provider(self.settings, source.provider, now.date())
        key = _read_key(session, self.settings, source, now, open_key=True)
        if key is None:
            raise PaymentError("read_key_rejected", 409)
        enforce_rate_limit(
            self.security_engine,
            self.settings,
            f"{source.provider}-reconcile",
            str(source.id),
            limit=1,
            period=RECONCILE_EVERY_SECONDS,
        )
        return _ReadBackPlan(
            user.id,
            member.id,
            source.provider,
            source.account_ref,
            source.environment,
            key[0],
            now - timedelta(days=days),
            key[1],
        )

    # The charges, refunds and disputes created in the window; a test key's are test mode.
    def _stripe(self, plan: _ReadBackPlan) -> _ReadBack:
        live = plan.key.startswith("rk_live_")
        reader = stripe.StripeReader(plan.key, transport=self.transport)
        pages: dict[str, stripe.Page] = {}
        for resource, page in stripe.objects(reader, plan.since):
            pages[resource] = page
        mapped = [
            stripe.MAPPERS[resource]({**item, "livemode": live})  # type: ignore[index]
            for resource, page in pages.items()
            for item in page.items
        ]
        return _ReadBack(
            mapped,
            len(pages["charges"].items),
            len(pages["refunds"].items),
            len(pages["disputes"].items),
            truncated=any(page.truncated for page in pages.values()),
        )

    # 021-A6.2 (WA-8): the payments created in the window, on the source's environment's host;
    # refunds and disputes come from the webhook only.
    def _whop(self, plan: _ReadBackPlan) -> _ReadBack:
        business, environment = plan.account_ref or "", plan.environment or ""
        reader = whop.WhopReader(plan.key, environment, transport=self.whop_transport)
        page = reader.payments(plan.since)
        mapped = [whop.map_read(item, business, environment) for item in page.items]
        return _ReadBack(mapped, payments=len(page.items), truncated=page.truncated)

    # The second transaction: the rechecks under the agency lock, then every mapped object under
    # the client's revenue lock (agency before revenue, the order every other path takes) and the
    # audit. Each object that is not counted keeps the closed reason its mapper gave (O-4, D-136).
    def _record(
        self,
        session: Session,
        session_token: str,
        plan: _ReadBackPlan,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        read: _ReadBack,
    ) -> Reconciled:
        from app.services.declarations import INLINE_RECEIPT_WORK

        tenancy = _same_manager(
            session, self.settings, session_token, agency_id, plan.user_id, plan.membership_id
        )
        tenancy.get_client(agency_id, client_id)
        source = _current_source(session, agency_id, client_id, source_id)
        if source.status != "active":
            raise PaymentError("source_inactive", 409)
        now = session.scalar(select(func.clock_timestamp()))
        require_provider(self.settings, plan.provider, now.date())
        key = _read_key(session, self.settings, source, now, open_key=False)
        bound = (source.provider, source.account_ref, source.environment)
        if (
            key is None
            or key[0] != plan.read_key_id
            or bound != (plan.provider, plan.account_ref, plan.environment)
        ):
            raise PaymentError("source_changed", 409)
        received = lock_revenue(session, client_id)
        history = session.scalar(
            select(func.count())
            .select_from(RevenueEvidence)
            .where(RevenueEvidence.client_id == client_id)
        )
        postings = sum(item.posting is not None for item in read.mapped)
        project = postings * ((history or 0) + postings) <= INLINE_RECEIPT_WORK
        counts = dict.fromkeys(("stored", "duplicate", "not_posted", "unmapped", "test_mode"), 0)
        reasons: dict[tuple[str, str], int] = {}
        for item in read.mapped:
            result = _post(session, source, item, received, project)
            counts[result.outcome] += 1
            if result.reason is not None:
                pair = (result.outcome, result.reason)
                reasons[pair] = reasons.get(pair, 0) + 1
        tenancy._audit(
            agency_id, "payment_source.reconciled", "payment_source", source.id, client_id
        )
        session.flush()
        return Reconciled(
            read.charges,
            read.refunds,
            read.disputes,
            counts,
            read.truncated,
            not project,
            read.payments,
            tuple((outcome, reason, n) for (outcome, reason), n in sorted(reasons.items())),
        )


@dataclass(frozen=True)
class LookedUp:
    # Whether Paymob found the transaction (or the order's last transaction).
    found: bool
    # sale or refund for a mapped posting; None otherwise.
    kind: str | None
    # The closed outcome and reason of the found transaction; None when nothing was found.
    outcome: str | None
    reason: str | None


@dataclass(frozen=True)
class _LookupPlan:
    """What a lookup was authorized against in its first transaction. The second transaction
    compares it with the current state before anything is recorded."""

    user_id: UUID
    membership_id: UUID
    region: str
    live_integration_ids: tuple[int, ...]
    read_key_id: UUID
    key: str = field(repr=False)


# 021-A6.4 (D-138 (3), D-143): look up one Paymob transaction, by its ID or as an order's last
# transaction, with a source's sealed read key, and record it exactly as a verified callback of
# that transaction (one mapping, one evidence key, the D-070 parent rule). Owners and Admins only,
# at most LOOKUP_LIMIT per source every LOOKUP_PERIOD seconds.
#
# No lock is held while Paymob answers (review of PR 55, D-144), as for the connector callback
# (D-049): the browser session and the lookup are authorized in a first transaction, which
# commits; Paymob is read outside any transaction; a second transaction authenticates the
# session again, takes the agency lock that every change of a membership, client, source or key
# takes, and requires the same actor and membership with the Owner or Admin role, the active
# client and source, and the same read key, region and declared live integration IDs. Otherwise
# Paymob's answer is discarded: a lost permission answers 403, a disabled source 409
# source_inactive and any other change 409 source_changed, and nothing is recorded or audited.
# A refused key answers 409 and an outage 503, and neither stores anything, so a retry counts the
# transaction once. A completed lookup is audited; it leaves no callback diagnostic.
class PaymobLookup:
    def __init__(
        self,
        engine: Engine,
        settings: Settings,
        security_engine: Engine,
        transport: stripe.Transport | None = None,
    ) -> None:
        self.engine, self.settings, self.security_engine = engine, settings, security_engine
        self.transport = transport

    def run(
        self,
        session_token: str,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        *,
        transaction_id: str | None = None,
        order_id: str | None = None,
    ) -> LookedUp:
        with Session(self.engine, expire_on_commit=False) as session, session.begin():
            plan = self._authorize(
                session, session_token, agency_id, client_id, source_id, transaction_id, order_id
            )
        reader = paymob_reads.PaymobReader(plan.key, transport=self.transport)
        try:
            found = reader.lookup(transaction_id=transaction_id, order_id=order_id)
        except stripe.ReadRefused:
            raise PaymentError("read_key_rejected", 409) from None
        except stripe.ReadUnavailable:
            raise PaymentError("provider_unavailable", 503) from None
        with Session(self.engine, expire_on_commit=False) as session, session.begin():
            return self._record(
                session, session_token, plan, agency_id, client_id, source_id, found
            )

    # The first transaction: every refusal that needs no call to Paymob, in the documented order,
    # and the rate limit. It takes no agency, source or revenue lock and writes nothing.
    def _authorize(
        self,
        session: Session,
        session_token: str,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        transaction_id: str | None,
        order_id: str | None,
    ) -> _LookupPlan:
        from app.services.auth import AuthService, enforce_rate_limit

        user, _ = AuthService(session, self.settings).authenticate(session_token)
        if (transaction_id is None) == (order_id is None):
            raise ValueError("Give a transaction ID or an order ID.")
        tenancy = TenancyService(session, user.id)
        member = tenancy._manager(agency_id)
        tenancy.get_client(agency_id, client_id)
        if any(
            value is not None and not paymob_reads.IDENTIFIER.fullmatch(value)
            for value in (transaction_id, order_id)
        ):
            raise ValueError("A Paymob ID is 1 to 19 digits.")
        source = _current_source(session, agency_id, client_id, source_id)
        if source.provider != "paymob":
            raise PaymentError("provider_mismatch", 409)
        if source.status != "active":
            raise PaymentError("source_inactive", 409)
        now = session.scalar(select(func.clock_timestamp()))
        require_paymob_reads(self.settings, now.date())
        key = _read_key(session, self.settings, source, now, open_key=True)
        if key is None:
            raise PaymentError("read_key_required", 409)
        enforce_rate_limit(
            self.security_engine,
            self.settings,
            "paymob-lookup",
            str(source.id),
            limit=LOOKUP_LIMIT,
            period=LOOKUP_PERIOD,
        )
        return _LookupPlan(
            user.id,
            member.id,
            source.region,
            tuple(sorted(source.live_integration_ids)),
            key[0],
            key[1],
        )

    # The second transaction: the rechecks under the agency lock, then the record under the
    # client's revenue lock (agency before revenue, the order every other path takes).
    def _record(
        self,
        session: Session,
        session_token: str,
        plan: _LookupPlan,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        found: paymob_reads.Lookup,
    ) -> LookedUp:
        tenancy = _same_manager(
            session, self.settings, session_token, agency_id, plan.user_id, plan.membership_id
        )
        tenancy.get_client(agency_id, client_id)
        source = _current_source(session, agency_id, client_id, source_id)
        if source.status != "active":
            raise PaymentError("source_inactive", 409)
        now = session.scalar(select(func.clock_timestamp()))
        require_paymob_reads(self.settings, now.date())
        key = _read_key(session, self.settings, source, now, open_key=False)
        if (
            key is None
            or key[0] != plan.read_key_id
            or source.region != plan.region
            or tuple(sorted(source.live_integration_ids)) != plan.live_integration_ids
        ):
            raise PaymentError("source_changed", 409)
        received = lock_revenue(session, client_id)
        result = LookedUp(False, None, None, None)
        if found.mismatch:
            result = LookedUp(True, None, "unmapped", "account_mismatch")
        elif found.transaction is not None:
            mapped = map_transaction(
                minimize(found.transaction),
                source.region,
                live_integrations=source.live_integration_ids,
            )
            mapped = _record_paymob(session, source, mapped, received)
            kind = None if mapped.posting is None else mapped.posting.kind.value
            result = LookedUp(True, kind, mapped.outcome, mapped.reason)
        tenancy._audit(
            agency_id, "payment_source.reconciled", "payment_source", source.id, client_id
        )
        session.flush()
        return result
