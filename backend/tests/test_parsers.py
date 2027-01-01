import pytest
from app.fixtures import samples
from app.parsers import inspect_file, stamp

ref = "2025-01-01T00:00:00+00:00"


def parse(tmp_path, name, raw):
    path = tmp_path / name
    path.write_bytes(raw)
    return inspect_file(path, name, ref, dict(gap=180, failures=3, traffic=100))


@pytest.mark.parametrize(
    "name,expected",
    [
        ("system.log", "Repeated failed logins"),
        ("readings.csv", "Missing interval"),
        ("traffic.pcap", "Unencrypted service"),
        ("device.json", None),
    ],
)
def test_samples(tmp_path, name, expected):
    info, rows = parse(tmp_path, name, samples()[name])
    assert info["type"] and rows
    if expected:
        assert any(expected in r["flags"] for r in rows)


def test_formats(tmp_path):
    assert stamp("2025-01-01T04:00:00+04:00", ref) == ref
    _, rows = parse(tmp_path, "data.jsonl", b'{"humidity":110}\n{"door":"open"}')
    assert rows[0]["flags"] == ["Impossible value"] and rows[1]["details"]["value"] == 1
    _, rows = parse(tmp_path, "syslog", b"Jan  1 00:00:01 router reboot")
    assert rows[0]["source"] == "router"
    info, _ = parse(tmp_path, "firmware.bin", b"\x00firmware-v1.0")
    assert "firmware-v1.0" in info["firmware_strings"]


def test_correlated_findings(tmp_path):
    _, logs = parse(tmp_path, "security.jsonl", samples()["security.jsonl"])
    flags = set(f for r in logs for f in r["flags"])
    assert {
        "Configuration change after suspicious login",
        "Audit logging disabled",
        "Login after repeated failures",
        "Firmware change",
    } <= flags
    _, rows = parse(
        tmp_path,
        "gps.jsonl",
        b'{"timestamp":1700000000,"gps":[50,30]}\n{"timestamp":1700000060,"gps":[51,30]}',
    )
    assert "Implausible travel" in rows[2]["flags"]
    assert rows[2]["details"]["speed_kmh"] > 6000
