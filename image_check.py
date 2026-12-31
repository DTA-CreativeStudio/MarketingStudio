"""Inspect the pinned runtime images offline without executing their contents."""

import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path
from uuid import uuid4
from restore_check import pod


def scan(image):
    config = json.loads(pod("image", "inspect", image))[0]
    if image not in config["RepoDigests"]:
        raise ValueError("Unexpected image digest")
    name = "studio-inspect-" + uuid4().hex
    report = dict(
        image=image,
        files=0,
        privilegedFiles=0,
        packages=0,
        credentials=0,
        credentialLocations=[],
        unsafePaths=0,
        cve="unverified",
    )
    for value in config["Config"].get("Env") or []:
        if re.search("(?i)(password|token|secret|private_key)=.+", value):
            report["credentials"] += 1
            report["credentialLocations"].append("ENV " + value.split("=", 1)[0])
    pod("create", "--pull=never", "--name", name, "--network=none", image)
    try:
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "root.tar"
            with archive.open("wb") as output:
                subprocess.run(["podman", "export", name], check=True, stdout=output)
            # Read the stream only. Never extract paths or follow image links.
            with tarfile.open(archive, "r|*") as stream:
                for f in stream:
                    if f.name.startswith("/") or ".." in f.name.split("/"):
                        report["unsafePaths"] += 1
                    if not f.isfile():
                        continue
                    report["files"] += 1
                    report["privilegedFiles"] += bool(f.mode & 0o6000)
                    if f.name.endswith(("var/lib/dpkg/status", "lib/apk/db/installed")):
                        report["packages"] += sum(
                            line.startswith((b"Package: ", b"P:"))
                            for line in stream.extractfile(f)
                        )
                    if f.size < 1024 * 1024 and (
                        f.name.endswith(
                            (".pem", ".key", "/.env", "/id_rsa", "/id_ed25519")
                        )
                        or f.name.endswith("/.aws/credentials")
                    ):
                        raw = stream.extractfile(f).read()
                        if re.search(
                            rb"-----BEGIN [^\n]*PRIVATE KEY-----|aws_secret_access_key|(?:PASSWORD|TOKEN|SECRET)=\S+",
                            raw,
                        ):
                            report["credentials"] += 1
                            report["credentialLocations"].append(f.name)
    finally:
        pod("rm", "--volumes", name)
    return report


if __name__ == "__main__":
    images = re.findall(
        r"image: (\S+@sha256:[0-9a-f]{64})", Path("infra/images.yaml").read_text()
    )
    if len(set(images)) != 4:
        raise ValueError("Expected four dependency digests")
    reports = [scan(image) for image in images]
    folder = Path(".local/release")
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "image-policy.json").write_text(json.dumps(reports, indent=2))
    print(reports)
    if any(r["credentials"] or r["unsafePaths"] or not r["files"] for r in reports):
        raise SystemExit("Review image policy failures")
