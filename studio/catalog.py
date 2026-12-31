"""Brand-scoped read models. Stable ordering keeps equal timestamps deterministic."""

from .core import db, require

PROJECTS = """SELECT p.*,r.scene,r.digest,r.image_hash,r.logo_hash,r.policy,v.id review,
 CASE WHEN r.policy IS DISTINCT FROM a.active THEN 'superseded' ELSE v.state END state,
 v.evidence_job,proof.id proof,proof.hash proof_hash
 FROM project p JOIN brand a ON (a.t,a.id)=(p.t,p.b)
 LEFT JOIN revision r ON (r.t,r.b,r.id)=(p.t,p.b,p.head)
 LEFT JOIN review v ON (v.t,v.b,v.r)=(r.t,r.b,r.id)
 LEFT JOIN LATERAL (
 SELECT j.id,f.hash FROM job j JOIN result f ON (f.t,f.b,f.j)=(j.t,j.b,j.id)
 WHERE (j.t,j.b,j.r)=(p.t,p.b,p.head) AND j.state='succeeded' AND f.step='png'
 AND (v.evidence_job IS NULL OR v.evidence_job=j.id)
 ORDER BY j.created DESC,j.id LIMIT 1
 ) proof ON true WHERE p.b=%s"""

ASSETS = """SELECT a.*,o.preview_hash,coalesce(a.parent,a.id) family,
 CASE WHEN state='quarantine' THEN 'quarantine'
 WHEN rights->>'consent'!='true' THEN 'revoked'
 WHEN (rights->>'expiry')::date<current_date THEN 'expired' ELSE 'ready' END availability
 FROM asset a LEFT JOIN blob o USING(t,hash) WHERE a.b=%s"""


def page(sql, args, offset, limit=50):
    rows = db(sql + " LIMIT %s OFFSET %s", *args, limit + 1, offset)
    return dict(
        items=rows[:limit], nextOffset=offset + limit if len(rows) > limit else None
    )


def catalog(req, b, offset, brand):
    q = req.GET.get("q", "").strip()
    require(len(q) <= 180)
    sql = PROJECTS
    args = [b]
    if req.GET.get("project"):
        sql += " AND p.id=%s"
        args.append(req.GET["project"])
    if "stream" in req.GET:
        sql += " AND p.stream=%s"
        args.append(int(req.GET["stream"]))
    if req.GET.get("inbox"):
        sql += " AND v.state='pending' AND r.policy IS NOT DISTINCT FROM a.active"
    if q:
        sql += " AND strpos(lower(p.name),lower(%s))>0"
        args.append(q)
    projects = page(sql + " ORDER BY p.updated DESC,p.id", args, offset)
    jobs = page(
        "SELECT * FROM job WHERE b=%s ORDER BY created DESC,id",
        [b],
        number(req, "jobs"),
    )
    assets = page(
        ASSETS
        + " AND (%s='' OR rights->>'consent'='true') AND strpos(lower(a.name||' '||coalesce(a.tags,'')),lower(%s))>0 ORDER BY a.created DESC,a.id",
        [b, req.GET.get("assetQuery", "")[:180], req.GET.get("assetQuery", "")[:180]],
        number(req, "assets"),
    )
    policies = page(
        "SELECT id,state,digest,created,data->>'provisional' provisional,data->'streams' streams,data->'logos' logos,data->'hashes' hashes FROM policy WHERE b=%s ORDER BY created DESC,id",
        [b],
        number(req, "policies"),
    )
    if brand["active"] and not any(
        p["id"] == brand["active"] for p in policies["items"]
    ):
        policies["items"] += db(
            "SELECT id,state,digest,created,data->'streams' streams,data->'logos' logos FROM policy WHERE b=%s AND id=%s",
            b,
            brand["active"],
        )
    # Keep pinned layers in the picker even when they predate the current page.
    if req.GET.get("project") and projects["items"]:
        scene = projects["items"][0]["scene"] or {}
        pinned = [scene[k] for k in ("image", "logo") if scene.get(k)]
        more = db(ASSETS + " AND a.id=ANY(%s::uuid[])", b, pinned)
        assets["items"] += [
            a for a in more if a["id"] not in {x["id"] for x in assets["items"]}
        ]
    sets = dict(projects=projects, assets=assets, jobs=jobs, policies=policies)
    return {k: v["items"] for k, v in sets.items()} | {
        "next": {k: v["nextOffset"] for k, v in sets.items()}
    }


def number(req, key):
    offset = int(req.GET.get(key, 0))
    require(0 <= offset <= 100000)
    return offset
