"""Typeform form sources (specification 021-A3.2, D-122 WA-2).

An Owner or Admin connects a Typeform account through the connector runtime (a forms connection
that reads no stream), picks one of its forms, and Connect registers on that form a webhook whose
URL is the new Typeform source's callback and whose secret Connect generated and sealed. The
submissions then arrive on the source and become leads only through the hidden ts_ref one-time
reference (021-A3.0). Disabling the source removes the webhook; a disconnect disables the
connection's sources, and a delivery to a disabled source answers 410, so Typeform turns the
webhook off. No answer, email, token or reference is stored.

The connection's access token is read, and refreshed when it ends within REFRESH_MARGIN, in a
transaction of its own that holds the connection row and commits before any other step, so a
rotated refresh token is never lost when the request later fails, and two refreshes in this
process never race. The worker's authorization check (app.services.connectors) refreshes a token
unused for five days.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.connectors.contracts import ConnectorProvider, ErrorKind, ProviderError
from app.connectors.typeform import FormDetail, FormsApi
from app.models import ConnectorConnection, IntegrationSource
from app.models.connectors import FORMS_PROVIDERS
from app.services.collection import require_token_keys
from app.services.integrations import IntegrationError, callback_path

REFERENCE_FIELD = "ts_ref"
# A token that ends within this margin is refreshed before a call.
REFRESH_MARGIN = timedelta(minutes=5)


@dataclass(frozen=True)
class FormChoice:
    form_id: str
    title: str | None


@dataclass(frozen=True)
class Registered:
    detail: FormDetail
    hidden_field: bool


def webhook_tag(source: IntegrationSource) -> str:
    return f"connect-{source.id.hex}"


def webhook_url(settings: Settings, source: IntegrationSource) -> str:
    origin = settings.integrations_public_origin
    if not origin:
        raise IntegrationError("public_origin_missing", 503)
    return origin + callback_path(source)


# A provider failure as the answer of an interactive request: an ended authorization needs a
# reconnect (the connection is marked in its own transaction), a throttle or outage is temporary.
def _failure(error: ProviderError) -> IntegrationError:
    if error.kind is ErrorKind.UNAUTHORIZED:
        return IntegrationError("connection_reconnect_required", 409)
    if error.kind is ErrorKind.FORBIDDEN:
        return IntegrationError("provider_refused", 409)
    if error.kind is ErrorKind.PERMANENT:
        return IntegrationError("provider_refused", 422)
    return IntegrationError("provider_unavailable", 503)


def _mark_reconnect(engine: Engine, connection_id: UUID, generation: int, now: datetime) -> None:
    from app.services.connectors import _locked_connection, _mark_reconnect_required

    with Session(engine) as session, session.begin():
        connection = _locked_connection(session, connection_id)
        _mark_reconnect_required(session, connection, generation, "credential_expired", now)


# The forms provider of an active forms connection of the client and its usable access token,
# refreshed and committed first when it ends within the margin.
def connection_token(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    now: datetime,
    *,
    providers: tuple[str, ...] = FORMS_PROVIDERS,
) -> tuple[FormsApi, str]:
    """The intake connection's provider and access token; providers names the family that the
    caller accepts (Typeform forms by default, Calendly bookings for 021-A4.1)."""
    from app.services.connectors import _live_secrets, _open, _store_refreshed

    keyring = require_token_keys(settings)
    generation = None
    with Session(engine) as session, session.begin():
        connection = session.scalar(
            select(ConnectorConnection)
            .where(
                ConnectorConnection.agency_id == agency_id,
                ConnectorConnection.client_id == client_id,
                ConnectorConnection.id == connection_id,
            )
            # FOR NO KEY UPDATE: the request that creates a source holds the KEY SHARE lock of
            # its foreign key to this row, which FOR UPDATE would wait for.
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        if connection is None or connection.provider not in providers:
            raise IntegrationError("connection_not_found", 404)
        if connection.status != "active":
            raise IntegrationError("connection_inactive", 409)
        provider = registry.get(connection.provider)
        if provider is None:
            raise IntegrationError("integration_unavailable", 503)
        secrets = {row.kind: row for row in _live_secrets(session, connection.id)}
        access, refresh = secrets.get("access_token"), secrets.get("refresh_token")
        if access is None or access.status != "active":
            raise IntegrationError("connection_reconnect_required", 409)
        expires = access.provider_expires_at
        if expires is None or expires > now + REFRESH_MARGIN:
            return cast(FormsApi, provider), _open(keyring, access)
        generation = connection.generation
        if refresh is not None:
            held = _open(keyring, refresh)
            try:
                grant = provider.refresh(held)
            except ProviderError as error:
                if error.kind is not ErrorKind.UNAUTHORIZED:
                    raise _failure(error) from None
            else:
                _store_refreshed(session, keyring, connection, access, grant, held, now)
                return cast(FormsApi, provider), grant.access_token
    _mark_reconnect(engine, connection_id, generation, now)
    raise IntegrationError("connection_reconnect_required", 409)


def list_forms(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    now: datetime,
) -> list[FormChoice]:
    provider, token = connection_token(
        engine, settings, registry, agency_id, client_id, connection_id, now
    )
    try:
        found = provider.list_forms(token)
    except ProviderError as error:
        raise _failure(error) from None
    return [FormChoice(item.form_id, item.title) for item in found]


# Check the chosen form and register the source's webhook on it with its secret. The form must
# belong to the connected account and not be in the EU Responses Data Center; a form without the
# hidden field ts_ref is accepted with a warning, because its responses then link no visitor.
def register_webhook(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    source: IntegrationSource,
    secret: str,
    now: datetime,
) -> Registered:
    assert source.connection_id is not None and source.provider_ref is not None
    url = webhook_url(settings, source)
    provider, token = connection_token(
        engine, settings, registry, source.agency_id, source.client_id, source.connection_id, now
    )
    try:
        detail = provider.form(token, source.provider_ref)
        if detail is None:
            raise IntegrationError("form_not_found", 422)
        if detail.region != "default":
            raise IntegrationError("region_unsupported", 422)
        provider.put_webhook(token, source.provider_ref, webhook_tag(source), url, secret)
    except ProviderError as error:
        raise _failure(error) from None
    return Registered(detail, REFERENCE_FIELD in detail.hidden)


# Remove the source's webhook, best effort: True when it is gone. A missing authorization or a
# provider failure leaves it, and the next delivery to the disabled source answers 410, which
# makes Typeform turn it off.
def remove_webhook(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    source: IntegrationSource,
    now: datetime,
) -> bool:
    if source.connection_id is None or source.provider_ref is None:
        return True
    try:
        provider, token = connection_token(
            engine,
            settings,
            registry,
            source.agency_id,
            source.client_id,
            source.connection_id,
            now,
        )
        return provider.delete_webhook(token, source.provider_ref, webhook_tag(source))
    except (IntegrationError, ProviderError):
        return False


# A disconnect (any reason) disables the forms sources of the connection in its transaction.
def disable_connection_sources(session: Session, connection_id: UUID, now: datetime) -> int:
    return session.execute(
        update(IntegrationSource)
        .where(
            IntegrationSource.connection_id == connection_id,
            IntegrationSource.status == "active",
        )
        .values(status="disabled", updated_at=now)
    ).rowcount


# Whether a public key names a source of this kind (Typeform, or Calendly for 021-A4.1) that
# exists but no longer takes deliveries.
def retired_source(session: Session, public_key: str, kind: str = "typeform") -> bool:
    return (
        session.scalar(
            select(IntegrationSource.id).where(
                IntegrationSource.public_key == public_key,
                IntegrationSource.kind == kind,
            )
        )
        is not None
    )
