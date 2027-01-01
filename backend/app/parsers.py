"""Run as a separate process. Never load user paths as code or extract archives."""

import csv
import io
import ipaddress
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import magic
from PIL import ExifTags, Image
from scapy.all import DNSQR, ICMP, IP, TCP, UDP, IPv6, PcapReader


def stamp(raw, fallback):
    try:
        if str(raw).isdigit() and len(str(raw)) in (10, 13):
            return datetime.fromtimestamp(
                int(raw) / (1000 if len(str(raw)) == 13 else 1), timezone.utc
            ).isoformat()
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if not dt.tzinfo:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError:
        try:
            dt = datetime.strptime(str(raw) + " " + fallback[:4], "%b %d %H:%M:%S %Y")
            return dt.replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            return fallback


def entry(kind, at, original, source, line, message, flags, details=None, level="Info"):
    return dict(
        kind=kind,
        at=at,
        original=str(original),
        source=str(source)[:200],
        line=line,
        message=str(message).replace("\0", "")[:3000],
        severity="High"
        if any(
            f in flags
            for f in (
                "Repeated failed logins",
                "Impossible value",
                "Unencrypted service",
                "Login after repeated failures",
                "Audit logging disabled",
                "Implausible travel",
                "Configuration change after suspicious login",
            )
        )
        else "Medium"
        if flags
        else level,
        details=details or {},
        flags=flags,
    )


