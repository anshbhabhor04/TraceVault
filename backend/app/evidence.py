import base64

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import String, or_

from .cases import scoped
from .db import (
    DATA,
    Audit,
    Custody,
    Device,
    Item,
    Note,
    Receipt,
    Report,
    Settings,
    Tag,
    audit,
    digest,
    get_db,
    now,
    options,
    sha,
    valid_chain,
)
from .preservation import check_item, coverage, custody, public_key, storage
from .reports import csv_bytes
from .security import Input, admin, check, current, scope
from .workers import types

api = APIRouter()


class Value(Input):
    value: str = Field(min_length=1)


class Policy(Input):
    storage: str = Field(pattern="^[a-zA-Z0-9_-]{1,40}$")
    limit: int = Field(ge=1, le=2048)
    failures: int = Field(ge=2, le=100)
    gap: int = Field(ge=1, le=86400)
    traffic: int = Field(ge=1, le=1000000000)
    known: list[str] = []
    speed: int = Field(default=350, ge=1, le=2000)
    burst: int = Field(default=20, ge=2, le=10000)
    failure_window: int = Field(default=300, ge=10, le=86400)


@api.get("/cases/{cid}/evidence")
def items(c=Depends(scope), db=Depends(get_db)):
    rows = db.query(Item).filter_by(case_id=c.id).order_by(Item.created.desc()).all()
    tags = {}
    for t in db.query(Tag).join(Item).filter(Item.case_id == c.id):
        tags.setdefault(t.item_id, []).append(t.value)
    return [dict(**i.public(), tags=tags.get(i.id, [])) for i in rows]


@api.get("/cases/{cid}/evidence/{eid}")
def details(eid: str, c=Depends(scope), db=Depends(get_db)):
    i = scoped(db, Item, c, eid)
    chain = db.query(Custody).filter_by(item_id=i.id).order_by(Custody.seq).all()
    receipt = db.query(Receipt).filter_by(item_id=i.id).first()
    return dict(
        locked_until=receipt.until if receipt else None,
        **i.public(),
        tags=[t.value for t in db.query(Tag).filter_by(item_id=eid)],
        notes=[n.public() for n in db.query(Note).filter_by(item_id=eid)],
        custody=[x.public() for x in chain],
        valid=bool(chain) and valid_chain(chain) and i.hash in chain[0].action,
        device=db.get(Device, i.device_id).name,
    )


