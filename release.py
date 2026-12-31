"""Offline, deterministic source candidates. No cloud or container mutations."""

import argparse
import hashlib
import importlib.metadata
import json
import re
import subprocess
import zipfile
import io
from pathlib import Path
from collections import Counter

OUT = Path(".local/release")
PROFILES = json.loads(Path("infra/profiles.json").read_text())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args]).decode().strip()


def plan(name):
    p = PROFILES[name]
    assert (
        p["external"] is False
        and 1 <= p["workers"] <= 4
        and p["memoryMiB"] >= 1024 * p["workers"]
    )
    assert len({r["database"] for r in PROFILES.values()}) == len(PROFILES)
    assert len({r["storage"] for r in PROFILES.values()}) == len(PROFILES)
    return dict(
        profile=name,
        **p,
        secretRefs=["STUDIO_TOKEN"]
        if name == "private-worker"
        else ["SECRET_KEY", "DB_PASSWORD", "APP_PASSWORD", "DISPATCH_PASSWORD"],
        steps=["backup", "expand", "canary", "observe", "owner review"],
        release="HOLD",
    )


def candidate(name):
    from qualify import fingerprint

    subprocess.run([__import__("sys").executable, "guard.py"], check=True)
    files = {
        "private_worker.py",
        "examples/client.py",
        "requirements.txt",
        ".python-version",
    }
    if name != "private-worker":
        files.update(
            "settings.py manage.py worker.py dispatcher.mjs event.py sources.py provision.py init_env.py package.json package-lock.json .node-version client.ts compose.yaml pilot.py".split()
        )
        for folder in ("web", "contracts", "studio", "examples"):
            for p in Path(folder).rglob("*"):
                if p.suffix in {
                    ".js",
                    ".ts",
                    ".mjs",
                    ".css",
                    ".py",
                    ".sql",
                    ".json",
                    ".html",
                } and not p.name.startswith("test"):
                    files.add(p.as_posix())
    raw = io.BytesIO()
    visible = set(
        git("ls-files", "--cached", "--others", "--exclude-standard").splitlines()
    )
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr(
            zipfile.ZipInfo("profile.json"), json.dumps(plan(name), sort_keys=True)
        )
        for path in sorted(files):
            p = Path(path)
            if (
                p.is_symlink()
                or not p.resolve().is_relative_to(Path.cwd())
                or path not in visible
            ):
                raise ValueError("Unapproved input " + path)
            z.writestr(zipfile.ZipInfo(path), p.read_bytes().replace(b"\r\n", b"\n"))
    data = raw.getvalue()
    key = sha(data)
    dest = OUT / (key + ".zip")
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(data)
    assert sha(dest.read_bytes()) == key
    proof = dict(
        profile=name,
        sha256=key,
        source=fingerprint(),
        base=git("rev-parse", "HEAD"),
        dirty=bool(git("status", "--porcelain")),
        files=len(files),
        signature="pending",
    )
    (OUT / (name + ".json")).write_text(json.dumps(proof, indent=2))
    print(proof)


def select(name, key):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Expected digest")
    p = OUT / (key + ".zip")
    assert sha(p.read_bytes()) == key
    with zipfile.ZipFile(p) as z:
        assert json.loads(z.read("profile.json"))["profile"] == name
        assert z.testzip() is None
    (OUT / (name + ".selected")).write_text(key)
    print("Offline selection only", name, key)


def inventory():
    rows = []
    for requirement in Path("requirements.txt").read_text().splitlines():
        name, version = requirement.split("==")
        d = importlib.metadata.distribution(name)
        assert d.version == version
        license = (
            d.metadata.get("License-Expression")
            or d.metadata.get("License", "unknown").splitlines()[0]
        )
        rows.append(
            dict(name=name, version=version, license=license[:100], source="python")
        )
    for k, d in json.loads(Path("package-lock.json").read_text())["packages"].items():
        if k:
            assert d.get("integrity") and d["resolved"].startswith(
                "https://registry.npmjs.org/"
            )
            rows.append(
                dict(
                    name=k,
                    version=d["version"],
                    license=d.get("license", "unknown"),
                    source="npm",
                )
            )
    for row in rows:
        row["review"] = row["license"] not in {
            "MIT",
            "Apache-2.0",
            "ISC",
            "BSD-3-Clause",
            "BSD-2-Clause",
        }
    (OUT / "inventory.json").write_text(json.dumps(rows, indent=2))
    print(
        len(rows), "packages", sum(r["review"] for r in rows), "license reviews pending"
    )


def report():
    from qualify import fingerprint
    from evidence import component

    tests = OUT / "tests.json"
    evidence = json.loads(tests.read_text()) if tests.exists() else {}
    fresh = evidence.get("digest") == fingerprint()
    index = "scope transfer claim workflow prompt_snapshots route batch scene render motion shared_export assets authority delivery outcomes quality sources_and_tombstone support two_plans".split()
    rows = []
    for line in (
        Path("docs/build/traceability.md").read_text(encoding="utf8").splitlines()
    ):
        if not re.match(r"^(FR|D)\d+ \|", line):
            continue
        id, title, owner, prompt, _ = line.split(" | ", 4)
        test = (
            "test_" + index[int(id[2:]) - 1]
            if id.startswith("FR")
            else "test_round_trip"
        )
        matches = [
            p
            for p in [*Path("studio").glob("test*.py"), Path("test_inputs.py")]
            if "def " + test + "(" in p.read_text(encoding="utf8")
        ]
        passing = fresh and any(
            any(
                name.startswith(".".join(p.with_suffix("").parts) + ".")
                and name.endswith("." + test)
                for name in evidence["tests"]
            )
            for p in matches
        )
        rows.append(
            dict(
                id=id,
                component=component(id, prompt),
                check="Synthetic preservation of decision fields"
                if id.startswith("D")
                else "Representative local regression",
                releaseEvidence=None,
                owner=owner,
                prompt=prompt,
                test=test,
                paths=[str(p) for p in matches],
                local="passing" if passing else "unverified",
                status="blocked"
                if id in ("FR11", "FR14", "FR18", "FR19")
                else "unverified",
            )
        )
    assert len({r["id"] for r in rows}) == 113 and all(r["paths"] for r in rows)
    counts = Counter(dict.fromkeys(["passing", "blocked", "deferred", "unverified"], 0))
    counts.update(r["status"] for r in rows)
    report = dict(
        base=git("rev-parse", "HEAD"),
        source=fingerprint(),
        counts=counts,
        local=dict(Counter(r["local"] for r in rows)),
        rows=rows,
        decisions=dict(dta="HOLD", beta="HOLD", ga="HOLD"),
    )
    (OUT / "coverage.json").write_text(json.dumps(report, indent=2))
    (OUT / "coverage.md").write_text(
        "# Release evidence\n\n"
        + str(dict(counts))
        + "\n\n"
        + "\n".join(
            f"- {r['id']} {r['prompt']} {r['owner']} · {r['component']} · release {r['status']}, local {r['local']} · {r['check']} · {r['paths'][0]} {r['test']}"
            for r in rows
        )
    )
    print(dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["plan", "build", "rollback", "inventory", "report"]
    )
    parser.add_argument(
        "profile", nargs="?", choices=list(PROFILES), default="development"
    )
    parser.add_argument("--digest", default="")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.action == "plan":
        for name in PROFILES:
            print(plan(name))
    elif args.action == "build":
        candidate(args.profile)
    elif args.action == "rollback":
        select(args.profile, args.digest)
    elif args.action == "inventory":
        inventory()
    else:
        report()
