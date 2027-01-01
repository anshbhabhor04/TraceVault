import io
import json
import math
from datetime import datetime, timedelta, timezone


def samples(end=None):
    from scapy.all import DNS, DNSQR, IP, TCP, UDP, Ether, wrpcap

    end = end or datetime.now(timezone.utc)

    def t(m):
        return (end - timedelta(minutes=m)).isoformat()

    logs = "\n".join(
        f"{t(12 - i)} gateway {msg}"
        for i, msg in enumerate(
            [
                "Service started",
                "Connected from 192.0.2.16",
                "Failed login",
                "Failed login",
                "Failed login",
                "Configuration changed",
                "Unexpected reboot",
                "Service ready",
            ]
        )
    )
    csv = "timestamp,source,temperature,humidity\n" + "\n".join(
        f"{t(48 - i)},Lab,{round(21 + math.sin(i / 3), 2) if i != 42 else 46},{44 + i % 4}"
        for i in range(48)
        if i not in range(30, 34)
    )
    frames = []
    for i in range(8):
        pkt = (
            Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02")
            / IP(src="192.0.2.20", dst="198.51.100.4")
            / (
                UDP(dport=53) / DNS(qd=DNSQR(qname="hub.example"))
                if i == 0
                else TCP(sport=51213, dport=80 if i == 7 else 443)
            )
        )
        pkt.time = end.timestamp() - 8 + i
        frames.append(pkt)

    class Buffer(io.BytesIO):
        def close(self):
            pass

    buf = Buffer()
    wrpcap(buf, frames)
    return {
        "security.jsonl": b"\n".join(
            json.dumps(dict(timestamp=t(9 - n), source="Lab hub", message=msg)).encode()
            for n, msg in enumerate(
                ["Failed login"] * 3
                + [
                    "Login successful",
                    "Configuration changed",
                    "Audit logging disabled",
                    "Firmware updated",
                ]
            )
        ),
        "system.log": logs.encode(),
        "readings.csv": csv.encode(),
        "traffic.pcap": buf.getvalue(),
        "device.json": json.dumps(
            {
                "simulated": True,
                "timestamp": t(1),
                "source": "Hub",
                "message": "Device online",
                "firmware": "4.2.0",
            },
            indent=2,
        ).encode(),
    }