@api.post("/cases/{cid}/evidence/{eid}/verify")
def verify(eid: str, c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    i = scoped(db, Item, c, eid)
    result = check_item(i, custody(db, i))
    actual = result["actual"] or "Missing"
    i.integrity = "Verified" if result["intact"] and result["chain"] else "Mismatch"
    audit(db, u.email, "Integrity " + i.integrity + " · " + actual, c.id, i.id)
    db.commit()
    return i.public()


@api.post("/cases/{cid}/evidence/{eid}/tag")
@api.post("/cases/{cid}/evidence/{eid}/note")
def annotate(
    eid: str,
    data: Value,
    req: Request,
    c=Depends(scope),
    db=Depends(get_db),
    u=Depends(current),
):
    i = scoped(db, Item, c, eid)
    if req.url.path.endswith("/tag"):
        check(len(data.value) <= 50, "Use a shorter tag", 422)
        tag = db.query(Tag).filter_by(item_id=i.id, value=data.value).first()
        if tag:
            db.delete(tag)
            action = "Removed tag "
        else:
            db.add(Tag(item_id=i.id, value=data.value))
            action = "Tagged "
        action += data.value
    else:
        db.add(Note(item_id=i.id, value=data.value, actor=u.email))
        action = "Added note"
    audit(db, u.email, action, c.id, i.id)
    db.commit()
    return {"ok": True}


@api.get("/cases/{cid}/evidence/{eid}/preview")
def preview(eid: str, c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    i = scoped(db, Item, c, eid)
    p = DATA / i.path
    check(
        p.is_file() and not p.is_symlink() and DATA in p.resolve().parents,
        "File unavailable",
        404,
    )
    check(
        i.integrity == "Verified" and digest(p) == i.hash,
        "Integrity mismatch. Preview blocked.",
        409,
    )
    with p.open("rb") as f:
        raw = f.read(65536)
    mime = i.info.get("type", "")
    image = (
        "data:" + mime + ";base64," + base64.b64encode(p.read_bytes()).decode()
        if mime in ("image/png", "image/jpeg", "image/webp", "image/gif")
        and i.size <= 5242880
        else ""
    )
    audit(db, u.email, "Previewed " + i.name, c.id, i.id)
    db.commit()
    return dict(
        text=raw.decode(errors="replace"),
        hex="\n".join(
            f"{j:08x}  " + raw[j : j + 16].hex(" ") for j in range(0, len(raw), 16)
        ),
        image=image,
        truncated=i.size > 65536,
    )


@api.get("/cases/{cid}/evidence/{eid}/download")
def download(eid: str, c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    i = scoped(db, Item, c, eid)
    p = DATA / i.path
    result = check_item(i, custody(db, i))
    check(result["intact"] and result["chain"], "Integrity check failed", 409)
    audit(db, u.email, "Downloaded " + i.name, c.id, i.id)
    db.commit()
    return FileResponse(p, filename=i.name, media_type="application/octet-stream")


@api.get("/cases/{cid}/reports/{rid}/download")
def report_file(
    rid: str,
    preview: bool = False,
    c=Depends(scope),
    db=Depends(get_db),
    u=Depends(current),
):
    r = scoped(db, Report, c, rid)
    p = DATA / r.path
    check(
        r.status == "Complete" and p.is_file() and digest(p) == r.hash,
        "Report unavailable or modified",
        409,
    )
    audit(db, u.email, ("Previewed " if preview else "Downloaded ") + r.name, c.id)
    db.commit()
    return FileResponse(
        p,
        filename=f"{c.code}-v{r.version}." + r.format.lower(),
        media_type={"PDF": "application/pdf", "ZIP": "application/zip"}.get(
            r.format, "text/plain"
        ),
        content_disposition_type="inline"
        if preview and r.format != "ZIP"
        else "attachment",
    )


@api.get("/cases/{cid}/logs")
@api.get("/cases/{cid}/sensors")
@api.get("/cases/{cid}/network")
@api.get("/cases/{cid}/alerts")
@api.get("/cases/{cid}/timeline")
def events(
    req: Request,
    q: str = "",
    source: str = "",
    severity: str = "",
    start: str = "",
    end: str = "",
    item: str = "",
    flagged: bool = False,
    offset: int = 0,
    limit: int = 200,
    c=Depends(scope),
    db=Depends(get_db),
):
    section = req.url.path.split("/")[-1]
    limit = max(1, min(limit, 10000))
    offset = max(0, offset)
    rows = []
    total = 0
    for key, cls in types.items():
        if key != section and section != "timeline":
            continue
        query = db.query(cls).filter_by(case_id=c.id)
        if q:
            query = query.filter(
                or_(
                    cls.message.icontains(q),
                    cls.source.icontains(q),
                    cls.flags.cast(String).icontains(q),
                )
            )
        if severity:
            query = query.filter_by(severity=severity)
        if item:
            query = query.filter_by(item_id=item)
        if source:
            query = query.filter(cls.source.icontains(source))
        if start:
            query = query.filter(cls.at >= start)
        if end:
            query = query.filter(cls.at <= end)
        if flagged:
            query = query.filter(cls.flags.cast(String) != "[]")
        total += query.count()
        rows.extend(
            dict(**x.public(), kind=key)
            for x in query.order_by(cls.at.desc(), cls.line.desc(), cls.id).limit(
                offset + limit
            )
        )
    if section == "timeline" and not severity and not flagged:
        for x in db.query(Custody).join(Item).filter(Item.case_id == c.id):
            if (
                (not item or x.item_id == item)
                and source.lower() in x.actor.lower()
                and q.lower() in x.action.lower()
                and (not start or x.created >= start)
                and (not end or x.created <= end)
            ):
                total += 1
                rows.append(
                    dict(
                        **x.public(),
                        at=x.created,
                        source=x.actor,
                        message=x.action,
                        kind="custody",
                        flags=[],
                        severity="Info",
                    )
                )
    rows.sort(key=lambda r: r["at"], reverse=True)
    return dict(total=total, rows=rows[offset : offset + limit])


@api.get("/audit")
def logs(q: str = "", export: bool = False, db=Depends(get_db), u=Depends(admin)):
    allrows = db.query(Audit).order_by(Audit.seq).all()
    rows = [
        x.public()
        for x in reversed(allrows)
        if q.lower() in (x.actor + x.action + str(x.case_id)).lower()
    ]
    if export:
        audit(db, u.email, "Exported audit log")
        db.commit()
        return Response(
            csv_bytes(
                [list(Audit.__table__.columns.keys())]
                + [list(row.values()) for row in rows]
            ),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=audit.csv"},
        )
    return dict(rows=rows, valid=valid_chain(allrows))


@api.get("/settings")
def settings(db=Depends(get_db), u=Depends(admin)):
    return options(db)


@api.put("/settings")
def policy(data: Policy, db=Depends(get_db), u=Depends(admin)):
    check(data.storage != "incoming", "Reserved storage directory", 422)
    db.query(Settings).one().options = data.model_dump()
    audit(db, u.email, "Updated policy · " + str(data.model_dump()))
    db.commit()
    return options(db)


@api.get("/signing-key")
def signing_key(u=Depends(current)):
    return Response(
        public_key(),
        media_type="application/x-pem-file",
        headers={"Content-Disposition": "attachment; filename=tracevault.pem"},
    )


@api.get("/cases/{cid}/integrity")
def integrity(c=Depends(scope), db=Depends(get_db)):
    import os

    files = db.query(Item).filter_by(case_id=c.id).all()
    locked, _ = coverage(db, Item, c.id)
    return dict(
        total=len(files),
        size=sum(i.size for i in files),
        mismatches=sum(i.integrity != "Verified" for i in files),
        locked=locked,
        archive=bool(storage()),
        fingerprint=sha(public_key()),
        dedicated=bool(os.getenv("SIGNING_KEY_FILE")),
        warnings=sum("warning" in i.info for i in files),
    )


@api.post("/cases/{cid}/integrity")
def sweep(c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    files = db.query(Item).filter_by(case_id=c.id).all()
    rows = [check_item(i, custody(db, i)) for i in files]
    failed = 0
    for i, row in zip(files, rows):
        state = "Verified" if row["intact"] and row["chain"] else "Mismatch"
        if state == "Mismatch":
            failed += 1
        if i.integrity != state:
            i.integrity = state
            audit(
                db, u.email, "Case verification · " + state + " · " + i.id, c.id, i.id
            )
    audit(
        db, u.email, f"Case check · {len(rows)} originals · {failed} exceptions", c.id
    )
    db.commit()
    return dict(checked=now(), rows=rows, failed=failed)


@api.get("/readiness")
def readiness(db=Depends(get_db), u=Depends(admin)):
    import os
    import shutil

    from .db import engine
    from .security import demo, secure

    checks = []

    def add(name, ok, detail):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    add(
        "Restricted access",
        not demo,
        "Demo administrator login enabled" if demo else "Session credentials required",
    )
    add(
        "HTTPS policy",
        secure and os.getenv("PUBLIC_ORIGIN", "").startswith("https://"),
        "Secure cookies and a fixed HTTPS origin are required for deployment.",
    )
    add("Database", engine.dialect.name == "postgresql", engine.dialect.name)
    add(
        "Distributed jobs and login throttling",
        os.getenv("REDIS_URL"),
        "Redis configured"
        if os.getenv("REDIS_URL")
        else "Local background tasks and process-local limits",
    )
    add(
        "Dedicated signing key",
        os.getenv("SIGNING_KEY_FILE"),
        "Public key fingerprint · " + sha(public_key()),
    )
    locked, items = coverage(db, Item)
    archived, reports = coverage(db, Report)
    add(
        "Object retention",
        storage() and items == locked and reports == archived,
        f"Active receipts cover {locked}/{items} originals and {archived}/{reports} completed reports. Check remote versions separately.",
    )
    chain = db.query(Audit).order_by(Audit.seq).all()
    add("Audit chain", chain and valid_chain(chain), f"{len(chain)} entries checked")
    free = shutil.disk_usage(DATA).free
    add(
        "Available working space",
        free > 3 * options(db)["limit"] * 1048576,
        f"{free / 1024**3:.2f} GiB available on the vault volume",
    )
    return dict(checks=checks, checked=now())
