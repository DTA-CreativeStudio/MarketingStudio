"""Disposable Podman rehearsal. Uses loopback ports, synthetic identities and test data only."""

import argparse
import os
import sys
import tempfile
import subprocess
import zipfile
import time
import json
import secrets
import io
from pathlib import Path
from contextlib import contextmanager
from uuid import uuid4
from release import OUT, sha
from restore_check import pod


def image(name):
    return next(
        line.split("image: ")[1]
        for line in Path("infra/images.yaml").read_text().splitlines()
        if "image: " in line and name + "@" in line
    )


@contextmanager
def container(name, port, *args, command=(), env=None):
    instance = "studio-drill-" + uuid4().hex
    subprocess.run(
        [
            "podman",
            "run",
            "--pull=never",
            "--rm",
            "-d",
            "--name",
            instance,
            "-p",
            f"127.0.0.1::{port}",
            *args,
            image(name),
            *command,
        ],
        check=True,
        env=env,
        stdout=subprocess.DEVNULL,
    )
    try:
        binding = pod("port", instance, str(port) + "/tcp").decode().strip()
        if not binding.startswith("127.0.0.1:"):
            raise ValueError("Expected loopback binding")
        yield instance, int(binding.rsplit(":", 1)[1])
    finally:
        pod("stop", "--time", "2", instance)


def storage():
    import boto3
    from botocore.config import Config
    from botocore.exceptions import BotoCoreError, ClientError

    data = secrets.token_bytes(512000)
    bucket = "rehearsal-" + uuid4().hex
    archive = None
    for phase in ("backup", "restore"):
        with container(
            "seaweedfs", 9000, command=("server", "-dir=/data", "-s3", "-s3.port=9000")
        ) as (_, port):
            client = boto3.client(
                "s3",
                region_name="us-east-1",
                endpoint_url=f"http://127.0.0.1:{port}",
                aws_access_key_id="local",
                aws_secret_access_key=secrets.token_hex(),
                config=Config(
                    proxies={},
                    connect_timeout=1,
                    read_timeout=3,
                    retries={"max_attempts": 0},
                ),
            )
            for _ in range(40):
                try:
                    client.create_bucket(Bucket=bucket)
                    break
                except (BotoCoreError, ClientError):
                    time.sleep(1)
            else:
                raise RuntimeError("Disposable object store startup failed")
            client.put_object(
                Bucket=bucket,
                Key="fixture",
                Body=data if phase == "backup" else archive,
            )
            archive = client.get_object(Bucket=bucket, Key="fixture")["Body"].read()
            if sha(data) != sha(archive):
                raise RuntimeError("Restored asset changed")
    return len(data)


# Load the actual application from the selected archive. The preceding code
# version needs a port override because its settings hardcoded the demo port.
PROBE = """
import os,sys,json
os.environ['DJANGO_SETTINGS_MODULE']='settings'
import settings
settings.DATABASES['default']['PORT']=int(settings.ENV['STUDIO_DB_PORT'])
import django
django.setup()
from django.test import Client
c=Client()
def request(path,body=None):
    r=c.post('/v1/'+path,body,content_type='application/json') if body is not None else c.get('/v1/'+path)
    if r.status_code not in (200,202):
        raise RuntimeError((path,r.status_code))
    return r.json()
request('login',dict(username='owner',password=settings.ENV['DEMO_PASSWORD']))
request('scopes',request('scopes')['choices'][0])
state=request('state')
assert state['assets'] and state['projects']
if sys.argv[1]=='candidate':
    request('control')
    job=request('jobs',dict(kind='render',revisionId=state['projects'][0]['head'],idempotencyKey='stage-reconnect'))
    from studio.core import db,one,scope
    from django.db import transaction
    with transaction.atomic():
        scope(job['t'],job['b'])
        row=one('SELECT * FROM outbox WHERE j=%s',job['id'])
    print(json.dumps(dict(schemaVersion='1.0',eventId=row['id'],tenantId=row['t'],brandId=row['b'],jobId=job['id'],traceId=row['trace'],kind='render.requested',idempotencyKey=job['key'])))
"""
WORKER = """
import sys,json
from worker import process
from django.db import transaction
from studio.core import one,scope
event=json.loads(sys.stdin.read())
assert process(event)
with transaction.atomic():
    scope(event['tenantId'],event['brandId'])
    assert one("SELECT count(*) n FROM result WHERE j=%s",event['jobId'])['n']==1
"""


