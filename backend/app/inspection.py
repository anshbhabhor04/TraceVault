"""Read-only installation checks and non-destructive version-pinned recovery."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from .db import (
    DATA,
    Audit,
    Item,
    Job,
    Receipt,
    Report,
    Session,
    audit,
    digest,
    now,
    valid_chain,
)
from .preservation import check_item, custody, s3, storage


def review(db, remote=False):
    errors = []
    chain = db.query(Audit).order_by(Audit.seq).all()
    if not chain or not valid_chain(chain):
        errors.append("Audit chain missing or invalid")
    visited = set()
    expected = {}
    for obj in db.query(Item):
        status = check_item(obj, custody(db, obj))
        if not status["intact"] or not status["chain"]:
            errors.append("Evidence mismatch " + obj.id)
        visited.add(obj.path)
        expected[(obj.id, None)] = (obj.case_id, obj.hash)
    for obj in db.query(Report).filter_by(status="Complete"):
        path = DATA / obj.path
        if (
            not path.is_file()
            or path.is_symlink()
            or DATA not in path.resolve().parents
            or digest(path) != obj.hash
        ):
            errors.append("Report mismatch " + obj.id)
        visited.add(obj.path)
        expected[(None, obj.id)] = (obj.case_id, obj.hash)
    receipts = db.query(Receipt).all()
    if remote:
        if not storage():
            raise ValueError("Archive is not configured")
        client = s3()
        for record in receipts:
            try:
                reference = (record.item_id, record.report_id)
                if expected.pop(reference, None) != (record.case_id, record.hash):
                    raise ValueError("Unexpected archive reference")
                if record.bucket != storage() or record.until <= now():
                    raise ValueError()
                response = client.get_object(
                    Bucket=record.bucket, Key=record.key, VersionId=record.version
                )
                stream = response["Body"]
                try:
                    if (
                        response.get("ObjectLockMode") != "COMPLIANCE"
                        or response["ObjectLockRetainUntilDate"].isoformat()
                        < record.until
                    ):
                        raise ValueError()
                    if stream_hash(stream) != record.hash:
                        raise ValueError()
                finally:
                    stream.close()
            except Exception:
                errors.append("Retention verification failed " + record.id)
        if expected:
            errors.append("Retention coverage is incomplete")
    pending = [
        x.id
        for cls in (Job, Report)
        for x in db.query(cls).filter(cls.status.in_(["Queued", "Running"]))
    ]
    orphaned = [
        str(p.relative_to(DATA))
        for p in DATA.glob("*/*")
        if p.is_file()
        and p.parent.name != "incoming"
        and len(p.name) == 36
        and str(p.relative_to(DATA)) not in visited
    ]
    return dict(
        checked=now(),
        files=len(visited),
        receipts=len(receipts),
        audit_records=len(chain),
        head=chain[-1].hash if chain else None,
        unfinished=pending,
        unreferenced=orphaned,
        errors=errors,
    )


def stream_hash(stream, out=None):
    h = hashlib.sha256()
    for chunk in stream.iter_chunks(1024 * 1024):
        h.update(chunk)
        if out:
            out.write(chunk)
    return h.hexdigest()


def recover(db, object_id, output):
    rec = (
        db.query(Receipt)
        .filter((Receipt.item_id == object_id) | (Receipt.report_id == object_id))
        .one()
    )
    obj = db.get(Item if rec.item_id else Report, object_id)
    if rec.bucket != storage() or rec.hash != obj.hash:
        raise ValueError("Unexpected archive reference")
    if DATA == output.resolve() or DATA in output.resolve().parents:
        raise ValueError("Select a separate recovery directory")
    body = s3().get_object(Bucket=rec.bucket, Key=rec.key, VersionId=rec.version)[
        "Body"
    ]
    try:
        with output.open("xb") as out:
            output.chmod(0o600)
            if stream_hash(body, out) != obj.hash:
                raise ValueError("Recovery digest mismatch")
            out.flush()
            os.fsync(out.fileno())
    finally:
        body.close()
    output.chmod(0o400)
    if digest(output) != obj.hash:
        raise ValueError("Recovery write mismatch")
    audit(
        db,
        "Recovery operator",
        "Recovered archive version " + rec.version + " · " + obj.hash,
        rec.case_id,
        rec.item_id,
    )
    db.commit()
    return {"verified": True, "sha256": obj.hash, "version": rec.version}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--remote", action="store_true", help="Read and verify each recorded S3 version"
    )
    cli.add_argument("--recover", help="Evidence item or report UUID")
    cli.add_argument("--output", type=Path, help="New recovery file outside the vault")
    args = cli.parse_args()
    if bool(args.recover) != bool(args.output):
        cli.error("--recover and --output must be used together")
    with Session() as db:
        result = (
            recover(db, args.recover, args.output)
            if args.recover
            else review(db, args.remote)
        )
        print(json.dumps(result, indent=2))
        if any(result.get(k) for k in ("errors", "unfinished", "unreferenced")):
            raise SystemExit(1)
