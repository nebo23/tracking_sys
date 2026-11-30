"""Run Connect with the owner's real accounts on the owner's workstation (D-121).

From backend, with the project environment:

    ..\\.venv\\Scripts\\python.exe -m app.local_live

It reads the ignored .env and connects to the native tracking_sys like every other command.
Before anything starts it checks, and reports without any setting value:
- that the settings are valid, that the token keyring is set (connections seal their tokens
  with it), and that the addresses agree with the fixed ports below;
- that tracking_sys records this checkout's migration head (it never migrates);
- which live providers are registered;
- that the API, frontend and relay ports are free.

Then, until Ctrl+C, it runs:
- the API on http://127.0.0.1:8000, its output in local-data/live/api.log, without access logs
  (callback request lines carry authorization codes);
- the frontend development server on http://127.0.0.1:5173, its output in
  local-data/live/web.log, with Google sign-in shown when it is enabled;
- the HTTPS callback relay (app.callback_relay) when the connector callback is
  https://localhost/connectors/oauth/callback;
- each one-pass worker on its own rhythm (JOBS), printing its counts when a pass did something
  and writing failures to local-data/live/workers.log. The lifecycle runner joins when
  TRACKING_LIFECYCLE_PASSWORD is set, and the billing worker when TRACKING_BILLING_ENABLED is.

With --check it runs the checks, prints what it would start and stops, so that an upgrade of
tracking_sys can be confirmed without starting anything.

It is a convenience for one person on one workstation, not a production scheduler or process
supervisor (020): when the API or the frontend stops, everything stops.
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import IO, Any
from urllib.parse import urlsplit

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import callback_relay
from app.config import BACKEND_ROOT, PROJECT_ROOT, LifecycleSettings, Settings
from app.database import create_database_engine, expected_revision
from app.services.connectors import LIVE_RULES, build_providers

API_HOST = "127.0.0.1"
API_PORT = 8000
WEB_PORT = 5173
API_ORIGIN = f"http://{API_HOST}:{API_PORT}"
WEB_ORIGIN = f"http://{API_HOST}:{WEB_PORT}"
FRONTEND_ROOT = PROJECT_ROOT / "frontend"
VITE = FRONTEND_ROOT / "node_modules" / "vite" / "bin" / "vite.js"
LOG_DIRECTORY = PROJECT_ROOT / "local-data" / "live"
READY_SECONDS = 60
WEB_SECONDS = 90
# After Ctrl+C every process of the console has the signal; this is how long they get to end.
GRACE_SECONDS = 5
PASS_SECONDS = 900


@dataclass(frozen=True)
class Job:
    label: str
    module: str
    every: int  # seconds from the end of one pass to the start of the next


# Mail first, so that a verification code arrives within seconds; the connector worker runs
# teardowns, the schedule and the queued reads; the others only act when something is due.
JOBS = (
    Job("mail", "app.mail_worker", 10),
    Job("connectors", "app.connector_worker", 60),
    Job("attribution", "app.attribution_worker", 300),
    Job("reports", "app.report_worker", 300),
    Job("offboarding", "app.offboarding_worker", 600),
)
LIFECYCLE = Job("lifecycle", "app.lifecycle", 3600)
# 017-C: ends trials and grants, runs pending provider actions and reconciles subscriptions; it
# changes nothing while billing is not allowed, so it joins only when billing is switched on.
BILLING = Job("billing", "app.billing_worker", 300)


class Refusal(Exception):
    """A reason not to start or to stop. Its text never contains a setting value."""


@dataclass
class Plan:
    settings: Settings
    providers: list[str]
    relay_port: int | None
    node: str
    jobs: tuple[Job, ...]
    notes: list[str] = field(default_factory=list)


# Validation errors name the setting and the rule, never the value (hide_input_in_errors).
def _reasons(error: ValidationError) -> str:
    reasons = set()
    for item in error.errors(include_url=False, include_input=False, include_context=False):
        where = ".".join(str(part) for part in item["loc"])
        message = str(item["msg"]).removeprefix("Value error, ")
        reasons.add(f"{where}: {message}" if where else message)
    return "; ".join(sorted(reasons))


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        raise Refusal("the settings in .env are not valid: " + _reasons(error)) from None


def _netloc(url: str) -> str:
    return urlsplit(url).netloc


# The addresses this command serves must be the ones the settings send browsers to. Returns the
# relay port (None without a relay) and notes that do not stop the start.
def check_settings(settings: Settings) -> tuple[int | None, list[str]]:
    notes: list[str] = []
    if settings.frontend_origin != WEB_ORIGIN or WEB_ORIGIN not in settings.allowed_origins:
        raise Refusal(
            f"this command serves the frontend at {WEB_ORIGIN}: TRACKING_FRONTEND_ORIGIN must be "
            "that address and TRACKING_ALLOWED_ORIGINS must include it."
        )
    if settings.google_sign_in_enabled:
        if settings.google_redirect_uri != f"{API_ORIGIN}/auth/google/callback":
            raise Refusal(
                f"Google sign-in must return to {API_ORIGIN}/auth/google/callback "
                "(TRACKING_GOOGLE_REDIRECT_URI)."
            )
        if _netloc(settings.google_completion_url) != _netloc(WEB_ORIGIN):
            notes.append(
                "Google sign-in ends outside the frontend: TRACKING_GOOGLE_COMPLETE_URL names "
                "another address."
            )
    try:
        relay_port = callback_relay.relay_port(settings.connector_redirect_uri)
    except ValueError:
        raise Refusal(
            "TRACKING_CONNECTOR_REDIRECT_URI must be https://localhost/connectors/oauth/callback "
            f"(through the relay) or {API_ORIGIN}{callback_relay.CALLBACK_PATH}."
        ) from None
    if relay_port is None and settings.connector_redirect_uri != (
        API_ORIGIN + callback_relay.CALLBACK_PATH
    ):
        raise Refusal(
            f"the loopback connector callback must be {API_ORIGIN}{callback_relay.CALLBACK_PATH}."
        )
    if _netloc(settings.connector_completion_url) != _netloc(WEB_ORIGIN):
        notes.append(
            "Connections end outside the frontend: TRACKING_CONNECTOR_COMPLETE_URL names another "
            "address."
        )
    if settings.token_keys() is None:
        raise Refusal("TRACKING_TOKEN_KEYRING is not set: a connection could not seal its tokens.")
    if settings.tombstone_keys() is None:
        notes.append(
            "TRACKING_TOMBSTONE_KEYRING is not set: erasure and conversion delivery stay off."
        )
    return relay_port, notes


# tracking_sys must record exactly this checkout's head; upgrading it is a separate, deliberate
# step (docs/engineering/local-live.md).
def check_schema(settings: Settings) -> None:
    head = expected_revision()
    engine = create_database_engine(settings, pool_size=1)
    try:
        with engine.connect() as connection:
            recorded = sorted(
                connection.execute(text("SELECT version_num FROM alembic_version")).scalars()
            )
    except SQLAlchemyError:
        raise Refusal("tracking_sys cannot be read with the settings in .env.") from None
    finally:
        engine.dispose()
    if recorded != [head]:
        shown = ", ".join(recorded) or "no revision"
        raise Refusal(
            f"tracking_sys records {shown}, and this checkout needs {head}: upgrade it first "
            "(docs/engineering/local-live.md)."
        )


# The live providers the API and the workers will register, and notes about any that is
# switched on without being registered.
def check_providers(
    settings: Settings, registry: Mapping[str, object] | None = None
) -> tuple[list[str], list[str]]:
    registry = build_providers(settings) if registry is None else registry
    live = [name for name in LIVE_RULES if name in registry]
    switched_on = {
        "instagram": settings.connector_instagram_enabled,
        "youtube": settings.connector_youtube_enabled,
        "meta_ads": settings.connector_meta_ads_enabled,
        "meta_capi": settings.connector_meta_ads_enabled,
        "shopify": settings.connector_shopify_enabled,
    }
    notes = [
        f"{name} is switched on, but its provider rules are not current: it is not registered."
        for name, on in switched_on.items()
        if on and name not in registry
    ]
    if settings.connector_synthetic_state is not None:
        notes.append(
            "TRACKING_CONNECTOR_SYNTHETIC_STATE is set: the stand-in providers are registered "
            "too, although the frontend does not offer them."
        )
    if not live:
        raise Refusal(
            "no live provider is switched on (TRACKING_CONNECTOR_INSTAGRAM_ENABLED, "
            "TRACKING_CONNECTOR_YOUTUBE_ENABLED)."
        )
    return live, notes


def port_in_use(port: int, host: str = API_HOST) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def check_ports(relay_port: int | None) -> None:
    for port, what in ((API_PORT, "the API"), (WEB_PORT, "the frontend")):
        if port_in_use(port):
            raise Refusal(
                f"port {port} for {what} is in use (another API, frontend or sandbox?): stop it "
                "first."
            )
    if relay_port is not None and (port_in_use(relay_port) or port_in_use(relay_port, "::1")):
        raise Refusal(f"port {relay_port} for the relay is in use: stop whatever holds it first.")


def check_frontend() -> str:
    node = shutil.which("node")
    if node is None:
        raise Refusal("Node.js is not on PATH, so the frontend cannot start.")
    if not VITE.is_file():
        raise Refusal("the frontend packages are missing: run npm ci in frontend first.")
    return node


# The lifecycle runner connects as its own role, so it joins only when that role's password is
# configured.
def lifecycle_jobs() -> tuple[tuple[Job, ...], str | None]:
    try:
        LifecycleSettings()
    except ValidationError:
        return (), "The lifecycle runner stays off until TRACKING_LIFECYCLE_PASSWORD is set."
    return (LIFECYCLE,), None


def billing_jobs(settings: Settings) -> tuple[Job, ...]:
    return (BILLING,) if settings.billing_enabled else ()


def preflight() -> Plan:
    settings = load_settings()
    relay_port, notes = check_settings(settings)
    check_schema(settings)
    providers, provider_notes = check_providers(settings)
    check_ports(relay_port)
    node = check_frontend()
    lifecycle, lifecycle_note = lifecycle_jobs()
    notes += provider_notes + ([lifecycle_note] if lifecycle_note else [])
    return Plan(
        settings, providers, relay_port, node, JOBS + billing_jobs(settings) + lifecycle, notes
    )


# The frontend talks to this API, shows Google sign-in when the API offers it, and never offers
# the stand-in providers. Process variables take precedence over Vite's own .env files.
def frontend_environment(settings: Settings, base: Mapping[str, str]) -> dict[str, str]:
    environment = dict(base)
    environment["VITE_API_ORIGIN"] = API_ORIGIN
    environment["VITE_GOOGLE_SIGN_IN"] = "true" if settings.google_sign_in_enabled else "false"
    environment["VITE_SYNTHETIC_PROVIDERS"] = "false"
    return environment


def _numbers(value: Any, prefix: str = "") -> Iterator[tuple[str, int | float]]:
    if isinstance(value, bool):
        return
    if isinstance(value, int | float):
        yield prefix, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _numbers(item, f"{prefix}.{key}" if prefix else str(key))


# A worker prints one JSON line of counts. The summary names the counts that are not zero, or is
# None when the pass did nothing (or printed something else).
def activity(output: str) -> str | None:
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines:
        return None
    try:
        counts = json.loads(lines[-1])
    except ValueError:
        return None
    busy = [f"{name} {value}" for name, value in _numbers(counts) if value]
    return ", ".join(busy) or None


def _every(seconds: int) -> str:
    return f"{seconds // 60} min" if seconds >= 60 else f"{seconds} s"


class Console:
    def __init__(self) -> None:
        self._lock = threading.Lock()

    def say(self, line: str) -> None:
        with self._lock:
            print(f"{datetime.now():%H:%M:%S}  {line}", flush=True)


@dataclass
class Child:
    name: str
    process: subprocess.Popen[bytes]
    log: IO[bytes]


def launch(
    name: str, command: Sequence[str], cwd: Path, log_path: Path, environment: Mapping[str, str]
) -> Child:
    log = log_path.open("ab")
    log.write(f"\n--- {datetime.now().isoformat(timespec='seconds')} start\n".encode())
    log.flush()
    process = subprocess.Popen(
        list(command),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        env=dict(environment),
    )
    return Child(name, process, log)


def _end(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        # The whole tree: the frontend server may have started processes of its own.
        subprocess.run(
            ["taskkill", "/pid", str(process.pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
    else:
        process.terminate()
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()


def shutdown(children: Sequence[Child], grace: float) -> None:
    deadline = time.monotonic() + grace
    for child in children:
        remaining = deadline - time.monotonic()
        if remaining > 0:
            try:
                child.process.wait(remaining)
            except subprocess.TimeoutExpired:
                pass
        _end(child.process)
        child.log.close()


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api_ready() -> bool:
    try:
        with _OPENER.open(f"{API_ORIGIN}/health/ready", timeout=2) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError):
        return False


def wait_until(ready: Callable[[], bool], process: subprocess.Popen[bytes], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        if ready():
            return True
        time.sleep(0.5)
    return False


def tail(path: Path, count: int = 20) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-count:])


# One job's loop: a pass, its counts when it did something, then the job's pause. A failing job
# is reported once when it starts failing and once when it works again, not on every pass.
def run_job(
    job: Job, stopping: threading.Event, console: Console, log: IO[str], lock: threading.Lock
) -> None:
    failing = False
    while not stopping.is_set():
        try:
            result = subprocess.run(
                [sys.executable, "-m", job.module],
                cwd=BACKEND_ROOT,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=PASS_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired:
            returncode, output, errors = -1, "", f"the pass took longer than {PASS_SECONDS} s"
        else:
            returncode, output, errors = result.returncode, result.stdout, result.stderr
        if stopping.is_set():
            break
        if returncode != 0:
            with lock:
                stamp = datetime.now().isoformat(timespec="seconds")
                log.write(f"--- {stamp} {job.label} exit {returncode}\n{errors}\n")
                log.flush()
            if not failing:
                console.say(
                    f"{job.label}: the pass failed (exit {returncode}); see "
                    "local-data/live/workers.log"
                )
            failing = True
        else:
            if failing:
                console.say(f"{job.label}: works again")
            failing = False
            summary = activity(output)
            if summary:
                console.say(f"{job.label}: {summary}")
        stopping.wait(job.every)


def banner(plan: Plan, *, checked: bool = False) -> str:
    heading = (
        "Every check passed. Without --check, this command starts:"
        if checked
        else "Connect is running with your real accounts."
    )
    lines = [
        "",
        heading,
        f"  App         {WEB_ORIGIN}",
        f"  API         {API_ORIGIN}  (ready: {API_ORIGIN}/health/ready)",
    ]
    if plan.relay_port is not None:
        relay = callback_relay.address(plan.relay_port)
        lines.append(
            f"  Relay       {relay} forwards provider redirects to the API. Open {relay}/ once "
            "and accept its certificate."
        )
    lines.append(f"  Providers   {', '.join(plan.providers)}")
    if plan.settings.mail_mode == "gmail":
        lines.append("  Mail        Gmail: real messages are sent")
    else:
        lines.append("  Mail        local: messages are saved as .eml files in the mail folder")
    rhythm = ", ".join(f"{job.label} every {_every(job.every)}" for job in plan.jobs)
    lines.append(f"  Workers     {rhythm}")
    lines.append("  Logs        local-data/live/")
    lines += [f"  Note        {note}" for note in plan.notes]
    lines += ["" if checked else "Press Ctrl+C to stop everything.", ""]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.local_live",
        description="Run Connect with the owner's real accounts on this workstation (D-121).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="run the checks, print what would start and stop without starting anything",
    )
    arguments = parser.parse_args(argv)
    try:
        plan = preflight()
    except Refusal as refusal:
        print(f"Not started: {refusal}", file=sys.stderr)
        return 2
    if arguments.check:
        print(banner(plan, checked=True), flush=True)
        return 0
    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
    console = Console()
    stopping = threading.Event()
    lock = threading.Lock()
    children: list[Child] = []
    relay: callback_relay.Relay | None = None
    interrupted, code = False, 0
    workers_log = (LOG_DIRECTORY / "workers.log").open("a", encoding="utf-8")
    try:
        if plan.relay_port is not None:
            try:
                relay = callback_relay.start(
                    plan.relay_port,
                    API_ORIGIN,
                    on_relay=lambda: console.say("relay: a provider redirect went to the API"),
                )
            except OSError:
                raise Refusal(f"the relay could not open port {plan.relay_port}.") from None
        console.say("Starting the API")
        api = launch(
            "api",
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:create_app",
                "--factory",
                "--host",
                API_HOST,
                "--port",
                str(API_PORT),
                "--no-access-log",
            ],
            BACKEND_ROOT,
            LOG_DIRECTORY / "api.log",
            os.environ,
        )
        children.append(api)
        if not wait_until(api_ready, api.process, READY_SECONDS):
            raise Refusal(
                "the API did not become ready. Last lines of local-data/live/api.log:\n"
                + tail(LOG_DIRECTORY / "api.log")
            )
        console.say("Starting the frontend")
        web = launch(
            "web",
            [plan.node, str(VITE), "--host", API_HOST, "--port", str(WEB_PORT), "--strictPort"],
            FRONTEND_ROOT,
            LOG_DIRECTORY / "web.log",
            frontend_environment(plan.settings, os.environ),
        )
        children.append(web)
        if not wait_until(lambda: port_in_use(WEB_PORT), web.process, WEB_SECONDS):
            raise Refusal(
                "the frontend did not start. Last lines of local-data/live/web.log:\n"
                + tail(LOG_DIRECTORY / "web.log")
            )
        for job in plan.jobs:
            threading.Thread(
                target=run_job,
                args=(job, stopping, console, workers_log, lock),
                name=f"job-{job.label}",
                daemon=True,
            ).start()
        print(banner(plan), flush=True)
        while all(child.process.poll() is None for child in children):
            time.sleep(1)
        ended = next(child.name for child in children if child.process.poll() is not None)
        console.say(f"The {ended} process ended (local-data/live/{ended}.log): stopping everything")
        code = 1
    except Refusal as refusal:
        print(f"Stopped: {refusal}", file=sys.stderr)
        code = 2
    except KeyboardInterrupt:
        interrupted = True
    finally:
        stopping.set()
        if relay is not None:
            relay.close()
        shutdown(children, GRACE_SECONDS if interrupted else 0)
        workers_log.close()
    if interrupted:
        print("Stopped.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
