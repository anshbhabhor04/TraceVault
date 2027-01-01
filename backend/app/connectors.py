"""Read-only connectors. Only operator-allowlisted, fixed resources can be contacted."""

import http.client
import ipaddress
import os
import queue
import re
import ssl
import time
from datetime import datetime, timezone

from . import media
from .db import DATA, cipher
from .fixtures import samples


def allowed(d):
    if d.method in ["Simulator", "Upload"]:
        return
    if os.getenv("DEMO_LOGIN") == "true":
        raise ValueError("Live connectors are disabled in demo mode")
    if d.method == "Media":
        media.selected(d)
        return
    if d.method == "Lab":
        if not os.getenv("LAB_INTERFACE"):
            raise ValueError("Lab capture disabled")
        return
    ip = ipaddress.ip_address(d.address)
    key = f"{d.address}:{d.port}"
    if (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or key not in os.getenv("DEVICE_ALLOWLIST", "").split(",")
    ):
        raise ValueError("Address and port must be approved by the server operator")
    if (
        not re.fullmatch(r"[A-Za-z0-9_./-]{1,256}", d.resource)
        or ".." in d.resource
        or d.resource.startswith("//")
    ):
        raise ValueError("Specify a fixed resource without traversal")
    if d.method != "MQTT" and not d.resource.startswith("/"):
        raise ValueError("An absolute resource path is required")


class Connector:
    def __init__(self, d):
        allowed(d)
        self.d = d
        self.metadata = {}
        self.observe = lambda metrics: None
        self.password = cipher().decrypt(d.secret.encode()).decode() if d.secret else ""

    def list_artifacts(self):
        return [self.d.resource]

    def test_connection(self):
        return self.list_artifacts()

    def disconnect(self):
        pass

    def acquire(self, artifact):
        raise NotImplementedError


class Upload(Connector):
    def list_artifacts(self):
        return ["Local file"]

    def acquire(self, artifact):
        with (DATA / "incoming" / artifact).open("rb") as f:
            while chunk := f.read(262144):
                yield chunk


class Media(Connector):
    def list_artifacts(self):
        return [self.d.resource + ".img"]

    def test_connection(self):
        with media.open_source(media.selected(self.d)):
            return self.list_artifacts()

    def acquire(self, artifact):
        yield from media.image(media.selected(self.d), self.metadata)


