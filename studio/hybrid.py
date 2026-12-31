"""Manifest-only synchronization. Private pixels and conflict copies stay on disk."""

import re
from .core import check, one, db, pack, require, original
from .governance import policy
from .platform import issue


def queue(s, credential, kind, data):
    return one(
        "INSERT INTO relay(t,b,credential,kind,data) VALUES(%s,%s,%s,%s,%s) RETURNING id",
        s.t,
        s.b,
        credential,
        kind,
        pack(data),
    )


def manage(s, d):
    if d["op"] == "enroll":
        return issue(s, "worker", s.user, dict(version=1, region=policy(s)["region"]))
    if d["op"] == "resolve":
        require(d["choice"] in ("local", "server"))
        return one(
            """UPDATE relay SET state='queued',updated=now(),data=data||%s::jsonb
          WHERE b=%s AND id=%s AND state='conflict' AND EXISTS(SELECT 1 FROM capability c
          WHERE c.id=relay.credential AND NOT c.revoked AND c.expires>now()) RETURNING id""",
            pack(dict(choice=d["choice"])),
            s.b,
            d["id"],
        )
    require(d["op"] == "sync")
    worker = one(
        "SELECT id,data FROM capability WHERE b=%s AND id=%s AND kind='worker' AND expires>now() AND NOT revoked",
        s.b,
        d["worker"],
    )
    check(worker["data"]["region"] == policy(s)["region"])
    require(
        d["location"] in ("local", "hybrid", "cloud")
        and re.fullmatch("[a-f0-9]{64}", d["base"])
    )
    check(
        type(d["restricted"]) is bool
        and (not d["restricted"] or d["location"] == "local")
    )
    require(re.fullmatch("[a-zA-Z0-9_-]{1,80}", d["ref"]))
    data = {k: d[k] for k in ("ref", "base", "location", "restricted")}
    kind = d.get("task", "preview")
    require(kind in ("preview", "render"))
    data["task"] = kind
    if kind == "render":
        from .commerce import gate

        gate(s, "render")
        require(
            all(type(d[k]) is int and 16 <= d[k] <= 4096 for k in ("width", "height"))
        )
        data.update(width=d["width"], height=d["height"])
    if d["location"] != "local":
        a = original(s.t, s.b, d["asset"])
        check(
            not a["rights"].get("restricted")
            and a["rights"].get("portable", True) is True
        )
        data.update(asset=a["id"], server=a["hash"], size=len(a["bytes"]))
    old = db(
        "SELECT id FROM relay WHERE credential=%s AND data @> %s::jsonb AND state IN ('queued','running')",
        worker["id"],
        pack(data),
    )
    return old[0] if old else queue(s, worker["id"], kind, data)


def work(s, key, d):
    require(d["version"] == 1)
    check(d["region"] == key["data"]["region"] == policy(s)["region"])
    if d["op"] == "pull":
        # Revalidate current rights before reporting any manifest, even when
        # the worker already has the previous attempt's checkpoint bytes.
        db(
            """UPDATE relay r SET state='revoked',updated=now()
          WHERE credential=%s AND state IN ('queued','running','conflict','done','resolved')
          AND data ? 'asset' AND NOT EXISTS(SELECT 1 FROM asset a WHERE a.b=r.b
          AND a.id=(r.data->>'asset')::uuid AND a.hash=r.data->>'server'
          AND rights->>'consent'='true' AND (rights->>'expiry')::date>=current_date
          AND coalesce(rights->>'restricted','false')='false' AND coalesce(rights->>'portable','true')='true')""",
            key["id"],
        )
        invalid = db(
            "SELECT id FROM relay WHERE credential=%s AND state='revoked'", key["id"]
        )
        rows = db(
            "SELECT id,data FROM relay WHERE credential=%s AND state IN ('queued','running') ORDER BY updated,id LIMIT 1 FOR UPDATE",
            key["id"],
        )
        if not rows:
            return dict(job=None, invalidated=invalid)
        db(
            "UPDATE relay SET state='running',attempt=attempt+1,updated=now() WHERE id=%s",
            rows[0]["id"],
        )
        return dict(job=rows[0], invalidated=invalid)
    row = one(
        "SELECT * FROM relay WHERE credential=%s AND id=%s FOR UPDATE",
        key["id"],
        d["id"],
    )
    data = row["data"]
    if data.get("asset"):
        a = original(s.t, s.b, data["asset"])
        check(
            not a["rights"].get("restricted")
            and a["rights"].get("portable", True) is True
            and a["hash"] == data["server"]
        )
    if d["op"] == "fetch":
        import base64

        check(
            row["state"] == "running" and data.get("asset") and not data["restricted"]
        )
        offset = d.get("offset", 0)
        require(type(offset) is int and 0 <= offset < len(a["bytes"]))
        return dict(
            offset=offset,
            content=base64.b64encode(a["bytes"][offset : offset + 262144]).decode(),
        )
    require(
        d["op"] == "report"
        and all(re.fullmatch("[a-f0-9]{64}", d[k]) for k in ("local", "result"))
    )
    report = dict(local=d["local"], result=d["result"])
    check(row["state"] != "revoked")
    if row["state"] != "running":
        check(all(data.get(k) == v for k, v in report.items()))
        return dict(state=row["state"])
    conflict = (
        len({data["base"], report["local"], data.get("server", data["base"])}) == 3
    )
    return one(
        "UPDATE relay SET state=%s,updated=now(),data=data||%s::jsonb WHERE id=%s RETURNING state",
        "resolved"
        if conflict and data.get("choice") and report["local"] == data.get("local")
        else "conflict"
        if conflict
        else "done",
        pack(report),
        row["id"],
    )
