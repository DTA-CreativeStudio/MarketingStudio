"""Illustrative local catalog. Historical versions remain addressable by contract."""

from datetime import datetime, UTC
from .core import require, one, db, check
from .delivery import instant

CURRENCIES = {"NGN": 2, "USD": 2, "GHS": 2, "ZAR": 2, "JPY": 0, "KWD": 3}
CATALOG = {
    ("trial", 1): dict(
        name="Illustrative trial",
        subscription=0,
        seats=None,
        credits=100,
        prepaid=False,
        enterprise=False,
    ),
    ("team", 1): dict(
        name="Illustrative team",
        subscription=100,
        seats=5,
        credits=100,
        prepaid=True,
        enterprise=False,
    ),
    ("team", 2): dict(
        name="Illustrative team",
        subscription=120,
        seats=10,
        credits=160,
        prepaid=True,
        enterprise=False,
    ),
    ("enterprise", 1): dict(
        name="Illustrative enterprise",
        subscription=0,
        seats=100,
        credits=1000,
        prepaid=False,
        enterprise=True,
    ),
    ("internal", 1): dict(
        name="Internal",
        subscription=0,
        seats=None,
        credits=0,
        prepaid=False,
        enterprise=False,
    ),
}


def product(code, version):
    require((code, version) in CATALOG, "Unknown catalog version")
    return CATALOG[code, version] | dict(
        product=code,
        catalogVersion=version,
        decimals=2,
        currency="NGN",
        illustrative=True,
        capabilities=["generate", "render", "publish"],
        limits={},
        rates={},
    )


def catalog(s):
    return [product(*key) for key in CATALOG if (key[0] == "internal") == s.private]


def scope_hold(s, ref):
    rows = db(
        "SELECT data FROM journal WHERE t=%s AND b=%s AND kind='usage' AND ref=%s ORDER BY seq DESC LIMIT 1",
        s.t,
        s.b,
        ref,
    )
    return rows[0]["data"] if rows else None


def lock(s):
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", s.t)


def reserve(s, ref, capability, model, project=None, estimate=1):
    from .commerce import contract, meter, gate, events

    lock(s)
    prior = scope_hold(s, ref)
    if prior:
        return prior
    gate(s, capability)
    plan = contract(s)
    limit = plan.get("limits", {}).get(capability)
    if limit is not None:
        latest = {}
        for r in events(s, "usage"):
            x = r["data"]
            if x["version"] == plan["version"] and x.get("capability") == capability:
                latest.setdefault(r["ref"], x)
        require(
            sum(v["event"] != "release" for v in latest.values()) < limit,
            "Operation limit reached",
        )
    rate = plan.get("rates", {}).get(capability, estimate if plan["prepaid"] else 0)
    meter(
        s,
        dict(
            op="reserve",
            job=ref,
            model=model,
            project=project,
            maximum=max(1, estimate, rate),
            capability=capability,
            rate=rate,
        ),
        internal=True,
    )
    return scope_hold(s, ref)


def authorize(s, ref, capability):
    from .commerce import contract, gate

    hold = scope_hold(s, ref)
    gate(s, capability, held=bool(hold))
    if not hold:
        require(contract(s)["version"] == 0, "Missing reservation")
        return
    require(
        hold["event"] == "reserve"
        and hold["version"] == contract(s)["version"]
        and instant(hold["expires"]) > datetime.now(UTC),
        "Reservation changed, expired or released",
    )


def settle(s, ref, cost=0, canceled=False, ambiguous=False):
    from .commerce import meter

    lock(s)
    hold = scope_hold(s, ref)
    if not hold or hold["event"] != "reserve":
        return
    if canceled:
        return meter(s, dict(op="release", job=ref), internal=True)
    return meter(
        s,
        dict(
            op="review" if ambiguous else "capture",
            job=ref,
            cost=cost,
            price=hold["rate"],
        ),
        internal=True,
    )


def render_ref(job):
    return "render/" + job["id"] + "/" + str(job["generation"])


def start_render(s, job):
    if job["state"] != "queued":
        return
    project = (
        one("SELECT p FROM revision WHERE b=%s AND id=%s", s.b, job["r"])["p"]
        if job["r"]
        else None
    )
    reserve(s, render_ref(job), "render", job["kind"], project)


def export_data(s):
    check(s.role == "owner" and not s.private)
    # No credentials, signed URLs, personal data, deleted inputs or other brands.
    return dict(
        brand=s.b,
        projects=db(
            "SELECT p.id,p.name,r.scene,r.digest FROM project p LEFT JOIN revision r ON r.id=p.head AND r.b=p.b AND r.t=p.t WHERE p.b=%s",
            s.b,
        ),
        drafts=[
            dict(id=r["id"], version=r["version"], source=r["data"]["source"])
            for r in s.items("draft")
        ],
        assets=db("SELECT id,name,hash,state FROM asset WHERE b=%s", s.b),
    )
