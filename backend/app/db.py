import base64
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import load_dotenv
from sqlalchemy import (
    JSON,
    BigInteger,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    text,
)
from sqlalchemy import Column as C
from sqlalchemy.orm import declarative_base, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("DATA_DIR", ROOT / "data")).resolve()
DATA.mkdir(parents=True, exist_ok=True)
URL = os.getenv("DATABASE_URL", "sqlite:///" + str(DATA / "local.sqlite"))
engine = create_engine(
    URL,
    pool_pre_ping=True,
    **(
        {"connect_args": {"check_same_thread": False, "timeout": 30}}
        if URL.startswith("sqlite")
        else {}
    ),
)
if URL.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def setup(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")


Session = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return str(uuid.uuid4())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def cipher():
    return Fernet(
        base64.urlsafe_b64encode(
            hashlib.sha256(os.environ["SECRET_KEY"].encode()).digest()
        )
    )


def s(default=""):
    return C(Text, default=default, nullable=False)


def fk(table, nullable=False):
    return C(String(36), ForeignKey(table + ".id"), nullable=nullable, index=True)


class Row:
    id = C(String(36), primary_key=True, default=uid)
    created = C(String, default=now, index=True)

    def public(self):
        return {
            k: getattr(self, k)
            for k in self.__table__.columns.keys()
            if k
            not in {
                "password",
                "secret",
                "refresh",
                "access",
                "path",
                "staging",
                "csrf",
                "locked",
                "failures",
            }
        }


class User(Row, Base):
    __tablename__ = "users"
    email = C(String, unique=True)
    name = s()
    role = s()
    password = s()
    active = C(Integer, default=1)
    failures = C(Integer, default=0)
    locked = C(Integer, default=0)


class Login(Row, Base):
    __tablename__ = "sessions"
    user_id = fk("users")
    access = C(String, unique=True)
    refresh = C(String, unique=True)
    csrf = s()
    expires = C(Integer)
    until = C(Integer)
    agent = s()


class Case(Row, Base):
    __tablename__ = "cases"
    code = C(String, unique=True)
    name = s()
    description = s()
    authorization = s()
    status = s("Open")
    updated = C(String, default=now, index=True)
    owner = fk("users")
    deleted = C(Integer, default=0)


class Member(Row, Base):
    __tablename__ = "case_members"
    case_id = fk("cases")
    user_id = fk("users")
    __table_args__ = (UniqueConstraint("case_id", "user_id"),)


class Device(Row, Base):
    __tablename__ = "devices"
    case_id = fk("cases")
    name = s()
    kind = s()
    identifier = s()
    method = s()
    address = s()
    port = C(Integer)
    resource = s()
    username = s()
    secret = s()
    deleted = C(Integer, default=0)
    tested = s()


class Job(Row, Base):
    __tablename__ = "acquisitions"
    case_id = fk("cases")
    device_id = fk("devices")
    actor = fk("users")
    method = s()
    artifact = s()
    category = s()
    heartbeat = C(String, default=now)
    status = s("Queued")
    telemetry = C(JSON, default=dict)
    progress = C(Integer, default=0)
    error = s()
    staging = s()
    command = s()
    result = s()
    snapshot = C(JSON, default=dict)


class Item(Row, Base):
    __tablename__ = "evidence_items"
    case_id = fk("cases")
    device_id = fk("devices")
    job_id = fk("acquisitions")
    name = s()
    category = s()
    method = s()
    size = C(BigInteger)
    hash = s()
    path = s()
    info = C(JSON, default=dict)
    integrity = s("Verified")


class Tag(Row, Base):
    __tablename__ = "tags"
    item_id = fk("evidence_items")
    value = s()
    __table_args__ = (UniqueConstraint("item_id", "value"),)


class Note(Row, Base):
    __tablename__ = "notes"
    item_id = fk("evidence_items")
    actor = s()
    value = s()


class Record(Row):
    from sqlalchemy.orm import declared_attr

    @declared_attr
    def case_id(cls):
        return fk("cases")

    @declared_attr
    def item_id(cls):
        return fk("evidence_items")

    at = C(String, index=True)
    original = s()
    source = s()
    line = C(Integer)
    message = s()
    severity = s()
    details = C(JSON)
    flags = C(JSON)


class Log(Record, Base):
    __tablename__ = "log_entries"


class Sensor(Record, Base):
    __tablename__ = "sensor_readings"


class Flow(Record, Base):
    __tablename__ = "network_flows"


class Alert(Record, Base):
    __tablename__ = "alerts"


class Report(Row, Base):
    __tablename__ = "reports"
    case_id = fk("cases")
    actor = fk("users")
    name = s()
    format = s()
    sections = C(JSON)
    hash = s()
    path = s()
    heartbeat = C(String, default=now)
    status = s("Queued")
    error = s()
    version = C(Integer)
    __table_args__ = (UniqueConstraint("case_id", "version"),)


class Receipt(Row, Base):
    __tablename__ = "retention_receipts"
    case_id = fk("cases")
    item_id = fk("evidence_items", True)
    report_id = fk("reports", True)
    key = s()
    version = s()
    bucket = s()
    until = s()
    hash = s()


class Settings(Row, Base):
    __tablename__ = "settings"
    options = C(JSON)


class Chain(Row):
    seq = C(Integer, index=True)
    actor = s()
    action = s()
    previous = s()
    hash = s()


class Audit(Chain, Base):
    __tablename__ = "audit_logs"
    case_id = fk("cases", True)


class Custody(Chain, Base):
    __tablename__ = "custody_events"
    item_id = fk("evidence_items")
    __table_args__ = (UniqueConstraint("item_id", "seq"),)


def protect(connection):
    pg = connection.dialect.name == "postgresql"
    if pg:
        connection.execute(
            text(
                "CREATE OR REPLACE FUNCTION immutable_record() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'append only'; END; $$ LANGUAGE plpgsql"
            )
        )
    for table in ("custody_events", "audit_logs"):
        for op in ("UPDATE", "DELETE"):
            name = table + "_" + op
            if pg:
                connection.execute(text(f"DROP TRIGGER IF EXISTS {name} ON {table}"))
                connection.execute(
                    text(
                        f"CREATE TRIGGER {name} BEFORE {op} ON {table} FOR EACH ROW EXECUTE FUNCTION immutable_record()"
                    )
                )
            else:
                connection.execute(
                    text(
                        f"CREATE TRIGGER IF NOT EXISTS {name} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'append only'); END"
                    )
                )


def hashes(row):
    return sha(
        json.dumps(
            {k: v for k, v in row.public().items() if k != "hash"}, sort_keys=True
        ).encode()
    )


def audit(db, actor, action, cid=None, item=None):
    if engine.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(73922)"))
    else:
        db.execute(text("UPDATE settings SET id=id WHERE 1=0"))
    for cls, key in [(Audit, {"case_id": cid})] + (
        [(Custody, {"item_id": item})] if item else []
    ):
        q = db.query(cls)
        if cls == Custody:
            q = q.filter_by(item_id=item)
        last = q.order_by(cls.seq.desc()).first()
        row = cls(
            id=uid(),
            created=now(),
            seq=last.seq + 1 if last else 1,
            actor=actor,
            action=action,
            previous=last.hash if last else "0" * 64,
            **key,
        )
        row.hash = hashes(row)
        db.add(row)
        db.flush()


def valid_chain(rows):
    prev = "0" * 64
    for n, row in enumerate(rows, 1):
        if row.seq != n or row.previous != prev or hashes(row) != row.hash:
            return False
        prev = row.hash
    return True


def options(db):
    return {
        "speed": 350,
        "burst": 20,
        "failure_window": 300,
        **db.query(Settings).one().options,
    }


def get_db():
    with Session() as db:
        yield db
