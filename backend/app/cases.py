from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from pydantic import Field
from sqlalchemy import func

from .connectors import allowed, connector, registry
from .db import (
    DATA,
    Alert,
    Audit,
    Case,
    Device,
    Item,
    Job,
    Member,
    Report,
    User,
    audit,
    cipher,
    get_db,
    now,
    options,
    sha,
    uid,
)
from .media import sources
from .reports import SECTIONS
from .security import Input, admin, check, current, permitted, scope, writable
from .workers import enqueue

router = APIRouter()


class CaseInput(Input):
    name: str = Field(min_length=1, max_length=140)
    status: Literal["Open", "In review", "Closed"] = "Open"
    description: str = ""
    authorization: str = ""


class DeviceInput(Input):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["Camera", "Smart hub", "Sensor", "Router", "Wearable"]
    identifier: str = ""
    method: str
    address: str = ""
    port: int = Field(default=0, ge=0, le=65535)
    username: str = ""
    secret: str = ""
    resource: str = ""


class Members(Input):
    members: list[str]


class RequestJob(Input):
    device_id: str
    artifact: str


class RequestReport(Input):
    name: str = Field(min_length=1, max_length=100)
    format: Literal["PDF", "JSON", "CSV", "ZIP"]
    sections: list[str]


def scoped(db, cls, c, id):
    return check(
        db.query(cls).filter_by(case_id=c.id, id=id).first(), "Record not found", 404
    )


def save(db, u, c, action):
    c.updated = now()
    audit(db, u.email, action, c.id)
    db.commit()


def brief(db, u):
    rows = permitted(db, u).order_by(Case.updated.desc()).all()

    def counts(cls):
        q = db.query(cls.case_id, func.count(cls.id)).group_by(cls.case_id)
        if cls == Device:
            q = q.filter_by(deleted=0)
        return dict(q.all())

    ds = counts(Device)
    items = counts(Item)
    return [
        dict(**c.public(), devices=ds.get(c.id, 0), evidence=items.get(c.id, 0))
        for c in rows
    ]


@router.get("/cases")
def cases(db=Depends(get_db), u=Depends(current)):
    return brief(db, u)


@router.get("/dashboard")
def dashboard(db=Depends(get_db), u=Depends(current)):
    cs = brief(db, u)
    ids = [c["id"] for c in cs]

    def query(cls):
        return db.query(cls).filter((cls.id if cls == Case else cls.case_id).in_(ids))

    today = datetime.now(timezone.utc).date()
    days = [str(today - timedelta(days=29 - i)) for i in range(30)]

    def series(cls, unique=None):
        day = func.substr(cls.created, 1, 10)
        counts = dict(
            query(cls)
            .with_entities(
                day,
                func.count(func.distinct(unique))
                if unique is not None
                else func.count(),
            )
            .group_by(day)
            .all()
        )
        return [counts.get(d, 0) for d in days]

    return dict(
        cases=cs,
        days=days,
        series=[
            series(Item, Item.case_id),
            series(Item, Item.device_id),
            series(Item),
            series(Alert),
        ],
        jobs=query(Job).filter(Job.status.in_(["Queued", "Running"])).count(),
        alerts=[x.public() for x in query(Alert).order_by(Alert.at.desc()).limit(100)],
        alertCount=query(Alert).count(),
        activity=[
            x.public() for x in query(Audit).order_by(Audit.seq.desc()).limit(20)
        ],
    )


@router.post("/cases", status_code=201)
def create_case(data: CaseInput, db=Depends(get_db), u=Depends(current)):
    writable(u)
    c = Case(
        **data.model_dump(),
        owner=u.id,
        code="CAS-" + now()[:4] + "-" + uid()[:5].upper(),
    )
    db.add(c)
    db.flush()
    db.add(Member(case_id=c.id, user_id=u.id))
    save(db, u, c, "Created case · " + c.name)
    return c.public()


