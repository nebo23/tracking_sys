"""WooCommerce key delivery, webhook secret and webhook receipt (specification 021-B1.2).

The fact sheet (specs/021-growth-backlog/fact-sheet-021-b1-2-woocommerce.md, section 7) sets the
three paths that the 009 runtime does not already provide:

- hold_key: WooCommerce posts the key it created for a request to POST /connectors/woocommerce/keys.
  The key is accepted only once, under a row lock, for an unexpired and unused request of a
  registered key-delivery provider, sealed to that request and held until the browser returns
  (app.services.connectors.complete_authorization). Every refusal answers 400, so WooCommerce
  deletes the key. expire_held_keys destroys the key of a request whose browser never returned.
- WebhookAdmin: an Owner or Admin issues the connection's webhook secret (letters and digits,
  shown once, kind webhook_signing), replacing the previous one at once, or removes it. Both are
  audited. A reconnect destroys every secret of the connection, this one included.
- receive_webhook: a delivery to POST /connectors/webhooks/woocommerce/{connection_id} is
  verified with the base64 HMAC-SHA256 of the raw body under that connection's live secret. A
  verified order topic brings the orders stream's incremental run forward (an open run absorbs
  it); the payload is never read or stored. The unsigned ping is answered without effect.
"""

import secrets
import string
from collections.abc import Mapping
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Engine, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.commerce import woocommerce_api
from app.config import Settings
from app.connectors.contracts import ConnectorProvider
from app.models import (
    Agency,
    ClientWorkspace,
    ConnectorConnection,
    ConnectorOAuthTransaction,
    ConnectorSyncRun,
    ConnectorTokenSecret,
)
from app.models.connectors import KEY_DELIVERY_PROVIDERS
from app.privacy.token_secrets import seal
from app.security import digest, now_utc
from app.services.connectors import (
    HELD,
    ConnectorAdmin,
    ConnectorError,
    _destroy,
    _held_context,
    _new_secret,
    _next_version,
    _open,
    require_keys,
    stream_names,
)

SECRET_ALPHABET = string.ascii_letters + string.digits
SECRET_LENGTH = 40
WEBHOOK_KIND = "webhook_signing"


def key_delivery_registered(registry: Mapping[str, ConnectorProvider]) -> bool:
    return any(name in registry for name in KEY_DELIVERY_PROVIDERS)


# Hold the key WooCommerce posted for a request (fact sheet section 7). Raises ConnectorError
# (400) for anything but an unexpired, unused request of a registered key-delivery provider
# without a key yet; the key is committed before the caller answers 200.
def hold_key(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    body: bytes,
) -> None:
    delivery = woocommerce_api.parse_key_delivery(body)
    if delivery is None:
        raise ConnectorError("invalid_key", 400)
    keyring = require_keys(settings)
    with Session(engine) as session, session.begin():
        item = session.scalar(
            select(ConnectorOAuthTransaction)
            .where(ConnectorOAuthTransaction.state_digest == digest(delivery.state))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            item is None
            or item.provider not in KEY_DELIVERY_PROVIDERS
            or item.provider not in registry
            or item.consumed_at is not None
            or item.expires_at <= now_utc()
            or item.held_kek_id is not None
        ):
            raise ConnectorError("invalid_key", 400)
        sealed = seal(keyring, delivery.credential, _held_context(item))
        item.held_kek_id, item.held_wrap_nonce = sealed.kek_id, sealed.wrap_nonce
        item.held_wrapped_dek, item.held_nonce = sealed.wrapped_dek, sealed.nonce
        item.held_ciphertext = sealed.ciphertext


# Destroy the held key of every request that expired before its browser returned. Returns the
# number of keys destroyed.
def expire_held_keys(engine: Engine, now: datetime | None = None) -> int:
    with Session(engine) as session, session.begin():
        result = session.execute(
            update(ConnectorOAuthTransaction)
            .where(
                ConnectorOAuthTransaction.held_kek_id.is_not(None),
                ConnectorOAuthTransaction.expires_at <= (now or now_utc()),
            )
            .values(**dict.fromkeys(HELD))
        )
    return result.rowcount


def _live_webhook_secret(session: Session, connection_id: UUID) -> ConnectorTokenSecret | None:
    return session.scalar(
        select(ConnectorTokenSecret)
        .where(
            ConnectorTokenSecret.connection_id == connection_id,
            ConnectorTokenSecret.kind == WEBHOOK_KIND,
            ConnectorTokenSecret.status != "destroyed",
        )
        .execution_options(populate_existing=True)
    )


def webhook_secret_set(session: Session, connection_id: UUID) -> bool:
    row = _live_webhook_secret(session, connection_id)
    return row is not None and row.status == "active"


