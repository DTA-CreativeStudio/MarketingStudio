"""Local adapters only. Usage units are simulated and have no currency value."""

from .core import require, check, db, digest
from .records import today
import base64
import io
import wave
import math
import struct
from PIL import Image, ImageDraw

MODES = ["text", "image", "vision", "video", "speech", "audio"]
PROVIDERS = {
    "studio": dict(
        capabilities=MODES,
        region="local",
        reliability=98,
        quality=95,
        cost=2,
        latency=10,
    ),
    "compact": dict(
        capabilities=MODES,
        region="local",
        reliability=97,
        quality=82,
        cost=1,
        latency=5,
    ),
}


def simulate(mode, text):
    if mode == "text":
        return dict(text="Draft · " + text[:500])
    if mode == "vision":
        return dict(description="Simulated visual review", reference=digest(text))
    out = io.BytesIO()
    if mode in ("image", "video"):
        frames = []
        for n in range(4):
            frame = Image.new("RGB", (128, 96), "#" + digest(text)[:6])
            ImageDraw.Draw(frame).ellipse(
                (12 + n * 20, 20, 52 + n * 20, 60), fill="white"
            )
            frames.append(frame)
        if mode == "image":
            frames[0].save(out, "PNG")
            mime = "image/png"
        else:
            frames[0].save(
                out, "GIF", save_all=True, append_images=frames[1:], duration=160
            )
            mime = "image/gif"
    else:
        with wave.open(out, "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(
                b"".join(
                    struct.pack("<h", int(2000 * math.sin(i * 0.2)))
                    for i in range(1600)
                )
            )
        mime = "audio/wav"
    return dict(
        mime=mime, base64=base64.b64encode(out.getvalue()).decode(), simulation=True
    )


def normalized(mode, result):
    """Validate returned content independently of the routing decision."""
    require(isinstance(result, dict), "Invalid provider result")
    if mode in ("text", "vision"):
        key = "text" if mode == "text" else "description"
        require(
            isinstance(result.get(key), str) and result[key].strip(),
            "Empty provider output",
        )
    else:
        mime = {
            "image": "image/png",
            "video": "image/gif",
            "speech": "audio/wav",
            "audio": "audio/wav",
        }[mode]
        require(
            result.get("mime") == mime and isinstance(result.get("base64"), str),
            "Unexpected media",
        )
        raw = base64.b64decode(result["base64"], validate=True)
        require(0 < len(raw) <= 1000000)
        if mode in ("speech", "audio"):
            with wave.open(io.BytesIO(raw)) as f:
                require(f.getnframes() > 0 and f.getframerate() > 0 and f.readframes(1))
        else:
            with Image.open(
                io.BytesIO(raw), formats=["PNG" if mode == "image" else "GIF"]
            ) as im:
                require(
                    im.width * im.height <= 16000000
                    and (mode != "video" or im.n_frames > 1)
                )
                im.verify()
    return result


def credential(s, provider, source):
    """Resolve only operator-managed aliases. No client-supplied environment names."""
    import os

    require(provider in PROVIDERS)
    if source == "none":
        return None
    require(source in ("tenant", "platform"))
    prefix = (
        "TENANT_" + s.t.replace("-", "").upper() if source == "tenant" else "PLATFORM"
    )
    value = os.environ.get("STUDIO_" + prefix + "_" + provider.upper() + "_TOKEN")
    require(value, "Provider credential unavailable")
    return value


def select_provider(s, d):
    mode = d["modality"]
    require(
        mode in MODES
        and d.get("region", "local") == "local"
        and d.get("offline", True) is True
        and d.get("classification", "internal") in ("internal", "restricted", "public")
        and d.get("credential", "none") in ("none", "tenant", "platform"),
        "Only offline local data is enabled",
    )
    if d.get("provider"):
        s.allow("manage")
    require(type(d["budget"]) is int and d["budget"] >= 0)
    if d.get("simulate"):
        s.allow("manage")
    failures = {p: 0 for p in PROVIDERS}
    for r in s.items("request"):
        x = r["data"]
        for p in x["failed"]:
            if r["created"].date().isoformat() == today():
                failures[p] += 1
    candidates = [
        p
        for p, v in PROVIDERS.items()
        if mode in v["capabilities"]
        and v["cost"] <= d["budget"]
        and failures[p] < 3
        and (not d.get("provider") or d["provider"] == p)
    ]
    require(candidates, "No provider within budget, policy and circuit limits")

    def score(p):
        v = PROVIDERS[p]
        return v["quality"] + v["reliability"] - v["cost"] * 3 - v["latency"] / 2

    return sorted(candidates, key=score, reverse=True)


