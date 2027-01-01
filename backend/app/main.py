import asyncio
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarError
from starlette.responses import FileResponse, JSONResponse

from .cases import router
from .db import ROOT, Case, Flow, Job, Report, Session, options
from .evidence import api
from .security import auth, permitted, session


def validate_deployment():
    if os.getenv("HARDENED") != "true":
        return
    required = [
        "ARCHIVE_BUCKET",
        "SIGNING_KEY_FILE",
        "REDIS_URL",
        "DATABASE_URL",
        "PUBLIC_ORIGIN",
        "SECRET_KEY",
    ]
    if (
        any(not os.getenv(k) for k in required)
        or not os.getenv("PUBLIC_ORIGIN", "").startswith("https://")
        or os.getenv("COOKIE_SECURE") != "true"
        or os.getenv("DEMO_LOGIN") == "true"
        or os.getenv("SEED_DEMO", "true") != "false"
        or not os.environ["DATABASE_URL"].startswith("postgresql")
        or len(os.environ["SECRET_KEY"]) < 32
    ):
        raise RuntimeError("Hardened deployment prerequisites missing")
    from .preservation import coverage, public_key, s3, storage

    public_key()
    if int(os.getenv("RETENTION_DAYS", "365")) < 1:
        raise RuntimeError("Retention days must be positive")
    client = s3()
    if (
        client.get_bucket_versioning(Bucket=storage()).get("Status") != "Enabled"
        or client.get_object_lock_configuration(Bucket=storage())[
            "ObjectLockConfiguration"
        ]["ObjectLockEnabled"]
        != "Enabled"
    ):
        raise RuntimeError("Versioning and Object Lock are required")
    with Session() as db:
        from .db import Item

        for model in (Item, Report):
            locked, total = coverage(db, model)
            if locked != total:
                raise RuntimeError(
                    "Missing or expired retention receipts. Reconcile this instance before enabling hardened mode."
                )


validate_deployment()


def origin_ok(req):
    origin = req.headers.get("origin")
    if not origin:
        return True
    fixed = os.getenv("PUBLIC_ORIGIN")
    if fixed:
        return origin == fixed
    if os.getenv("DEMO_LOGIN") == "true" and origin == "https://" + os.getenv(
        "CODEX_PREVIEW_HOST", "invalid.invalid"
    ):
        return True
    try:
        return urlsplit(origin).netloc.lower() == req.headers.get(
            "host", ""
        ).lower() and urlsplit(origin).scheme in ("http", "https")
    except ValueError:
        return False


app = FastAPI(
    title="TraceVault | IoT Device Evidence Extractor",
    version="2.0",
    docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
)
for routes in [auth, router, api]:
    app.include_router(routes, prefix="/api/v1")


def error(status, msg):
    return JSONResponse({"error": msg}, status_code=status)


@app.exception_handler(StarError)
async def http_error(req, e):
    return error(e.status_code, e.detail)


@app.exception_handler(RequestValidationError)
async def validation(req, e):
    x = e.errors()[0]
    return error(422, str(x["loc"][-1]) + " · " + x["msg"])


@app.exception_handler(ValueError)
async def value_error(req, e):
    return error(422, str(e))


@app.exception_handler(Exception)
async def unexpected(req, e):
    return error(500, "Request failed. Check server configuration.")


@app.middleware("http")
async def headers(req, call_next):
    if req.method not in ("GET", "HEAD", "OPTIONS") and not origin_ok(req):
        return error(403, "Cross-origin request denied")
    if req.url.path.rstrip("/").endswith("/acquisitions/upload"):
        try:
            with Session() as db:
                session(db, req.cookies, csrf=req.headers.get("x-csrf", ""))
        except HTTPException as exc:
            return error(exc.status_code, exc.detail)
        with Session() as db:
            limit = options(db)["limit"]
        if (
            not req.headers.get("content-length", "").isdigit()
            or int(req.headers["content-length"]) > limit * 1048576 + 65536
        ):
            return error(413, "Upload exceeds limit or missing length")
    res = await call_next(req)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Cache-Control"] = "no-store"
    res.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if not req.url.path.startswith(("/api/v1/docs", "/redoc")):
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'"
        )
    if os.getenv("HARDENED") == "true":
        res.headers["Strict-Transport-Security"] = "max-age=31536000"
    res.headers["Referrer-Policy"] = "same-origin"
    return res


@app.websocket("/api/v1/ws/jobs")
@app.websocket("/api/v1/ws/network")
async def stream(ws: WebSocket):
    try:
        if not origin_ok(ws):
            await ws.close(4403)
            return
        cid = ws.query_params.get("case")
        prev = None
        with Session() as db:
            session(db, ws.cookies)
        await ws.accept()
        while True:
            with Session() as db:
                u, _ = session(db, ws.cookies)
                ids = permitted(db, u).with_entities(Case.id)
                if cid:
                    ids = ids.filter(Case.id == cid)
                if ws.url.path.endswith("network"):
                    rows = [
                        dict(live=True, id=j.id, **(j.telemetry or {}))
                        for j in db.query(Job).filter(
                            Job.case_id.in_(ids),
                            Job.method == "Lab",
                            Job.status == "Running",
                        )
                    ] + [
                        x.public()
                        for x in db.query(Flow)
                        .filter(Flow.case_id.in_(ids))
                        .order_by(Flow.created.desc())
                        .limit(15)
                    ]
                else:
                    rows = [
                        dict(
                            id=x.id,
                            status=x.status,
                            progress=getattr(x, "progress", 0),
                            telemetry=getattr(x, "telemetry", None),
                        )
                        for cls in (Job, Report)
                        for x in db.query(cls)
                        .filter(cls.case_id.in_(ids))
                        .order_by(cls.created.desc())
                        .limit(15)
                    ]
            if prev != rows:
                await ws.send_json(rows)
                prev = rows
            try:
                await asyncio.wait_for(ws.receive_text(), timeout=1.5)
            except asyncio.TimeoutError:
                pass
    except HTTPException:
        await ws.close(4401)
    except WebSocketDisconnect:
        pass


dist = Path(os.getenv("DIST_DIR", ROOT / "frontend/dist"))
if dist.is_dir():
    app.mount("/assets", StaticFiles(directory=dist / "assets"))

    @app.get("/{route:path}", include_in_schema=False)
    def spa(route: str):
        if route.startswith("api/"):
            return error(404, "Not found")
        return FileResponse(dist / "index.html")
