"""Calendly booking sources (specification 021-A4.1, D-122 WA-4).

An Owner or Admin connects a Calendly user through the connector runtime (a bookings connection
that reads no stream) and adds a Calendly source; Connect creates, for that user, a webhook
subscription of invitee.created and invitee.canceled whose URL is the source's callback and whose
signing key Connect generated and sealed. The deliveries become bookings in the 015-D booking
store, and a booking is linked to a visitor only by redeeming the continuity handoff that the
tracker sent from the Calendly embed (021-A2.2). Disabling the source deletes the subscription; a
disconnect disables the connection's sources, whose later deliveries answer 410.

The access token is read and refreshed in a transaction of its own
(app.services.typeform_forms.connection_token), so a rotated refresh token is stored before any
other step.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import cast

from sqlalchemy import Engine

from app.config import Settings
from app.connectors.calendly import BookingsApi
from app.connectors.contracts import ConnectorProvider, ProviderError
from app.models import IntegrationSource
from app.models.connectors import BOOKINGS_PROVIDERS
from app.services.integrations import IntegrationError
from app.services.typeform_forms import _failure, connection_token, webhook_url


def _api(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    source: IntegrationSource,
    now: datetime,
) -> tuple[BookingsApi, str]:
    assert source.connection_id is not None
    provider, token = connection_token(
        engine,
        settings,
        registry,
        source.agency_id,
        source.client_id,
        source.connection_id,
        now,
        providers=BOOKINGS_PROVIDERS,
    )
    return cast(BookingsApi, provider), token


# Create the source's subscription for the connected user and keep its UUID on the source.
def register_subscription(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    source: IntegrationSource,
    signing_key: str,
    now: datetime,
) -> str:
    url = webhook_url(settings, source)
    provider, token = _api(engine, settings, registry, source, now)
    # A source turned on again first deletes the subscription it had, if Calendly still has it,
    # since Calendly refuses a second subscription with the same URL (409). This is best effort:
    # a subscription that is still there then answers 409 below.
    if source.provider_ref is not None:
        try:
            provider.delete_subscription(token, source.provider_ref)
        except ProviderError:
            pass
    try:
        user = provider.current_user(token)
        subscription = provider.create_subscription(token, user, url, signing_key)
    except ProviderError as error:
        if error.provider_code == "subscription_exists":
            raise IntegrationError("subscription_exists", 409) from None
        raise _failure(error) from None
    source.provider_ref = subscription
    return subscription


# Delete the source's subscription, best effort: True when it is gone. A failure leaves it, and
# the next delivery to the disabled source answers 410.
def remove_subscription(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    source: IntegrationSource,
    now: datetime,
) -> bool:
    if source.connection_id is None or source.provider_ref is None:
        return True
    try:
        provider, token = _api(engine, settings, registry, source, now)
        return provider.delete_subscription(token, source.provider_ref)
    except (IntegrationError, ProviderError):
        return False