class Simulator(Connector):
    def list_artifacts(self):
        return [
            "system.log",
            "readings.csv",
            "traffic.pcap",
            "device.json",
            "training.img",
            "security.jsonl",
        ]

    def acquire(self, artifact):
        if artifact == "training.img":
            yield from media.image(None, self.metadata)
            return
        data = samples()[artifact]
        for i in range(0, len(data), max(1, len(data) // 8)):
            time.sleep(0.14)
            yield data[i : i + max(1, len(data) // 8)]


class HTTP(Connector):
    def test_connection(self):
        c = http.client.HTTPSConnection(
            self.d.address,
            self.d.port,
            timeout=8,
            context=ssl.create_default_context(cafile=os.getenv("DEVICE_CA") or None),
        )
        try:
            c.connect()
        finally:
            c.close()
        return self.list_artifacts()

    def acquire(self, artifact):
        c = http.client.HTTPSConnection(
            self.d.address,
            self.d.port,
            timeout=8,
            context=ssl.create_default_context(cafile=os.getenv("DEVICE_CA") or None),
        )
        try:
            c.request(
                "GET",
                artifact,
                headers={"Authorization": "Bearer " + self.password}
                if self.password
                else {},
            )
            res = c.getresponse()
            if res.status != 200:
                raise ValueError("Remote API rejected request")
            self.metadata["http_last_modified"] = res.getheader("Last-Modified")
            while data := res.read(65536):
                yield data
        finally:
            c.close()


class SFTP(Connector):
    def connect(self):
        import paramiko

        self.client = paramiko.SSHClient()
        self.client.load_host_keys(
            os.getenv("SSH_KNOWN_HOSTS", str(DATA / "known_hosts"))
        )
        self.client.connect(
            self.d.address,
            self.d.port,
            self.d.username,
            password=self.password,
            timeout=8,
            banner_timeout=8,
            auth_timeout=8,
            allow_agent=False,
            look_for_keys=False,
        )
        self.fs = self.client.open_sftp()
        self.fs.get_channel().settimeout(8)

    def test_connection(self):
        self.connect()
        self.fs.stat(self.d.resource)
        return self.list_artifacts()

    def acquire(self, artifact):
        self.connect()
        attributes = self.fs.stat(artifact)
        self.metadata.update(
            source_uid=attributes.st_uid,
            source_gid=attributes.st_gid,
            source_permissions=oct(attributes.st_mode & 0o7777)
            if attributes.st_mode
            else None,
            source_mtime=attributes.st_mtime,
            source_modified_utc=datetime.fromtimestamp(
                attributes.st_mtime, timezone.utc
            ).isoformat()
            if attributes.st_mtime
            else None,
        )
        with self.fs.open(artifact, "rb") as f:
            while data := f.read(65536):
                yield data

    def disconnect(self):
        if hasattr(self, "client"):
            self.client.close()


class MQTT(Connector):
    def connect(self):
        import paho.mqtt.client as mqtt

        self.q = queue.Queue(256)
        self.client = c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        c.tls_set(ca_certs=os.getenv("DEVICE_CA") or None)
        c.connect_timeout = 8
        if self.d.username:
            c.username_pw_set(self.d.username, self.password)

        def on_message(c, u, m):
            if self.q.full() or len(m.payload) > 1048576:
                self.metadata["dropped_messages"] = (
                    self.metadata.get("dropped_messages", 0) + 1
                )
            else:
                self.q.put_nowait(m.payload)

        c.on_message = on_message
        c.on_connect = lambda c, u, f, rc, p: self.q.put(rc == 0)
        c.connect(self.d.address, self.d.port)
        c.loop_start()
        if self.q.get(timeout=8) != True:
            raise ValueError("MQTT denied")

    def test_connection(self):
        self.connect()
        return self.list_artifacts()

    def acquire(self, artifact):
        self.connect()
        self.client.subscribe(artifact, qos=1)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                payload = self.q.get(timeout=0.5)
                if not isinstance(payload, bytes):
                    raise ValueError("Subscription interrupted")
                self.metadata["messages"] = self.metadata.get("messages", 0) + 1
                yield payload + b"\n"
            except queue.Empty:
                continue

    def disconnect(self):
        if hasattr(self, "client"):
            self.client.disconnect()
            self.client.loop_stop()


class Lab(Connector):
    def list_artifacts(self):
        return ["lab.pcap"]

    def test_connection(self):
        from scapy.all import get_if_list

        if os.environ["LAB_INTERFACE"] not in get_if_list():
            raise ValueError("Missing interface")
        return self.list_artifacts()

    def acquire(self, artifact):
        import tempfile

        from scapy.all import sniff, wrpcap

        metrics = {"packets": 0, "bytes": 0}

        def observe(packet):
            metrics["packets"] += 1
            metrics["bytes"] += len(packet)
            self.observe(dict(metrics))

        frames = sniff(
            iface=os.environ["LAB_INTERFACE"],
            timeout=10,
            count=1000,
            promisc=False,
            prn=observe,
        )
        if not frames:
            raise ValueError("No packets")
        with tempfile.NamedTemporaryFile() as f:
            wrpcap(f.name, frames)
            yield f.read()


registry = {
    "Simulator": Simulator,
    "Media": Media,
    "Upload": Upload,
    "HTTP": HTTP,
    "SFTP": SFTP,
    "MQTT": MQTT,
    "Lab": Lab,
}


def connector(d):
    return registry[d.method](d)
