"""The provider conformance kit (specification 021-H1, D-120: HE-04).

Every adapter and its synthetic twin must pass these checks before it is registered. They use
only the provider protocol of app.connectors.contracts and a Subject: the adapter, wired to an
in-memory stand-in of the provider, with the few hooks a stand-in needs (consent, a refused
code, a rate limit). Nothing contacts a provider.

Declaration checks (no calls) run for every manifest entry:
- the manifest's capability is the adapter's own; the identifier is valid and admitted by the
  connection tables' provider constraints (HE-03);
- a live provider has a synthetic twin with the same family, lane, named account, agent
  approval, streams and stream metrics;
- streams, metrics and the named account are coherent, and the provider rules exist;
- a social provider's declared metrics have exactly one reporting catalog entry each;
- a public-profile reader (021-IG-P) declares the reader capability and no stream.

Behavior checks run for every Subject:
- the authorization URL carries the state and the redirect URI, and a PKCE challenge exactly
  when the capability declares one;
- a refused code raises ProviderError; a granted code returns the account and every requested
  scope where the capability requires them, and the grant's representation hides its tokens;
- a refresh returns a new access token where the capability refreshes;
- each stream with data pages to the end, a resumed cursor returns the same remainder, every
  record's metrics are declared for the stream, an absent value carries a closed reason and
  never doubles as a value, and the covered window is ordered;
- a rate limit answers ProviderError with a rate-limited or retryable kind;
- revocation answers "done" or "unsupported" as the capability's revocation scope says;
- a reader reads a public profile with its grant, every count with a state and a value only
  when observed, an unknown username as unavailable, and a rate limit as rate-limited or
  retryable;
- a declared webhook accepts its signed body and rejects a changed one, a declared signed
  request accepts a valid one and rejects a forged one, and a declared callback signature
  accepts the provider's query and rejects a changed code.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app.commerce.shopify_api import CallbackRejected
from app.config import Settings
from app.connectors.contracts import (
    UNAVAILABLE_REASONS,
    ConnectorProvider,
    ErrorKind,
    ProviderError,
    TokenGrant,
    WebhookRejected,
)
from app.connectors.manifest import BY_PROVIDER, MANIFESTS, ProviderManifest
from app.models.connectors import PROVIDERS
from app.privacy.providers import rule
from app.reporting import catalog
from app.services.connectors import ACCOUNT_FORMS, pkce_challenge

REDIRECT = "https://connect.example.test/connectors/oauth/callback"
STATE = "kit-state-" + "s" * 33
VERIFIER = "v" * 64
IDENTIFIER = "abcdefghijklmnopqrstuvwxyz0123456789_"
# The providers the connection tables admit (models.connectors.PROVIDERS, HE-03).
CONSTRAINED = frozenset(re.findall(r"'([a-z0-9_]+)'", PROVIDERS))


@dataclass
class Subject:
    name: str
    provider: ConnectorProvider
    # The stand-in's consent page: approves an authorization URL and returns the code.
    consent: Callable[[str], str]
    # Prepares the stand-in to refuse the next exchange and returns the code to present.
    refuse: Callable[[], str]
    # Makes the next read answer a rate limit.
    throttle: Callable[[], None]
    # The account a connect names and the zone of its days, for named-account adapters.
    account: str | None = None
    day_zone: str | None = None
    # The streams that hold data in the stand-in, to page through.
    streams: tuple[str, ...] = ()
    # Prepares the stand-in for the next call of the named step, for stand-ins that answer
    # from a queue ("describe", "refresh", "page", "revoke").
    prepare: Mapping[str, Callable[[], None]] = field(default_factory=dict)
    # For a capability that declares webhooks: a body the stand-in accepts and the headers of
    # its validly signed delivery.
    webhook: tuple[bytes, Callable[[bytes], Mapping[str, str]]] | None = None
    # For a capability that declares signed requests: a valid and a forged signed request.
    signed_request: tuple[Callable[[], str], Callable[[], str]] | None = None
    # For a capability that declares a callback signature: the signed callback query of an
    # authorization URL.
    callback: Callable[[str], tuple[tuple[str, str], ...]] | None = None
    # For a reader (021-IG-P): a username the stand-in holds as a public account.
    public: str | None = None
    # For a forms connection (021-A3.2): a form of the granted account with ts_ref.
    forms: str | None = None
    # For a bookings connection (021-A4.1): the user URI the grant's account answers.
    bookings: str | None = None
    # For a CRM connection (021-A4.2): the location the grant answers, an opportunity and an
    # appointment the stand-in holds there, and the code of an agency-wide (Company) install,
    # whose token is refused.
    crm: tuple[str, str, str, Callable[[], str]] | None = None

    def _ready(self, step: str) -> None:
        hook = self.prepare.get(step)
        if hook is not None:
            hook()

    def store(self) -> dict[str, str | None]:
        named = self.provider.capability.named_account
        return {"account": self.account} if named in ("shop", "store_url") else {}

    def reading(self) -> dict[str, str | None]:
        capability = self.provider.capability
        arguments: dict[str, str | None] = {}
        if capability.named_account is not None:
            arguments["account"] = self.account
        if capability.connection_day_zone:
            arguments["day_zone"] = self.day_zone
        return arguments


# ---------------------------------------------------------------- declaration checks --


def check_manifest_entry(entry: ProviderManifest, settings: Settings) -> None:
    assert set(entry.provider) <= set(IDENTIFIER) and 1 <= len(entry.provider) <= 32
    assert entry.provider[0].isalpha()
    assert entry.provider in CONSTRAINED, "add the provider to the connection constraints (HE-03)"
    capability = entry.capability(settings)
    assert capability.provider == entry.provider
    if entry.switch(settings):
        assert entry.build(settings).capability == capability
    assert entry.synthetic == entry.provider.startswith("synthetic")
    assert entry.synthetic == (not entry.rules)
    for name in entry.rules:
        rule(name)  # an unknown rule raises
    if entry.lane == "guided":
        assert capability.named_account is not None
    if capability.named_account is not None:
        assert capability.named_account in ACCOUNT_FORMS
        assert entry.lane == "guided"
    assert capability.pkce in {"S256", None}
    assert capability.revocation_scope in {"token", "grant", "account", "unsupported"}
    streams = {spec.name for spec in capability.stream_specs()}
    for spec in capability.stream_specs():
        assert spec.history_days >= 1 and spec.overlap_days >= 0
    for metric in capability.metrics:
        assert metric.streams is None or set(metric.streams) <= streams, metric.name
    if entry.family == "conversions":
        assert capability.delivery and not streams
    if entry.family == "commerce":
        assert {spec.storage for spec in capability.stream_specs()} == {"commerce"}
    if entry.family == "advertising":
        assert {spec.storage for spec in capability.stream_specs()} == {"advertising"}
    assert capability.reader == (entry.family == "public")
    assert capability.intake == (entry.family in {"forms", "bookings", "crm"})
    if capability.intake:
        assert not streams and not capability.delivery and not capability.reader
        assert capability.named_account is None and capability.refresh
    if capability.reader:
        assert not streams and not capability.delivery and capability.named_account is None


def check_twin(entry: ProviderManifest, settings: Settings) -> None:
    if entry.synthetic:
        return
    assert entry.twin is not None, "every live provider has a synthetic twin (HE-04)"
    twin = BY_PROVIDER[entry.twin]
    assert twin.synthetic
    assert (twin.family, twin.lane, twin.account_types) == (
        entry.family,
        entry.lane,
        entry.account_types,
    )
    live, stand_in = entry.capability(settings), twin.capability(settings)
    assert (stand_in.named_account, stand_in.agent_disclosure) == (
        live.named_account,
        live.agent_disclosure,
    )
    assert [spec.name for spec in stand_in.stream_specs()] == [
        spec.name for spec in live.stream_specs()
    ]
    for spec in live.stream_specs():
        assert {item.name for item in stand_in.stream_metrics(spec.name)} == {
            item.name for item in live.stream_metrics(spec.name)
        }, spec.name


def check_reporting(entry: ProviderManifest, settings: Settings) -> None:
    family = catalog.family_of(entry.provider)
    if entry.family != "social":
        assert family is None
        return
    assert family is not None, "a social provider needs its reporting family (016-A)"
    capability = entry.capability(settings)
    for spec in capability.stream_specs():
        entries = {item.metric for item in catalog.stream_entries(family.name, spec.name)}
        declared = {metric.name for metric in capability.stream_metrics(spec.name)}
        assert declared == entries, (entry.provider, spec.name, declared ^ entries)


def declaration_checks(entry: ProviderManifest, settings: Settings) -> None:
    check_manifest_entry(entry, settings)
    check_twin(entry, settings)
    check_reporting(entry, settings)


# ------------------------------------------------------------------- behavior checks --


def authorize(subject: Subject) -> str:
    capability = subject.provider.capability
    return subject.provider.authorization_url(
        state=STATE,
        code_challenge=pkce_challenge(VERIFIER) if capability.pkce else None,
        redirect_uri=REDIRECT,
        scopes=capability.scopes,
        **subject.store(),
    )


def grant(subject: Subject) -> TokenGrant:
    code = subject.consent(authorize(subject))
    return subject.provider.exchange(
        code=code,
        code_verifier=VERIFIER if subject.provider.capability.pkce else None,
        redirect_uri=REDIRECT,
        **subject.store(),
    )


def check_authorization_url(subject: Subject) -> None:
    query = parse_qs(urlsplit(authorize(subject)).query)
    if subject.provider.capability.key_delivery:
        # 021-B1.2: the store posts the key to Connect's key route and returns the browser to
        # the callback with the state as user_id (WooCommerce's /wc-auth/v1/authorize).
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(REDIRECT))
        assert query.get("user_id") == [STATE]
        assert query.get("return_url") == [REDIRECT]
        assert query.get("callback_url") == [origin + "/connectors/woocommerce/keys"]
        assert query.get("scope") == list(subject.provider.capability.scopes)
        assert "code_challenge" not in query and "state" not in query
        return
    assert query.get("state") == [STATE]
    assert query.get("redirect_uri") == [REDIRECT]
    if subject.provider.capability.pkce:
        assert query.get("code_challenge") == [pkce_challenge(VERIFIER)]
        assert query.get("code_challenge_method") == ["S256"]
    else:
        assert "code_challenge" not in query


def check_refused_code(subject: Subject) -> None:
    code = subject.refuse()
    with pytest.raises(ProviderError):
        subject.provider.exchange(
            code=code,
            code_verifier=VERIFIER if subject.provider.capability.pkce else None,
            redirect_uri=REDIRECT,
            **subject.store(),
        )


def check_grant(subject: Subject) -> TokenGrant:
    capability = subject.provider.capability
    granted = grant(subject)
    assert granted.access_token and granted.refusal is None
    if capability.named_account is None:
        assert granted.external_account_id
    else:
        # A named-account adapter describes the account the connect named with the new grant
        # (014, D2); the runtime keeps that account.
        subject._ready("describe")
        snapshot = subject.provider.describe_account(granted.access_token, subject.account or "")
        assert snapshot.account_id == subject.account
    if capability.require_all_scopes:
        assert set(capability.scopes) <= set(granted.scopes)
    shown = repr(granted)
    assert granted.access_token not in shown
    if granted.refresh_token:
        assert granted.refresh_token not in shown
    return granted


def check_refresh(subject: Subject, granted: TokenGrant) -> None:
    capability = subject.provider.capability
    if not capability.refresh:
        return
    presented = (
        granted.refresh_token
        if capability.refresh_mode == "refresh_token"
        else granted.access_token
    )
    assert presented, "a refreshing capability needs a token to present"
    subject._ready("refresh")
    renewed = subject.provider.refresh(presented, **subject.store())
    assert renewed.access_token


def _pages(subject: Subject, token: str, stream: str, cursor: str | None = None) -> list:
    pages = []
    for _ in range(50):
        subject._ready("page")
        page = subject.provider.fetch_page(token, stream=stream, cursor=cursor, **subject.reading())
        pages.append(page)
        cursor = page.next_cursor
        if cursor is None:
            return pages
    raise AssertionError(f"{stream} did not end within 50 pages")


def check_paging(subject: Subject, granted: TokenGrant) -> None:
    capability = subject.provider.capability
    for stream in subject.streams:
        assert capability.stream_spec(stream) is not None or stream == capability.stream
        declared = {metric.name for metric in capability.stream_metrics(stream)}
        pages = _pages(subject, granted.access_token, stream)
        records = [record for page in pages for record in page.records]
        assert records, f"the stand-in holds no {stream} data"
        for record in records:
            assert set(record.metrics) <= declared, (stream, set(record.metrics) - declared)
            assert set(record.unavailable) <= declared
            assert set(record.unavailable.values()) <= UNAVAILABLE_REASONS
            assert not set(record.metrics) & set(record.unavailable)
        for page in pages:
            if page.covered_from is not None and page.complete_through is not None:
                assert page.covered_from <= page.complete_through
        if len(pages) > 1 and pages[0].next_cursor is not None:
            resumed = _pages(subject, granted.access_token, stream, pages[0].next_cursor)
            remainder = [record.provider_object_id for page in pages[1:] for record in page.records]
            again = [record.provider_object_id for page in resumed for record in page.records]
            assert again == remainder, f"a resumed {stream} cursor changed the remainder"


def check_rate_limit(subject: Subject, granted: TokenGrant) -> None:
    stream = subject.streams[0] if subject.streams else None
    if stream is None:
        return
    subject.throttle()
    with pytest.raises(ProviderError) as raised:
        subject.provider.fetch_page(granted.access_token, stream=stream, **subject.reading())
    assert raised.value.kind in {ErrorKind.RATE_LIMITED, ErrorKind.RETRYABLE}


def _count_ok(count) -> bool:
    return count.state in {"observed", "hidden", "not_returned"} and (
        (count.value is None) == (count.state != "observed")
    )


def check_reader(subject: Subject, granted: TokenGrant) -> None:
    if not subject.provider.capability.reader:
        assert subject.public is None
        return
    assert subject.public is not None, "a reader needs a public account to read"
    provider, account = subject.provider, granted.external_account_id
    found = provider.discover(granted.access_token, account, subject.public)
    assert found.state == "observed" and found.account_id
    assert all(_count_ok(item) for item in (found.followers, found.follows, found.media_count))
    assert 1 <= len(found.media) <= 25
    for media in found.media:
        assert media.media_id.isdigit()
        assert all(_count_ok(item) for item in (media.likes, media.comments, media.views))
        if media.product_type != "REELS":
            assert media.views.state == "not_returned"
    missing = provider.discover(granted.access_token, account, "kit.no_such_account")
    assert missing.state == "unavailable" and not missing.media
    subject.throttle()
    with pytest.raises(ProviderError) as raised:
        provider.discover(granted.access_token, account, subject.public)
    assert raised.value.kind in {ErrorKind.RATE_LIMITED, ErrorKind.RETRYABLE}


# 021-A3.2: a forms connection lists its account's forms, reads one form's hidden fields and
# region, and registers then removes a webhook on it; a throttle surfaces as an error.
def check_forms(subject: Subject, granted: TokenGrant) -> None:
    if (
        not subject.provider.capability.intake
        or subject.bookings is not None
        or subject.crm is not None
    ):
        assert subject.forms is None
        return
    assert subject.forms is not None, "a forms connection needs a form to read"
    provider, token = subject.provider, granted.access_token
    listed = provider.list_forms(token)
    assert subject.forms in {item.form_id for item in listed}
    detail = provider.form(token, subject.forms)
    assert detail is not None and "ts_ref" in detail.hidden and detail.region == "default"
    assert provider.form(token, "kitNoSuchForm") is None
    tag = "connect-" + "a" * 32
    url = "https://hooks.example.test/integrations/typeform/isk_" + "k" * 43
    provider.put_webhook(token, subject.forms, tag, url, "whsec_" + "s" * 43)
    assert provider.delete_webhook(token, subject.forms, tag) is True
    assert provider.delete_webhook(token, subject.forms, tag) is True
    subject.throttle()
    with pytest.raises(ProviderError) as raised:
        provider.list_forms(token)
    assert raised.value.kind in {ErrorKind.RATE_LIMITED, ErrorKind.RETRYABLE}


# 021-A4.1: a bookings connection answers its user, creates a subscription for that user once
# per URL and deletes it again; a throttle surfaces as an error.
def check_bookings(subject: Subject, granted: TokenGrant) -> None:
    if subject.bookings is None:
        return
    assert subject.provider.capability.intake and subject.forms is None
    provider, token = subject.provider, granted.access_token
    user = provider.current_user(token)
    assert user.user_uri == subject.bookings
    url = "https://hooks.example.test/integrations/calendly/isk_" + "k" * 43
    subscription = provider.create_subscription(token, user, url, "whsec_" + "s" * 43)
    with pytest.raises(ProviderError) as raised:
        provider.create_subscription(token, user, url, "whsec_" + "t" * 43)
    assert raised.value.provider_code == "subscription_exists"
    assert provider.delete_subscription(token, subscription) is True
    assert provider.delete_subscription(token, subscription) is True
    subject.throttle()
    with pytest.raises(ProviderError) as raised:
        provider.current_user(token)
    assert raised.value.kind in {ErrorKind.RATE_LIMITED, ErrorKind.RETRYABLE}


# 021-A4.2: a CRM connection answers one location, refuses an agency-wide install, reads the
# opportunity and appointment a webhook names (None when they no longer exist) and surfaces a
# throttle as an error.
def check_crm(subject: Subject, granted: TokenGrant) -> None:
    if subject.crm is None:
        return
    assert subject.provider.capability.intake and subject.forms is subject.bookings is None
    location, opportunity, appointment, company = subject.crm
    assert (granted.external_account_id, granted.account_kind) == (location, "location")
    provider, token = subject.provider, granted.access_token
    refused = provider.exchange(code=company(), code_verifier=None, redirect_uri=REDIRECT)
    assert refused.refusal == "location_required" and not refused.external_account_id
    found = provider.opportunity(token, opportunity)
    assert found is not None and found.opportunity_id == opportunity
    assert found.location_id in (None, location) and found.pipeline_id and found.stage_id
    booked = provider.appointment(token, appointment)
    assert booked is not None and booked.appointment_id == appointment
    assert booked.location_id in (None, location)
    assert provider.opportunity(token, "KitMissing000000001") is None
    assert provider.appointment(token, "KitMissing000000001") is None
    subject.throttle()
    with pytest.raises(ProviderError) as raised:
        provider.opportunity(token, opportunity)
    assert raised.value.kind in {ErrorKind.RATE_LIMITED, ErrorKind.RETRYABLE}


def check_revocation(subject: Subject, granted: TokenGrant) -> None:
    capability = subject.provider.capability
    subject._ready("revoke")
    outcome = subject.provider.revoke(granted.access_token, "access_token", **subject.store())
    if capability.revocation_scope == "unsupported":
        assert outcome == "unsupported"
    else:
        assert outcome == "done"


def check_webhooks(subject: Subject) -> None:
    declared = subject.provider.capability.webhooks
    assert (subject.webhook is not None) == declared, "a declared webhook needs its check"
    if subject.webhook is None:
        return
    body, sign = subject.webhook
    headers = sign(body)
    delivery = subject.provider.verify_webhook(headers, body, datetime.now(UTC))
    assert delivery.event_id
    with pytest.raises(WebhookRejected):
        subject.provider.verify_webhook(headers, body + b" ", datetime.now(UTC))


def check_signed_requests(subject: Subject) -> None:
    declared = subject.provider.capability.signed_requests
    assert (subject.signed_request is not None) == declared, "a declared request needs its check"
    if subject.signed_request is None:
        return
    valid, forged = subject.signed_request
    request = subject.provider.verify_signed_request(valid(), datetime.now(UTC))
    assert request.external_account_id
    with pytest.raises(WebhookRejected):
        subject.provider.verify_signed_request(forged(), datetime.now(UTC))


def check_callback(subject: Subject) -> None:
    declared = subject.provider.capability.callback_signature
    assert (subject.callback is not None) == declared, "a declared callback needs its check"
    if subject.callback is None:
        return
    query = subject.callback(authorize(subject))
    subject.provider.verify_callback(query, subject.account or "")
    tampered = tuple((key, value + "0") if key == "code" else (key, value) for key, value in query)
    with pytest.raises((CallbackRejected, ProviderError)):
        subject.provider.verify_callback(tampered, subject.account or "")


def behavior_checks(subject: Subject) -> None:
    check_authorization_url(subject)
    check_webhooks(subject)
    check_signed_requests(subject)
    check_callback(subject)
    check_refused_code(subject)
    granted = check_grant(subject)
    check_paging(subject, granted)
    check_rate_limit(subject, granted)
    check_reader(subject, granted)
    check_forms(subject, granted)
    check_bookings(subject, granted)
    check_crm(subject, granted)
    check_refresh(subject, granted)
    check_revocation(subject, check_grant(subject))


def manifest_ids() -> list[str]:
    return [entry.provider for entry in MANIFESTS]
