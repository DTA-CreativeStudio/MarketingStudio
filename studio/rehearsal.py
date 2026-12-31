"""Review private local files using scoped owner authentication, never release them."""

from uuid import UUID
from .core import one, check, require, sha


def manifest_for(s, run):
    from pilot import inspect_run

    check(s.private and s.role == "owner" and not s.limited)
    run = str(UUID(run))
    try:
        root, manifest = inspect_run(run)
    except (OSError, KeyError, ValueError):
        raise ValueError("Pilot files unavailable or changed")
    policy = one(
        "SELECT id,data FROM policy WHERE t=%s AND b=%s ORDER BY created DESC LIMIT 1",
        s.t,
        s.b,
    )
    require(
        manifest.get("private")
        and manifest.get("inputHashes") == policy["data"]["hashes"]
        and list(manifest["workstreams"]) == policy["data"]["streams"]
        and len(manifest["workstreams"]) == 8
        and manifest["distribution"] == "blocked",
        "Refresh the pilot against the latest private inputs",
    )
    return dict(
        run=run,
        owner=s.user,
        policy=policy["id"],
        digest=sha((root / "review.json").read_bytes()),
        stages=list(manifest["workstreams"]),
        files=list(manifest["files"]),
        contacts=manifest["contacts"],
    )


def review(s, d):
    snapshot = manifest_for(s, d["run"])
    prior = next(
        (r for r in s.items("rehearsal") if r["data"]["run"] == snapshot["run"]), None
    )
    if not prior:
        require(d["op"] == "openPilot")
        return s.save(
            "rehearsal",
            snapshot | dict(decisions=[], state="review", fixes=0, defects=[]),
        )
    x = prior["data"]
    require(
        all(x[k] == v for k, v in snapshot.items()), "Owner, brand or rehearsal changed"
    )
    if d["op"] == "openPilot":
        return dict(id=prior["id"], version=prior["version"])
    require(
        prior["version"] == d["base"] and x["digest"] == d["digest"],
        "Reload the review before deciding",
    )
    if d["op"] == "reviewStage":
        require(
            x["state"] == "review"
            and d["stage"] == x["stages"][len(x["decisions"])]
            and d["notes"].strip()
            and d["decision"] in ("accept", "changes")
        )
        require(type(d.get("fixes", 0)) is int and d.get("fixes", 0) >= 0)
        x["fixes"] += d.get("fixes", 0)
        x["decisions"].append(
            dict(
                stage=d["stage"],
                notes=d["notes"][:1200],
                decision=d["decision"],
                actor=s.user,
            )
        )
        if d["decision"] == "changes":
            x["defects"].append(d["notes"][:1200])
            x["state"] = "rebuild"
        elif len(x["decisions"]) == 8:
            x["state"] = "awaiting owner"
    elif d["op"] == "signPilot":
        require(
            x["state"] == "awaiting owner"
            and d.get("inspected") is True
            and d.get("confirmedContacts") == x["contacts"],
            "Inspect all proofs and confirm the contact line",
        )
        signoff = s.save(
            "internalSignoff",
            dict(
                owner=s.user,
                digest=x["digest"],
                run=x["run"],
                policy=x["policy"],
                purpose="internal rehearsal only",
            ),
        )
        x.update(state="approved internally", signoff=signoff["id"])
    else:
        require(d["op"] == "simulatePilot" and x["state"] == "approved internally")
        signoff = s.get("internalSignoff", x["signoff"])["data"]
        require(signoff["digest"] == x["digest"] and signoff["owner"] == s.user)
        from .channels import channels

        x["receipts"] = [
            s.save(
                "deliveryReceipt",
                dict(
                    simulated=True,
                    channel=k,
                    account="internal rehearsal",
                    digest=x["digest"],
                    run=x["run"],
                    signoff=x["signoff"],
                ),
            )["id"]
            for k in channels
        ]
        x["state"] = "simulated"
    return s.save("rehearsal", x, prior["id"], prior["version"])
