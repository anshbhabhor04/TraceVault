import os

from app.db import (
    DATA,
    Audit,
    Base,
    Item,
    Session,
    engine,
    protect,
    sha,
    valid_chain,
)
from app.main import app
from app.seed import seed
from fastapi.testclient import TestClient

Base.metadata.create_all(engine)
with engine.begin() as conn:
    protect(conn)
seed()


def api(email="admin@tracevault.local"):
    c = TestClient(app, base_url="http://testserver/api/v1/")
    res = c.post(
        "auth/login", json=dict(email=email, password=os.environ["ADMIN_PASSWORD"])
    )
    assert res.status_code == 200, res.text
    c.headers.update({"x-csrf": c.cookies["tv_csrf"]})
    return c


def test_security():
    c = api()
    old = c.cookies["tv_refresh"]
    assert c.post("auth/refresh").status_code == 200 and old != c.cookies["tv_refresh"]
    assert c.post("cases", json={"name": "unauthorized"}).status_code == 403
    assert c.get("users").status_code == 200
    assert TestClient(app).get("/api/v1/cases").status_code == 401


def test_access():
    c = api()
    u = []
    for role in ["Viewer", "Investigator"]:
        email = role + "@example.test"
        r = c.post(
            "users",
            json=dict(
                name="Test",
                role=role,
                password=os.environ["ADMIN_PASSWORD"],
                email=email,
            ),
        )
        assert r.status_code == 200
        u.append((r.json()["id"], api(email)))
    path = "cases/" + c.post("cases", json={"name": "Role test"}).json()["id"]
    for _, client in u:
        assert client.get(path).status_code == 404
        assert client.get("audit").status_code == 403
    assert (
        c.put(path + "/members", json={"members": [x[0] for x in u]}).status_code == 200
    )
    viewer = u[0][1]
    author = u[1][1]
    assert viewer.get(path).status_code == 200
    assert viewer.put(path, json={"name": "Edit"}).status_code == 403
    assert viewer.post("cases", json={"name": "Bad"}).status_code == 403
    assert author.put(path, json={"name": "Edit"}).status_code == 200
    assert author.put(path + "/members", json={"members": []}).status_code == 403
    assert author.delete(path).status_code == 403
    assert (
        author.post(
            path + "/devices",
            json=dict(
                name="Test",
                kind="Camera",
                method="HTTP",
                address="127.0.0.1",
                port=9000,
                resource="/",
            ),
        ).status_code
        == 422
    )
    assert c.delete(path).status_code == 200


def test_workflow():
    c = api()
    path = "cases/" + c.post("cases", json={"name": "Analysis"}).json()["id"]
    d = c.post(
        path + "/devices", json=dict(name="Sensor", kind="Sensor", method="Upload")
    ).json()

    def upload(name="test.log"):
        return c.post(
            path + "/acquisitions/upload",
            files={"file": (name, b"Configuration changed")},
            data={"device_id": d["id"], "category": "Logical files"},
        )

    assert upload().status_code == 403
    assert (
        c.put(path, json=dict(name="Analysis", authorization="Lab")).status_code == 200
    )
    assert upload("../escape").status_code == 422
    job = upload()
    assert job.status_code == 202, job.text
    assert (
        c.get(path + "/acquisitions/" + job.json()["id"]).json()["status"] == "Complete"
    )
    i = c.get(path + "/evidence").json()[0]
    p = path + "/evidence/" + i["id"]
    assert i["hash"] == sha(b"Configuration changed")
    assert c.get(p + "/preview").json()["text"] == "Configuration changed"
    assert c.get(p + "/download").content == b"Configuration changed"
    assert c.post(p + "/tag", json={"value": "review"}).status_code == 200
    assert c.post(p + "/note", json={"value": "observed"}).status_code == 200
    assert c.get(path + "/logs?flagged=true").json()["total"] == 1
    assert c.get(path + "/timeline").json()["total"] > 2
    assert c.get(p).json()["valid"]
    for fmt in ("PDF", "JSON", "CSV"):
        r = c.post(
            path + "/reports",
            json=dict(
                name="Test",
                format=fmt,
                sections=[
                    "Summary",
                    "Evidence",
                    "Findings",
                    "Timeline",
                    "Notes",
                    "Custody",
                    "Charts",
                ],
            ),
        )
        assert r.status_code == 202
        report = c.get(path + "/reports").json()[0]
        assert report["status"] == "Complete"
        raw = c.get(path + "/reports/" + report["id"] + "/download").content
        assert sha(raw) == report["hash"]
        if fmt == "PDF":
            assert raw.startswith(b"%PDF")
    with Session() as db:
        file = DATA / db.get(Item, i["id"]).path
        assert file.stat().st_mode & 0o222 == 0
        file.chmod(0o600)
        file.write_bytes(b"changed")
        assert valid_chain(db.query(Audit).order_by(Audit.seq).all())
    assert c.post(p + "/verify").json()["integrity"] == "Mismatch"
    assert c.get(p + "/download").status_code == 409
    assert c.get("audit").json()["valid"]


