"""Check protocol responses, including database authentication and SMTP greeting."""

import smtplib
import time
from urllib.request import urlopen
from urllib.error import HTTPError
import psycopg
from redis import Redis
from settings import env


def database():
    with psycopg.connect(
        host="127.0.0.1",
        port=55438,
        user="postgres",
        password=env["DB_PASSWORD"],
        dbname="postgres",
        connect_timeout=3,
    ) as conn:
        return conn.execute("select 1").fetchone() == (1,)


def smtp():
    with smtplib.SMTP("127.0.0.1", 11025, timeout=3) as mail:
        return mail.noop()[0] == 250


def http(port, path):
    try:
        with urlopen(f"http://127.0.0.1:{port}/{path}", timeout=3) as r:
            return r.status == 200
    except HTTPError as e:
        return port == 19090 and e.code == 403 and b"AccessDenied" in e.read()


if __name__ == "__main__":
    for name, probe in {
        "PostgreSQL": database,
        "Redis": Redis(port=56389, socket_timeout=3).ping,
        "SeaweedFS": lambda: http(19090, ""),
        "Mailpit": lambda: http(18025, "api/v1/info"),
        "SMTP": smtp,
    }.items():
        for _ in range(40):
            try:
                if probe():
                    break
            except Exception:
                pass
            time.sleep(1)
        else:
            raise SystemExit(
                f"{name} health failed. Check podman compose -p marketingstudio ps"
            )
        print(name, "ready", flush=True)
