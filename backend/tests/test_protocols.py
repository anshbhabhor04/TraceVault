"""Exercise real TLS, SFTP and MQTT clients against isolated loopback fixture servers."""

import asyncio
import io
import socket
import ssl
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from types import SimpleNamespace

import paramiko
import pytest
from amqtt.broker import Broker
from app.connectors import connector
from app.db import cipher
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

HOST = "127.0.0.1"
PAYLOAD = b'{"sensor":"temperature","value":22}'


@pytest.fixture
def local(monkeypatch):
    # The production policy rejects loopback. Substitute a loopback-only policy for this fixture.
    def local_only(d):
        assert d.address == HOST and d.port > 0

    monkeypatch.setattr("app.connectors.allowed", local_only)
    return SimpleNamespace(
        address=HOST,
        method="HTTP",
        resource="/data.json",
        username="fixture",
        secret=cipher().encrypt(b"fixture-secret").decode(),
    )


@pytest.fixture
def tls(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, HOST)])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ip_address(HOST))]), False
        )
        .sign(key, hashes.SHA256())
    )
    pem = tmp_path / "fixture.pem"
    private = tmp_path / "key.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    monkeypatch.setenv("DEVICE_CA", str(pem))
    return str(pem), str(private)


def test_https_over_tls(local, tls):
    class Fixture(BaseHTTPRequestHandler):
        def do_GET(self):
            if (
                self.path != "/data.json"
                or self.headers.get("Authorization") != "Bearer fixture-secret"
            ):
                return self.send_error(403)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(PAYLOAD)

    with ThreadingHTTPServer((HOST, 0), Fixture) as server:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(*tls)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            local.port = server.server_port
            c = connector(local)
            c.test_connection()
            assert b"".join(c.acquire(local.resource)) == PAYLOAD
        finally:
            server.shutdown()


def test_mqtt_over_tls(local, tls):
    async def run():
        with socket.socket() as s:
            s.bind((HOST, 0))
            port = s.getsockname()[1]
        broker = Broker(
            config={
                "listeners": {
                    "default": {
                        "type": "tcp",
                        "bind": f"{HOST}:{port}",
                        "ssl": True,
                        "certfile": tls[0],
                        "keyfile": tls[1],
                    }
                },
                "plugins": {
                    "amqtt.plugins.authentication.AnonymousAuthPlugin": {
                        "allow_anonymous": True
                    }
                },
            }
        )
        await broker.start()
        local.method = "MQTT"
        local.resource = "lab/temperature"
        local.port = port
        c = connector(local)
        try:

            async def publish():
                for _ in range(30):
                    await asyncio.sleep(0.1)
                    await broker.internal_message_broadcast(local.resource, PAYLOAD, 1)

            task = asyncio.create_task(publish())
            result = await asyncio.to_thread(
                lambda: next(c.acquire(local.resource), None)
            )
            assert result == PAYLOAD + b"\n"
        finally:
            task.cancel()
            await asyncio.to_thread(c.disconnect)
            await broker.shutdown()

    asyncio.run(run())


def test_pinned_sftp_read(local, monkeypatch, tmp_path):
    class Auth(paramiko.ServerInterface):
        def check_auth_password(self, user, password):
            return (
                paramiko.AUTH_SUCCESSFUL
                if (user, password) == ("fixture", "fixture-secret")
                else paramiko.AUTH_FAILED
            )

        def check_channel_request(self, kind, chanid):
            return (
                paramiko.OPEN_SUCCEEDED
                if kind == "session"
                else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
            )

    class Files(paramiko.SFTPServerInterface):
        def stat(self, path):
            info = paramiko.SFTPAttributes()
            info.st_size = len(PAYLOAD)
            info.st_uid = 123
            info.st_mode = 0o440
            return info

        def open(self, path, flags, attr):
            if path != "/data.json" or flags != 0:
                return paramiko.SFTP_PERMISSION_DENIED
            file = paramiko.SFTPHandle(flags)
            file.readfile = io.BytesIO(PAYLOAD)
            return file

    with socket.socket() as server:
        server.bind((HOST, 0))
        server.listen(1)
        local.port = server.getsockname()[1]
        local.method = "SFTP"
        key = paramiko.RSAKey.generate(2048)
        known = tmp_path / "known_hosts"
        known.write_text(f"[{HOST}]:{local.port} {key.get_name()} {key.get_base64()}\n")
        monkeypatch.setenv("SSH_KNOWN_HOSTS", str(known))

        def serve():
            with paramiko.Transport(server.accept()[0]) as t:
                t.add_server_key(key)
                t.set_subsystem_handler("sftp", paramiko.SFTPServer, Files)
                t.start_server(server=Auth())
                t.join(timeout=12)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        c = connector(local)
        try:
            assert b"".join(c.acquire(local.resource)) == PAYLOAD
            assert c.metadata["source_permissions"] == "0o440"
        finally:
            c.disconnect()
            thread.join(3)
