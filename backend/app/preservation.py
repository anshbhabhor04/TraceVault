"""Local integrity checks, independent export signatures and optional locked archival copies."""

import hashlib
import json
import os
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .db import (
    DATA,
    Audit,
    Case,
    Custody,
    Item,
    Job,
    Note,
    Receipt,
    Report,
    Tag,
    User,
    digest,
    now,
    sha,
    uid,
    valid_chain,
)


class PreservationError(Exception):
    pass


def key():
    path = os.getenv("SIGNING_KEY_FILE")
    if path:
        k = serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
        if not isinstance(k, Ed25519PrivateKey):
            raise PreservationError("Expected Ed25519 signing key")
        return k
    if os.getenv("HARDENED") == "true":
        raise PreservationError("Independent signing key required")
    seed = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=b"TraceVault training signature v1",
    ).derive(os.environ["SECRET_KEY"].encode())
    return Ed25519PrivateKey.from_private_bytes(seed)


def public_key():
    return (
        key()
        .public_key()
        .public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )


def storage():
    if os.getenv("DEMO_LOGIN") == "true":
        return None
    return os.getenv("ARCHIVE_BUCKET") or None


def coverage(db, model, case_id=None):
    """Count distinct objects with matching local receipts, without calling S3."""
    objects = db.query(model)
    if case_id:
        objects = objects.filter(model.case_id == case_id)
    if model is Report:
        objects = objects.filter(Report.status == "Complete")
        link, unused = Receipt.report_id, Receipt.item_id
    else:
        link, unused = Receipt.item_id, Receipt.report_id
    match = (
        db.query(Receipt)
        .filter(
            link == model.id,
            unused.is_(None),
            Receipt.case_id == model.case_id,
            Receipt.hash == model.hash,
            Receipt.bucket == storage(),
            Receipt.version.notin_(["", "null"]),
            Receipt.key != "",
            Receipt.until > now(),
        )
        .exists()
    )
    return objects.filter(match).count(), objects.count()


def s3():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        config=Config(connect_timeout=5, read_timeout=60, retries={"max_attempts": 3}),
    )


def archive(db, obj, path):
    """Require a version-specific verification read. Never remove or shorten a lock."""
    bucket = storage()
    if not bucket:
        if os.getenv("HARDENED") == "true":
            raise PreservationError("A compliance bucket is required")
        return
    days = int(os.getenv("RETENTION_DAYS", "365"))
    if days < 1:
        raise PreservationError("Invalid retention period")
    until = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days)
    name = f"tracevault/{obj.case_id}/{obj.id}/{uid()}"
    try:
        client = s3()
        client.upload_file(
            str(path),
            bucket,
            name,
            ExtraArgs={
                "ObjectLockMode": "COMPLIANCE",
                "ObjectLockRetainUntilDate": until,
                "ChecksumAlgorithm": "SHA256",
                "Metadata": {"sha256": obj.hash},
            },
        )
        head = client.head_object(Bucket=bucket, Key=name)
        version = head.get("VersionId")
        if (
            not version
            or version == "null"
            or head.get("ObjectLockMode") != "COMPLIANCE"
            or head["ObjectLockRetainUntilDate"] < until
            or head["ContentLength"] != path.stat().st_size
        ):
            raise PreservationError("Version or retention could not be verified")
        body = client.get_object(Bucket=bucket, Key=name, VersionId=version)["Body"]
        h = hashlib.sha256()
        try:
            for block in body.iter_chunks(1024 * 1024):
                h.update(block)
        finally:
            body.close()
        if h.hexdigest() != obj.hash:
            raise PreservationError("Archived bytes failed verification")
    except Exception as exc:
        raise PreservationError(
            "Could not verify locked archive copy. Reconcile the vault and archive before retrying."
        ) from exc
    db.add(
        Receipt(
            case_id=obj.case_id,
            item_id=obj.id if isinstance(obj, Item) else None,
            report_id=obj.id if isinstance(obj, Report) else None,
            version=version,
            hash=obj.hash,
            bucket=bucket,
            key=name,
            until=until.isoformat(),
        )
    )


def custody(db, i):
    return db.query(Custody).filter_by(item_id=i.id).order_by(Custody.seq).all()


def check_item(i, chain):
    path = DATA / i.path
    try:
        actual = (
            digest(path)
            if path.is_file()
            and not path.is_symlink()
            and DATA in path.resolve().parents
            else None
        )
    except OSError:
        actual = None
    return dict(
        id=i.id,
        name=i.name,
        hash=i.hash,
        actual=actual,
        intact=actual == i.hash,
        chain=bool(chain) and valid_chain(chain) and i.hash in chain[0].action,
        warning=i.info.get("warning"),
        method=i.method,
    )


def package(db, r, path):
    c = db.get(Case, r.case_id)
    records = db.query(Item).filter_by(case_id=c.id).order_by(Item.created).all()
    if not records:
        raise PreservationError("This case has no evidence to export.")
    manifest = {
        "schema": "TraceVault/1",
        "case": c.public(),
        "created": now(),
        "exported_by": db.get(User, r.actor).email,
        "report_id": r.id,
        "items": [],
        "key_fingerprint": sha(public_key()),
    }
    last = db.query(Audit).order_by(Audit.seq.desc()).first()
    if last:
        manifest["audit_checkpoint"] = {"seq": last.seq, "hash": last.hash}
    with zipfile.ZipFile(path, "x", allowZip64=True) as z:
        for i in records:
            events = custody(db, i)
            check = check_item(i, events)
            if not check["chain"] or not check["intact"]:
                raise PreservationError(
                    "Package blocked. Verify the original bytes and custody chain."
                )
            name = "originals/" + i.id
            h = hashlib.sha256()
            with (
                (DATA / i.path).open("rb") as src,
                z.open(name, "w", force_zip64=True) as out,
            ):
                while block := src.read(1048576):
                    out.write(block)
                    h.update(block)
            if h.hexdigest() != i.hash:
                raise PreservationError("Evidence changed during export.")
            manifest["items"].append(
                dict(
                    file=name,
                    evidence=i.public(),
                    acquisition=db.get(Job, i.job_id).public(),
                    custody=[e.public() for e in events],
                    notes=[x.public() for x in db.query(Note).filter_by(item_id=i.id)],
                    tags=[x.value for x in db.query(Tag).filter_by(item_id=i.id)],
                )
            )
        raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        z.writestr("manifest.json", raw)
        z.writestr("manifest.sig", key().sign(raw))
