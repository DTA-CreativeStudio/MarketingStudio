"""Restore a consistent backup inside a disposable Podman PostgreSQL cluster."""

import subprocess
from uuid import uuid4
import time
import os
import json
from pathlib import Path


def pod(*args, raw=None):
    return subprocess.run(
        ["podman", *args], input=raw, stdout=subprocess.PIPE, check=True
    ).stdout


def compare(db):
    # Hash every public table in stable row order. Only the table identifier,
    # row count and aggregate digest cross the container boundary.
    query = r"""SET TIME ZONE 'UTC';
    SELECT format('SELECT %L,count(*),encode(sha256(convert_to(coalesce(string_agg(h, '''' ORDER BY h),''''),''UTF8'')),''hex'')
       FROM (SELECT encode(sha256(convert_to(to_jsonb(r)::text,''UTF8'')),''hex'') h FROM public.%I r) q',tablename,tablename)
    FROM pg_tables WHERE schemaname='public' ORDER BY tablename
    \gexec
    """
    tables = (
        pod(
            "exec",
            "-i",
            db,
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            raw=query.encode(),
        )
        .decode()
        .splitlines()
    )
    if not tables or not any(line.startswith("asset|") for line in tables):
        raise RuntimeError("Missing snapshot evidence")
    # Stable application keys and content digests detect loss without printing records.
    query = """SELECT jsonb_build_object('tenant',(SELECT count(*) FROM tenant),
 'members',(SELECT count(*) FROM membership),
 'assets',(SELECT count(*) FROM asset),
 'blobs',(SELECT md5(string_agg(hash,',' ORDER BY hash)) FROM blob WHERE hash=encode(sha256(bytes),'hex')),
 'policy',(SELECT md5(string_agg(digest,',' ORDER BY digest)) FROM policy),
 'revisions',(SELECT md5(string_agg(digest,',' ORDER BY digest)) FROM revision),
 'results',(SELECT md5(string_agg(hash,',' ORDER BY hash)) FROM result WHERE hash=encode(sha256(bytes),'hex')),
 'usage',(SELECT count(*) FROM usage_entry))"""
    return dict(
        tables=tables,
        checks=json.loads(pod("exec", db, "psql", "-U", "postgres", "-Atc", query)),
    )


def verify():
    started = time.monotonic()
    origin = os.environ.get("STUDIO_DB_CONTAINER", "marketingstudio_db_1")
    test = "studio-restore-" + uuid4().hex
    before = compare(origin)
    dump = pod("exec", origin, "pg_dump", "-U", "postgres", "-Fc", "postgres")
    # No port, network or shared volumes. Keep the archive in memory.
    pod(
        "run",
        "--rm",
        "-d",
        "--name",
        test,
        "--network=none",
        "--tmpfs",
        "/var/lib/postgresql:rw,size=512m",
        "-e",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        next(
            line.split("image: ")[1]
            for line in Path("infra/images.yaml").read_text().splitlines()
            if "image: docker.io/library/postgres@" in line
        ),
    )
    try:
        for _ in range(60):
            if (
                subprocess.run(
                    [
                        "podman",
                        "exec",
                        test,
                        "pg_isready",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "postgres",
                    ],
                    capture_output=True,
                ).returncode
                == 0
            ):
                break
            time.sleep(1)
        else:
            raise RuntimeError("Restore cluster not ready")
        pod(
            "exec",
            test,
            "psql",
            "-U",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            "CREATE ROLE studio_gateway NOINHERIT; CREATE ROLE studio_dispatch NOINHERIT; CREATE ROLE studio_app; GRANT studio_app TO studio_gateway;",
        )
        pod(
            "exec",
            "-i",
            test,
            "pg_restore",
            "--exit-on-error",
            "--no-owner",
            "-U",
            "postgres",
            "-d",
            "postgres",
            raw=dump,
        )
        after = compare(test)
        seconds = time.monotonic() - started
        proof = dict(
            elapsedSeconds=round(seconds, 2),
            targetSeconds=300,
            tables=len(before["tables"]),
            snapshotEqual=after == before,
            withinTarget=seconds <= 300,
        )
        Path(".local/release").mkdir(parents=True, exist_ok=True)
        Path(".local/release/restore.json").write_text(json.dumps(proof, indent=2))
        if not proof["snapshotEqual"] or not proof["withinTarget"]:
            raise RuntimeError("Recovery target failed or source changed during backup")
        print("Independent restore and snapshot checks passed", proof)
    finally:
        pod("stop", "--time", "3", test)


if __name__ == "__main__":
    verify()