def test_cancel_and_retry(monkeypatch):
    tasks = []
    monkeypatch.setattr(
        "app.cases.enqueue", lambda bg, kind, key: tasks.append((kind, key))
    )
    c = api()
    path = (
        "cases/"
        + c.post(
            "cases", json={"name": "Cancellation", "authorization": "training"}
        ).json()["id"]
    )
    d = c.post(
        path + "/devices",
        json={"name": "camera", "kind": "Camera", "method": "Simulator"},
    ).json()
    jobs = path + "/acquisitions"
    j = c.post(jobs, json={"device_id": d["id"], "artifact": "traffic.pcap"}).json()
    assert tasks == [("job", j["id"])]
    assert c.post(jobs + "/" + j["id"] + "/cancel").json()["status"] == "Cancelled"
    retry = c.post(jobs + "/" + j["id"] + "/retry")
    assert retry.json()["status"] == "Queued" and retry.json()["id"] != j["id"]
    assert len(tasks) == 2
    assert c.get(path + "/evidence").json() == []


def test_disabled_session_revoked():
    c = api()
    data = dict(email="temporary@example.test", name="Temporary", role="Viewer")
    u = c.post("users", json={**data, "password": os.environ["ADMIN_PASSWORD"]}).json()
    v = api(data["email"])
    assert v.get("auth/me").status_code == 200
    assert c.put("users/" + u["id"], json={**data, "active": False}).status_code == 200
    assert v.get("auth/me").status_code == 401


def test_append_only_triggers():
    import pytest
    from app.db import audit
    from sqlalchemy import text
    from sqlalchemy.exc import DatabaseError

    with Session() as db:
        audit(db, "Test", "Append-only policy")
        db.commit()
        with pytest.raises(DatabaseError):
            db.execute(text("UPDATE audit_logs SET action='edited'"))
        db.rollback()
        assert valid_chain(db.query(Audit).order_by(Audit.seq).all())


