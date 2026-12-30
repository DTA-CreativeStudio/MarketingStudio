import json
import uuid
import hashlib
import datetime
from django.db import connection
from django.core.exceptions import PermissionDenied
from django.http import Http404
from psycopg.rows import dict_row


def uid():
    return str(uuid.uuid4())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pack(data):
    return json.dumps(data, sort_keys=True, default=str)


def digest(data):
    return sha(pack(data).encode())


def db(sql, *args):
    with connection.cursor() as cur:
        cur.cursor.row_factory = dict_row
        cur.execute(sql, args)
        if not cur.description:
            return []
        rows = cur.fetchall()
        for row in rows:
            for k, v in row.items():
                if isinstance(v, uuid.UUID):
                    row[k] = str(v)
                if isinstance(v, memoryview):
                    row[k] = bytes(v)
                if k in (
                    "data",
                    "scene",
                    "rights",
                    "streams",
                    "logos",
                    "hashes",
                    "response",
                ) and isinstance(v, str):
                    row[k] = json.loads(v)
        return rows


def one(sql, *args):
    rows = db(sql, *args)
    if not rows:
        raise Http404()
    return rows[0]


def check(condition):
    if not condition:
        raise PermissionDenied()


def require(condition, message="invalid input"):
    if not condition:
        raise ValueError(message)


def identify(user):
    db("SELECT set_config('studio.actor',%s,true)", str(user))


def scope(t, b=None):
    db("SELECT set_config('studio.brand',%s,true)", str(b or ""))
    db("SET LOCAL ROLE studio_app")
    db("SELECT set_config('studio.tenant',%s,true)", str(t))


permissions = {
    "owner": "read edit review manage policy audit jobs billing",
    "admin": "read edit review manage policy audit jobs",
    "strategist": "read edit jobs",
    "creator": "read edit jobs",
    "reviewer": "read review",
    "publisher": "read",
    "analyst": "read audit",
    "billing": "billing",
    "guest": "read",
    "support": "read",
}


def membership(t, user, lock=""):
    return one(
        "SELECT m.*,name,dual,private FROM membership m JOIN tenant ON t=id WHERE t=%s AND actor=%s AND role!='revoked' AND (until_at IS NULL OR until_at>now()) "
        + lock,
        t,
        user,
    )


def access(t, b, user):
    identify(user)
    m = membership(t, user, "FOR SHARE OF m")
    check(not m["limited"] or m["limited"] == b)
    scope(t, b)
    brand = one("SELECT * FROM brand WHERE t=%s AND id=%s FOR SHARE", t, b)
    return m, brand, permissions[m["role"]].split()


def audit(t, b, user, action, target, reason, trace):
    db(
        "INSERT INTO audit(t,b,actor,action,target,reason,trace,created) VALUES(%s,%s,%s,%s,%s,%s,%s,now())",
        t,
        b,
        user,
        action,
        str(target),
        str(reason)[:300],
        trace,
    )


def allowed(rights):
    return (
        isinstance(rights, dict)
        and all(
            isinstance(rights.get(k), str) and rights[k].strip()
            for k in ("owner", "license", "territory", "expiry")
        )
        and rights.get("consent") is True
        and datetime.date.fromisoformat(rights["expiry"])
        >= datetime.datetime.now(datetime.UTC).date()
    )


def original(t, b, id):
    row = one(
        "SELECT a.*,bytes,preview,preview_hash FROM asset a JOIN blob USING(t,hash) WHERE t=%s AND b=%s AND id=%s AND state='ready' FOR SHARE OF a",
        t,
        b,
        id,
    )
    check(allowed(row["rights"]))
    return row


def validate_scene(t, b, scene):
    import re

    if isinstance(scene, dict) and "schemaVersion" in scene:
        from .scene import validate

        return validate(t, b, scene)

    require(
        isinstance(scene, dict)
        and set(scene) == {"text", "background", "image", "logo", "footer"}
    )
    for k, n in [("text", 96), ("footer", 50)]:
        require(
            isinstance(scene[k], str)
            and 0 < len(scene[k].strip()) <= n
            and scene[k].isprintable()
        )
    require(re.fullmatch("#[a-fA-F0-9]{6}", scene["background"]))
    return {k: original(t, b, scene[k])["hash"] for k in ("image", "logo")}


def version(t, b, data):
    for id in data.get("logos", {}).values():
        original(t, b, id)
    h = digest(data)
    db(
        "INSERT INTO policy(t,b,data,digest) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
        t,
        b,
        pack(data),
        h,
    )
    return one(
        "SELECT id,digest,state FROM policy WHERE t=%s AND b=%s AND digest=%s", t, b, h
    )


def enqueue(t, b, user, r, key, kind, trace):
    require(
        kind in ("thumbnail", "render") and isinstance(key, str) and 0 < len(key) <= 128
    )
    if kind == "render":
        row = one("SELECT scene FROM revision WHERE t=%s AND b=%s AND id=%s", t, b, r)
        validate_scene(t, b, row["scene"])
    else:
        require(r is None)
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
    old = db("SELECT * FROM job WHERE t=%s AND b=%s AND key=%s", t, b, key)
    if old:
        if old[0]["r"] != r or old[0]["kind"] != kind:
            raise Conflict()
        return old[0]
    require(
        one("SELECT waiting FROM studio_load()")["waiting"] < 100,
        "queue full",
    )
    job = one(
        "INSERT INTO job(t,b,r,actor,key,kind) VALUES(%s,%s,%s,%s,%s,%s) RETURNING *",
        t,
        b,
        r,
        user,
        key,
        kind,
    )
    db("INSERT INTO outbox(t,b,j,trace) VALUES(%s,%s,%s,%s)", t, b, job["id"], trace)
    return job


class Conflict(Exception):
    pass