def stage(profile):
    started = time.monotonic()
    manifest = json.loads((OUT / (profile + ".json")).read_text())
    digest = manifest["sha256"]
    if len(digest) != 64 or not all(x in "0123456789abcdef" for x in digest):
        raise ValueError("Invalid digest")
    archive = (OUT / (digest + ".zip")).read_bytes()
    if sha(archive) != digest:
        raise ValueError("Archive mismatch")
    with tempfile.TemporaryDirectory() as folder:
        app = Path(folder) / "candidate"
        prior = Path(folder) / "prior"
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            if json.loads(z.read("profile.json"))["profile"] != profile:
                raise ValueError("Wrong track")
            z.extractall(app)
        old = subprocess.check_output(
            [
                "git",
                "archive",
                "--format=zip",
                "HEAD",
                "studio",
                "web",
                "settings.py",
                "event.py",
                "sources.py",
                "contracts",
                "worker.py",
            ]
        )
        with zipfile.ZipFile(io.BytesIO(old)) as z:
            z.extractall(prior)
        password = secrets.token_hex(24)
        with container(
            "postgres",
            5432,
            "--tmpfs",
            "/var/lib/postgresql:rw,size=512m",
            "--tmpfs",
            "/etc/ssl/private:ro,noexec,nosuid,nodev,notmpcopyup",
            "-e",
            "POSTGRES_PASSWORD",
            env=dict(os.environ, POSTGRES_PASSWORD=password),
        ) as (instance, port):
            for _ in range(60):
                if (
                    subprocess.run(
                        [
                            "podman",
                            "exec",
                            instance,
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
                raise RuntimeError("Database startup timed out")

            pod(
                "exec",
                instance,
                "test",
                "!",
                "-e",
                "/etc/ssl/private/ssl-cert-snakeoil.key",
            )
            transfer = secrets.token_urlsafe(42)

            def run(*args, root=app, raw=None):
                return subprocess.check_output(
                    [sys.executable, *args],
                    cwd=root,
                    input=raw,
                    timeout=180,
                    env=dict(os.environ, STUDIO_TRANSFER_SECRET=transfer),
                )

            (app / ".env").write_text(
                f"DB_PASSWORD={password}\nSTUDIO_DB_PORT={port}\n"
            )
            run("init_env.py")
            (prior / ".env").write_bytes((app / ".env").read_bytes())
            run("manage.py", "migrate", "studio", "0013", "--noinput")
            run("provision.py")
            run("-m", "studio.setup")
            run("-c", PROBE, "baseline", root=prior)
            run("manage.py", "migrate", "--noinput")
            event = run("-c", PROBE, "candidate")
            run("-c", WORKER, raw=event)
            run("-c", WORKER, raw=event)
            run("-c", PROBE, "rollback", root=prior)
            run("-c", PROBE, "candidate")
            private = False
            if profile == "dta" and os.getenv("DTA_PILOT_RUN"):
                from uuid import UUID
                import shutil

                run_id = str(UUID(os.environ["DTA_PILOT_RUN"]))
                source = Path(".local/pilot") / run_id
                if source.is_symlink() or any(
                    p.is_symlink() for p in source.rglob("*")
                ):
                    raise RuntimeError("Linked pilot input")
                shutil.copytree(source, app / source)
                run(
                    "-c",
                    "import runpy,sys; runpy.run_path(sys.argv[1],run_name='__main__')",
                    str(Path("private_check.py").resolve()),
                )
                private = True
            if profile == "saas":
                package = run(
                    "-c",
                    PROBE
                    + "\nprint(json.dumps(request('production',dict(op='export',permission=True,assets=[a['id'] for a in state['assets']]))))",
                    "export",
                )
                pod(
                    "exec",
                    instance,
                    "createdb",
                    "-U",
                    "postgres",
                    "-T",
                    "template0",
                    "second",
                )
                target = Path(folder) / "second"
                with zipfile.ZipFile(io.BytesIO(archive)) as z:
                    z.extractall(target)
                values = dict(
                    line.split("=", 1)
                    for line in (app / ".env").read_text().splitlines()
                )
                values.update(SECRET_KEY=secrets.token_hex(32), STUDIO_DB_NAME="second")
                (target / ".env").write_text(
                    "".join(f"{k}={v}\n" for k, v in values.items())
                )
                run("manage.py", "migrate", "--noinput", root=target)
                run("-m", "studio.setup", root=target)
                run(
                    "-c",
                    PROBE
                    + """
bundle=json.load(sys.stdin)
request('scopes',next(x for x in request('scopes')['choices'] if x['name']=='Blank'))
assert not request('state')['assets']
preview=request('knowledge/imports',dict(bundle=bundle))
request('knowledge/imports',dict(bundle=bundle,confirm=preview['digest']))
assert len(request('state')['assets'])==2
""",
                    "import",
                    root=target,
                    raw=package,
                )
    return dict(
        sha256=digest,
        profile=profile,
        prior="HEAD",
        migrated=True,
        workerReconnect=True,
        maskedFixtureKey=True,
        privateReconciliation=private,
        secondDeployment=profile == "saas",
        rollbackRead=True,
        elapsedSeconds=round(time.monotonic() - started, 2),
        release="HOLD",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=["dta", "saas", "storage"])
    profile = parser.parse_args().profile
    started = time.monotonic()
    result = (
        stage(profile)
        if profile != "storage"
        else dict(
            equalBytes=storage(), elapsedSeconds=round(time.monotonic() - started, 2)
        )
    )
    if result["elapsedSeconds"] > 300:
        raise RuntimeError("Five-minute target exceeded")
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / ("stage-" + profile + ".json")).write_text(json.dumps(result, indent=2))
    print(result)
