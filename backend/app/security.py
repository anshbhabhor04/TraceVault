import os
import secrets
import time
from collections import defaultdict
from typing import Literal

from argon2 import PasswordHasher
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .db import Case, Login, Member, User, audit, get_db, sha

auth = APIRouter()
ph = PasswordHasher()
secure = os.getenv("COOKIE_SECURE") == "true"
demo = os.getenv("DEMO_LOGIN") == "true"
attempts = defaultdict(list)


class Input(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True, extra="forbid", str_max_length=4000
    )


class Credentials(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(min_length=1, max_length=256)


class Change(BaseModel):
    current: str
    password: str = Field(min_length=12, max_length=256)


class Account(Input):
    email: str = Field(pattern=r"^\S+@\S+\.\S+$", max_length=200)
    name: str = Field(min_length=1, max_length=100)
    role: Literal["Admin", "Investigator", "Viewer"]
    password: str = Field(default="", max_length=256)
    active: bool = True


def check(v, msg="Access denied", status=403):
    if not v:
        raise HTTPException(status, msg)
    return v


def password_ok(u, p):
    try:
        return ph.verify(u.password, p)
    except Exception:
        return False


def rotate(res, l):
    t = int(time.time())
    for k in ("access", "refresh", "csrf"):
        raw = secrets.token_urlsafe(32)
        setattr(l, k, sha(raw.encode()))
        res.set_cookie(
            "tv_" + k,
            raw,
            httponly=k != "csrf",
            secure=secure,
            samesite="strict",
            max_age=900 if k == "access" else 43200,
        )
    l.expires = t + 900
    l.until = t + 43200


def session(db, cookies, refresh=False, csrf=None):
    k = "refresh" if refresh else "access"
    token = cookies.get("tv_" + k, "")
    q = db.query(Login).filter(getattr(Login, k) == sha(token.encode()))
    l = (q.with_for_update() if refresh else q).first()
    check(
        l and (l.until if refresh else l.expires) > time.time(), "Sign in required", 401
    )
    if csrf is not None:
        check(
            secrets.compare_digest(l.csrf, sha(csrf.encode())), "Invalid security token"
        )
    u = db.get(User, l.user_id)
    check(u and u.active, "Account disabled", 401)
    return u, l


def current(req: Request, db=Depends(get_db)):
    u, l = session(
        db,
        req.cookies,
        csrf=req.headers.get("x-csrf", "") if req.method != "GET" else None,
    )
    req.state.login = l
    return u


def admin(u=Depends(current)):
    check(u.role == "Admin")
    return u


def writable(u):
    check(u.role != "Viewer", "Read-only account")


def permitted(db, u):
    q = db.query(Case).filter_by(deleted=0)
    if u.role != "Admin":
        q = q.filter(Case.id.in_(db.query(Member.case_id).filter_by(user_id=u.id)))
    return q


def scope(cid: str, req: Request, db=Depends(get_db), u=Depends(current)):
    if req.method != "GET":
        writable(u)
    return check(
        permitted(db, u).filter_by(id=cid).first(),
        "Case not found or access denied",
        404,
    )


def issue(req, res, db, u):
    l = Login(user_id=u.id, agent=req.headers.get("user-agent", "")[:160])
    rotate(res, l)
    db.add(l)
    u.failures = 0
    u.locked = 0
    audit(db, u.email, "Signed in")
    db.commit()
    return u.public()


@auth.get("/auth/config")
def config():
    return {"demo": demo}


@auth.post("/auth/demo")
def demo_login(req: Request, res: Response, db=Depends(get_db)):
    check(demo and req.headers.get("x-tracevault") == "1")
    return issue(
        req,
        res,
        db,
        check(
            db.query(User).filter_by(email="admin@tracevault.local", active=1).first()
        ),
    )


@auth.post("/auth/login")
def login(data: Credentials, req: Request, res: Response, db=Depends(get_db)):
    t = int(time.time())
    ip = req.client.host
    if os.getenv("REDIS_URL"):
        from redis import Redis
        from redis.exceptions import RedisError

        try:
            client = Redis.from_url(
                os.environ["REDIS_URL"], socket_timeout=2, socket_connect_timeout=2
            )
            key = "login:" + sha(ip.encode()) + ":" + str(t // 60)
            with client.pipeline() as pipe:
                count = pipe.incr(key).expire(key, 65).execute()[0]
        except RedisError:
            raise HTTPException(503, "Login throttling unavailable")
    else:
        attempts[ip] = [x for x in attempts[ip] if x > t - 60][-20:] + [t]
        count = len(attempts[ip])
    check(count <= 20, "Too many attempts. Try again in a minute.", 429)
    u = (
        db.query(User)
        .filter_by(email=data.email.strip().lower())
        .with_for_update()
        .first()
    )
    if u and u.locked > t:
        raise HTTPException(429, "Account locked for up to 5 minutes.")
    if not u or not u.active or not password_ok(u, data.password):
        if u:
            u.failures += 1
            if u.failures >= 5:
                u.locked = t + 300
                u.failures = 0
        audit(db, "System", "Sign-in rejected")
        db.commit()
        raise HTTPException(401, "Invalid email or password, or account disabled.")
    return issue(req, res, db, u)


@auth.post("/auth/refresh")
def refresh(req: Request, res: Response, db=Depends(get_db)):
    u, l = session(db, req.cookies, True, req.headers.get("x-csrf", ""))
    rotate(res, l)
    db.commit()
    return u.public()


@auth.get("/auth/me")
def me(u=Depends(current)):
    return u.public()


@auth.post("/auth/logout")
def logout(req: Request, res: Response, u=Depends(current), db=Depends(get_db)):
    db.delete(req.state.login)
    audit(db, u.email, "Signed out")
    db.commit()
    for k in ("access", "refresh", "csrf"):
        res.delete_cookie("tv_" + k)
    return {"ok": True}


@auth.get("/auth/sessions")
def sessions(req: Request, u=Depends(current), db=Depends(get_db)):
    return [
        dict(**x.public(), current=x.id == req.state.login.id)
        for x in db.query(Login).filter(
            Login.user_id == u.id, Login.until > time.time()
        )
    ]


@auth.post("/auth/change-password")
def change(
    data: Change, req: Request, res: Response, u=Depends(current), db=Depends(get_db)
):

    check(password_ok(u, data.current), "Incorrect current password")
    u.password = ph.hash(data.password)
    db.query(Login).filter(
        Login.user_id == u.id, Login.id != req.state.login.id
    ).delete()
    rotate(res, req.state.login)
    audit(db, u.email, "Password changed")
    db.commit()
    return {"ok": True}


@auth.get("/users")
def users(db=Depends(get_db), u=Depends(admin)):
    return [x.public() for x in db.query(User).order_by(User.created)]


@auth.post("/users")
@auth.put("/users/{user_id}")
def account(data: Account, user_id: str = "", db=Depends(get_db), u=Depends(admin)):
    target = check(db.get(User, user_id), "Unknown account", 404) if user_id else User()
    check(target.id != u.id, "Use Profile to manage your own account", 400)
    check(
        not db.query(User)
        .filter(User.id != user_id, User.email == data.email.lower())
        .first(),
        "Email already in use",
        409,
    )
    if not user_id or data.password:
        check(len(data.password) >= 12, "Use at least 12 characters", 422)
        target.password = ph.hash(data.password)
        target.locked = 0
        target.failures = 0
    target.email = data.email.lower()
    target.role = data.role
    target.name = data.name
    target.active = int(data.active)
    db.add(target)
    db.query(Login).filter_by(user_id=user_id).delete()
    audit(
        db,
        u.email,
        "User saved · "
        + target.email
        + " · "
        + target.role
        + ("" if target.active else " disabled"),
    )
    db.commit()
    return target.public()


@auth.delete("/auth/sessions/{sid}")
def revoke(sid: str, req: Request, u=Depends(current), db=Depends(get_db)):
    check(req.state.login.id != sid, "Use sign out for this session", 409)
    login = check(
        db.query(Login).filter_by(user_id=u.id, id=sid).first(),
        "Session not found",
        404,
    )
    db.delete(login)
    audit(db, u.email, "Revoked another session")
    db.commit()
    return {"ok": True}