def test_image_export_and_tamper(tmp_path):
    import io
    import zipfile

    import pytest
    from app.media import read_all
    from cryptography.exceptions import InvalidSignature
    from verify_package import verify

    with pytest.raises(ValueError):
        list(read_all(io.BytesIO(b"123"), 4))
    with pytest.raises(ValueError):
        list(read_all(io.BytesIO(b"12345"), 4))
    c = api()
    path = (
        "cases/"
        + c.post("cases", json=dict(name="Media", authorization="Synthetic")).json()[
            "id"
        ]
    )
    d = c.post(
        path + "/devices",
        json=dict(name="Simulator", method="Simulator", kind="Router"),
    ).json()
    job = c.post(
        path + "/acquisitions", json=dict(device_id=d["id"], artifact="training.img")
    )
    assert job.status_code == 202
    i = c.get(path + "/evidence").json()[0]
    assert i["size"] == 1048576 and i["category"] == "Physical image"
    assert i["info"]["sector_bytes"] == 512 and i["info"]["sectors"] == 2048
    expected = b"".join(
        (b"TRACEVAULT SIMULATED SECTOR %08d" % n).ljust(512, b"\0") for n in range(2048)
    )
    assert i["hash"] == sha(expected)
    assert c.post(path + "/integrity").json()["failed"] == 0
    data = dict(name="Signed export", sections=["Evidence"], format="ZIP")
    r = c.post(path + "/reports", json=data).json()
    raw = c.get(path + "/reports/" + r["id"] + "/download")
    assert raw.status_code == 200
    key = c.get("signing-key").content
    out = tmp_path / "case.zip"
    out.write_bytes(raw.content)
    assert verify(out, key)["items"] == 1
    reference = tmp_path / "control.img"
    reference.write_bytes(expected)
    assert verify(out, key, reference)["reference_bytes_matched"] == len(expected)
    for invalid in (b"x" + expected[1:], expected[:-1], expected + b"x"):
        reference.write_bytes(invalid)
        with pytest.raises(ValueError, match="Reference"):
            verify(out, key, reference)
    with zipfile.ZipFile(out) as z:
        files = {n: z.read(n) for n in z.namelist()}
    for altered, error in [
        ("originals/" + i["id"], ValueError),
        ("manifest.json", InvalidSignature),
    ]:
        with zipfile.ZipFile(out, "w") as z:
            for name, content in files.items():
                z.writestr(
                    name,
                    content
                    if name != altered
                    else bytes([content[0] ^ 1]) + content[1:],
                )
        with pytest.raises(error):
            verify(out, key)
    with Session() as db:
        p = DATA / db.get(Item, i["id"]).path
        p.chmod(0o600)
        p.write_bytes(b"modified")
    assert c.post(path + "/integrity").json()["failed"] == 1
    assert c.get(path + "/evidence/" + i["id"] + "/preview").status_code == 409
    c.post(path + "/reports", json=data)
    assert c.get(path + "/reports").json()[0]["status"] == "Failed"


def test_locked_copy_and_fail_closed(monkeypatch, tmp_path):
    import boto3
    import pytest
    from app.db import Receipt
    from botocore.exceptions import ClientError
    from moto import mock_aws

    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="lab-archive", ObjectLockEnabledForBucket=True)
        monkeypatch.setenv("ARCHIVE_BUCKET", "lab-archive")
        c = api()
        path = (
            "cases/"
            + c.post("cases", json=dict(name="Retention", authorization="Lab")).json()[
                "id"
            ]
        )
        d = c.post(
            path + "/devices", json=dict(name="Upload", method="Upload", kind="Router")
        ).json()

        def run():
            j = c.post(
                path + "/acquisitions/upload",
                data={"device_id": d["id"], "category": "Logical files"},
                files={"file": ("log.txt", b"fixture")},
            )
            return c.get(path + "/acquisitions/" + j.json()["id"]).json()

        assert run()["status"] == "Complete"
        assert c.get(path + "/integrity").json()["locked"] == 1
        with Session() as db:
            rec = db.query(Receipt).one()
            from app.inspection import recover, review

            baseline = review(db, remote=True)
            # Other tests share a temporary database and use local storage.
            assert not any(
                "Retention verification failed" in e for e in baseline["errors"]
            )
            rec.hash = "0" * 64
            assert (
                "Retention verification failed " + rec.id
                in review(db, remote=True)["errors"]
            )
            db.rollback()

            destination = tmp_path / "recovered.bin"
            assert (
                recover(db, rec.item_id, destination)["verified"]
                and destination.read_bytes() == b"fixture"
            )
            with pytest.raises(FileExistsError):
                recover(db, rec.item_id, destination)
            with pytest.raises(ClientError):
                s3.delete_object(Bucket=rec.bucket, Key=rec.key, VersionId=rec.version)
        payload = dict(name="Archive test", sections=["Evidence"], format="JSON")
        report = c.post(path + "/reports", json=payload).json()
        with Session() as db:
            from app.db import Report
            from app.preservation import coverage

            cid = path.split("/")[-1]
            assert coverage(db, Report, cid) == (1, 1)
            receipt = db.query(Receipt).filter_by(report_id=report["id"]).one()
            receipt.until = "2000-01-01T00:00:00+00:00"
            assert coverage(db, Report, cid) == (0, 1)
            db.rollback()
        monkeypatch.setenv("ARCHIVE_BUCKET", "does-not-exist")
        assert run()["status"] == "Failed"
        assert len(c.get(path + "/evidence").json()) == 1


