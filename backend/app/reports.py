import csv
import html
import io
import json

from .db import (
    Alert,
    Case,
    Custody,
    Device,
    Flow,
    Item,
    Job,
    Log,
    Note,
    Sensor,
    Tag,
    User,
)

SECTIONS = [
    "Summary",
    "Authorization",
    "Devices",
    "Acquisitions",
    "Evidence",
    "Custody",
    "Findings",
    "Timeline",
    "Charts",
    "Notes",
]


def csv_bytes(rows):
    out = io.StringIO()
    w = csv.writer(out)

    def safe(value):
        v = str(value)
        return "'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v

    for row in rows:
        w.writerow(list(map(safe, row)))
    return out.getvalue().encode("utf-8-sig")


def render(db, r):
    c = db.get(Case, r.case_id)

    def records(cls):
        return db.query(cls).filter_by(case_id=c.id).order_by(cls.created).all()

    devices = records(Device)
    items = records(Item)
    ids = [i.id for i in items]
    data = {
        "TraceVault 2.0": [
            dict(
                case=c.code,
                title=c.name,
                report=r.name,
                version=r.version,
                created=r.created,
                investigator=db.get(User, r.actor).name,
                limitations="Simulator data is synthetic. Live reads may change device state. Alerts require review. Missing timezones are interpreted as UTC. Undated records use ingestion time.",
            )
        ]
    }

    def add(section, rows):
        if section in r.sections:
            data[section] = rows

    add("Summary", [{k: v for k, v in c.public().items() if k != "authorization"}])
    add("Authorization", [dict(authority=c.authorization)])
    add("Devices", [d.public() for d in devices])
    add("Acquisitions", [j.public() for j in records(Job)])
    add(
        "Evidence",
        [
            dict(
                **i.public(),
                tags=[t.value for t in db.query(Tag).filter_by(item_id=i.id)],
            )
            for i in items
        ],
    )
    add(
        "Custody",
        [
            x.public()
            for x in db.query(Custody)
            .filter(Custody.item_id.in_(ids))
            .order_by(Custody.created)
        ],
    )
    add("Findings", [x.public() for x in records(Alert)])
    timeline = sorted(
        [
            dict(time=x.at, event=x.message, item=x.item_id, line=x.line)
            for cls in (Log, Sensor, Flow)
            for x in records(cls)
        ]
        + [dict(time=x.created, event="Acquired " + x.name, item=x.id) for x in items],
        key=lambda x: x["time"],
    )
    add("Timeline", timeline)
    counts = [
        dict(device=d.name, items=sum(i.device_id == d.id for i in items))
        for d in devices
    ]
    add("Charts", counts)
    add("Notes", [x.public() for x in db.query(Note).filter(Note.item_id.in_(ids))])
    if r.format == "JSON":
        return json.dumps(data, indent=2).encode()
    if r.format == "CSV":
        return csv_bytes(
            [["Section", "Record", "Field", "Value"]]
            + [
                [s, n, k, v]
                for s, rows in data.items()
                for n, row in enumerate(rows, 1)
                for k, v in row.items()
            ]
        )
    from weasyprint import HTML

    body = """<style>@page{margin:18mm;@bottom-right{content:counter(page)}}body{font:10pt sans-serif;color:#16253f;overflow-wrap:anywhere}h2{color:#175bea;break-after:avoid}article{padding:10px;border-bottom:1px solid #ddd}b{color:#53637f}aside{background:#2964ec;height:9px}</style>"""
    for s, rows in data.items():
        body += "<h2>" + html.escape(s) + "</h2>"
        for row in rows:
            body += "<article>" + "<br>".join(
                "<b>" + html.escape(k) + "</b> " + html.escape(str(v))
                for k, v in row.items()
            )
            if s == "Charts":
                body += f'<aside style="width:{100 * row["items"] / max(1, len(items))}%"></aside>'
            body += "</article>"
    return HTML(string=body).write_pdf()
