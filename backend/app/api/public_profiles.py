"""Instagram public-profile routes (specification 021-IG-P, D-122 IP-7).

Readers with client:read list a client's tracked public profiles with the reader's state and
read one profile's daily counts and recent posts. An Owner or Admin session adds a public
Business or Creator account by its username, removes one (with all its data at once) and asks
for one more read per profile per hour. Every count carries its state (observed, hidden or
not_returned); a missing count is null, never zero. The data is public data from Instagram,
not insights of a connected account.
"""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field

from app.api.dependencies import BrowserDep, ReaderDep, SessionDep
from app.api.schemas import ErrorResponse, Input, Output
from app.services import public_profiles as service
from app.services.access import Principal, resolve_scope

router = APIRouter(tags=["Public profiles"])

Username = Annotated[str, Field(min_length=1, max_length=30, pattern=r"^[A-Za-z0-9._]{1,30}$")]
MetricState = Literal["observed", "hidden", "not_returned"]


class PublicCount(Output):
    value: int | None
    state: MetricState


class PublicAccountDay(Output):
    observed_on: date
    observed_at: datetime
    followers: PublicCount
    follows: PublicCount
    media: PublicCount


class PublicProfileActions(Output):
    read: bool
    remove: bool


class PublicProfileItem(Output):
    id: UUID
    platform: Literal["instagram"]
    username: str
    state: Literal[
        "pending", "active", "unavailable", "reader_missing", "reader_reconnect_required"
    ]
    added_at: datetime
    last_read_at: datetime | None
    last_outcome: (
        Literal[
            "observed", "unavailable", "reader_missing", "reader_reconnect", "deferred", "failed"
        ]
        | None
    )
    next_read_at: datetime
    read_available_at: datetime | None
    latest: PublicAccountDay | None
    actions: PublicProfileActions


class PublicReader(Output):
    state: Literal["connected", "missing", "reconnect_required"]
    connection_id: UUID | None
    account: str | None


class PublicProfileLimits(Output):
    client: int
    agency: int
    agency_used: int | None


class PublicProfileList(Output):
    reader: PublicReader
    limits: PublicProfileLimits
    profiles: list[PublicProfileItem]


class PublicMediaItem(Output):
    media_id: str
    media_type: Literal["IMAGE", "VIDEO", "CAROUSEL_ALBUM"] | None
    product_type: Literal["AD", "FEED", "STORY", "REELS"] | None
    published_at: datetime | None
    permalink: str | None
    observed_on: date | None
    likes: PublicCount
    comments: PublicCount
    views: PublicCount


class PublicProfileDetail(Output):
    profile: PublicProfileItem
    days: list[PublicAccountDay]
    media: list[PublicMediaItem]


class PublicProfileInput(Input):
    platform: Literal["instagram"]
    username: Username


REFUSALS: dict[int | str, dict[str, object]] = {
    404: {"model": ErrorResponse, "description": "profile_not_found."},
    409: {
        "model": ErrorResponse,
        "description": "profile_exists, profile_limit_reached, reader_missing or "
        "reader_reconnect_required.",
    },
    429: {"model": ErrorResponse, "description": "read_too_soon, with Retry-After."},
}


@router.get(
    "/agencies/{agency_id}/clients/{client_id}/public-profiles",
    response_model=PublicProfileList,
)
def list_public_profiles(
    agency_id: UUID,
    client_id: UUID,
    request: Request,
    session: SessionDep,
    principal: ReaderDep,
) -> PublicProfileList:
    access = resolve_scope(session, principal, agency_id, client_id, "client:read")
    found = service.list_profiles(session, request.app.state.connector_providers, access)
    return PublicProfileList.model_validate(found)


@router.post(
    "/agencies/{agency_id}/clients/{client_id}/public-profiles",
    response_model=PublicProfileItem,
    status_code=201,
    responses=REFUSALS,
)
def add_public_profile(
    agency_id: UUID,
    client_id: UUID,
    data: PublicProfileInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PublicProfileItem:
    row = service.PublicProfiles(session, browser.user.id).add(
        agency_id, client_id, platform=data.platform, username=data.username
    )
    return _profile(session, request, browser.user.id, agency_id, client_id, row.id)


@router.get(
    "/agencies/{agency_id}/clients/{client_id}/public-profiles/{profile_id}",
    response_model=PublicProfileDetail,
    responses=REFUSALS,
)
def read_public_profile(
    agency_id: UUID,
    client_id: UUID,
    profile_id: UUID,
    request: Request,
    session: SessionDep,
    principal: ReaderDep,
    days: Annotated[int, Query(ge=1, le=service.RANGE_DAYS)] = 30,
) -> PublicProfileDetail:
    access = resolve_scope(session, principal, agency_id, client_id, "client:read")
    found = service.profile_detail(
        session, request.app.state.connector_providers, access, profile_id, days
    )
    return PublicProfileDetail.model_validate(found)


@router.delete(
    "/agencies/{agency_id}/clients/{client_id}/public-profiles/{profile_id}",
    status_code=204,
    responses=REFUSALS,
)
def remove_public_profile(
    agency_id: UUID,
    client_id: UUID,
    profile_id: UUID,
    session: SessionDep,
    browser: BrowserDep,
) -> Response:
    service.PublicProfiles(session, browser.user.id).remove(agency_id, client_id, profile_id)
    return Response(status_code=204)


@router.post(
    "/agencies/{agency_id}/clients/{client_id}/public-profiles/{profile_id}/read",
    response_model=PublicProfileItem,
    status_code=202,
    responses=REFUSALS,
)
def request_public_profile_read(
    agency_id: UUID,
    client_id: UUID,
    profile_id: UUID,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PublicProfileItem:
    registry = request.app.state.connector_providers
    service.PublicProfiles(session, browser.user.id).request_read(
        agency_id, client_id, profile_id, registry
    )
    return _profile(session, request, browser.user.id, agency_id, client_id, profile_id)


# The profile as the acting user reads it after a change.
def _profile(
    session: SessionDep,
    request: Request,
    user_id: UUID,
    agency_id: UUID,
    client_id: UUID,
    profile_id: UUID,
) -> PublicProfileItem:
    access = resolve_scope(session, Principal("user", user_id), agency_id, client_id, "client:read")
    view = service.profile_item(session, request.app.state.connector_providers, access, profile_id)
    return PublicProfileItem.model_validate(view)
