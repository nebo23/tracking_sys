"""Specification 021-A3.1 Tally verification and parsing (D-122: GP-02 and WA-1).

Tally signs with base64 HMAC-SHA256 under the form owner's secret; its documented example signs
JSON.stringify of the parsed body, so the raw body is tried first and that re-serialization
second. Only the form ID, submission ID, creation time and the hidden ts_ref (the one-time form
reference of 021-A3.0, D-129) are read; a token in any field is ignored.
Synthetic values only.
"""

import base64
import hashlib
import hmac
import json

import pytest

from app.integrations.bookings import Invalid, Unsupported
from app.services.integrations import (
    Unverifiable,
    _tally_submission,
    tally_canonical,
    verify_tally,
)

SECRET = "synthetic-tally-signing-secret"
TOKEN = "sbj_" + "T" * 43
REFERENCE = "tsr_" + "T" * 43


def sign(data: bytes, secret: str = SECRET) -> str:
    return base64.b64encode(hmac.new(secret.encode(), data, hashlib.sha256).digest()).decode()


def submission(**data) -> dict:
    body = {
        "eventId": "a4cb511e-d513-4fa5-baee-b815d718dfd1",
        "eventType": "FORM_RESPONSE",
        "createdAt": "2026-11-30T10:00:00.000Z",
        "data": {
            "responseId": "2wgx4n",
            "submissionId": "2wgx4n",
            "respondentId": "dwQKYm",
            "formId": "VwbNEw",
            "formName": "Synthetic lead form",
            "createdAt": "2026-11-30T10:00:00.000Z",
            "fields": [
                {"key": "question_a", "label": "Email", "type": "INPUT_EMAIL", "value": "x@y.z"},
                {
                    "key": "question_b",
                    "label": "ts_subject",
                    "type": "HIDDEN_FIELDS",
                    "value": TOKEN,
                },
                {
                    "key": "question_d",
                    "label": "ts_ref",
                    "type": "HIDDEN_FIELDS",
                    "value": REFERENCE,
                },
                {
                    "key": "question_c",
                    "label": "utm_campaign",
                    "type": "HIDDEN_FIELDS",
                    "value": "spring",
                },
            ],
        },
    }
    body["data"].update(data)
    return body


def test_the_raw_body_is_verified_first():
    raw = json.dumps(submission(), separators=(",", ":")).encode()
    payload, basis = verify_tally(raw, sign(raw), ["another-secret-value-123", SECRET])
    assert basis == "raw" and payload["data"]["formId"] == "VwbNEw"


def test_tallys_re_serialized_json_is_verified_second():
    # A body with spaces and an escaped non-ASCII character: Tally's example signs the compact
    # JSON.stringify form of the parsed value, not these bytes.
    raw = json.dumps(submission(formName="Caf\u00e9 \u2028 form", score=10.0), indent=2).encode()
    canonical = tally_canonical(raw)
    assert b" " not in canonical.replace(b"Caf\xc3\xa9 \xe2\x80\xa8 form", b"")
    assert "Caf\u00e9 \u2028 form".encode() in canonical and b'"score":10' in canonical
    payload, basis = verify_tally(raw, sign(canonical), [SECRET])
    assert basis == "canonical" and payload["data"]["submissionId"] == "2wgx4n"


@pytest.mark.parametrize(
    ("value", "rendered"),
    [("1.5", "1.5"), ("1e-7", "1e-7"), ("2.5e+22", "2.5e+22"), ("-0.0", "0"), ("100", "100")],
)
def test_numbers_are_rendered_as_javascript_renders_them(value, rendered):
    assert tally_canonical(f'{{"n":{value}}}'.encode()) == f'{{"n":{rendered}}}'.encode()


@pytest.mark.parametrize(
    "header",
    [None, "", "sha256=" + "a" * 64, "a" * 44, "abc", sign(b"other")],
)
def test_a_missing_malformed_or_wrong_signature_is_refused(header):
    raw = json.dumps(submission()).encode()
    with pytest.raises(Unverifiable):
        verify_tally(raw, header, [SECRET])


def test_a_signature_under_another_secret_is_refused():
    raw = json.dumps(submission()).encode()
    with pytest.raises(Unverifiable):
        verify_tally(raw, sign(raw, "a-different-secret-value"), [SECRET])


# R031-02: a body whose re-serialization cannot be computed is refused as unreadable, never a
# server error, and a body signed as sent is accepted without computing it.
LONE_SURROGATE = b'{"eventType":"FORM_RESPONSE","data":{"note":"\\ud800"}}'
DEEP = b'{"a":' * 900 + b"1" + b"}" * 900


@pytest.mark.parametrize("raw", [LONE_SURROGATE, DEEP])
def test_a_body_that_cannot_be_re_serialized_is_refused(raw):
    with pytest.raises(Unverifiable):
        verify_tally(raw, sign(b"other"), [SECRET])
    with pytest.raises(Unverifiable):
        tally_canonical(raw)


def test_a_raw_signed_body_needs_no_re_serialization():
    assert verify_tally(LONE_SURROGATE, sign(LONE_SURROGATE), [SECRET])[1] == "raw"


def test_only_the_form_submission_time_and_hidden_reference_are_read():
    form, submission_id, occurred, reference = _tally_submission(submission())
    assert (form, submission_id, reference) == ("VwbNEw", "2wgx4n", REFERENCE)
    assert occurred.isoformat() == "2026-11-30T10:00:00+00:00"
    # The reference must be in a hidden field named ts_ref, with the tsr_ form.
    answers = submission(fields=[{"label": "ts_ref", "type": "INPUT_TEXT", "value": REFERENCE}])
    assert _tally_submission(answers)[3] is None
    malformed = submission(fields=[{"label": "ts_ref", "type": "HIDDEN_FIELDS", "value": "x"}])
    assert _tally_submission(malformed)[3] is None
    # D-129: a subject token in a hidden field is never read, even with the reference's name.
    token = submission(fields=[{"label": "ts_subject", "type": "HIDDEN_FIELDS", "value": TOKEN}])
    assert _tally_submission(token)[3] is None
    named = submission(fields=[{"label": "ts_ref", "type": "HIDDEN_FIELDS", "value": TOKEN}])
    assert _tally_submission(named)[3] is None


@pytest.mark.parametrize(
    "change",
    [
        {"formId": None},
        {"formId": "a/b"},
        {"submissionId": ""},
        {"submissionId": "x" * 65},
        {"createdAt": "yesterday"},
        {"createdAt": "2026-11-30T10:00:00"},
    ],
)
def test_an_unreadable_submission_is_invalid(change):
    with pytest.raises(Invalid):
        _tally_submission(submission(**change))


def test_another_event_type_is_unsupported():
    body = submission()
    body["eventType"] = "FORM_DELETED"
    with pytest.raises(Unsupported):
        _tally_submission(body)