def test_revocation_and_origin():
    a = api()
    b = api()
    assert (
        a.post(
            "cases",
            headers={"Origin": "https://elsewhere.invalid"},
            json={"name": "Denied"},
        ).status_code
        == 403
    )
    sessions = b.get("auth/sessions").json()
    sid = next(s["id"] for s in sessions if s["current"])
    assert a.delete("auth/sessions/" + sid).status_code == 200
    assert b.get("auth/me").status_code == 401
    assert "default-src" in a.get("dashboard").headers["content-security-policy"]


def test_hardened_config(monkeypatch):
    import pytest
    from app.main import validate_deployment

    monkeypatch.setenv("HARDENED", "true")
    with pytest.raises(RuntimeError):
        validate_deployment()


def test_reject_unapproved_imaging(monkeypatch, tmp_path):
    import json

    c = api()
    case = c.post("cases", json={"name": "Lab", "authorization": "Test"}).json()
    path = "cases/" + case["id"]
    source = tmp_path / "fake"
    source.write_bytes(b"fixture")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "disk": {
                    "case_id": case["id"],
                    "serial": "SIM",
                    "path": str(source),
                    "bytes": 7,
                }
            }
        )
    )
    monkeypatch.setenv("MEDIA_MANIFEST", str(manifest))
    params = dict(
        name="Read-only media",
        kind="Camera",
        method="Media",
        resource="disk",
        identifier="Wrong",
    )
    assert c.post(path + "/devices", json=params).status_code == 422
    d = c.post(path + "/devices", json={**params, "identifier": "SIM"}).json()
    assert c.post(path + "/devices/" + d["id"] + "/test").status_code == 422
    assert source.read_bytes() == b"fixture"


def test_empty_upload_and_case_isolation():
    client = api()

    def create(name):
        return (
            "cases/"
            + client.post(
                "cases", json={"name": name, "authorization": "Test input"}
            ).json()["id"]
        )

    a, b = create("One"), create("Two")
    device = client.post(
        a + "/devices", json=dict(name="Input", method="Upload", kind="Camera")
    ).json()

    def upload(path, content):
        return client.post(
            path + "/acquisitions/upload",
            files={"file": ("test.log", content)},
            data={"device_id": device["id"], "category": "Logical files"},
        )

    assert upload(b, b"sample").status_code == 404
    assert upload(a, b"").status_code == 413
    assert client.get(a + "/acquisitions").json() == []
    assert upload(a, b"sample").status_code == 202
    evidence = client.get(a + "/evidence").json()[0]
    other = b + "/evidence/" + evidence["id"]
    assert client.get(other + "/download").status_code == 404
    assert client.post(other + "/verify").status_code == 404
    assert client.get(b + "/evidence").json() == []


def test_declared_upload_length_limit():
    client = api()
    result = client.post(
        "cases/unused/acquisitions/upload",
        headers={"content-length": "999999999"},
        content=b"fixture",
    )
    assert result.status_code == 413
