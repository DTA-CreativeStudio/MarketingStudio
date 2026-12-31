import subprocess
import sys
import re
from pathlib import Path


def inspect(name, raw):
    if (
        name.startswith(("private-inputs/", ".local/", "development/", "prompts/"))
        or (Path(name).name.startswith(".env") and name != ".env.example")
        or Path(name).name
        in {
            "DTA_Content_Production_Engine_Specification.md",
            "DTA_Creative_Config.json",
            "DTA_Creative_Studio_Charter.md",
            "DTA_Creative_Playbook.md",
            "DTA_Prompt_Library.md",
        }
    ):
        raise SystemExit("Private file " + name)
    if re.search(
        rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[a-zA-Z0-9]{32,}|AKIA[A-Z0-9]{16}|(?:APP_PASSWORD|DISPATCH_PASSWORD|SECRET_KEY|DB_PASSWORD|DEMO_PASSWORD|STUDIO_TOKEN|STUDIO_TRANSFER_SECRET|STUDIO_SINK_SECRET|PAYSTACK_TEST_SECRET)\s*=\s*['\"]?[a-zA-Z0-9_+-]{24,}",
        raw,
    ):
        raise SystemExit("Possible secret in " + name)


if "--negative" in sys.argv:
    inspect("fixture", b"ghp_" + b"x" * 36)
for name in (
    subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
    )
    .decode()
    .split("\0")
):
    if name and Path(name).is_file():
        inspect(name, Path(name).read_bytes())
