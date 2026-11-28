"""The local HTTPS callback relay (D-121): python -m app.callback_relay."""

import http.client
import socket
import ssl
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography import x509

from app import callback_relay
from app.callback_relay import (
    CALLBACK_PATH,
    checked_target,
    ensure_certificate,
    relay_port,
    target_location,
)


@pytest.mark.parametrize(
    ("uri", "port"),
    [
        ("https://localhost/connectors/oauth/callback", 443),
        ("https://localhost:8443/connectors/oauth/callback", 8443),
        ("http://127.0.0.1:8000/connectors/oauth/callback", None),
        ("http://localhost:8000/connectors/oauth/callback", None),
    ],
)
def test_the_relay_port_follows_the_connector_callback(uri: str, port: int | None) -> None:
    assert relay_port(uri) == port


@pytest.mark.parametrize(
    "uri",
    [
        "https://api.example.test/connectors/oauth/callback",
        "https://127.0.0.1/connectors/oauth/callback",
        "https://localhost/connectors/oauth/callback/",
        "https://localhost/other",
        "https://localhost/connectors/oauth/callback?x=1",
        "https://user@localhost/connectors/oauth/callback",
        "http://example.test/connectors/oauth/callback",
    ],
)
def test_no_other_callback_is_relayed(uri: str) -> None:
    with pytest.raises(ValueError):
        relay_port(uri)


@pytest.mark.parametrize(
    "target", ["http://127.0.0.1:8000", "http://localhost:8000/", "http://[::1]:8000"]
)
def test_the_target_is_a_loopback_origin(target: str) -> None:
    assert checked_target(target) == target.rstrip("/")


@pytest.mark.parametrize(
    "target",
    [
        "http://example.test:8000",
        "http://127.0.0.1:8000/path",
        "ftp://127.0.0.1",
        "http://127.0.0.1:8000?next=x",
        "http://127.0.0.1:99999",
        "http://user@127.0.0.1:8000",
    ],
)
def test_no_other_target_is_accepted(target: str) -> None:
    with pytest.raises(ValueError):
        checked_target(target)


def test_the_location_keeps_the_query_unchanged() -> None:
    query = "code=AQ%2Bx%2F%3D&state=abc&scope=a%20b&iss=https%3A%2F%2Faccounts.google.com"
    expected = f"http://127.0.0.1:8000{CALLBACK_PATH}?{query}"
    assert target_location("http://127.0.0.1:8000", query) == expected
    assert target_location("http://127.0.0.1:8000", "") == f"http://127.0.0.1:8000{CALLBACK_PATH}"


def test_the_certificate_is_made_for_localhost_and_reused(tmp_path) -> None:
    certificate_path, key_path = ensure_certificate(tmp_path)
    certificate = x509.load_pem_x509_certificate(certificate_path.read_bytes())
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert names.get_values_for_type(x509.DNSName) == ["localhost"]
    assert certificate.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is False
    first = certificate_path.read_bytes()
    assert ensure_certificate(tmp_path) == (certificate_path, key_path)
    assert certificate_path.read_bytes() == first


def test_the_certificate_is_replaced_near_its_end_or_when_unreadable(tmp_path) -> None:
    certificate_path, _ = ensure_certificate(tmp_path)
    first = certificate_path.read_bytes()
    near_end = datetime.now(UTC) + timedelta(days=callback_relay.CERTIFICATE_DAYS - 3)
    ensure_certificate(tmp_path, now=near_end)
    second = certificate_path.read_bytes()
    assert second != first
    certificate_path.write_bytes(b"not a certificate")
    ensure_certificate(tmp_path)
    assert certificate_path.read_bytes() not in {b"not a certificate", second}


@pytest.fixture
def relay(tmp_path):
    forwarded: list[int] = []
    running = callback_relay.start(
        0,
        "http://127.0.0.1:8000",
        directory=tmp_path,
        on_relay=lambda: forwarded.append(1),
        hosts=("127.0.0.1",),
    )
    yield SimpleNamespace(
        port=running.port, forwarded=forwarded, cafile=str(tmp_path / "localhost.crt")
    )
    running.close()


# One HTTPS request that verifies the certificate for the name localhost.
def _get(relay: SimpleNamespace, path: str) -> tuple[int, dict[str, str], bytes]:
    context = ssl.create_default_context(cafile=relay.cafile)
    with socket.create_connection(("127.0.0.1", relay.port), timeout=5) as raw:
        with context.wrap_socket(raw, server_hostname="localhost") as tls:
            request = f"GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
            tls.sendall(request.encode())
            response = http.client.HTTPResponse(tls)
            response.begin()
            headers = {name.lower(): value for name, value in response.getheaders()}
            return response.status, headers, response.read()


def test_the_callback_goes_to_the_api_with_its_query(relay) -> None:
    query = "code=AQB%2Bx&state=s1&scope=a%20b"
    status, headers, body = _get(relay, f"{CALLBACK_PATH}?{query}")
    assert status == 307
    assert headers["location"] == f"http://127.0.0.1:8000{CALLBACK_PATH}?{query}"
    assert headers["cache-control"] == "no-store"
    assert headers["referrer-policy"] == "no-referrer"
    assert body == b""
    assert relay.forwarded == [1]


def test_the_root_answers_and_every_other_path_is_not_found(relay) -> None:
    status, _, body = _get(relay, "/")
    assert status == 200 and b"relay is running" in body
    assert _get(relay, "/favicon.ico")[0] == 404
    assert _get(relay, f"{CALLBACK_PATH}/extra?code=x")[0] == 404
    assert relay.forwarded == []


def test_an_oversized_query_is_refused(relay) -> None:
    status, headers, _ = _get(relay, f"{CALLBACK_PATH}?code={'a' * 5000}")
    assert status == 414
    assert "location" not in headers
    assert relay.forwarded == []


def test_no_request_line_is_logged(relay, capsys) -> None:
    _get(relay, f"{CALLBACK_PATH}?code=secret-code-value&state=s")
    _get(relay, "/missing?code=secret-code-value")
    captured = capsys.readouterr()
    assert "secret-code-value" not in captured.out + captured.err


def test_a_client_without_tls_does_not_stop_the_relay(relay) -> None:
    with socket.create_connection(("127.0.0.1", relay.port), timeout=5) as raw:
        try:
            raw.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
            raw.recv(64)
        except OSError:
            pass
    assert _get(relay, "/")[0] == 200


def test_a_busy_port_is_refused(relay, tmp_path) -> None:
    with pytest.raises(OSError):
        callback_relay.start(relay.port, directory=tmp_path, hosts=("127.0.0.1",))


def test_no_relay_starts_for_the_loopback_callback(monkeypatch, capsys) -> None:
    loopback = SimpleNamespace(
        connector_redirect_uri="http://127.0.0.1:8000/connectors/oauth/callback"
    )
    monkeypatch.setattr(callback_relay, "Settings", lambda: loopback)
    assert callback_relay.main([]) == 0
    assert "no relay is needed" in capsys.readouterr().out
