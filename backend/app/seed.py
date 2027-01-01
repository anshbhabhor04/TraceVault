import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from .db import (
    DATA,
    Case,
    Device,
    Item,
    Job,
    Member,
    Session,
    Settings,
    User,
    audit,
    sha,
    uid,
)
from .fixtures import samples
from .parsers import inspect_file
from .security import ph
from .workers import folder, save_events


def seed():
    with Session() as db:
        if db.query(User).first():
            return
        pwd = os.environ["ADMIN_PASSWORD"]
        if len(pwd) < 12 or len(os.environ["SECRET_KEY"]) < 32:
            raise RuntimeError("Configure strong secrets in .env")
        demo = os.getenv("SEED_DEMO", "true") == "true"
        if demo and (os.getenv("HARDENED") == "true" or os.getenv("ARCHIVE_BUCKET")):
            raise RuntimeError(
                "Disable sample seeding before enabling archive or hardened mode"
            )
        users = []
        for name, role in [
            ("Alex Morgan", "Admin"),
            ("Maya Chen", "Investigator"),
            ("Sam Lee", "Viewer"),
        ][: 3 if demo else 1]:
            u = User(
                name=name,
                email=role.lower() + "@tracevault.local",
                role=role,
                password=ph.hash(pwd if role == "Admin" else secrets.token_hex(24)),
            )
            db.add(u)
            users.append(u)
        opt = dict(
            storage="vault", limit=100, gap=180, failures=3, traffic=1000000, known=[]
        )
        db.add(Settings(options=opt))
        db.flush()
        if demo:
            fixtures(db, users, opt)
        audit(db, "System", "Workspace initialized")
        db.commit()


def fixtures(db, users, opt):
    end = datetime.now(timezone.utc)
    cases = []
    devices = []
    for n, name in enumerate(
        [
            "Smart Home Intrusion",
            "Warehouse Sensor Tampering",
            "Office Network Breach",
            "CCTV Access Investigation",
            "Wearable Data Review",
            "Gateway Connectivity",
            "Building Access Review",
            "Thermostat Audit",
        ]
    ):
        t = (end - timedelta(days=45 - n * 4)).isoformat()
        c = Case(
            created=t,
            name=name,
            owner=users[0].id,
            code=f"CAS-{end.year}-{48 - n:03}",
            status=[
                "Open",
                "In review",
                "Open",
                "Open",
                "In review",
                "Open",
                "Closed",
                "Closed",
            ][n],
            description="Controlled simulation for investigator training. All device data is synthetic.",
            authorization="Lab authorization TV-" + str(48 - n) + " · simulator only",
            updated=(
                end - timedelta(minutes=[3, 18, 47, 115, 302, 520, 720, 1840][n])
            ).isoformat(),
        )
        db.add(c)
        db.flush()
        cases.append(c)
        for u in users:
            db.add(Member(user_id=u.id, case_id=c.id))
        for m in range([5, 4, 6, 3, 2, 3, 2, 2][n]):
            k = (n + m) % 5
            d = Device(
                name=[
                    "Nest Cam",
                    "Climate Sensor",
                    "Edge Router",
                    "Smart Hub",
                    "Fitness Band",
                ][k]
                + f" {m + 1:02}",
                method="Simulator",
                kind=["Camera", "Sensor", "Router", "Smart hub", "Wearable"][k],
                case_id=c.id,
                identifier=f"SIM-{n}{m}",
                created=(end - timedelta(days=35 - n * 3 - m)).isoformat(),
                port=0,
            )
            devices.append(d)
            db.add(d)
    db.flush()
    for day, num in enumerate(
        [
            7,
            10,
            6,
            13,
            9,
            8,
            14,
            12,
            17,
            10,
            14,
            9,
            8,
            12,
            6,
            10,
            8,
            13,
            11,
            17,
            12,
            9,
            14,
            19,
            12,
            15,
            10,
            13,
            20,
            16,
        ]
    ):
        for idx in range(num):
            age = (29 - day) * 1440 + min(
                int(end.hour * 60 + end.minute), (num - idx) * 13
            )
            special = day == 29 and idx >= num - 4
            if special:
                k = idx - num + 4
                d = devices[[9, 5, 2, 0][k]]
                age = [115, 47, 18, 3][k]
                name = ["traffic.pcap", "readings.csv", "device.json", "system.log"][k]
            else:
                span = [7, 9, 6, 11, 5, 10, 12, 7, 8, 15, 10, 13, 9, 16][day % 14]
                d = devices[(day * 11 + (idx % span) * 3) % len(devices)]
                name = "device.json"
                if datetime.fromisoformat(d.created) > end - timedelta(minutes=age):
                    d = devices[0]
            when = end - timedelta(minutes=age)
            t = when.isoformat()
            flag = (
                day < 29 and idx < [1, 3, 2, 0, 3, 2, 5, 3, 1, 4, 2, 3, 5, 2][day % 14]
            )
            msg = "Configuration changed" if flag else "Status snapshot"
            if name == "device.json":
                raw = json.dumps(
                    dict(
                        timestamp=t,
                        device=d.name,
                        simulated=True,
                        message=msg,
                        identifier=d.identifier,
                    ),
                    indent=2,
                ).encode()
            else:
                raw = samples(when)[name]
            cat = "Network capture" if name.endswith("pcap") else "Logical files"
            j = Job(
                case_id=d.case_id,
                device_id=d.id,
                actor=users[0].id,
                created=t,
                method="Simulator",
                artifact=name,
                category=cat,
                status="Complete",
                progress=100,
                result=sha(raw),
                command="Simulate " + name,
            )
            db.add(j)
            db.flush()
            path = folder(opt) / uid()
            path.write_bytes(raw)
            path.chmod(0o440)
            if name == "device.json":
                info = {"type": "application/json"}
                rows = [
                    dict(
                        at=t,
                        original=t,
                        kind="logs",
                        line=1,
                        source=d.name,
                        severity="Info",
                        message=msg,
                        details={},
                        flags=["Configuration change"] if flag else [],
                    )
                ]
            else:
                info, rows = inspect_file(path, name, t, opt)
            i = Item(
                case_id=d.case_id,
                device_id=d.id,
                created=t,
                job_id=j.id,
                name=name,
                category=cat,
                method="Simulator",
                size=len(raw),
                hash=j.result,
                path=str(path.relative_to(DATA)),
                info={**info, "device": d.identifier, "source_path": name},
            )
            db.add(i)
            db.flush()
            save_events(db, i, rows)
            audit(
                db,
                "Simulator",
                "Imported simulated " + name + " · " + i.hash,
                d.case_id,
                i.id,
            )


if __name__ == "__main__":
    seed()
