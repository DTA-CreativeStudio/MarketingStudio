"""Bind successful local checks to their source inputs. Never store request output in evidence."""

from pathlib import Path
import hashlib
import subprocess
import sys
import json
import os


def fingerprint():
    h = hashlib.sha256()
    for name in sorted(
        subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
        )
        .decode()
        .split("\0")
    ):
        p = Path(name)
        if p.is_file() and p.suffix in {
            ".py",
            ".sql",
            ".js",
            ".ts",
            ".mjs",
            ".css",
            ".html",
            ".json",
            ".txt",
            ".yaml",
            ".yml",
            ".ps1",
        }:
            h.update(name.encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


if __name__ == "__main__":
    folder = Path(".local/release")
    folder.mkdir(parents=True, exist_ok=True)
    evidence = folder / "tests.json"
    before = fingerprint()
    evidence.write_text("{}")
    command = [
        sys.executable,
        "manage.py",
        "test",
        "studio",
        "operations_browser",
        "platform_browser",
        "capacity_test",
        "test_inputs",
        "--noinput",
        "-v",
        "2",
    ]
    with Path(".local/verification.log").open("w", encoding="utf8") as log:
        result = subprocess.run(
            command,
            env=dict(os.environ, PYTHONIOENCODING="utf8"),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    if result.returncode:
        raise SystemExit(result.returncode)
    import re

    log = Path(".local/verification.log").read_text(encoding="utf8")
    summary = re.search(r"Ran (\d+) tests in [\d.]+s\s+OK\s", log)
    if not summary or before != fingerprint():
        raise SystemExit("Source changed during verification or incomplete suite")
    # Migration progress can share a line with the first test on stderr.
    names = re.findall(r"\btest_\w+ \(([\w.]+)\) \.\.\.", log)
    if len(names) != int(summary[1]):
        raise SystemExit("Test index incomplete")
    evidence.write_text(json.dumps(dict(digest=before, tests=names), indent=2))
    print(summary[0].strip())
