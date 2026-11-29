"""Explicit request/response allowlists prevent credential material from escaping."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.security import normalize_email
from app.services.tenancy import Role

# Reusable annotated field types. Name requires 1-200 characters with at least one visible
# character. Password enforces the 15-128 character policy for new passwords. Token bounds
# opaque one-time tokens. SecretStr masks password/token values in reprs and logs.
Name = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
Password = Annotated[SecretStr, Field(min_length=15, max_length=128)]
Token = Annotated[SecretStr, Field(min_length=32, max_length=128)]


# Base for request bodies: extra="forbid" rejects unexpected fields, and hide_input_in_errors
# keeps submitted values out of textual validation errors. It does not replace the
# application's sanitized validation handler, which returns only a generic error code.
class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


# Base for responses: from_attributes reads ORM object attributes, and only the declared
# fields are serialized, so hashes, digests, and encrypted payloads cannot leak by accident.
class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# Documented shape of every sanitized error body: a stable machine-readable code only.
class ErrorResponse(Output):
    error: str


# A 409 answer of a route that creates or enables a counted resource (017-A, D4): a state
# conflict, or plan_limit_reached with the limit, its value and the current use. It extends
# ErrorResponse, so every other 409 code keeps its shape.
class PlanLimitError(ErrorResponse):
    limit: Literal["clients", "seats", "connections", "managed_links"] | None = None
    value: int | None = None
    used: int | None = None


PLAN_LIMIT = {
    409: {
        "model": PlanLimitError,
        "description": "plan_limit_reached with the limit, its value and the use, or another "
        "state conflict.",
    }
}


# Generic acknowledgement for registration and recovery requests; it is identical whether or
# not an eligible account exists, which limits account enumeration.
class Acknowledgement(Output):
    message: str = "If eligible, a message has been queued."


# Request body carrying an email address, normalized by the shared account email policy.
class EmailInput(Input):
    email: str = Field(min_length=3, max_length=320)

    # Field validator run by Pydantic during parsing; invalid syntax raises ValueError.
    @field_validator("email")
    @classmethod
    def normalized_email(cls, value: str) -> str:
        return normalize_email(value)


# The Terms of Service and Privacy Policy versions a person accepted (017-A, D10).
class AgreementAcceptance(Input):
    terms: str = Field(min_length=1, max_length=32)
    privacy: str = Field(min_length=1, max_length=32)


# The current versions, and whether their texts are published (GET /auth/agreements).
class AgreementVersions(Output):
    terms: str
    privacy: str
    published: bool


# 422 agreement_required: the request did not accept the current versions, which it returns.
class AgreementRequiredError(ErrorResponse):
    agreements: AgreementVersions | None = None


AGREEMENT_REQUIRED = {
    422: {
        "model": AgreementRequiredError,
        "description": "agreement_required with the current versions, or validation_failed.",
    }
}


# Registration input: inherits the normalized email and adds display name, new password and the
# accepted agreement versions. The versions are optional in the schema, so that a request
# without them is answered with agreement_required rather than validation_failed.
class Registration(EmailInput):
    display_name: Name
    password: Password
    agreements: AgreementAcceptance | None = None


# Login input: accepts any submitted password up to 128 characters. The new-password length
# policy is not reapplied here; Argon2 verification decides. Every sign-in sends the accepted
# agreement versions (017-A, D10).
class Login(EmailInput):
    password: SecretStr = Field(min_length=1, max_length=128)
    agreements: AgreementAcceptance | None = None


# Numeric verification request (D-022): the normalized email plus a six-digit code kept as a
# string so leading zeroes survive.
class VerificationCode(EmailInput):
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


# Authorization URL returned to an authenticated browser that starts Google account linking.
class AuthorizationURL(Output):
    authorization_url: str


# Body for consuming one-time verification, reset, or invitation tokens; tokens are never
# accepted in backend URL query parameters.
class TokenInput(Input):
    token: Token


# Reset input: the inherited one-time token plus the new password.
class PasswordReset(TokenInput):
    password: Password


# Authenticated password change: current password for re-verification and a new password.
class PasswordChange(Input):
    current_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: Password


# Account closure (D-024). An account with a password must re-enter it; an account without one
# omits it and must use a session created within the reauthentication window.
class AccountClosure(Input):
    password: SecretStr | None = Field(default=None, min_length=1, max_length=128)


# Public identity projection. Only verified users can hold sessions, so the timestamp is set.
class UserResponse(Output):
    id: UUID
    email_normalized: str
    display_name: str
    email_verified_at: datetime


# Login and /auth/me response; the session token itself stays in the HttpOnly cookie.
class SessionResponse(Output):
    user: UserResponse
    csrf_token: str


# Name-only body used to create or rename agencies and to create client workspaces.
class AgencyInput(Input):
    name: Name


# Agency profile projection; ClientResponse reuses these fields.
class AgencyResponse(Output):
    id: UUID
    name: str
    status: str
    created_at: datetime


# Membership summary for the agency list: agency identifier, the caller's role, the agency's
# status and the caller's own membership. A closing agency (017-A, D8) is listed only for its
# Owners, who can still read and cancel its closure; suspended and closed agencies are not listed.
class AgencyAccess(Output):
    agency_id: UUID
    role: Role
    status: Literal["active", "closing"] = Field(
        description="active, or closing for an Owner whose agency awaits its closure."
    )
    membership_id: UUID = Field(
        description=(
            "The caller's own membership in the agency (D-111), so that an interface can tell "
            "the caller's own records, such as the exports they saved."
        )
    )


# Partial client update; the route rejects a body with neither field.
class ClientUpdate(Input):
    name: Name | None = None
    status: Literal["active", "archived"] | None = None


# Client workspace projection: agency profile fields plus the owning agency identifier.
class ClientResponse(AgencyResponse):
    agency_id: UUID


# Membership projection without user email or other private profile data.
class MembershipResponse(Output):
    id: UUID
    agency_id: UUID
    user_id: UUID
    role: Role
    status: str


# One client grant of a member as the agency's Owners and Admins see it (018-B plan, B1;
# D-101): the client and the two optional visibilities.
class MemberClientGrant(Output):
    client_id: UUID
    can_view_financials: bool
    can_view_identities: bool


# A membership with the person's name, email and account state, the date the person joined and
# their client grants, for the Owners and Admins who may list members (018-B plan, B1; D-101).
# A closed account is never named: its pseudonyms are not returned, and account says closed.
class MemberDetail(MembershipResponse):
    joined_at: datetime
    display_name: str | None = Field(description="Null for an account its person closed.")
    email_normalized: str | None = Field(description="Null for an account its person closed.")
    account: Literal["active", "disabled", "closed"] = Field(
        description="closed after the person closed it; disabled when an administrator disabled it."
    )
    clients: list[MemberClientGrant] = Field(
        description="Explicit client grants, archived clients included. Owners and Admins read "
        "every active client whatever their grants."
    )


# Partial membership update; the route rejects a body with neither field.
class MembershipUpdate(Input):
    role: Role | None = None
    status: Literal["active", "disabled"] | None = None


# Client grant options; financial visibility is false unless explicitly requested. Identity
# visibility (006 D8) is optional: omitted keeps an existing grant's flag and defaults a new
# grant to false; service keys refuse it.
class FinancialGrant(Input):
    can_view_financials: bool = False
    can_view_identities: bool | None = None


# One client grant entry used by invitations and service keys.
class ClientGrantInput(FinancialGrant):
    client_id: UUID


# Invitation request: normalized recipient email, role, and up to 100 explicit client grants.
class InvitationInput(EmailInput):
    role: Role
    clients: list[ClientGrantInput] = Field(default_factory=list, max_length=100)


# Invitation projection for managers; the token digest is never included.
class InvitationResponse(Output):
    id: UUID
    agency_id: UUID
    email_normalized: str
    role: Role
    status: str
    created_at: datetime
    expires_at: datetime


# Service key request: name, at least one client grant, a 1-90 day lifetime, and the immutable
# kind: "read" (default) or "ingest" for event and consent writes only (D-027).
class ServiceKeyInput(Input):
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")
    clients: list[ClientGrantInput] = Field(min_length=1, max_length=100)
    expires_in_days: int = Field(default=90, ge=1, le=90)
    kind: Literal["read", "ingest"] = "read"


# Service key metadata projection without the stored key digest.
class ServiceKeyResponse(Output):
    id: UUID
    agency_id: UUID
    name: str
    kind: str
    status: str
    created_at: datetime
    expires_at: datetime


# Issuance response; the only place the raw key is ever returned, once, at creation.
class IssuedServiceKey(Output):
    credential: ServiceKeyResponse
    key: str


# The usage view of an agency (017-A, D6): its current plan, the use of each counted limit and
# the current UTC month's tracked events. It names no client, person or event.
class PlanSummary(Output):
    key: str
    name: str
    assigned_at: datetime


class PlanLimitUse(Output):
    limit: Literal["clients", "seats", "connections", "managed_links"]
    value: int | None = Field(description="The plan's limit; null when unlimited.")
    used: int
    state: Literal["within", "at_limit", "unlimited"]


class TrackedEventsUse(Output):
    period_start: datetime
    period_end: datetime
    count: int
    count_capped: bool = Field(
        description="True when more events exist than the bounded count reports."
    )
    allowance: int | None = Field(description="The monthly allowance; null when unlimited.")
    state: Literal["within", "over_allowance", "unlimited"]


class AgencyPlanResponse(Output):
    agency_id: UUID
    plan: PlanSummary
    limits: list[PlanLimitUse]
    tracked_events: TrackedEventsUse
    as_of: datetime


# Agency closure (017-A, D8): the agency's exact name, and the current password for an account
# that has one; an account without a password omits it and must use a recent session.
class AgencyClosureInput(Input):
    confirm_name: str = Field(min_length=1, max_length=200)
    password: SecretStr | None = Field(default=None, min_length=1, max_length=128)


class OpenAgencyClosure(Output):
    id: UUID
    requested_at: datetime
    closes_at: datetime
    requested_by_membership_id: UUID


# The closure state of an agency for its Owners: closing with its open closure, or active.
class AgencyClosureResponse(Output):
    agency_id: UUID
    agency_status: Literal["active", "closing"]
    closure: OpenAgencyClosure | None


# Offboarding export request (017-B, D-098 D3): the current password, or for an account without
# one a recent session, as for account closure.
class AgencyExportInput(Input):
    password: SecretStr | None = Field(default=None, min_length=1, max_length=128)


# One offboarding export: its state, times, sizes and the manifest digest; never a name or path.
class AgencyExportView(Output):
    id: UUID
    status: Literal["pending", "ready", "failed", "revoked", "expired"] = Field(
        description="expired is a ready export past expires_at; its file is no longer served."
    )
    error_code: Literal["export_too_large", "closure_completed", "build_failed"] | None
    requested_at: datetime
    ready_at: datetime | None
    expires_at: datetime
    revoked_at: datetime | None
    part_count: int | None
    byte_size: int | None
    row_count: int | None
    manifest_sha256: str | None
    download_count: int
    last_downloaded_at: datetime | None


# The agency's latest offboarding export and the end of its request window (24 hours before
# the closing time while the agency is closing, otherwise null).
class AgencyExportState(Output):
    agency_id: UUID
    window_ends_at: datetime | None
    export: AgencyExportView | None


# Audit event projection: identifiers and action codes only, without payload data. The actor
# is a member, or the platform operator (017-A, D7), who has no user ID.
class AuditResponse(Output):
    id: UUID
    agency_id: UUID
    client_id: UUID | None
    actor_kind: Literal["user", "platform_operator"]
    actor_user_id: UUID | None
    action: str
    resource_type: str
    resource_id: UUID
    occurred_at: datetime
