"""Local HTTPS hop for provider redirects (D-121): python -m app.callback_relay.

Meta redirects an authorization only to an HTTPS address registered on its app, and the hosted
API that would receive it belongs to specification 020. On the owner's workstation this relay
listens on the loopback addresses for the port of TRACKING_CONNECTOR_REDIRECT_URI, which must be
https://localhost[:port]/connectors/oauth/callback, with a self-signed certificate for localhost
kept in the ignored local-data/relay folder. It answers that one path with a temporary redirect
(307) to the same path and query on the loopback API. The browser then reaches the API's own
callback with the session and binding cookies it holds for 127.0.0.1, so the single-use state,
the binding cookie and PKCE are checked exactly as for a direct callback, and the API exchanges
the code with the same registered redirect URI.

The root path answers with a short page, so that the certificate can be accepted before a
connect. Every other path is 404. Request lines carry authorization codes, so nothing is logged,
and no answer may be cached or send a referrer. The relay reads no other setting, stores nothing
and calls nothing. It is a development aid for one workstation, not a hosted callback (020).
"""

import argparse
import ipaddress
import socket
import socketserver
import ssl
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from app.config import PROJECT_ROOT, Settings

CALLBACK_PATH = "/connectors/oauth/callback"
DEFAULT_TARGET = "http://127.0.0.1:8000"
CERTIFICATE_DIRECTORY = PROJECT_ROOT / "local-data" / "relay"
CERTIFICATE_DAYS = 90
# A certificate this close to its end is replaced at the next start.
RENEW_BEFORE = timedelta(days=7)
# The API accepts a code of at most 2,048 and a state of at most 128 characters; a provider adds
# a few parameters of its own (Google sends scope and iss).
MAX_QUERY = 4096
HANDSHAKE_TIMEOUT = 10
LOOPBACK_HOSTS = ("127.0.0.1", "::1")
LOOPBACK_NAMES = {"127.0.0.1", "localhost", "::1"}
ROOT_PAGE = b"The Connect callback relay is running. You can close this tab.\n"


# The relay's port for a connector callback, or None when the callback is the API's own loopback
# route and no relay is needed. Any other callback is refused: a hosted HTTPS callback is the API
# itself (020), never this relay.
def relay_port(redirect_uri: str) -> int | None:
    parts = urlsplit(redirect_uri)
    if parts.scheme == "http" and parts.hostname in LOOPBACK_NAMES:
        return None
    if (
        parts.scheme != "https"
        or parts.hostname != "localhost"
        or parts.path != CALLBACK_PATH
        or parts.query
        or parts.fragment
        or parts.username
        or parts.password
    ):
        raise ValueError("The relay serves only https://localhost/connectors/oauth/callback.")
    return parts.port or 443


# The loopback API origin the relay forwards to. Only a loopback HTTP(S) origin is accepted, so
# the relay can never send a browser and its authorization code anywhere else.
def checked_target(target: str) -> str:
    parts = urlsplit(target)
    if (
        parts.scheme not in {"http", "https"}
        or parts.hostname not in LOOPBACK_NAMES
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
        or parts.username
        or parts.password
    ):
        raise ValueError("The relay forwards only to the loopback API origin.")
    _ = parts.port  # a port outside 0-65535 raises ValueError here
    return f"{parts.scheme}://{parts.netloc}"


# Where the browser goes next: the same path and the unchanged query on the API.
def target_location(target: str, query: str) -> str:
    return f"{target}{CALLBACK_PATH}" + (f"?{query}" if query else "")


def _covers_localhost(certificate: x509.Certificate) -> bool:
    try:
        names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    except x509.ExtensionNotFound:
        return False
    return "localhost" in names.value.get_values_for_type(x509.DNSName)


# The certificate and key files, created when missing, unreadable, not for localhost, or within
# RENEW_BEFORE of their end. The key is a P-256 key in the ignored local-data folder; it protects
# only this local hop, and replacing it costs one more browser warning.
def ensure_certificate(
    directory: Path = CERTIFICATE_DIRECTORY, now: datetime | None = None
) -> tuple[Path, Path]:
    certificate_path, key_path = directory / "localhost.crt", directory / "localhost.key"
    now = now or datetime.now(UTC)
    if certificate_path.is_file() and key_path.is_file():
        try:
            current = x509.load_pem_x509_certificate(certificate_path.read_bytes())
            serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        except ValueError:
            current = None
        if (
            current is not None
            and _covers_localhost(current)
            and current.not_valid_before_utc <= now
            and current.not_valid_after_utc - now > RENEW_BEFORE
        ):
            return certificate_path, key_path
    directory.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=CERTIFICATE_DAYS))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("localhost"),
                    x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                    x509.IPAddress(ipaddress.ip_address("::1")),
                ]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256())
    )
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    certificate_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return certificate_path, key_path


