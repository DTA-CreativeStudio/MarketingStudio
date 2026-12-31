"""Build a redacted local evidence index. A disposable signature detects accidental
mix-ups during verification. It is never an owner or publisher identity."""

from pathlib import Path
import json
import hashlib
import base64
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from qualify import fingerprint

OUT = Path(".local/release")
COMPONENTS = {
    1: "docs/build/traceability.md",
    2: "bootstrap.ps1",
    4: "studio/api.py",
    5: "studio/core.py",
    8: "studio/assets.py",
    9: "studio/setup.py",
    10: "worker.py",
    12: "studio/planning.py",
    13: "studio/planning.py",
    14: "studio/intelligence.py",
    15: "studio/intelligence.py",
    16: "studio/routing.py",
    17: "studio/workflow.py",
    18: "studio/workflow.py",
    19: "studio/scene.py",
    20: "studio/scene.py",
    21: "studio/rendering.py",
    22: "studio/exports.py",
    23: "studio/formats.py",
    25: "studio/motion.py",
    26: "studio/motion.py",
    28: "studio/outreach.py",
    30: "studio/preflight.py",
    31: "studio/delivery.py",
    32: "studio/delivery.py",
    33: "studio/channels.py",
    34: "studio/outcomes.py",
    35: "studio/outcomes.py",
    38: "studio/entitlements.py",
    40: "studio/payments.py",
    47: "image_check.py",
    48: "stage.py",
    49: "pilot.py",
}
FR = "api knowledge intelligence workflow intelligence routing planning scene rendering formats exports assets delivery delivery outcomes preflight outcomes governance commerce".split()


def component(id, prompt):
    path = (
        "studio/" + FR[int(id[2:]) - 1] + ".py"
        if id.startswith("FR")
        else COMPONENTS[int(prompt.split()[-1][1:])]
    )
    if not Path(path).is_file():
        raise ValueError("Missing component " + path)
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":")).encode()


def index():
    current = fingerprint()

    def read(name):
        return json.loads((OUT / name).read_text())

    if (
        read("tests.json").get("digest") != current
        or read("coverage.json").get("source") != current
    ):
        raise ValueError("Rerun qualification and coverage for these source bytes")
    receipts = {}
    for track in ("saas", "dta", "private-worker"):
        manifest = read(track + ".json")
        digest = manifest["sha256"]
        if manifest.get("source") != current or sha(OUT / (digest + ".zip")) != digest:
            raise ValueError("Rebuild " + track)
        if (
            track != "private-worker"
            and read("stage-" + track + ".json")["sha256"] != digest
        ):
            raise ValueError("Stage the matching archive")
        receipts[track] = digest
    files = [
        OUT / (n + ".json")
        for n in (
            "tests",
            "coverage",
            "inventory",
            "image-policy",
            "restore",
            "stage-storage",
            "stage-dta",
            "stage-saas",
            "capacity64",
        )
    ]
    files.extend(Path(".local") / f"control-{w}.png" for w in (390, 1280))
    files.extend(Path("studio/migrations").glob("*.sql"))
    files.extend(Path("studio/migrations").glob("0*.py"))
    recovery = read("restore.json")
    if (
        not recovery["snapshotEqual"]
        or not recovery["withinTarget"]
        or read("stage-storage.json")["elapsedSeconds"] > 300
    ):
        raise ValueError("Recovery evidence incomplete")
    body = dict(
        source=current,
        artifacts=receipts,
        base=read("coverage.json")["base"],
        files={p.as_posix(): sha(p) for p in files},
        release="HOLD",
        signer="ephemeral-local-test",
    )
    key = Ed25519PrivateKey.generate()
    sig = key.sign(canonical(body))
    public = key.public_key().public_bytes_raw()
    envelope = dict(
        body=body,
        signature=base64.b64encode(sig).decode(),
        public=base64.b64encode(public).decode(),
    )
    path = OUT / "attestation.json"
    path.write_text(json.dumps(envelope, indent=2))
    verify(path, public)
    print("Verified local attestation", sha(path))


def verify(path, public):
    envelope = json.loads(path.read_text())
    body = envelope["body"]
    Ed25519PublicKey.from_public_bytes(public).verify(
        base64.b64decode(envelope["signature"]), canonical(body)
    )
    if any(sha(Path(p)) != digest for p, digest in body["files"].items()) or any(
        sha(OUT / (digest + ".zip")) != digest for digest in body["artifacts"].values()
    ):
        raise ValueError("Evidence digest mismatch")


if __name__ == "__main__":
    index()
