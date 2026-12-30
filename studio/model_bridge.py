"""Opt-in, operator-owned loopback image and review adapters.

No tenant-supplied URL, credential, redirect or file path is accepted. Model
responses cannot approve an artifact or change a source record.
"""

import base64
from http.client import HTTPConnection, HTTPException
import io
import json
import os
from PIL import Image
from .core import digest, require, sha


def enabled(task):
    return bool(
        os.getenv("STUDIO_MODEL_PORT")
        and os.getenv("STUDIO_" + task.upper() + "_MODEL")
    )


def call(task, payload, scope):
    require(enabled(task), "Local model unavailable")
    model = os.environ["STUDIO_" + task.upper() + "_MODEL"]
    envelope = dict(task=task, model=model, input=payload)
    key = digest([scope, envelope])
    client = HTTPConnection(
        "127.0.0.1", int(os.environ["STUDIO_MODEL_PORT"]), timeout=25
    )
    try:
        client.request(
            "POST",
            "/v1/" + task,
            json.dumps(envelope),
            {"Content-Type": "application/json", "Idempotency-Key": key},
        )
        response = client.getresponse()
        require(response.status == 200, "Local model failed")
        body = response.read(12_000_001)
        require(len(body) <= 12_000_000, "Oversize response")
        result = json.loads(body)
        require(
            isinstance(result, dict)
            and result.get("model") == model
            and type(result.get("units")) is int
            and result["units"] >= 0,
            "Invalid model evidence",
        )
        return result, dict(model=model, units=result["units"], request=key)
    except (OSError, HTTPException, json.JSONDecodeError):
        raise ValueError("Local model unavailable")
    finally:
        client.close()


def generate(d, scope):
    payload = {
        k: d.get(k, "")
        for k in (
            "style",
            "composition",
            "lighting",
            "subject",
            "exclusions",
            "space",
            "width",
            "height",
        )
    }
    payload.update(version=1, backgroundOnly=True)
    result, evidence = call("image", payload, scope)
    raw = base64.b64decode(result["png"], validate=True)
    with Image.open(io.BytesIO(raw), formats=["PNG"]) as image:
        require(
            image.size == (d["width"], d["height"]) and not image.is_animated,
            "Unexpected model dimensions",
        )
        return image.convert("RGB"), evidence | dict(checksum=sha(raw))


def critique(raw, fmt, scope):
    if not enabled("critique"):
        return dict(state="unavailable")
    if fmt not in ("png", "jpeg", "webp", "poster", "swipe", "gif"):
        return dict(state="unsupported")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.thumbnail((1400, 1400))
            out = io.BytesIO()
            im.convert("RGB").save(out, "PNG")
        result, meta = call(
            "critique",
            dict(png=base64.b64encode(out.getvalue()).decode(), artifact=sha(raw)),
            scope,
        )
        findings = result["findings"]
        require(
            isinstance(findings, list)
            and len(findings) <= 30
            and all(isinstance(v, str) and 0 < len(v) <= 500 for v in findings)
        )
        return meta | dict(state="received", findings=findings)
    except (KeyError, ValueError, TypeError, OSError):
        return dict(state="unavailable")
