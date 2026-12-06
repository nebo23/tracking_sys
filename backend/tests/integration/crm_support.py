"""Keyed CRM deal IDs for the integration tests (021 W4, D-138 4.9).

A deal received since migration 0047 is stored by deal_key, the keyed digest of its ID under the
client's matching key, and its plain ID is not stored. These helpers compute the key of a known
synthetic ID. The domain is written here rather than imported, so a change of the service's domain
fails the tests. They read the client's existing matching key and never create one, so a test that
asks before any deal arrived fails instead of creating state.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import CrmDeal, IntegrationSource
from app.privacy.deletion import keyed_identifier
from app.services.identity import matching_key

DEAL_DOMAIN = "crm_deal:v1"


def deal_key_of(engine: Engine, settings: Settings, source_id: UUID | str, deal_id: str) -> str:
    keyring = settings.token_keys()
    assert keyring is not None, "the test settings carry no token keyring"
    with Session(engine) as session:
        source = session.get(IntegrationSource, UUID(str(source_id)))
        assert source is not None, "unknown integration source"
        secret = matching_key(session, keyring, source.agency_id, source.client_id, create=False)
        assert secret is not None, "the client has no matching key yet"
        return keyed_identifier(secret, DEAL_DOMAIN, source.client_id, "deal", deal_id).hex()


def deal_of(engine: Engine, settings: Settings, source_id: UUID | str, deal_id: str) -> CrmDeal:
    key = deal_key_of(engine, settings, source_id, deal_id)
    with Session(engine, expire_on_commit=False) as session:
        return session.scalars(
            select(CrmDeal).where(
                CrmDeal.source_id == UUID(str(source_id)), CrmDeal.deal_key == key
            )
        ).one()
