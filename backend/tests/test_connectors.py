"""Offline transport contract checks. No external endpoints are contacted."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from app.connectors import connector
from app.db import cipher


@pytest.fixture
def device(monkeypatch):
    monkeypatch.setenv("DEVICE_ALLOWLIST", "192.0.2.10:8443")
    return SimpleNamespace(
        address="192.0.2.10",
        port=8443,
        method="HTTP",
        username="readonly",
        resource="/events.log",
        secret=cipher().encrypt(b"testtoken").decode(),
    )


def test_origin_and_path(device):
    for bad in ("127.0.0.1", "169.254.169.254", "192.0.2.11", "example.test"):
        device.address = bad
        with pytest.raises(ValueError):
            connector(device)
    device.address = "192.0.2.10"
    for path in ("//example.test", "/../file", "/#"):
        device.resource = path
        with pytest.raises(ValueError):
            connector(device)


def test_https(device, monkeypatch):
    client = MagicMock()
    monkeypatch.setattr("http.client.HTTPSConnection", client)
    res = client.return_value.getresponse.return_value
    res.status = 200
    res.read.side_effect = [b"events", b""]
    c = connector(device)
    assert b"".join(c.acquire(device.resource)) == b"events"
    client.return_value.request.assert_called_once_with(
        "GET", "/events.log", headers={"Authorization": "Bearer testtoken"}
    )
    res.status = 302
    with pytest.raises(ValueError):
        list(c.acquire(device.resource))


def test_sftp(device, monkeypatch):
    device.method = "SFTP"
    client = MagicMock()
    monkeypatch.setattr("paramiko.SSHClient", client)
    fs = client.return_value.open_sftp.return_value
    fs.open.return_value.__enter__.return_value.read.side_effect = [b"logs", b""]
    c = connector(device)
    assert list(c.acquire(device.resource)) == [b"logs"]
    fs.open.assert_called_once_with("/events.log", "rb")
    client.return_value.load_host_keys.assert_called_once()
    c.disconnect()


def test_mqtt(device, monkeypatch):
    device.method = "MQTT"
    client = MagicMock()
    monkeypatch.setattr("paho.mqtt.client.Client", client)
    m = client.return_value
    m.loop_start.side_effect = lambda: m.on_connect(m, None, None, 0, None)
    m.subscribe.side_effect = lambda topic, qos: m.on_message(
        m, None, SimpleNamespace(payload=b'{"motion":1}')
    )
    c = connector(device)
    assert next(c.acquire(device.resource)) == b'{"motion":1}\n'
    m.tls_set.assert_called_once()
    c.disconnect()
