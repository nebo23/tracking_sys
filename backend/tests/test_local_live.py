"""The local run command with the owner's real accounts (D-121): python -m app.local_live."""

import base64
import subprocess
import threading
from types import SimpleNamespace

import pytest

from app import local_live
from app.config import Settings
from app.local_live import (
    API_ORIGIN,
    Job,
    Refusal,
    activity,
    check_providers,
    check_settings,
    frontend_environment,
    run_job,
)

KEYRING = {
    "token_keyring": "dev1:" + base64.urlsafe_b64encode(b"k" * 32).decode().rstrip("="),
    "token_keyring_active": "dev1",
}
RELAYED = {"connector_redirect_uri": "https://localhost/connectors/oauth/callback"}
GOOGLE = {
    "google_sign_in_enabled": True,
    "google_client_id": "synthetic.apps.googleusercontent.com",
    "google_client_secret": "synthetic-secret",
}


def _with(settings: Settings, **changes) -> Settings:
    base = settings.model_dump() | {"cookie_secure": False}
    return Settings(_env_file=None, **(base | changes))


def test_a_connection_needs_the_token_keyring(settings: Settings) -> None:
    with pytest.raises(Refusal, match="TRACKING_TOKEN_KEYRING"):
        check_settings(_with(settings))


def test_the_relayed_callback_uses_the_relay_port(settings: Settings) -> None:
    port, notes = check_settings(_with(settings, **KEYRING, **RELAYED))
    assert port == 443
    assert any("TRACKING_TOMBSTONE_KEYRING" in note for note in notes)


def test_the_loopback_callback_needs_no_relay(settings: Settings) -> None:
    port, _ = check_settings(_with(settings, **KEYRING))
    assert port is None


@pytest.mark.parametrize(
    "changes",
    [
        {"frontend_origin": "http://127.0.0.1:5183"},
        {"allowed_origins": ["http://127.0.0.1:8000"]},
        {"connector_redirect_uri": "http://localhost:8000/connectors/oauth/callback"},
        {"connector_redirect_uri": "http://127.0.0.1:8010/connectors/oauth/callback"},
        GOOGLE | {"google_redirect_uri": "http://127.0.0.1:8010/auth/google/callback"},
    ],
)
def test_addresses_that_this_command_does_not_serve_are_refused(
    settings: Settings, changes: dict
) -> None:
    with pytest.raises(Refusal):
        check_settings(_with(settings, **(KEYRING | changes)))


def test_google_sign_in_that_ends_outside_the_frontend_is_noted(settings: Settings) -> None:
    configured = _with(
        settings,
        **(KEYRING | GOOGLE | {"google_complete_url": f"{API_ORIGIN}/docs"}),
    )
    _, notes = check_settings(configured)
    assert any("TRACKING_GOOGLE_COMPLETE_URL" in note for note in notes)


def test_only_registered_live_providers_are_listed(settings: Settings) -> None:
    configured = _with(settings, connector_youtube_enabled=False)
    configured.connector_instagram_enabled = True
    live, notes = check_providers(configured, {"youtube": object(), "synthetic": object()})
    assert live == ["youtube"]
    assert any(note.startswith("instagram is switched on") for note in notes)
    with pytest.raises(Refusal, match="no live provider"):
        check_providers(configured, {"synthetic": object()})


def test_a_store_that_is_switched_on_without_its_rules_is_noted(settings: Settings) -> None:
    configured = _with(settings)
    configured.connector_shopify_enabled = True
    live, notes = check_providers(configured, {"youtube": object()})
    assert live == ["youtube"]
    assert any(note.startswith("shopify is switched on") for note in notes)


def test_the_billing_worker_joins_only_when_billing_is_switched_on(settings: Settings) -> None:
    assert local_live.billing_jobs(_with(settings)) == ()
    switched_on = _with(settings)
    switched_on.billing_enabled = True
    assert local_live.billing_jobs(switched_on) == (local_live.BILLING,)
    assert local_live.BILLING.module == "app.billing_worker"


