from pathlib import Path
import secrets

path = Path(".env")
existing = path.read_text().splitlines() if path.exists() else []
with path.open("a") as out:
    for key in (
        "DB_PASSWORD",
        "SECRET_KEY",
        "DEMO_PASSWORD",
        "APP_PASSWORD",
        "DISPATCH_PASSWORD",
    ):
        if not any(line.startswith(key + "=") for line in existing):
            print(key + "=" + secrets.token_hex(24), file=out)