class Packets:
    def can_parse(self, name, mime):
        return name.endswith((".pcap", ".pcapng")) or "pcap" in mime

    def parse(self, path, ref, opt):
        volumes = {}
        contacts = {}
        known = set(opt.get("known", []))
        with PcapReader(str(path)) as packets:
            for n, p in enumerate(packets, 1):
                if n > 10000:
                    raise ValueError("Packet limit")
                ip = p.getlayer(IP) or p.getlayer(IPv6)
                if not ip:
                    continue
                t = float(p.time)
                dt = datetime.fromtimestamp(t, timezone.utc).isoformat()
                transport = (
                    "TCP"
                    if TCP in p
                    else "UDP"
                    if UDP in p
                    else "ICMP"
                    if ICMP in p
                    else "IP"
                )
                src, dst = (
                    (int(p.sport), int(p.dport))
                    if transport in ("TCP", "UDP")
                    else (0, 0)
                )
                proto = {
                    80: "HTTP",
                    21: "FTP",
                    23: "Telnet",
                    53: "DNS",
                    443: "HTTPS",
                    1883: "MQTT",
                    22: "SSH",
                }.get(dst, transport)
                query = p[DNSQR].qname.decode(errors="replace") if DNSQR in p else ""
                flags = []
                if proto in ("HTTP", "Telnet", "FTP", "MQTT"):
                    flags.append("Unencrypted service")
                if ip.dst not in known:
                    flags.append("Unknown destination")
                    known.add(ip.dst)
                sec = int(t)
                destinations = contacts.setdefault((ip.src, sec // 60), set())
                if ip.dst not in destinations:
                    destinations.add(ip.dst)
                    if len(destinations) == opt.get("burst", 20):
                        flags.append("Destination burst")
                v = volumes.get(sec, 0)
                volumes[sec] = v + len(p)
                if v <= opt["traffic"] < volumes[sec]:
                    flags.append("Traffic spike")
                yield entry(
                    "network",
                    dt,
                    str(p.time),
                    ip.src,
                    n,
                    f"{ip.src}:{src} → {ip.dst}:{dst} · {proto} {query}",
                    flags,
                    dict(
                        src=ip.src,
                        dst=ip.dst,
                        sport=src,
                        dport=dst,
                        protocol=proto,
                        transport=transport,
                        dns=query,
                        bytes=len(p),
                    ),
                )


ranges = {
    "temperature": (-90, 110),
    "humidity": (0, 100),
    "motion": (0, 1),
    "door": (0, 1),
    "power": (0, 100000),
    "latitude": (-90, 90),
    "longitude": (-180, 180),
}


class Records:
    def can_parse(self, name, mime):
        return (
            name.endswith(
                (".csv", ".log", ".txt", ".json", ".jsonl", ".ndjson", ".syslog")
            )
            or mime.startswith("text/")
            or "json" in mime
        )

    def rows(self, text):
        lines = text.splitlines()
        if not lines:
            return
        if text.strip().startswith(("[", "{")):
            try:
                data = json.loads(text)
                yield from enumerate(data if isinstance(data, list) else [data], 1)
                return
            except ValueError:
                pass
        if "," in lines[0] and any(
            x in lines[0].lower().split(",")
            for x in ("time", "timestamp", "sensor", "message", "temperature")
        ):
            yield from enumerate(csv.DictReader(io.StringIO(text)), 2)
            return
        for n, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                yield n, json.loads(line)
                continue
            except ValueError:
                pass
            m = re.match(
                r"^(?:<\d+>)?(\d{4}-\d\d-\d\d[T ]\S+|[A-Z][a-z]{2}\s+\d+ \d\d:\d\d:\d\d)\s+(\S+)\s+(.*)",
                line,
            )
            yield (
                n,
                dict(zip(("timestamp", "source", "message"), m.groups()))
                if m
                else dict(message=line),
            )

    def parse(self, path, ref, opt):
        previous = {}
        failed = {}
        suspicious = {}
        gps = {}
        seen = set()
        values = {}
        if path.stat().st_size > 16 * 1024**2:
            raise ValueError("Text limit")
        for n, row in self.rows(
            path.read_text(encoding="utf-8-sig", errors="replace").replace("\0", "")
        ):
            if n > 10000:
                raise ValueError("Row limit")
            if not isinstance(row, dict):
                row = {"message": str(row)}
            raw = row.get("timestamp", row.get("time", row.get("ts", "")))
            at = stamp(raw, ref)
            ts = datetime.fromisoformat(at).timestamp()
            source = str(row.get("source", row.get("device", "Device")))
            sensor = str(row.get("sensor", row.get("type", ""))).lower()
            if sensor in ranges:
                row[sensor] = row.get("value")
            if isinstance(row.get("gps"), dict):
                row.update(row["gps"])
            if isinstance(row.get("gps"), list) and len(row["gps"]) == 2:
                row["latitude"], row["longitude"] = row["gps"]
            speed = None
            if "latitude" in row and "longitude" in row and raw:
                try:
                    lat, lon = float(row["latitude"]), float(row["longitude"])
                    if -90 <= lat <= 90 and -180 <= lon <= 180:
                        if source in gps:
                            prev, a, b = gps[source]
                            if ts > prev:
                                angle = (
                                    math.sin(math.radians(lat - a) / 2) ** 2
                                    + math.cos(math.radians(lat))
                                    * math.cos(math.radians(a))
                                    * math.sin(math.radians(lon - b) / 2) ** 2
                                )
                                speed = round(
                                    2
                                    * 6371
                                    * math.asin(math.sqrt(min(1, max(0, angle))))
                                    * 3600
                                    / (ts - prev),
                                    1,
                                )
                        gps[source] = (ts, lat, lon)
                except (ValueError, TypeError):
                    pass
            keys = [k for k in ranges if k in row]
            for k in keys or ["log"]:
                flags = []
                key = (source, k)
                if key in previous:
                    delta = ts - previous[key]
                    if delta < 0:
                        flags.append("Time jump")
                    if delta > opt["gap"]:
                        flags.append("Log gap" if k == "log" else "Missing interval")
                previous[key] = ts
                if k == "log":
                    msg = str(row.get("message", row.get("msg", json.dumps(row))))
                    window = opt.get("failure_window", 300)
                    failed[source] = [
                        x for x in failed.get(source, []) if 0 <= ts - x <= window
                    ]
                    if re.search(
                        r"failed (login|password)|authentication fail|login failed",
                        msg,
                        re.I,
                    ):
                        failed[source].append(ts)
                        if len(failed[source]) == opt["failures"]:
                            flags.append("Repeated failed logins")
                    elif re.search(
                        r"login (successful|succeeded)|accepted (password|publickey)|authentication success",
                        msg,
                        re.I,
                    ):
                        if len(failed[source]) >= opt["failures"]:
                            flags.append("Login after repeated failures")
                            suspicious[source] = ts
                        failed[source] = []
                    if re.search(
                        r"(audit( logging)?|logging) (disabled|stopped)|logs? (cleared|erased)",
                        msg,
                        re.I,
                    ):
                        flags.append("Audit logging disabled")
                    if re.search(
                        r"firmware (updated|changed|flashed|downgraded)", msg, re.I
                    ):
                        flags.append("Firmware change")
                    if re.search(r"reboot|system restart", msg, re.I):
                        flags.append("Unexpected reboot")
                    if re.search(r"config\w* (changed|updated|modified)", msg, re.I):
                        flags.append("Configuration change")
                        if (
                            source in suspicious
                            and 0 <= ts - suspicious[source] <= window
                        ):
                            flags.append("Configuration change after suspicious login")
                    for addr in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", msg):
                        try:
                            ipaddress.ip_address(addr)
                        except ValueError:
                            continue
                        if addr not in seen:
                            seen.add(addr)
                            flags.append("New IP address")
                    level = str(row.get("severity", row.get("level", "Info"))).title()
                    if re.search("error|critical|fatal", msg, re.I):
                        level = "High"
                    yield entry(
                        "logs",
                        at,
                        raw,
                        source,
                        n,
                        msg,
                        list(dict.fromkeys(flags)),
                        level=level,
                    )
                else:
                    if (
                        k == "latitude"
                        and speed is not None
                        and speed > opt.get("speed", 350)
                    ):
                        flags.append("Implausible travel")
                    val = row[k]
                    unit = str(
                        row.get(
                            "unit",
                            dict(temperature="°C", humidity="%", power="W").get(k, ""),
                        )
                    )
                    try:
                        v = float(
                            {"open": 1, "closed": 0, "true": 1, "false": 0}.get(
                                str(val).lower(), val
                            )
                        )
                    except (ValueError, TypeError):
                        v = None
                    if v is None or not math.isfinite(v):
                        flags.append("Impossible value")
                        v = None
                    else:
                        if (
                            not ranges[k][0] <= v <= ranges[k][1]
                            or k in ("door", "motion")
                            and v not in (0, 1)
                        ):
                            flags.append("Impossible value")
                        history = values.setdefault(key, [])
                        if (
                            k not in ("door", "motion", "latitude", "longitude")
                            and len(history) >= 5
                            and abs(v - statistics.mean(history))
                            > max(0.01, 3 * statistics.pstdev(history))
                        ):
                            flags.append("Sensor outlier")
                        history.append(v)
                        del history[:-30]
                    yield entry(
                        "sensors",
                        at,
                        raw,
                        source,
                        n,
                        f"{k.title()} · {val} {unit}",
                        flags,
                        dict(sensor=k, value=v, unit=unit, speed_kmh=speed),
                    )


class Metadata:
    def can_parse(self, *args):
        return True

    def parse(self, path, ref, opt):
        return []


def inspect_file(path, name, ref, opt):
    st = path.stat()
    mime = magic.from_file(str(path), mime=True)
    info = dict(
        type=mime,
        working_permissions=oct(st.st_mode & 0o777),
        working_owner=st.st_uid,
        working_modified_utc=datetime.fromtimestamp(
            st.st_mtime, timezone.utc
        ).isoformat(),
    )
    if mime.startswith("image/"):
        with Image.open(path) as im:
            info.update(
                dimensions=str(im.size),
                exif={
                    ExifTags.TAGS.get(i, str(i)): str(v)[:500]
                    for i, v in im.getexif().items()
                },
            )
        if shutil.which("exiftool"):
            out = subprocess.check_output(
                [
                    "exiftool",
                    "-j",
                    "-Make",
                    "-Model",
                    "-SerialNumber",
                    "-DateTimeOriginal",
                    "-GPSPosition",
                    str(path),
                ],
                timeout=4,
            )
            info["camera"] = {
                k: v for k, v in json.loads(out)[0].items() if k != "SourceFile"
            }
    if name.endswith((".bin", ".img", ".fw", ".rom")):
        with path.open("rb") as f:
            info["firmware_strings"] = [
                x.decode() for x in re.findall(rb"[ -~]{8,120}", f.read(1024**2))[:60]
            ]
    parser = next(
        p for p in [Packets(), Records(), Metadata()] if p.can_parse(name.lower(), mime)
    )
    rows = (
        list(parser.parse(path, ref, opt))
        if not name.lower().endswith((".bin", ".img", ".fw", ".rom"))
        else []
    )
    if len(rows) > 10000:
        raise ValueError("Event limit")
    return info, rows


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (12, 12))
    resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024**2,) * 2)
    print(
        json.dumps(
            inspect_file(Path(sys.argv[1]), *json.load(sys.stdin)), allow_nan=False
        )
    )