class _Handler(BaseHTTPRequestHandler):
    server: "_RelayServer"
    server_version = "ConnectRelay"
    sys_version = ""
    timeout = HANDSHAKE_TIMEOUT

    def do_GET(self) -> None:  # noqa: N802 (http.server naming)
        parts = urlsplit(self.path)
        if parts.path == CALLBACK_PATH:
            if len(parts.query) > MAX_QUERY:
                self._answer(414)
                return
            self._answer(307, location=target_location(self.server.target, parts.query))
            if self.server.on_relay is not None:
                self.server.on_relay()
        elif parts.path == "/":
            self._answer(200, ROOT_PAGE)
        else:
            self._answer(404)

    def _answer(self, status: int, body: bytes = b"", location: str | None = None) -> None:
        self.send_response(status)
        if location is not None:
            self.send_header("Location", location)
        if body:
            self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if body:
            self.wfile.write(body)

    # Request lines carry authorization codes: nothing is logged, errors included.
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


# A threaded HTTPS server on one loopback address that owns its port. On Windows SO_REUSEADDR
# would let it bind next to a running server (R011-09), so it is off and SO_EXCLUSIVEADDRUSE is
# on. The TLS handshake runs in each connection's own thread, so a client that stalls cannot hold
# up the next one.
class _RelayServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        context: ssl.SSLContext,
        target: str,
        on_relay: Callable[[], None] | None,
    ) -> None:
        self.address_family = socket.AF_INET6 if ":" in address[0] else socket.AF_INET
        self.context, self.target, self.on_relay = context, target, on_relay
        super().__init__(address, _Handler)

    def server_bind(self) -> None:
        if sys.platform == "win32":
            self.allow_reuse_address = False
            exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if exclusive is not None:
                self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        # TCPServer's bind without HTTPServer's reverse name lookup, which can stall on Windows.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "localhost", self.server_address[1]

    def get_request(self) -> tuple[socket.socket, object]:
        connection, address = self.socket.accept()
        wrapped = self.context.wrap_socket(
            connection, server_side=True, do_handshake_on_connect=False
        )
        return wrapped, address

    def finish_request(self, request: ssl.SSLSocket, client_address: object) -> None:
        request.settimeout(HANDSHAKE_TIMEOUT)
        try:
            request.do_handshake()
        except (ssl.SSLError, OSError):
            # A browser that has not yet accepted the certificate ends the handshake here.
            return
        super().finish_request(request, client_address)


@dataclass
class Relay:
    port: int
    servers: list[_RelayServer]

    def close(self) -> None:
        for server in self.servers:
            server.shutdown()
            server.server_close()


def _ipv6_loopback() -> bool:
    if not socket.has_ipv6:
        return False
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
    except OSError:
        return False
    return True


# Start the relay on every available loopback address and return it. A busy port raises
# OSError. Port 0 picks a free port (tests), shared by the addresses that follow.
def start(
    port: int,
    target: str = DEFAULT_TARGET,
    *,
    directory: Path = CERTIFICATE_DIRECTORY,
    on_relay: Callable[[], None] | None = None,
    hosts: Sequence[str] = LOOPBACK_HOSTS,
) -> Relay:
    target = checked_target(target)
    certificate_path, key_path = ensure_certificate(directory)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certificate_path, key_path)
    relay = Relay(port, [])
    try:
        for host in hosts:
            if ":" in host and not _ipv6_loopback():
                continue
            server = _RelayServer((host, relay.port), context, target, on_relay)
            relay.port = server.server_address[1]
            relay.servers.append(server)
            threading.Thread(
                target=server.serve_forever, name=f"callback-relay-{host}", daemon=True
            ).start()
    except BaseException:
        relay.close()
        raise
    if not relay.servers:
        raise OSError("No loopback address is available for the relay.")
    return relay


def address(port: int) -> str:
    return "https://localhost" + ("" if port == 443 else f":{port}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.callback_relay",
        description="Forward provider redirects from https://localhost to the loopback API.",
    )
    parser.add_argument("--target", default=DEFAULT_TARGET, help="The loopback API origin.")
    options = parser.parse_args(argv)
    settings = Settings()
    port = relay_port(settings.connector_redirect_uri)
    if port is None:
        print("The connector callback is the API's own loopback route: no relay is needed.")
        return 0
    try:
        relay = start(
            port,
            options.target,
            on_relay=lambda: print("A provider redirect was forwarded to the API.", flush=True),
        )
    except OSError:
        print(f"Port {port} is in use or cannot be opened: the relay did not start.")
        return 1
    print(f"Relay on {address(relay.port)} to {checked_target(options.target)}. Ctrl+C stops it.")
    print(f"Open {address(relay.port)}/ once in the browser to accept its certificate.")
    try:
        while True:
            # time.sleep, unlike an untimed wait, lets Ctrl+C through on Windows.
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        relay.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