@router.get("/cases/{cid}")
def overview(c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    members = [x.user_id for x in db.query(Member).filter_by(case_id=c.id)]
    can = u.role == "Admin" or c.owner == u.id
    return dict(
        **c.public(),
        members=members,
        media=list(sources(c.id)) if u.role != "Viewer" else [],
        manage=can,
        people=[
            dict(id=x.id, name=x.name, role=x.role)
            for x in db.query(User).filter_by(active=1)
            if can or x.id in members
        ],
    )


@router.put("/cases/{cid}")
def edit_case(
    data: CaseInput, c=Depends(scope), db=Depends(get_db), u=Depends(current)
):
    if c.status != data.status and busy(db, c):
        raise HTTPException(409, "Wait for active jobs before changing status")
    if data.authorization != c.authorization:
        check(c.owner == u.id or u.role == "Admin")
        check(not busy(db, c), "Wait for active jobs", 409)
    for k, v in data.model_dump().items():
        setattr(c, k, v)
    save(
        db,
        u,
        c,
        "Updated case · " + c.status + " · authority " + sha(c.authorization.encode()),
    )
    return c.public()


def busy(db, c):
    return any(
        db.query(cls)
        .filter(cls.case_id == c.id, cls.status.in_(["Running", "Queued"]))
        .first()
        for cls in (Job, Report)
    )


@router.delete("/cases/{cid}")
def remove_case(c=Depends(scope), db=Depends(get_db), u=Depends(admin)):
    check(
        not busy(db, c) and not db.query(Item).filter_by(case_id=c.id).first(),
        "Cases with active jobs or evidence are protected",
        409,
    )
    c.deleted = 1
    save(db, u, c, "Archived empty case")
    return {"ok": True}


@router.put("/cases/{cid}/members")
def assign(data: Members, c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    check(u.role == "Admin" or c.owner == u.id)
    ids = set(data.members + [c.owner])
    check(
        db.query(User).filter(User.id.in_(ids)).count() == len(ids),
        "Unknown member",
        400,
    )
    db.query(Member).filter_by(case_id=c.id).delete()
    db.add_all([Member(case_id=c.id, user_id=i) for i in ids])
    save(db, u, c, "Members updated · " + ",".join(sorted(ids)))
    return {"ok": True}


@router.get("/cases/{cid}/devices")
def devices(c=Depends(scope), db=Depends(get_db)):
    return [
        d.public()
        for d in db.query(Device)
        .filter_by(case_id=c.id, deleted=0)
        .order_by(Device.created.desc())
    ]


@router.get("/cases/{cid}/devices/{did}")
def device(did: str, c=Depends(scope), db=Depends(get_db)):
    d = scoped(db, Device, c, did)
    check(not d.deleted, "Archived device", 404)
    try:
        artifacts = connector(d).list_artifacts()
    except ValueError:
        artifacts = []
    return dict(**d.public(), artifacts=artifacts)


@router.post("/cases/{cid}/devices")
@router.put("/cases/{cid}/devices/{did}")
def register(
    data: DeviceInput,
    did: str = "",
    c=Depends(scope),
    db=Depends(get_db),
    u=Depends(current),
):
    d = scoped(db, Device, c, did) if did else Device(case_id=c.id)
    check(data.method in registry, "Unknown connector", 422)
    check(not did or not busy(db, c), "Wait for active jobs", 409)
    reset = any(
        getattr(d, k) != getattr(data, k)
        for k in ["address", "method", "port", "username", "resource"]
    )
    for k, v in data.model_dump(exclude={"secret"}).items():
        setattr(d, k, v)
    if reset:
        d.secret = ""
    if data.secret:
        d.secret = cipher().encrypt(data.secret.encode()).decode()
    allowed(d)
    d.tested = ""
    db.add(d)
    save(db, u, c, "Registered device · " + d.name + " · " + d.method + " " + d.address)
    return d.public()


@router.delete("/cases/{cid}/devices/{did}")
def remove_device(did: str, c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    d = scoped(db, Device, c, did)
    check(not busy(db, c), "Wait for active jobs", 409)
    d.deleted = 1
    d.secret = ""
    save(db, u, c, "Retired device · " + d.name)
    return {"ok": True}


@router.post("/cases/{cid}/devices/{did}/test")
def test_device(did: str, c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    d = scoped(db, Device, c, did)
    check(not d.deleted)
    if d.method not in ("Simulator", "Upload"):
        check(c.authorization, "Record authorization first")
    con = connector(d)
    try:
        con.test_connection()
    except Exception:
        save(db, u, c, "Connection failed · " + d.name)
        raise HTTPException(
            422, "Connection failed. Check the device and trust configuration."
        )
    finally:
        con.disconnect()
    d.tested = now()
    save(
        db, u, c, "Tested connection · " + d.name + " · " + d.method + " " + d.resource
    )
    return d.public()


def gate(c, d):
    check(c.authorization.strip(), "Record legal authorization first")
    check(c.status != "Closed" and not d.deleted, "Case closed or device retired")


def queue(db, c, d, u, bg, artifact, category, staging=""):
    gate(c, d)
    if not staging:
        check(
            d.method != "Upload" and artifact in connector(d).list_artifacts(),
            "Select an available artifact",
            422,
        )
    cmd = (
        {
            "Media": "Read-only full image",
            "Upload": "Ingest",
            "SFTP": "SFTP STAT + READ",
            "MQTT": "SUBSCRIBE",
            "HTTP": "HTTPS GET",
            "Lab": "Passive capture",
            "Simulator": "Simulate",
        }[d.method]
        + " "
        + artifact
    )
    j = Job(
        case_id=c.id,
        device_id=d.id,
        method=d.method,
        actor=u.id,
        artifact=artifact,
        command=cmd,
        category=category,
        staging=staging,
        snapshot=d.public(),
    )
    db.add(j)
    save(db, u, c, "Acquisition queued · " + cmd)
    enqueue(bg, "job", j.id)
    return j.public()


@router.post("/cases/{cid}/acquisitions", status_code=202)
def start(
    data: RequestJob,
    bg: BackgroundTasks,
    c=Depends(scope),
    db=Depends(get_db),
    u=Depends(current),
):
    d = scoped(db, Device, c, data.device_id)
    return queue(
        db,
        c,
        d,
        u,
        bg,
        data.artifact,
        "Physical image"
        if d.method == "Media"
        or (d.method == "Simulator" and data.artifact == "training.img")
        else "Network capture"
        if data.artifact.lower().endswith((".pcap", ".pcapng"))
        else "Logical files",
    )


@router.post("/cases/{cid}/acquisitions/upload", status_code=202)
def upload(
    bg: BackgroundTasks,
    file: UploadFile = File(),
    device_id: str = Form(),
    category: Literal["Physical image", "Network capture", "Logical files"] = Form(),
    c=Depends(scope),
    db=Depends(get_db),
    u=Depends(current),
):
    d = scoped(db, Device, c, device_id)
    gate(c, d)
    check(d.method == "Upload")
    name = file.filename or ""
    check(
        0 < len(name) < 240
        and not any(k in name for k in ("/", "\\", "..", "\0", "\r", "\n")),
        "Invalid filename",
        422,
    )
    limit = options(db)["limit"] * 1048576
    check(file.size and file.size <= limit, "Empty file or upload limit exceeded", 413)
    key = uid()
    stage = DATA / "incoming"
    stage.mkdir(exist_ok=True)
    with (stage / key).open("xb") as f:
        import shutil

        shutil.copyfileobj(file.file, f)
    return queue(db, c, d, u, bg, name, category, key)


@router.get("/cases/{cid}/acquisitions")
def jobs(c=Depends(scope), db=Depends(get_db)):
    return [
        j.public()
        for j in db.query(Job).filter_by(case_id=c.id).order_by(Job.created.desc())
    ]


@router.get("/cases/{cid}/acquisitions/{jid}")
def status(jid: str, c=Depends(scope), db=Depends(get_db)):
    return scoped(db, Job, c, jid).public()


@router.post("/cases/{cid}/acquisitions/{jid}/cancel")
def cancel(jid: str, c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    j = check(
        db.query(Job).filter_by(case_id=c.id, id=jid).with_for_update().first(),
        "Unknown job",
        404,
    )
    check(j.status in ("Queued", "Running"), "Job has finished", 409)
    j.status = "Cancelled"
    save(db, u, c, "Cancelled acquisition · " + jid)
    return j.public()


@router.post("/cases/{cid}/acquisitions/{jid}/retry")
def retry(
    jid: str,
    bg: BackgroundTasks,
    c=Depends(scope),
    db=Depends(get_db),
    u=Depends(current),
):
    j = scoped(db, Job, c, jid)
    check(j.status in ("Failed", "Cancelled"), "Job cannot be retried", 409)
    d = scoped(db, Device, c, j.device_id)
    check(
        j.method == d.method
        and (not j.staging or (DATA / "incoming" / j.staging).is_file()),
        "Re-submit the source",
        409,
    )
    return queue(db, c, d, u, bg, j.artifact, j.category, j.staging)


@router.get("/cases/{cid}/reports")
def reports(c=Depends(scope), db=Depends(get_db), u=Depends(current)):
    q = db.query(Report).filter_by(case_id=c.id)
    if u.role == "Viewer":
        q = q.filter_by(status="Complete")
    return [r.public() for r in q.order_by(Report.version.desc())]


@router.post("/cases/{cid}/reports", status_code=202)
def report(
    data: RequestReport,
    bg: BackgroundTasks,
    c=Depends(scope),
    db=Depends(get_db),
    u=Depends(current),
):
    check(
        data.sections and set(data.sections) <= set(SECTIONS),
        "Select report sections",
        422,
    )
    db.refresh(c, with_for_update=True)
    if data.format == "ZIP":
        check(
            c.authorization and db.query(Item).filter_by(case_id=c.id).first(),
            "An authorized case with evidence is required",
            409,
        )
        data.sections = [
            "Evidence",
            "Custody",
            "Notes",
            "Acquisitions",
            "Authorization",
            "Summary",
        ]
    r = Report(
        case_id=c.id,
        actor=u.id,
        version=db.query(Report).filter_by(case_id=c.id).count() + 1,
        **data.model_dump(),
    )
    db.add(r)
    save(db, u, c, "Requested report · " + r.name)
    enqueue(bg, "report", r.id)
    return r.public()


@router.get("/workspace/{section}")
def inventory(
    section: str,
    q: str = "",
    case: str = "",
    offset: int = 0,
    db=Depends(get_db),
    u=Depends(current),
):
    from sqlalchemy import or_

    cls = check(
        {
            "devices": Device,
            "evidence": Item,
            "acquisitions": Job,
            "reports": Report,
        }.get(section),
        "Unknown page",
        404,
    )
    allowed_cases = permitted(db, u)
    if case:
        allowed_cases = allowed_cases.filter(Case.id == case)
    rows = (
        db.query(cls, Case)
        .join(Case, cls.case_id == Case.id)
        .filter(cls.case_id.in_(allowed_cases.with_entities(Case.id)))
    )
    if cls == Device:
        rows = rows.filter(Device.deleted == 0)
    if cls == Report and u.role == "Viewer":
        rows = rows.filter(Report.status == "Complete")
    if q:
        keys = [Case.code, Case.name] + [
            getattr(cls, k)
            for k in [
                "name",
                "method",
                "status",
                "hash",
                "identifier",
                "artifact",
                "kind",
            ]
            if hasattr(cls, k)
        ]
        rows = rows.filter(or_(*[k.icontains(q) for k in keys]))
    return dict(
        total=rows.count(),
        rows=[
            dict(**x.public(), case_name=c.name, code=c.code)
            for x, c in rows.order_by(cls.created.desc(), cls.id)
            .offset(max(0, offset))
            .limit(30)
        ],
    )
