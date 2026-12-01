"""Specification 021-A3.3 ClickFunnels verification and parsing (D-122 WA-3, D-129).

ClickFunnels signs "timestamp.raw body" with hex HMAC-SHA256 under the endpoint's webhook secret,
with a 600-second window. Only the submission ID, the workspace, the funnel, the time and the
hidden input ts_ref of a form_submission.created event are read. Synthetic values only.
"""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.integrations.bookings import Invalid, Unsupported
from app.services.integrations import (
    Unverifiable,
    _clickfunnels_submission,
    clickfunnels_digest,
    verify_clickfunnels,
)

SECRET = "synthetic-clickfunnels-secret-01"
REFERENCE = "tsr_" + "C" * 43
TOKEN = "sbj_" + "T" * 43
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def headers(raw: bytes, secret: str = SECRET, at: datetime = NOW) -> dict[str, str]:
    stamp = str(int(at.timestamp()))
    digest = hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return {
        "X-Webhook-ClickFunnels-Signature": digest,
        "X-Webhook-ClickFunnels-Timestamp": stamp,
    }


def event(**data) -> dict:
    body = {
        "event_id": "123b4741-3f2d-431a-90d1-ddca0f4d6721",
        "event_type": "form_submission.created",
        "subject_id": 9001,
        "subject_type": "Form::Submission",
        "created_at": "2026-12-01T11:58:00Z",
        "workspace_id": 42,
        "funnel_id": 77,
        "page_id": 501,
        "data": {
            "id": 9001,
            "public_id": "BbBNRxw",
            "contact_id": 314,
            "workspace_id": 42,
            "page_id": 501,
            "created_at": "2026-12-01T11:58:00Z",
            "data": {"email": "x@y.z", "ts_ref": REFERENCE, "url": "/optin"},
        },
    }
    body["data"].update(data)
    return body


def test_the_timestamped_signature_is_verified_and_nothing_else():
    raw = json.dumps(event()).encode()
    assert verify_clickfunnels(raw, headers(raw), ["another-secret-12345", SECRET], NOW)["data"]
    tampered = {**headers(raw), "X-Webhook-ClickFunnels-Timestamp": str(int(NOW.timestamp()) + 1)}
    for bad in (
        {},
        headers(raw, "another-secret-00000"),
        tampered,
        {**headers(raw), "X-Webhook-ClickFunnels-Signature": "z" * 64},
        {"X-Webhook-ClickFunnels-Signature": headers(raw)["X-Webhook-ClickFunnels-Signature"]},
    ):
        with pytest.raises(Unverifiable):
            verify_clickfunnels(raw, bad, [SECRET], NOW)
    # Outside the 600-second window a valid signature is refused; inside it, accepted.
    for minutes, valid in ((-11, False), (11, False), (-9, True), (9, True)):
        signed = headers(raw, at=NOW + timedelta(minutes=minutes))
        if valid:
            assert verify_clickfunnels(raw, signed, [SECRET], NOW)
        else:
            with pytest.raises(Unverifiable):
                verify_clickfunnels(raw, signed, [SECRET], NOW)
    with pytest.raises(Unverifiable):
        verify_clickfunnels(raw + b" ", headers(raw), [SECRET], NOW)


def test_only_the_submission_workspace_funnel_time_and_reference_are_read():
    found = _clickfunnels_submission(event())
    assert (found.submission_id, found.workspace_id, found.funnel_id) == ("9001", "42", "77")
    assert found.occurred_at == datetime(2026, 12, 1, 11, 58, tzinfo=UTC)
    assert found.reference == REFERENCE
    assert "x@y.z" not in repr(found)
    # D-129: only a well-formed reference in the input ts_ref links; a token never does.
    for inputs in ({"ts_ref": TOKEN}, {"ts_subject": TOKEN}, {"ts_ref": "x"}, None, []):
        assert _clickfunnels_submission(event(data=inputs)).reference is None
    # The envelope supplies what the submission omits; a null funnel stays null.
    bare = event()
    bare["data"] = {"data": {"ts_ref": REFERENCE}}
    bare["funnel_id"] = None
    found = _clickfunnels_submission(bare)
    assert (found.submission_id, found.workspace_id, found.funnel_id) == ("9001", "42", None)
    assert clickfunnels_digest("42", "9001") != clickfunnels_digest("43", "9001")


@pytest.mark.parametrize(
    "change",
    [
        {"id": "nine", "workspace_id": None},
        {"created_at": "yesterday"},
        {"created_at": "2026-12-01T11:58:00"},
        {"workspace_id": True},
    ],
)
def test_an_unreadable_submission_is_invalid(change):
    body = event(**change)
    body.pop("subject_id")
    body.pop("workspace_id")
    body.pop("created_at")
    with pytest.raises(Invalid):
        _clickfunnels_submission(body)


def test_another_event_type_is_unsupported():
    body = event()
    body["event_type"] = "contact.identified"
    with pytest.raises(Unsupported):
        _clickfunnels_submission(body)
    with pytest.raises(Invalid):
        _clickfunnels_submission({"event_type": "form_submission.created", "data": []})
