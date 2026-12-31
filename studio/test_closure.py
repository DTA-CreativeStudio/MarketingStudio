import io
import json
import os
import threading
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import Client, TransactionTestCase, override_settings
from django.contrib.auth.models import User
from django.core import signing, mail
from PIL import Image
from .core import one, db, uid
from . import test_platform as base
from .maintenance import tick
from worker import process


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Closure(TransactionTestCase):
    for name in (
        "setUp",
        "post",
        "login",
        "get",
        "control",
        "bearer",
        "event",
        "_fixture_teardown",
    ):
        locals()[name] = getattr(base.Platform, name)
    terms = dict(
        product="enterprise",
        catalogVersion=1,
        **{"from": "2025-01-01T00:00Z", "to": "2090-01-01T00:00Z"},
    )

    def test_admin(self):
        operator = Client()
        operator.force_login(User.objects.create_user("staff", is_staff=True))

        def staff(**data):
            return operator.post("/v1/platform", data, content_type="application/json")

        request = self.control("requestPlan", **self.terms)
        self.assertEqual(
            staff(op="plan", brand=self.choice["b"], **request).status_code, 200
        )
        self.assertEqual(
            staff(op="plan", brand=self.choice["b"], **request).status_code, 403
        )
        self.assertTrue(self.get("operations")["plan"]["enterprise"])
        self.post(
            "signup",
            dict(
                email="someone@example.invalid",
                password=secrets.token_urlsafe(),
                organization="Collision",
                brand="First",
            ),
        )
        db("INSERT INTO tenant(name) VALUES('Collision')")
        ticket = self.post("verify", dict(token=mail.outbox[-1].body))
        self.assertFalse(ticket["verified"])
        self.assertEqual(
            operator.get("/v1/platform").json()["retries"][0]["retry"], ticket["retry"]
        )
        db("UPDATE tenant SET name='Renamed' WHERE name='Collision'")
        self.assertTrue(
            staff(op="retryProvision", id=ticket["retry"]).json()["verified"]
        )
        self.assertEqual(
            staff(op="retryProvision", id=ticket["retry"]).status_code, 404
        )

    @patch.dict(
        os.environ,
        STUDIO_SCIM="1",
        OIDC_ISSUER="https://id.invalid",
        VERIFIED_DOMAIN="example.invalid",
    )
    def test_directory(self):
        self.post("operations", dict(op="plan", **self.terms))
        key = self.control("directoryKey", manage=True)
        c = Client(
            enforce_csrf_checks=True, HTTP_AUTHORIZATION="Bearer " + key["token"]
        )
        url = "/v1/developer/scim/v2/Users"
        data = dict(userName="new@example.invalid", externalId="new")

        def create():
            return c.post(url, json.dumps(data), content_type="application/scim+json")

        r = create()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(create().status_code, 409)
        self.assertEqual(c.get(url).json()["totalResults"], 1)
        path = url + "/" + r.json()["id"]
        self.assertFalse(c.delete(path).json()["active"])
        self.assertTrue(
            c.patch(
                path,
                json.dumps(
                    dict(Operations=[dict(op="replace", path="active", value=True)])
                ),
                content_type="application/scim+json",
            ).json()["active"]
        )
        self.assertEqual(
            one("SELECT role FROM membership WHERE actor=%s", r.json()["id"])["role"],
            "guest",
        )
        self.assertFalse(
            User.objects.get(username=data["userName"]).has_usable_password()
        )

    def test_loopback(self):
        received = []
        secret = secrets.token_urlsafe()

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append(
                    signing.TimestampSigner(
                        key=secret, salt="studio.event.v1", fallback_keys=[]
                    ).unsign_object(body.decode(), max_age=30)
                )
                self.send_response(503 if len(received) == 1 else 204)
                self.end_headers()

            def log_message(self, *args):
                pass

        with (
            HTTPServer(("127.0.0.1", 0), Receiver) as server,
            patch.dict(
                os.environ,
                STUDIO_LOOPBACK_SINKS=json.dumps(dict(local=server.server_port)),
                STUDIO_SINK_SECRET=secret,
            ),
        ):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                key = self.control("issue", scopes=["campaigns", "renders"])
                self.control(
                    "subscribe", id=key["id"], destination="local", topics=["renders"]
                )
                campaign = self.bearer(
                    key["token"], "campaigns", dict(name="Private fixture")
                ).json()["id"]
                head = self.get("state")["projects"][0]["head"]
                res = self.bearer(
                    key["token"], "renders", dict(revisionId=head, campaignId=campaign)
                )
                job = one("SELECT * FROM job WHERE id=%s", res.json()["id"])
                self.assertTrue(process(self.event(job)))
                trace = self.get("control")["traces"][0]
                self.assertEqual(trace["trace"], res["X-Correlation-ID"])
                self.assertEqual(trace["campaign"], campaign)
                self.assertTrue(trace["artifact"])
                tick()
                self.assertEqual(
                    one("SELECT state FROM relay WHERE kind='renders'")["state"],
                    "retry",
                )
                db("UPDATE relay SET due=now() WHERE kind='renders'")
                tick()
                tick()
                self.assertEqual(len(received), 2)
                self.assertEqual(received[0], received[1])
                self.assertEqual(set(received[0]), {"id", "kind", "resource"})
            finally:
                server.shutdown()
                thread.join()

    def upload(self):
        asset = self.get("state")["assets"][0]
        id = self.post("assets", dict(name="Random", rights=asset["rights"]))["id"]
        f = io.BytesIO()
        Image.frombytes("RGB", (500, 500), os.urandom(750000)).save(f, "PNG")
        self.assertEqual(
            self.c.post(
                "/v1/assets/" + id + "/upload",
                f.getvalue(),
                content_type="application/octet-stream",
            ).status_code,
            200,
        )
        return id

    @patch.dict(os.environ, STUDIO_RETENTION_SWEEP="enabled")
    def test_sweep(self):
        asset = self.upload()
        h = one(
            "UPDATE asset SET created=now()-interval '2 days' WHERE id=%s RETURNING hash",
            asset,
        )["hash"]
        self.control("retain", asset=asset, days=1)
        self.control("hold", asset=asset, active=True)
        tick()
        self.assertTrue(db("SELECT 1 FROM blob WHERE hash=%s", h))
        self.control("hold", asset=asset, active=False)
        tick()
        self.assertFalse(db("SELECT 1 FROM blob WHERE hash=%s", h))
        self.assertTrue(db("SELECT 1 FROM audit WHERE action='retention/deleted'"))

    def test_purge_retry(self):
        from django.conf import settings

        asset = self.upload()
        with (
            patch.dict(settings.ENV, PREVIEW_STORE="s3"),
            patch("studio.storage.cache") as cache,
        ):
            delete = cache.return_value.client.delete_object
            delete.side_effect = [OSError(), None]
            self.control("retain", asset=asset, days=1)
            db("UPDATE asset SET created=now()-interval '2 days' WHERE id=%s", asset)
            with patch.dict(os.environ, STUDIO_RETENTION_SWEEP="enabled"):
                tick()
            self.assertFalse(db("SELECT 1 FROM asset WHERE id=%s", asset))
            self.assertEqual(one("SELECT attempts FROM preview_purge")["attempts"], 1)
            tick()
            self.assertEqual(delete.call_count, 1)
            db("UPDATE preview_purge SET due=now()")
            tick()
            self.assertEqual(delete.call_count, 2)
            self.assertFalse(db("SELECT 1 FROM preview_purge"))

    def test_resume(self):
        from private_worker import run

        key = self.control("enroll")
        asset = self.upload()
        job = self.control(
            "sync",
            task="render",
            width=640,
            height=320,
            worker=key["id"],
            location="hybrid",
            asset=asset,
            ref="fixture",
            base="0" * 64,
            restricted=False,
        )
        offsets = []

        def call(path, d):
            if d["op"] == "fetch":
                offsets.append(d["offset"])
                if len(offsets) == 2:
                    raise TimeoutError()
            return self.bearer(key["token"], path, d).json()

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(TimeoutError):
                run(root, call)
            self.assertEqual(run(root, call)["state"], "done")
            self.assertEqual(offsets.count(0), 1)
            with Image.open(next(root.glob("*.png"))) as im:
                self.assertEqual(im.size, (640, 320))
            self.post("assets/" + asset + "/revoke", {})
            self.assertEqual(
                one("SELECT state FROM relay WHERE id=%s", job["id"])["state"],
                "revoked",
            )

    def test_portable(self):
        with patch.dict(os.environ, STUDIO_TRANSFER_SECRET=secrets.token_urlsafe()):
            bundle = self.post(
                "production",
                dict(
                    op="export",
                    permission=True,
                    assets=[self.get("state")["assets"][0]["id"]],
                ),
            )
            self.post(
                "scopes",
                next(x for x in self.get("scopes")["choices"] if x["name"] == "Blank"),
            )
            with override_settings(SECRET_KEY=secrets.token_urlsafe()):
                self.login("owner")
                self.post(
                    "scopes",
                    next(
                        x for x in self.get("scopes")["choices"] if x["name"] == "Blank"
                    ),
                )
                preview = self.post("knowledge/imports", dict(bundle=bundle))
                self.post(
                    "knowledge/imports", dict(bundle=bundle, confirm=preview["digest"])
                )
                self.assertEqual(len(self.get("state")["assets"]), 1)

    def test_monitor(self):
        from .maintenance import monitor

        operator = Client()
        operator.force_login(User.objects.create_user("monitor", is_staff=True))

        def status(value):
            response = operator.post(
                "/v1/platform",
                dict(
                    op="incident",
                    brand=self.choice["b"],
                    component="provider",
                    status=value,
                ),
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        status("investigating")
        job = self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
        db("UPDATE job SET created=now()-interval '2 minutes' WHERE id=%s", job["id"])
        monitor()
        monitor()
        rows = self.get("control")["notifications"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            {x["reason"] for x in rows[0]["data"]["active"]},
            {"lag", "providerUnavailable"},
        )
        status("resolved")
        self.assertTrue(process(self.event(job)))
        monitor()
        self.assertEqual(
            self.get("control")["notifications"][0]["data"]["recovered"],
            ["lag", "providerUnavailable"],
        )

    def test_revoked_metrics(self):
        asset = self.upload()
        self.post(
            "operations",
            dict(
                op="metrics",
                events=[
                    dict(
                        source="sample",
                        event="evt",
                        measure="views",
                        count=10,
                        at="2026-01-01T00:00:00Z",
                        asset=asset,
                    )
                ],
            ),
        )
        self.assertEqual(self.get("operations")["metrics"]["current"]["views"], 10)
        self.post("assets/" + asset + "/revoke", {})
        self.assertIsNone(self.get("operations")["metrics"]["current"]["views"])
        self.assertFalse(self.get("state?assetQuery=Random")["assets"])