class WebhookAdmin(ConnectorAdmin):
    def _store(self, agency_id: UUID, client_id: UUID, connection_id: UUID) -> ConnectorConnection:
        self._manager(agency_id, write=True)
        self._client(agency_id, client_id, active=True)
        connection = self._connection(agency_id, client_id, connection_id)
        if connection.provider not in KEY_DELIVERY_PROVIDERS:
            raise ConnectorError("not_found", 404)
        if connection.status != "active":
            raise ConnectorError("connection_not_active", 409)
        return connection

    # Issue a new webhook secret, replacing the live one at once. Returns it, shown only now.
    def replace_secret(self, agency_id: UUID, client_id: UUID, connection_id: UUID) -> str:
        connection = self._store(agency_id, client_id, connection_id)
        keyring = require_keys(self.settings)
        now = now_utc()
        previous = _live_webhook_secret(self.session, connection.id)
        if previous is not None:
            _destroy(previous, now, "not_required")
            self.session.flush()
        value = "".join(secrets.choice(SECRET_ALPHABET) for _ in range(SECRET_LENGTH))
        row = _new_secret(
            keyring,
            connection,
            WEBHOOK_KIND,
            _next_version(self.session, connection.id, WEBHOOK_KIND),
            value,
            None,
            now,
        )
        # Nothing to revoke at the store: the secret is Connect's own.
        row.revocation = "not_required"
        self.session.add(row)
        self._audit(
            agency_id, "connector.webhook_secret_replaced", "connection", connection.id, client_id
        )
        self.session.flush()
        return value

    def remove_secret(self, agency_id: UUID, client_id: UUID, connection_id: UUID) -> None:
        connection = self._store(agency_id, client_id, connection_id)
        previous = _live_webhook_secret(self.session, connection.id)
        if previous is None:
            return
        _destroy(previous, now_utc(), "not_required")
        self._audit(
            agency_id, "connector.webhook_secret_removed", "connection", connection.id, client_id
        )
        self.session.flush()


# Receive one WooCommerce webhook delivery for a connection. Returns "ping", "ignored" or
# "accepted"; raises ConnectorError(401) when the signature is not that connection's.
def receive_webhook(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    connection_id: UUID,
    headers: Mapping[str, str],
    body: bytes,
    now: datetime | None = None,
) -> str:
    if woocommerce_api.is_ping(headers, body):
        return "ping"
    lowered = {name.lower(): value for name, value in headers.items()}
    keyring = require_keys(settings)
    with Session(engine, expire_on_commit=False) as session, session.begin():
        connection = session.get(ConnectorConnection, connection_id)
        row = _live_webhook_secret(session, connection_id)
        if (
            connection is None
            or connection.provider not in KEY_DELIVERY_PROVIDERS
            or connection.provider not in registry
            or row is None
            or row.status != "active"
            or not woocommerce_api.verify_signature(
                body, lowered.get("x-wc-webhook-signature"), _open(keyring, row)
            )
        ):
            raise ConnectorError("signature_invalid", 401)
        if lowered.get("x-wc-webhook-topic") not in woocommerce_api.TOPICS:
            return "ignored"
        streams = stream_names(registry[connection.provider])
        # A shared lock orders this with a concurrent disconnect, as for 009-D deliveries.
        target = session.scalar(
            select(ConnectorConnection)
            .join(Agency, Agency.id == ConnectorConnection.agency_id)
            .join(
                ClientWorkspace,
                (ClientWorkspace.agency_id == ConnectorConnection.agency_id)
                & (ClientWorkspace.id == ConnectorConnection.client_id),
            )
            .where(
                ConnectorConnection.id == connection_id,
                ConnectorConnection.status == "active",
                Agency.status == "active",
                ClientWorkspace.status == "active",
            )
            .with_for_update(of=ConnectorConnection, read=True)
        )
        if target is None:
            return "ignored"
        for stream in streams:
            session.execute(
                insert(ConnectorSyncRun)
                .values(
                    id=uuid4(),
                    agency_id=target.agency_id,
                    client_id=target.client_id,
                    connection_id=target.id,
                    connection_generation=target.generation,
                    status="queued",
                    kind="incremental",
                    stream=stream,
                    created_at=now or now_utc(),
                )
                .on_conflict_do_nothing(
                    index_elements=["connection_id", "stream"],
                    index_where=text("status IN ('queued', 'running')"),
                )
            )
    return "accepted"


__all__ = [
    "WebhookAdmin",
    "expire_held_keys",
    "hold_key",
    "key_delivery_registered",
    "receive_webhook",
    "webhook_secret_set",
]
