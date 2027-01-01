import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from celery import Celery

from .connectors import connector
from .db import (
    DATA,
    Alert,
    Case,
    Device,
    Flow,
    Item,
    Job,
    Log,
    Member,
    Report,
    Sensor,
    Session,
    User,
    audit,
    digest,
    now,
    options,
    sha,
    uid,
)
from .preservation import PreservationError, archive, package
from .reports import render

broker = os.getenv("REDIS_URL")
celery = Celery("tracevault", broker=broker)


def enqueue(background, kind, key):
    if broker:
        try:
            execute.apply_async(args=[kind, key], retry=False)
        except Exception:
            with Session() as db:
                obj = db.get(Job if kind == "job" else Report, key)
                if obj.status == "Queued":
                    obj.status = "Failed"
                    obj.error = "Queue unavailable. Retry after service recovery."
                    audit(db, "System", obj.error, obj.case_id)
                    db.commit()
    else:
        background.add_task(execute.run, kind, key)


def analyze(path, name, opt):
    with tempfile.TemporaryFile() as out:
        p = subprocess.run(
            [
                sys.executable,
                "-I",
                str(Path(__file__).with_name("parsers.py")),
                str(path),
            ],
            input=json.dumps([name, now(), opt]).encode(),
            stdout=out,
            stderr=subprocess.DEVNULL,
            timeout=22,
            env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8"},
        )
        if p.returncode:
            raise ValueError("Cannot parse")
        out.seek(0)
        return json.load(out)


types = {"logs": Log, "sensors": Sensor, "network": Flow, "alerts": Alert}


def save_events(db, i, rows):
    events = []
    for row in rows:
        cls = types[row.pop("kind")]
        args = dict(case_id=i.case_id, item_id=i.id, created=i.created, **row)
        events.append(cls(**args))
        for f in row["flags"]:
            events.append(
                Alert(**{**args, "message": f, "details": {"event": row["message"]}})
            )
    db.add_all(events)


def folder(opt):
    p = DATA / opt["storage"]
    if p.is_symlink() or p.resolve().parent != DATA:
        raise ValueError("Invalid storage directory")
    p.mkdir(exist_ok=True, parents=True)
    return p


def acquire(db, j, opt, user):
    d = db.get(Device, j.device_id)
    if d.deleted or any(
        d.public().get(k) != v for k, v in j.snapshot.items() if k != "tested"
    ):
        raise ValueError("Device changed")
    if (
        db.get(Case, j.case_id).status == "Closed"
        or not db.get(Case, j.case_id).authorization
    ):
        raise ValueError("Authorization missing")
    conn = connector(d)
    size = 0
    hashed = hashlib.sha256()
    start = time.monotonic()
    dest = folder(opt) / uid()
    last = [0.0]

    def observe(metrics):
        if time.monotonic() - last[0] < 0.4:
            return
        last[0] = time.monotonic()
        if db.query(Job.status).filter_by(id=j.id).scalar() == "Cancelled":
            raise InterruptedError()
        j.telemetry = metrics
        j.heartbeat = now()
        db.commit()

    conn.observe = observe
    try:
        with tempfile.NamedTemporaryFile(dir=DATA) as work:
            for block in conn.acquire(j.staging or j.artifact):
                size += len(block)
                imaging = d.method == "Media" or (
                    d.method == "Simulator" and j.artifact == "training.img"
                )
                if not imaging and (
                    size > opt["limit"] * 1048576 or time.monotonic() - start > 180
                ):
                    raise ValueError("Acquisition limit")
                hashed.update(block)
                work.write(block)
                expected = conn.metadata.get("expected_bytes", 0)
                observe({"bytes": size, "expected": expected, **conn.metadata})
                if j.status == "Cancelled":
                    return
                j.progress = (
                    min(65, int(65 * size / expected))
                    if expected
                    else min(65, j.progress + 5)
                )
            j.telemetry = {"bytes": size, **conn.metadata}
            if conn.metadata.get("dropped_messages"):
                raise PreservationError(
                    "MQTT collection overflow. Isolate the source and retry."
                )
            if not size:
                raise ValueError("Empty input")
            work.flush()
            work.seek(0)
            with dest.open("xb") as target:
                shutil.copyfileobj(work, target)
                target.flush()
                os.fsync(target.fileno())
            dest.chmod(0o440)
            if hashed.hexdigest() != digest(dest):
                raise ValueError("Copy mismatch")
            j.heartbeat = now()
            j.progress = 75
            db.commit()
            name = (
                "messages.jsonl"
                if d.method == "MQTT"
                else j.artifact.split("/")[-1] or "response.json"
            )
            try:
                info, rows = analyze(Path(work.name), name, opt)
            except Exception:
                info, rows = (
                    {
                        "warning": "Analysis failed or exceeded limits. Original retained."
                    },
                    [],
                )
            info.update(conn.metadata)
            info.update(source_path=j.artifact, device=d.identifier, command=j.command)
            db.refresh(j, with_for_update=True)
            if j.status == "Cancelled":
                dest.unlink()
                return
            i = Item(
                id=uid(),
                name=name,
                case_id=j.case_id,
                job_id=j.id,
                device_id=d.id,
                path=str(dest.relative_to(DATA)),
                size=size,
                method=d.method,
                category=j.category,
                hash=hashed.hexdigest(),
                info=info,
            )
            db.add(i)
            db.flush()
            archive(db, i, dest)
            save_events(db, i, rows)
            j.result = i.hash
            audit(
                db,
                user,
                f"Acquired {name} via {d.method} · SHA-256 {i.hash}",
                j.case_id,
                i.id,
            )

    finally:
        conn.disconnect()


@celery.task
def execute(kind, key):
    cls = Job if kind == "job" else Report
    with Session() as db:
        if (
            not db.query(cls)
            .filter_by(id=key, status="Queued")
            .update({"status": "Running", "heartbeat": now()})
        ):
            return
        db.commit()
        r = db.get(cls, key)
        actor = db.get(User, r.actor)
        user = actor.email
        opt = options(db)
        try:
            if (
                not actor.active
                or actor.role == "Viewer"
                or actor.role != "Admin"
                and not db.query(Member)
                .filter_by(user_id=actor.id, case_id=r.case_id)
                .first()
            ):
                raise ValueError()
            if cls == Job:
                acquire(db, r, opt, user)
                if r.status == "Cancelled":
                    return
                r.progress = 100
            else:
                path = folder(opt) / uid()
                if r.format == "ZIP":
                    try:
                        package(db, r, path)
                    except Exception:
                        path.unlink(missing_ok=True)
                        raise
                else:
                    raw = render(db, r)
                    path.write_bytes(raw)
                    if digest(path) != sha(raw):
                        raise PreservationError("Report failed write verification")
                path.chmod(0o440)
                r.path = str(path.relative_to(DATA))
                r.hash = digest(path)
                archive(db, r, path)
            r.status = "Complete"
            db.get(Case, r.case_id).updated = now()
            audit(db, user, kind + " completed · " + key, r.case_id)
            db.commit()
            if cls == Job and r.staging:
                try:
                    (DATA / "incoming" / r.staging).unlink(missing_ok=True)
                except OSError:
                    pass
        except Exception as exc:
            db.rollback()
            r = db.get(cls, key)
            if r.status != "Cancelled":
                r.status = "Failed"
                r.error = (
                    "Check connection, authorization, input size and storage."
                    if cls == Job
                    else "Report failed. Try fewer sections or check storage."
                )
                if isinstance(exc, PreservationError):
                    r.error = str(exc)
                audit(db, user, kind + " failed · " + key + " · " + r.error, r.case_id)
                db.commit()