def test_the_check_prints_the_plan_and_starts_nothing(settings: Settings, monkeypatch, capsys):
    plan = local_live.Plan(
        _with(settings, **KEYRING, **RELAYED),
        ["instagram", "youtube"],
        443,
        "node",
        local_live.JOBS + (local_live.LIFECYCLE,),
        ["TRACKING_TOMBSTONE_KEYRING is not set: erasure and conversion delivery stay off."],
    )
    monkeypatch.setattr(local_live, "preflight", lambda: plan)

    def never(*args, **kwargs):
        raise AssertionError("--check must not start anything")

    monkeypatch.setattr(local_live, "launch", never)
    monkeypatch.setattr(local_live.callback_relay, "start", never)
    assert local_live.main(["--check"]) == 0
    printed = capsys.readouterr().out
    assert "Every check passed" in printed
    assert "Providers   instagram, youtube" in printed
    assert "lifecycle every 60 min" in printed
    assert "Press Ctrl+C" not in printed


def test_a_refused_check_names_the_reason(monkeypatch, capsys) -> None:
    def refuse():
        raise Refusal("tracking_sys records 0004_identity, and this checkout needs 0035.")

    monkeypatch.setattr(local_live, "preflight", refuse)
    assert local_live.main(["--check"]) == 2
    assert "Not started: tracking_sys records 0004_identity" in capsys.readouterr().err


def test_the_frontend_talks_to_this_api_without_stand_ins(settings: Settings) -> None:
    base = {"PATH": "x", "VITE_SYNTHETIC_PROVIDERS": "true", "VITE_SUPPORT_EMAIL": "help@x.test"}
    environment = frontend_environment(_with(settings, **GOOGLE), base)
    assert environment["VITE_API_ORIGIN"] == API_ORIGIN
    assert environment["VITE_GOOGLE_SIGN_IN"] == "true"
    assert environment["VITE_SYNTHETIC_PROVIDERS"] == "false"
    assert environment["VITE_SUPPORT_EMAIL"] == "help@x.test"
    assert frontend_environment(settings, {})["VITE_GOOGLE_SIGN_IN"] == "false"


@pytest.mark.parametrize(
    ("output", "summary"),
    [
        ('{"delivered": 1, "failed": 0, "expired": 0}\n', "delivered 1"),
        ('{"runs": {"completed": 2, "failed": 0}, "delivery": {"sent": 0}}', "runs.completed 2"),
        ('{"delivered": 0, "failed": 0}', None),
        ('{"enabled": true, "count": 0}', None),
        ("", None),
        ("not json", None),
    ],
)
def test_a_pass_is_summarized_by_its_counts(output: str, summary: str | None) -> None:
    assert activity(output) == summary


def test_a_failing_job_is_reported_once_and_again_when_it_recovers(monkeypatch) -> None:
    answers = [
        (1, "", "Traceback: boom"),
        (1, "", "Traceback: boom"),
        (0, '{"delivered": 1}', ""),
        (0, '{"delivered": 0}', ""),
    ]
    stopping = threading.Event()

    def fake_run(*args, **kwargs):
        code, out, err = answers.pop(0)
        if not answers:
            stopping.set()
        return subprocess.CompletedProcess(args, code, out, err)

    lines: list[str] = []
    written: list[str] = []
    monkeypatch.setattr(local_live.subprocess, "run", fake_run)
    console = SimpleNamespace(say=lines.append)
    log = SimpleNamespace(write=written.append, flush=lambda: None)
    run_job(Job("mail", "app.mail_worker", 0), stopping, console, log, threading.Lock())
    assert lines == [
        "mail: the pass failed (exit 1); see local-data/live/workers.log",
        "mail: works again",
        "mail: delivered 1",
    ]
    assert sum("Traceback: boom" in item for item in written) == 2
