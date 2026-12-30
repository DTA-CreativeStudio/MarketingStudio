import io
import os
from unittest.mock import patch
from django.test import TransactionTestCase, Client
from django.conf import settings
from django.db import transaction
from django.contrib.auth.models import User
from PIL import Image
from .setup import setup
from .core import db, one, uid, scope
from worker import process
from sources import fixture, validate


from django.test import override_settings


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Flow(TransactionTestCase):
    def setUp(self):
        setup()
        self.login("owner")

    def login(self, name):
        self.c = Client()
        self.post("login", dict(username=name, password=settings.ENV["DEMO_PASSWORD"]))
        self.choice = self.get("scopes")["choices"][0]
        self.post("scopes", self.choice)

    def post(self, url, d, status=200):
        res = self.c.post("/v1/" + url, d, content_type="application/json")
        self.assertEqual(res.status_code, status, res.content[:200])
        return res.json()

    def get(self, url):
        res = self.c.get("/v1/" + url)
        self.assertEqual(res.status_code, 200, res.content[:200])
        return res.json()

    def event(self, j):
        x = one("SELECT * FROM outbox WHERE j=%s ORDER BY generation DESC", j["id"])
        return dict(
            schemaVersion="1.0",
            jobId=x["j"],
            brandId=x["b"],
            tenantId=x["t"],
            traceId=x["trace"],
            eventId=x["id"],
            kind=j["kind"] + ".requested",
            idempotencyKey=j["key"],
        )

    def test_design(self):
        p = self.get("state")["projects"][0]
        d = dict(revisionId=p["head"], idempotencyKey=uid(), kind="render")
        j = self.post("jobs", d, 202)
        self.assertEqual(j, self.post("jobs", d, 202))
        e = self.event(j)
        self.assertTrue(process(e))
        self.assertTrue(process(e))
        self.assertEqual(len(db("SELECT * FROM usage_entry WHERE j=%s", j["id"])), 1)
        png = self.c.get("/v1/jobs/" + j["id"] + "/download").content
        im = Image.open(io.BytesIO(png))
        self.assertEqual(im.size, (1080, 1350))
        self.assertGreater(len(im.crop((0, 1230, 1080, 1350)).getcolors(99999)), 1)
        path = "projects/" + p["id"] + "/"
        review = self.post(path + "review", dict(base=p["head"]))
        url = "reviews/" + review["id"] + "/decisions"
        data = dict(state="approved", digest=p["digest"])
        self.post(url, data, 403)
        self.login("reviewer")
        self.post(url, data)
        self.login("creator")
        data = dict(base=p["head"], scene=p["scene"] | dict(text="Edited"))
        self.post(path + "revisions", data)
        self.post(path + "revisions", data, 409)
        self.assertIsNone(self.get("state")["projects"][0]["state"])
        self.post("members", dict(role="owner", actor=1), 403)

    def test_scope(self):
        a = self.get("state")["assets"][0]
        token = self.get("assets/" + a["id"] + "/sign")["token"]
        self.post("scopes", self.get("scopes")["choices"][-1])
        self.assertFalse(self.get("state")["assets"])
        self.assertEqual(
            self.c.get("/v1/assets/" + a["id"] + "?token=" + token).status_code, 404
        )
        with transaction.atomic():
            scope(uid())
            self.assertFalse(db("SELECT * FROM asset"))
        self.assertTrue(db("SELECT * FROM asset"))

    def test_jobs(self):
        j = self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
        e = self.event(j)
        with self.assertRaises(ValueError):
            process(e | dict(schemaVersion="2"))
        self.post("jobs/" + j["id"] + "/cancel", {})
        self.assertTrue(process(e))
        self.assertFalse(db("SELECT * FROM result WHERE j=%s", j["id"]))
        self.post("jobs/" + j["id"] + "/retry", {})
        e = self.event(j)
        db(
            "UPDATE job SET state='running',lease=now()-interval '1 minute' WHERE id=%s",
            j["id"],
        )
        self.assertTrue(process(e))

    def test_invite(self):
        u = User.objects.create_user("other")
        token = self.post("invite", dict(username="other", role="guest"))
        self.c.force_login(u)
        self.post("accept", token)
        self.post("accept", token, 404)

    def test_assets(self):
        a = self.get("state")["assets"][0]
        new = self.post("assets", a | dict(parent=a["id"]))
        url = "/v1/assets/" + new["id"]
        self.assertEqual(
            self.c.post(
                url + "/upload", b"bad", content_type="application/octet-stream"
            ).status_code,
            400,
        )
        self.assertEqual(self.c.get(url + "/preview").status_code, 404)
        self.post("assets/" + a["id"] + "/revoke", {})
        self.assertEqual(
            self.c.get("/v1/assets/" + a["id"] + "/preview").status_code, 403
        )

    def test_import(self):
        files = fixture()
        data = validate(files)
        self.assertEqual(
            list(range(1, 95)), [d["id"] for d in data["config"]["decisions"]]
        )
        with (
            patch.dict(
                os.environ, STUDIO_OWNER=User.objects.create_user("operator").username
            ),
            patch("studio.setup.read", return_value=files),
        ):
            setup(True, "fixture")
            setup(True, "fixture")
            files[next(iter(files))] += " change"
            setup(True, "fixture")
        self.assertEqual(len(db("SELECT id FROM policy")), 2)

    def test_authority(self):
        owner = User.objects.get(username="owner")
        self.post("members", dict(actor=owner.pk, role="guest"), 400)
        owner_client = self.c
        self.login("creator")
        old = self.c
        self.c = owner_client
        self.post(
            "members",
            dict(actor=User.objects.get(username="creator").pk, role="revoked"),
        )
        self.assertEqual(old.get("/v1/state").status_code, 403)
        self.login("reviewer")
        self.assertEqual(len(self.get("scopes")["choices"]), 1)
        self.post("scopes", dict(t=self.choice["t"], b=uid()), 403)

    def test_expired(self):
        u = User.objects.create_user("late")
        token = self.post("invite", dict(username="late", role="guest"))
        db("UPDATE invite SET expires=now()-interval '1 day'")
        self.c.force_login(u)
        self.post("accept", token, 404)

    def test_poison(self):
        j = self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
        e = self.event(j)
        with patch("worker.Image.new", side_effect=ValueError):
            self.assertFalse(process(e))
            self.assertFalse(process(e))
            self.assertTrue(process(e))
        self.assertEqual(self.get("jobs/" + j["id"])["state"], "dead")

    def test_storage_and_hashes(self):
        from .storage import PreviewStore
        from .core import original, sha
        from urllib.request import urlopen
        from urllib.error import HTTPError

        a = self.get("state")["assets"][0]
        row = original(a["t"], a["b"], a["id"])
        self.assertEqual(sha(row["bytes"]), a["hash"])
        store = PreviewStore()
        store.ensure()
        store.put(row)
        try:
            self.assertEqual(store.get(row), row["preview"])
            with self.assertRaises(HTTPError) as denied:
                urlopen(
                    "http://127.0.0.1:19090/" + store.bucket + "/" + store.path(row),
                    timeout=4,
                )
            self.assertIn(denied.exception.code, [401, 403])
        finally:
            store.client.delete_object(Bucket=store.bucket, Key=store.path(row))

    def test_personal(self):
        self.post("authority", dict(dual=False))
        p = self.get("state")["projects"][0]
        job = self.post(
            "jobs", dict(revisionId=p["head"], kind="render", idempotencyKey=uid()), 202
        )
        process(self.event(job))
        review = self.post("projects/" + p["id"] + "/review", dict(base=p["head"]))
        self.post(
            "reviews/" + review["id"] + "/decisions",
            dict(state="approved", digest=p["digest"]),
        )
        old = self.get("state")["assets"][0]
        new = self.post("assets", old | dict(parent=old["id"]))
        raw = one("SELECT bytes FROM blob WHERE hash=%s", old["hash"])["bytes"]
        self.assertEqual(
            self.c.post(
                "/v1/assets/" + new["id"] + "/upload",
                raw,
                content_type="application/octet-stream",
            ).status_code,
            200,
        )
        self.assertEqual(self.get("state")["projects"][0]["digest"], p["digest"])
        self.post(
            "assets", old | dict(rights=old["rights"] | dict(expiry="2000-01-01")), 400
        )
        self.post("scopes", self.get("scopes")["choices"][-1])
        second = self.post("assets", old | dict(parent=None))
        self.assertEqual(
            self.c.post(
                "/v1/assets/" + second["id"] + "/upload",
                raw,
                content_type="application/octet-stream",
            ).status_code,
            200,
        )
        self.assertEqual(
            one("SELECT count(*) n FROM blob WHERE hash=%s", old["hash"])["n"], 2
        )

    def test_parallel_scope(self):
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections

        scopes = self.get("scopes")["choices"]

        def run(i):
            try:
                for j in range(8):
                    choice = scopes[0 if (i + j) % 2 else -1]
                    with transaction.atomic():
                        scope(choice["t"], choice["b"])
                        self.assertEqual(len(db("SELECT t FROM brand")), 1)
                        self.assertTrue(
                            all(
                                x["t"] == choice["t"] for x in db("SELECT t FROM brand")
                            )
                        )
                    with transaction.atomic():
                        db("SET LOCAL ROLE studio_app")
                        self.assertFalse(db("SELECT t FROM brand"))
            finally:
                connections.close_all()

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(run, range(4)))

    def test_tenant_limits(self):
        from worker import claim

        events = [
            self.event(
                self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
            )
            for i in range(3)
        ]
        self.assertTrue(claim(events[0]))
        self.assertTrue(claim(events[1]))
        self.assertFalse(claim(events[2]))
        self.post("scopes", self.get("scopes")["choices"][-1])
        other = self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
        self.assertTrue(process(self.event(other)))

    def test_exit_before_ack(self):
        import subprocess
        import sys
        from django.db import connection
        from worker import q, group_ready, deliver
        import json

        stream = "test-" + uid()
        group_ready(stream)
        self.addCleanup(q.delete, stream, stream + ".dead")
        jobs = [
            self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
            for _ in range(3)
        ]
        self.post("scopes", self.get("scopes")["choices"][-1])
        second = self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
        database = connection.settings_dict["NAME"]
        self.assertTrue(database.startswith("test_"))
        env = os.environ | dict(STUDIO_STREAM=stream, STUDIO_TEST_DB=database)

        def dispatch():
            subprocess.run(
                ["node", "--env-file=.env", "dispatcher.mjs", "--once"],
                env=env,
                check=True,
                timeout=30,
            )

        dispatch()
        events = [json.loads(fields["body"]) for _, fields in q.xrange(stream)]
        self.assertEqual(len(events), 3)
        self.assertIn(second["id"], [e["jobId"] for e in events[:2]])
        # Force a real process exit after committing and before XACK.
        program = """import sys,os,settings
settings.DATABASES["default"].update(NAME=sys.argv[1],USER="studio_gateway",PASSWORD=settings.env["APP_PASSWORD"])
from worker import deliver,q
s=os.environ["STUDIO_STREAM"]
mid,fields=q.xreadgroup("creative","stopped",{s:">"},count=1)[0][1][0]
deliver(s,mid,fields,after_commit=lambda:os._exit(42))"""
        proc = subprocess.run(
            [sys.executable, "-c", program, database], env=env, timeout=60
        )
        self.assertEqual(proc.returncode, 42)
        self.assertEqual(q.xpending(stream, "creative")["pending"], 1)
        mid, fields = q.xautoclaim(stream, "creative", "recovery", 0, "0-0", count=1)[
            1
        ][0]
        self.assertTrue(deliver(stream, mid, fields))
        self.assertEqual(q.xpending(stream, "creative")["pending"], 0)
        for table in ["result", "usage_entry"]:
            self.assertEqual(
                one(f"SELECT count(*) n FROM {table} WHERE j=%s", events[0]["jobId"])[
                    "n"
                ],
                1,
            )
        # Drop a disposable stream to model lost broker state and re-drive pending rows.
        q.delete(stream)
        db("UPDATE outbox SET sent=now()-interval '2 minutes' WHERE sent IS NOT NULL")
        dispatch()
        self.assertEqual(q.xlen(stream), 3)
        group_ready(stream)
        q.xadd(stream, {"body": json.dumps({"schemaVersion": "9"})})
        for mid, fields in q.xreadgroup("creative", "recovery", {stream: ">"}, count=5)[
            0
        ][1]:
            self.assertTrue(deliver(stream, mid, fields))
        self.assertEqual(q.xlen(stream + ".dead"), 1)
        self.assertEqual(len(db("SELECT j FROM result")), len(jobs) + 1)

    def test_support_and_invitation_lifecycle(self):
        other = User.objects.create_user("recipient")
        inv = self.post("invite", dict(username=other.username, role="guest"))
        self.post("invitations/" + inv["id"] + "/revoke", {})
        client = Client()
        client.force_login(other)
        self.assertEqual(
            client.post("/v1/accept", inv, content_type="application/json").status_code,
            404,
        )
        actor = User.objects.get(username="creator").id
        self.post("members", dict(actor=actor, role="support"))
        owner = self.c
        self.login("creator")
        self.assertEqual(self.get("state")["role"], "support")
        self.post("projects", dict(name="denied", stream=1), 403)
        db(
            "UPDATE membership SET until_at=now()-interval '1 second' WHERE actor=%s",
            actor,
        )
        self.assertEqual(self.c.get("/v1/state").status_code, 404)
        self.c = owner
        self.post("members", dict(actor=actor, role="creator"))
        self.login("creator")
        client = self.c
        self.c = owner
        self.post("sessions/revoke", dict(actor=actor))
        self.assertEqual(client.get("/v1/state").status_code, 403)

    def test_sessions_and_retries(self):
        from django.utils.timezone import now
        from django.contrib.sessions.models import Session
        from datetime import timedelta

        def request(name):
            return self.c.post(
                "/v1/projects",
                dict(name=name, stream=1),
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="sample",
            )

        a = request("test")
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.json(), request("test").json())
        self.assertEqual(request("changed").status_code, 409)
        self.assertEqual(
            one("SELECT count(*) n FROM audit WHERE target=%s", a.json()["id"])["n"], 1
        )
        Session.objects.filter(session_key=self.c.session.session_key).update(
            expire_date=now() - timedelta(seconds=1)
        )
        self.assertEqual(self.c.get("/v1/state").status_code, 403)
        self.login("owner")
        self.post("logout", {})
        self.assertEqual(self.c.get("/v1/state").status_code, 403)

    def test_real_gateway_isolation(self):
        import psycopg
        from django.db import connection

        with psycopg.connect(
            host="127.0.0.1",
            port=55438,
            user="studio_gateway",
            password=settings.ENV["APP_PASSWORD"],
            dbname=connection.settings_dict["NAME"],
            autocommit=True,
        ) as con:
            with con.transaction():
                for table in ["brand", "tenant", "membership", "invite"]:
                    self.assertFalse(con.execute(f"SELECT * FROM {table}").fetchall())
                con.execute("SET LOCAL ROLE studio_app")
                self.assertFalse(con.execute("SELECT * FROM revision").fetchall())
            for sc in self.get("scopes")["choices"] * 3:
                with con.transaction():
                    con.execute("SET LOCAL ROLE studio_app")
                    con.execute(
                        "SELECT set_config('studio.tenant',%s,true), set_config('studio.brand',%s,true)",
                        (sc["t"], sc["b"]),
                    )
                    self.assertEqual(
                        [str(r[0]) for r in con.execute("SELECT id FROM brand")],
                        [sc["b"]],
                    )
                self.assertFalse(con.execute("SELECT * FROM membership").fetchall())
            with (
                self.assertRaises(psycopg.errors.InsufficientPrivilege),
                con.transaction(),
            ):
                con.execute("SET LOCAL ROLE studio_app")
                con.execute("UPDATE audit SET reason='changed'")

    def test_policy_versions(self):
        d = dict(streams=[str(i) for i in range(8)], logos={})
        first = self.post("policies", d)
        self.assertEqual(first, self.post("policies", d))
        second = self.post("policies", d | dict(streams=[str(i) for i in range(1, 9)]))
        self.post(
            "policies/validate", first | dict(campaign={"publication": True}), 400
        )
        self.assertFalse(
            self.post("policies/validate", first | dict(campaign={"footer": "OK"}))[
                "platform"
            ]["publication"]
        )
        for v in (first, second):
            self.post("policies/approve", v)
        for v in (first, second, first):
            self.post("policies/activate", v)
            self.assertEqual(self.get("state")["active"], v["id"])

    @override_settings(SYNTHETIC_APPROVAL_TEST=True)
    def test_synthetic_private_brand(self):
        from .core import sha
        from PIL import ImageDraw

        operator = User.objects.create_user("dedicated")
        with (
            patch.dict(os.environ, STUDIO_OWNER=operator.username),
            patch("studio.setup.read", return_value=fixture()),
        ):
            setup(True, "fixture")
        self.c.force_login(operator)
        sc = self.get("scopes")["choices"][0]
        self.post("scopes", sc)
        policy = self.get("state")["policies"][0]
        self.post(
            "policies/inspect", dict(files=fixture() | {"unknown": "surprise"}), 400
        )
        self.assertEqual(
            self.post("policies/inspect", dict(files=fixture()))["changed"], []
        )
        self.post("policies/approve", policy)
        self.post("policies/activate", policy, 400)
        logos = {}
        colors = [(211, 45, 76, 255), (37, 101, 234, 255), (255, 202, 1, 255)]
        for variant, color in zip(["light", "dark", "icon"], colors):
            img = Image.new("RGBA", (80, 60))
            ImageDraw.Draw(img).rectangle((4, 4, 75, 55), fill=color)
            f = io.BytesIO()
            img.save(f, "PNG")
            a = self.post(
                "assets",
                dict(
                    name=variant,
                    rights=dict(
                        owner="Synthetic",
                        license="Test",
                        territory="Lab",
                        consent=True,
                        expiry="2099-01-01",
                    ),
                ),
            )
            logos[variant] = a["id"]
            url = "assets/" + a["id"]
            self.assertEqual(
                self.c.post(
                    "/v1/" + url + "/upload",
                    f.getvalue(),
                    content_type="application/octet-stream",
                ).status_code,
                200,
            )
            original = self.c.get(
                "/v1/" + url, dict(token=self.get(url + "/sign")["token"])
            ).content
            self.assertEqual(sha(original), sha(f.getvalue()))
            self.assertEqual(Image.open(io.BytesIO(original)).getpixel((10, 10)), color)
        draft = self.post("policies", dict(base=policy["id"], logos=logos))
        self.post("policies/approve", draft)
        self.post("policies/activate", draft)
        refs = self.get("policies/" + draft["id"])["data"]["references"]
        self.assertEqual({k: m["asset"] for k, m in refs.items()}, logos)
        self.assertFalse(
            self.post("policies/validate", draft)["platform"]["publication"]
        )

    def test_cross_tenant_actions(self):
        from django.db import IntegrityError
        from django.http import Http404

        a = self.get("state")
        project = a["projects"][0]
        asset = a["assets"][0]
        job = self.post(
            "jobs",
            dict(kind="render", revisionId=project["head"], idempotencyKey=uid()),
            202,
        )
        event = self.event(job)
        self.assertTrue(process(event))
        review = self.post(
            "projects/" + project["id"] + "/review", dict(base=project["head"])
        )
        self.login("reviewer")
        self.c.force_login(User.objects.get(username="owner"))
        other = self.get("scopes")["choices"][-1]
        self.post("scopes", other)
        for path in [
            "assets/" + asset["id"] + "/sign",
            "assets/" + asset["id"] + "/preview",
            "jobs/" + job["id"],
            "jobs/" + job["id"] + "/download",
            "jobs/" + job["id"] + "/preview",
            "policies/" + uid(),
        ]:
            self.assertEqual(self.c.get("/v1/" + path).status_code, 404)
        for path in [
            "assets/" + asset["id"] + "/revoke",
            "jobs/" + job["id"] + "/cancel",
            "projects/" + project["id"] + "/revisions",
            "reviews/" + review["id"] + "/decisions",
        ]:
            self.post(path, {}, 404)
        self.assertFalse(self.get("search?q=Orbit")["items"])
        with self.assertRaises(Http404):
            process(event | dict(tenantId=other["t"], brandId=other["b"]))
        with self.assertRaises(IntegrityError), transaction.atomic():
            db(
                "INSERT INTO project(t,b,name) VALUES(%s,%s,'blocked')",
                other["t"],
                project["b"],
            )
        self.post("scopes", self.get("scopes")["choices"][1])
        self.post(
            "reviews/" + review["id"] + "/decisions",
            dict(state="approved", digest=project["digest"]),
            404,
        )

    def test_cancellation_and_key_collision(self):
        p = self.get("state")["projects"][0]
        d = dict(kind="render", revisionId=p["head"], idempotencyKey=uid())
        job = self.post("jobs", d, 202)
        self.post(
            "jobs", dict(kind="thumbnail", idempotencyKey=d["idempotencyKey"]), 409
        )
        from worker import render

        def cancel(scene, images, checkpoint):
            self.post("jobs/" + job["id"] + "/cancel", {})
            return render(scene, images, checkpoint)

        with patch("worker.render", side_effect=cancel):
            process(self.event(job))
        self.assertEqual(self.get("jobs/" + job["id"])["state"], "canceled")
        self.assertFalse(db("SELECT * FROM result"))
        self.assertFalse(db("SELECT * FROM usage_entry"))

    def test_interruption_replacement_and_derivatives(self):
        p = self.get("state")["projects"][0]
        j = self.post(
            "jobs", dict(kind="render", revisionId=p["head"], idempotencyKey=uid()), 202
        )
        self.assertTrue(process(self.event(j)))
        review = self.post("projects/" + p["id"] + "/review", dict(base=p["head"]))
        self.login("reviewer")
        self.post(
            "reviews/" + review["id"] + "/decisions",
            dict(state="approved", digest=p["digest"]),
        )
        self.login("creator")
        a = next(
            x for x in self.get("state")["assets"] if x["id"] == p["scene"]["image"]
        )
        new = self.post(
            "assets", dict(name="Version two", rights=a["rights"], parent=a["id"])
        )
        path = "/v1/assets/" + new["id"]
        image = io.BytesIO()
        Image.new("RGB", (600, 400), "orange").save(image, "PNG")
        payload = image.getvalue()

        def send(raw):
            return self.c.post(
                path + "/upload", raw, content_type="application/octet-stream"
            )

        self.assertEqual(send(payload[:24]).status_code, 400)
        self.assertEqual(self.c.get(path + "/preview").status_code, 404)
        self.post(
            "projects/" + p["id"] + "/revisions",
            dict(base=p["head"], scene=p["scene"] | dict(image=new["id"])),
            404,
        )
        self.assertEqual(send(payload).status_code, 200)
        self.assertEqual(send(payload).status_code, 404)
        history = self.get("assets/" + new["id"] + "/history")["items"]
        self.assertEqual(len(history), 2)
        self.assertNotEqual(history[0]["hash"], history[1]["hash"])
        old = self.get("state")["projects"][0]
        self.assertEqual((old["image_hash"], old["state"]), (a["hash"], "approved"))
        self.post("assets/" + a["id"] + "/revoke", {})
        for operation in ("download", "preview"):
            self.assertEqual(
                self.c.get("/v1/jobs/" + j["id"] + "/" + operation).status_code, 403
            )

    def test_role_matrix(self):
        from .core import permissions

        self.assertEqual(
            set(permissions),
            set(
                "owner admin strategist creator reviewer publisher analyst billing guest support".split()
            ),
        )
        actor = User.objects.get(username="creator")
        for role in (
            "admin",
            "strategist",
            "creator",
            "reviewer",
            "publisher",
            "analyst",
            "billing",
            "guest",
            "support",
        ):
            with self.subTest(role=role):
                self.post("members", dict(actor=actor.pk, role=role))
                agent = Client()
                agent.force_login(actor)
                self.assertEqual(
                    agent.post(
                        "/v1/scopes", self.choice, content_type="application/json"
                    ).status_code,
                    200,
                )
                for route, allowed in (
                    ("audit", ("admin", "analyst")),
                    ("usage", ("billing",)),
                    ("members", ("admin",)),
                ):
                    self.assertEqual(
                        agent.get("/v1/" + route).status_code,
                        200 if role in allowed else 403,
                    )
                allowed = role in ("creator", "strategist", "admin")
                self.assertEqual(
                    agent.post(
                        "/v1/projects",
                        dict(name=role, stream=2),
                        content_type="application/json",
                    ).status_code,
                    200 if allowed else 403,
                )
        self.assertEqual(len(self.get("state")["projects"]), 4)

    def test_brand_limited_approval(self):
        choices = self.get("scopes")["choices"]
        reviewer = User.objects.get(username="reviewer")
        self.post(
            "members", dict(actor=reviewer.pk, role="reviewer", limited=choices[1]["b"])
        )
        p = self.get("state")["projects"][0]
        j = self.post(
            "jobs", dict(kind="render", revisionId=p["head"], idempotencyKey=uid()), 202
        )
        self.assertTrue(process(self.event(j)))
        review = self.post("projects/" + p["id"] + "/review", dict(base=p["head"]))
        self.login("reviewer")
        self.assertEqual(self.choice["b"], choices[1]["b"])
        self.post(
            "reviews/" + review["id"] + "/decisions",
            dict(state="approved", digest=p["digest"]),
            404,
        )
        self.post("scopes", choices[0], 403)
        self.assertEqual(one("SELECT state FROM review")["state"], "pending")

    def test_active_lease_and_pressure(self):
        from worker import claim

        j = self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
        e = self.event(j)
        self.assertTrue(claim(e))
        self.assertFalse(claim(e))
        db(
            "UPDATE job SET attempt=3,lease=now()-interval '1 minute' WHERE id=%s",
            j["id"],
        )
        self.assertFalse(claim(e))
        self.assertEqual(self.get("jobs/" + j["id"])["state"], "dead")
        db(
            "INSERT INTO job(t,b,key,kind,actor) SELECT %s,%s,gen_random_uuid()::text,'thumbnail',%s FROM generate_series(1,100)",
            j["t"],
            j["b"],
            j["actor"],
        )
        self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 400)
        self.assertEqual(len(db("SELECT * FROM outbox")), 1)

    def _fixture_teardown(self):
        # Raw SQL tables are outside Django's automatic test flush.
        db("TRUNCATE tenant,auth_user,django_session CASCADE")