def request(s, d):
    from .governance import policy

    check(policy(s)["region"] == "local")
    from .commerce import contract

    s.allow("jobs")
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", s.b)
    if d["op"] in ("cancelRequest", "poll"):
        r = s.get("request", d["id"])
        x = r["data"]
        check(r["actor"] == s.user)
        if x.get("reservation") and x["state"] == "queued" and d["op"] == "poll":
            from .entitlements import authorize

            authorize(s, x["reservation"], "generate")
            require(
                x["plan"] == contract(s)["version"],
                "Plan changed. Reconcile the reservation.",
            )
        if x["state"] == "unknown":
            # The adapter already accepted this ID. Retrieve the stored result once.
            x.update(
                state="complete",
                usage=x["estimate"],
                result=normalized(x["modality"], x.pop("accepted")),
            )
        elif x["state"] == "queued":
            if d["op"] == "cancelRequest":
                x.update(state="canceled")
            else:
                x.update(
                    state="complete",
                    usage=x["estimate"],
                    result=normalized(
                        x["modality"], simulate(x["modality"], x.pop("input"))
                    ),
                )
        else:
            return dict(id=r["id"], version=r["version"]) | x
        if x.get("reservation"):
            from .entitlements import settle

            settle(
                s, x["reservation"], cost=x["usage"], canceled=x["state"] == "canceled"
            )
        return s.save("request", x, r["id"], r["version"]) | x
    if d["op"] == "submit":
        fingerprint = digest([d["modality"], d["input"]])
        # A second click may have a new HTTP key. Reconcile an accepted
        # request before routing the same input to any fallback provider.
        for outstanding in s.items("request"):
            prior = outstanding["data"]
            if (
                outstanding["actor"] == s.user
                and prior["state"] == "unknown"
                and prior.get("fingerprint") == fingerprint
            ):
                return dict(
                    id=outstanding["id"],
                    version=outstanding["version"],
                    state="unknown",
                    usage=0,
                    estimate=prior["estimate"],
                    provider=prior["provider"],
                )
    choices = select_provider(s, d)
    if d["op"] == "estimate":
        return dict(order=choices, estimate=PROVIDERS[choices[0]]["cost"])
    require(d["input"].strip() and len(d["input"]) <= 8000)
    failed = []
    source = d.get("credential", "none")
    if source != "none":
        s.allow("manage")
    for p in choices[:2]:
        fault = d.get("simulate", {}).get(p)
        try:
            credential(s, p, source)
            if fault == "unavailable":
                raise ValueError("Provider unavailable")
            if fault == "invalid":
                normalized(d["modality"], {})
        except ValueError:
            failed.append(p)
            continue
        x = dict(
            provider=p,
            fingerprint=fingerprint,
            reason=PROVIDERS[p]
            | dict(
                order=choices,
                manual=bool(d.get("provider")),
                credential=source,
                classification="restricted"
                if s.private
                else d.get("classification", "internal"),
                offline=True,
            ),
            modality=d["modality"],
            failed=failed,
            estimate=PROVIDERS[p]["cost"],
            usage=0,
            state="queued",
            input=d["input"],
        )
        from .core import uid

        x.update(reservation="provider/" + uid(), plan=contract(s)["version"])
        from .entitlements import reserve

        reserve(s, x["reservation"], "generate", p, d.get("project"), x["estimate"])
        if fault == "timeout":
            x.update(state="unknown", accepted=simulate(x["modality"], x.pop("input")))
        break
    else:
        x = dict(state="failed", failed=failed, usage=0)
    return s.save("request", x) | {k: v for k, v in x.items() if k != "accepted"}
