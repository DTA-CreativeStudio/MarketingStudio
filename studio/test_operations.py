from concurrent.futures import ThreadPoolExecutor
from django.db import connections
from django.test import TransactionTestCase, Client
from . import tests
from django.test import override_settings
from .core import uid, one
from worker import process


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Operations(TransactionTestCase):
    setUp, login, get, post, _fixture_teardown = (
        tests.Flow.setUp,
        tests.Flow.login,
        tests.Flow.get,
        tests.Flow.post,
        tests.Flow._fixture_teardown,
    )
    event = tests.Flow.event

    def op(self, op, status=200, **kw):
        return self.post("operations", dict(op=op, **kw), status)

    def race(self, requests, route="operations"):
        def send(data):
            try:
                c = Client()
                c.cookies = self.c.cookies.copy()
                return c.post(
                    "/v1/" + route, data, content_type="application/json"
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(10) as pool:
            return sorted(pool.map(send, requests))

    def review(self):
        p = self.get("state")["projects"][0]
        j = self.post(
            "jobs", dict(revisionId=p["head"], kind="render", idempotencyKey=uid()), 202
        )
        process(self.event(j))
        a = one("SELECT id FROM auth_user WHERE username='reviewer'")["id"]
        return self.op(
            "review",
            job=j["id"],
            channel="X",
            account="@fixture",
            caption="Preview",
            steps=[dict(reviewers=[a])],
            due="2099-01-01T00:00:00Z",
        )["id"]

    def test_delivery(self):
        from .delivery import tick

        r = self.review()
        self.login("reviewer")
        self.assertEqual(
            self.race([dict(op="decide", id=r, decision="approve")] * 2), [200, 400]
        )
        self.login("owner")
        self.op("connect", channel="X", account="@fixture")
        self.op("schedule", 400, id=r, zone="America/New_York", at="2025-11-02T01:30")
        self.op("schedule", id=r, zone="UTC", at="2025-01-01T00:00", timeout=True)

        def dispatch(_):
            try:
                return tick()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(dispatch, range(2)))
        self.op("cancel", 400, id=r)
        self.assertEqual(self.get("operations")["usage"][0]["event"], "review")
        self.op("reconcile", id=r)
        self.assertEqual(self.get("operations")["usage"][0]["event"], "capture")
        self.assertEqual(len(self.get("operations")["posts"]), 1)

    def test_balance(self):
        p = self.get("state")["projects"][0]["id"]
        jobs = [
            dict(op="reserve", project=p, job=uid(), model="fixture", maximum=15)
            for i in range(10)
        ]
        self.assertEqual(self.race(jobs), [200] * 6 + [400] * 4)
        self.assertEqual(self.get("operations")["balance"]["available"], 10)
        for i, r in enumerate(self.get("operations")["usage"]):
            for _ in range(2):
                if i == 0:
                    self.op("release", job=r["job"])
                else:
                    self.op("capture", job=r["job"], cost=9, price=12)
        balance = self.get("operations")["balance"]
        self.assertEqual(
            [balance[k] for k in ("held", "available", "spent", "margin")],
            [0, 40, 60, 15],
        )

    def test_outcomes(self):
        x = dict(
            source="CRM",
            event="1",
            outcome="abc",
            campaign="c",
            variant="A",
            channel="X",
            measure="consultation",
            at="2026-05-01T10:00Z",
        )
        self.op(
            "metrics",
            events=[
                x,
                x,
                x | dict(source="web", channel="Facebook", at="2026-05-01T09:00Z"),
                x | dict(event="2", measure="views", count=0),
            ],
        )
        result = self.get("operations")
        self.assertEqual(result["metrics"]["current"]["consultation"], 1)
        self.assertIsNone(result["metrics"]["current"]["retention"])
        self.assertIsNone(
            self.get("operations?channel=Facebook")["metrics"]["current"][
                "consultation"
            ]
        )
        e = self.op(
            "experiment",
            **{"from": "2026-01-01T00:00Z", "to": "2026-06-01T00:00Z"},
            hypothesis="Short copy",
            unit="visit",
            variants=["A", "B"],
            primary="consultation",
            stop="June",
            campaign="c",
        )
        suggestion = self.op("suggest", id=e["id"])
        self.op("promote", 400, id=suggestion["id"])
        from .core import db

        db("UPDATE tenant SET dual=false WHERE id=%s", self.choice["t"])
        staged = self.op("suggest", id=e["id"])
        self.op("approveSuggestion", id=staged["id"])
        self.op("stage", id=staged["id"])
        row = next(
            r for r in self.get("operations")["suggestions"] if r["id"] == staged["id"]
        )
        self.assertEqual(row["data"]["percent"], 10)
        self.assertTrue(all(old != new for old, new in row["data"]["regression"]))
        self.op("rollback", id=staged["id"])
        for op in ("approveSuggestion", "stage", "promote"):
            self.op(op, id=suggestion["id"])
        self.assertTrue(self.get("operations")["instruction"])
        self.op("rollback", id=suggestion["id"])
        self.assertFalse(self.get("operations")["instruction"])
        self.op("forget", id=result["sources"][0]["id"])
        self.assertFalse(self.get("operations")["suggestions"])
        self.post("scopes", self.get("scopes")["choices"][-1])
        self.assertFalse(self.get("operations")["sources"])

    def test_signup(self):
        from django.core import mail

        for org in ("TestOne", "TestTwo"):
            email = org.lower() + "@example.com"
            data = dict(
                email=email,
                organization=org,
                brand="Sample",
                password="test password 1234",
            )
            self.post("signup", data)
            token = mail.outbox[-1].body
            self.post("verify", dict(token=token))
            self.post("verify", dict(token=token), 400)
            self.post("signup", data, 400)
            self.post("login", dict(username=email, password=data["password"]))
            self.post("scopes", self.get("scopes")["choices"][0])
            self.assertFalse(self.get("state")["projects"])
            self.op("brand", name="More", sample=True)
            self.assertEqual(len(self.get("scopes")["choices"]), 2)
            self.op("lifecycle", state="suspended")
            self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 403)
            self.op("lifecycle", state="export requested")
            self.assertIn("export", self.get("operations"))

    def test_payment(self):
        import json
        import hmac
        import os
        from unittest.mock import patch

        p = self.get("state")["projects"][0]["id"]
        ref = uid()
        self.op("reserve", project=p, job=ref, model="fixture", maximum=10)
        self.op("capture", job=ref, cost=11, price=9)
        self.assertEqual(self.get("operations")["balance"]["held"], 10)
        for _ in range(2):
            self.op("capture", job=ref, cost=11, price=9, reason="Reviewed")
        self.assertEqual(self.get("operations")["balance"]["spent"], 9)
        id = self.op("invoice")["id"]
        body = json.dumps(dict(data=dict(reference=id))).encode()
        secret = "sk_test_fixture"
        with (
            patch.dict(os.environ, PAYSTACK_TEST_SECRET=secret),
            patch("studio.payments.call") as call,
        ):
            call.return_value = dict(
                reference=id, domain="test", currency="NGN", amount=9, status="success"
            )
            for i in range(2):
                res = self.c.post(
                    "/v1/paystack/callback",
                    body,
                    content_type="application/json",
                    HTTP_X_PAYSTACK_SIGNATURE=hmac.digest(
                        secret.encode(), body, "sha512"
                    ).hex(),
                )
                self.assertEqual(res.status_code, 200)
            self.assertEqual(call.call_count, 1)
            call.return_value["status"] = "cancelled"
            self.assertEqual(self.op("sync", id=id)["state"], "success")
            call.return_value["status"] = "reversed"
            self.op("sync", id=id)
            self.assertEqual(self.get("operations")["state"], "restricted")

    def test_review_rejection(self):
        r = self.review()
        self.login("reviewer")
        self.op("decide", id=r, decision="reject")
        self.op("decide", 400, id=r, decision="approve")
        self.login("owner")
        r = self.review()
        self.login("reviewer")
        self.op("decide", id=r, decision="approve")
        self.login("owner")
        opts = dict(id=r, at="2025-01-01T00:00", zone="UTC", manual=True)
        self.op("schedule", 400, account="different", **opts)
        self.op("schedule", **opts)
        from .delivery import tick

        tick()
        self.assertEqual(
            self.get("operations")["publications"][0]["data"]["state"], "unknown"
        )
        import base64
        import io
        from zipfile import ZipFile

        package = self.get("operations?bundle=" + r)
        with ZipFile(io.BytesIO(base64.b64decode(package["package"]))) as z:
            self.assertEqual(z.read("proof.png"), base64.b64decode(package["preview"]))
            self.assertEqual(z.read("caption.txt"), b"Preview")
            self.assertIn(b"@fixture", z.read("manifest.json"))
        self.op("reconcile", 400, id=r, evidence="")
        self.op("reconcile", id=r, evidence="local handoff receipt")

    def test_contract(self):
        plan = dict(
            name="Example",
            currency="NGN",
            credits=0,
            seats=5,
            prepaid=True,
            enterprise=False,
            subscription=0,
            capabilities=["render"],
            **{"from": "2020-01-01T00:00Z", "to": "2099-01-01T00:00Z"},
        )
        self.op("plan", **plan)
        self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 403)
        self.assertEqual(
            self.race(
                [dict(username=name, role="creator") for name in ("new", "other")],
                "invite",
            ),
            [200, 400],
        )

    def test_adapters(self):
        from .channels import channels
        from .core import access
        from .records import Records
        from django.db import transaction

        actor = self.get("state")["actor"]
        for name, adapter in channels.items():
            target = dict(account="@fixture", channel=name)
            self.op("connect", **target)
            self.op("refresh", **target)
            with transaction.atomic():
                args = self.choice["t"], self.choice["b"], actor
                s = Records(*args, *access(*args))
                with self.assertRaises(ValueError):
                    adapter.validate(s, target, b"wrong")
                body = {"jpeg": b"\xff\xd8", "png": b"\x89PNG", "mp4": b"0000ftyp"}[
                    adapter.media
                ]
                with self.assertRaises(ValueError):
                    adapter.validate(s, target, body)
                id = uid()
                if name != "YouTube":
                    from PIL import Image
                    from io import BytesIO

                    stream = BytesIO()
                    Image.new("RGB", (320, 320)).save(stream, format=adapter.media)
                    body = stream.getvalue()
                else:
                    import subprocess
                    from imageio_ffmpeg import get_ffmpeg_exe

                    body = subprocess.check_output(
                        [
                            get_ffmpeg_exe(),
                            "-v",
                            "error",
                            "-f",
                            "lavfi",
                            "-i",
                            "color=blue:s=320x240:d=0.3",
                            "-c:v",
                            "libx264",
                            "-movflags",
                            "frag_keyframe+empty_moov",
                            "-f",
                            "mp4",
                            "pipe:1",
                        ],
                        timeout=15,
                    )
                    body += (300008).to_bytes(4, "big") + b"free" + bytes(300000)
                    self.assertEqual(adapter.upload(s, id, target, body, 1), 262144)
                    self.assertEqual(adapter.upload(s, id, target, body, 1), len(body))
                post = adapter.send(s, id, target | dict(caption="test"), body)
                self.assertEqual(adapter.poll(s, id), post)
                self.assertEqual(post, adapter.send(s, id, target, body))
            self.op("disconnect", **target)
        self.assertEqual(len(self.get("operations")["posts"]), 5)

    def test_edit_and_revocation(self):
        r = self.review()
        self.login("reviewer")
        self.op("decide", id=r, decision="approve")
        self.login("owner")
        p = self.get("state")["projects"][0]
        self.post(
            "projects/" + p["id"] + "/revisions",
            dict(base=p["head"], scene=p["scene"] | dict(text="edited")),
        )
        self.op("schedule", 400, id=r, manual=True, zone="UTC", at="2025-01-01T00:00")
        r = self.review()
        self.login("reviewer")
        self.op("decide", id=r, decision="approve")
        self.login("owner")
        self.op("schedule", id=r, manual=True, zone="UTC", at="2025-01-01T00:00")
        self.op("revoke", id=r)
        from .delivery import tick

        self.assertFalse(tick())

    def test_expiry(self):
        from .commerce import expire_one
        from unittest.mock import patch
        from datetime import datetime, UTC

        p = self.get("state")["projects"][0]["id"]
        with patch("studio.commerce.datetime") as clock:
            clock.now.return_value = datetime(2020, 1, 1, tzinfo=UTC)
            self.op("reserve", job=uid(), project=p, model="studio", maximum=25)
        self.assertTrue(expire_one())
        self.assertFalse(expire_one())
        self.assertEqual(self.get("operations")["balance"]["available"], 100)

    def test_shared_export(self):
        from .exports import take_export
        import base64

        d = self.post(
            "formats",
            dict(
                op="save",
                source=dict(
                    title="Design", width=480, height=320, kind="art", share=True
                ),
            ),
        )
        j = self.post("formats", dict(op="queue", id=d["id"], base=1, fmt="jpeg"))
        take_export()
        actor = one("SELECT id FROM auth_user WHERE username='reviewer'")["id"]
        r = self.op(
            "review",
            job=j["id"],
            channel="Instagram",
            account="@demo",
            caption="Proof",
            steps=[dict(reviewers=[actor])],
            due="2099-01-01T00:00:00Z",
        )
        self.login("reviewer")
        data = self.get("operations?bundle=" + r["id"])
        self.assertTrue(base64.b64decode(data["preview"]).startswith(b"\xff\xd8"))
        self.op("decide", id=r["id"], decision="approve")
        self.login("owner")
        self.op("connect", channel="Instagram", account="@demo")
        self.op("schedule", id=r["id"], zone="UTC", at="2025-01-01T00:00")
        from .delivery import tick

        self.assertEqual(tick()["state"], "confirmed")

    def test_interrupted_checkout(self):
        from unittest.mock import patch

        project = self.get("state")["projects"][0]["id"]
        ref = uid()
        self.op("reserve", project=project, job=ref, model="fixture", maximum=10)
        self.op("capture", job=ref, cost=5, price=9)
        id = self.op("invoice")["id"]
        with patch("studio.payments.call") as call:
            call.return_value = dict(
                reference=id, authorization_url="https://checkout.paystack.com/test"
            )
            self.op("checkout", id=id, email="demo@example.invalid")
            self.op("checkout", 400, id=id, email="demo@example.invalid")
            for status, expected in [
                ("pending", "active"),
                ("failed", "grace"),
                ("success", "active"),
                ("disputed", "restricted"),
            ]:
                call.return_value = dict(
                    reference=id, domain="test", currency="NGN", amount=9, status=status
                )
                self.op("sync", id=id)
                self.assertEqual(self.get("operations")["state"], expected)

    def test_subscription_and_refund(self):
        import os
        from unittest.mock import patch

        self.op(
            "plan",
            name="Example",
            currency="NGN",
            credits=100,
            seats=8,
            prepaid=False,
            enterprise=True,
            subscription=20,
            capabilities=["render"],
            **{"from": "2020-01-01T00:00Z", "to": "2099-01-01T00:00Z"},
        )
        ref = self.op("invoice")["id"]
        plan = dict(amount=20, currency="NGN", plan_code="PLN_fixture")
        customer = dict(customer_code="CUS_fixture")
        tx = dict(
            domain="test",
            reference=ref,
            status="success",
            amount=20,
            currency="NGN",
            customer=customer,
        )
        sub = dict(
            subscription_code="SUB_fixture",
            status="active",
            customer=customer,
            plan=plan,
            email_token="fixture",
        )
        with (
            patch.dict(os.environ, PAYSTACK_TEST_PLAN="PLN_fixture"),
            patch("studio.payments.call") as call,
        ):
            call.side_effect = [
                plan,
                dict(
                    authorization_url="https://checkout.paystack.com/test",
                    reference=ref,
                ),
                tx,
                tx,
                sub,
                {},
                {},
                tx,
                tx | dict(status="reversed"),
            ]
            self.op("checkout", id=ref, email="demo@example.invalid", recurring=True)
            self.op("sync", id=ref)
            self.assertEqual(
                self.op("cancelSubscription", id=ref, code="SUB_fixture")["state"],
                "non-renewing",
            )
            self.op("refund", id=ref)
            self.assertEqual(self.op("sync", id=ref)["state"], "refund pending")
            self.assertEqual(self.op("sync", id=ref)["state"], "reversed")

    def test_parallel_and_delegation(self):
        from unittest.mock import patch
        from datetime import datetime, UTC

        actor = one("SELECT id FROM auth_user WHERE username='creator'")["id"]
        reviewer = one("SELECT id FROM auth_user WHERE username='reviewer'")["id"]
        self.post("members", dict(actor=actor, role="reviewer"))
        r = self.review()
        job = self.get("operations")["publications"][0]["data"]["job"]
        flow = self.op("reviewFlow", name="Parallel", steps=[dict(reviewers=[actor])])
        flow = self.op(
            "reviewFlow",
            name="Parallel",
            id=flow["id"],
            base=1,
            steps=[
                dict(reviewers=[actor, reviewer]),
                dict(reviewers=[actor], channel="YouTube"),
            ],
        )
        self.assertEqual(flow["version"], 2)
        parallel = self.op(
            "review",
            job=job,
            channel="X",
            account="@demo",
            caption="Two votes",
            flow=flow["id"],
            flowVersion=flow["version"],
            due="2099-01-01T00:00Z",
        )
        self.login("reviewer")
        self.op("delegate", id=r, actor=actor, until="2098-01-01T00:00Z")
        self.assertEqual(
            self.op("decide", id=parallel["id"], decision="approve")["state"],
            "in review",
        )
        self.login("creator")
        with patch("studio.delivery.datetime", wraps=datetime) as now:
            now.now.return_value = datetime(2098, 2, 1, tzinfo=UTC)
            self.op("decide", 400, id=r, decision="approve", **{"for": reviewer})
        self.assertEqual(
            self.op("decide", id=parallel["id"], decision="changes")["state"],
            "changes requested",
        )

    def test_sequence_and_rights(self):
        from .core import db
        from .delivery import tick

        a = self.review()
        x = self.get("operations")["publications"][0]["data"]
        second = self.op(
            "review",
            after=a,
            channel=x["channel"],
            account=x["account"],
            caption="Next",
            job=x["job"],
            steps=[dict(reviewers=x["steps"][0])],
            due=x["due"],
        )["id"]
        self.login("reviewer")
        for id in (a, second):
            self.op("decide", id=id, decision="approve")
        self.login("owner")
        self.op("connect", channel="X", account=x["account"])
        opts = dict(zone="UTC", at="2025-01-01T00:00")
        self.op("schedule", id=second, **opts)
        self.assertFalse(tick())
        self.op("schedule", id=a, timeout=True, **opts)
        self.assertEqual(tick()["state"], "unknown")
        self.assertFalse(tick())
        self.op("reconcile", id=a)
        db(
            """UPDATE asset SET rights=jsonb_set(rights,'{expiry}','"2020-01-01"') WHERE b=%s""",
            self.choice["b"],
        )
        self.assertEqual(tick()["state"], "failed")
        data = self.get("operations")
        self.assertEqual(len(data["posts"]), 1)
        self.assertEqual(len(data["receipts"]), 1)
        self.assertIn("expired", data["publications"][0]["data"]["error"])

    def test_cancel_race(self):
        from .delivery import tick

        a = self.review()
        self.login("reviewer")
        self.op("decide", id=a, decision="approve")
        self.login("owner")
        self.op("connect", channel="X", account="@fixture")
        self.op("schedule", id=a, zone="UTC", at="2025-01-01T00:00")

        def dispatch():
            try:
                return tick()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            future = pool.submit(dispatch)
            result = self.c.post(
                "/v1/operations",
                dict(op="cancel", id=a),
                content_type="application/json",
            )
            future.result()
        data = self.get("operations")
        state = data["publications"][0]["data"]["state"]
        self.assertIn(
            (result.status_code, state, len(data["posts"])),
            [(200, "canceled", 0), (400, "confirmed", 1)],
        )

    def test_vault(self):
        from .core import db

        target = dict(channel="LinkedIn", account="sample")
        self.op("connect", **target)
        row = one("SELECT * FROM channel_secret")
        self.assertNotIn(b"sample", row["secret"])
        self.assertNotIn("reference", self.get("operations")["accounts"][0]["data"])
        self.op("refresh", **target)
        self.assertNotEqual(one("SELECT id FROM channel_secret")["id"], row["id"])
        self.op("disconnect", **target)
        self.assertFalse(db("SELECT id FROM channel_secret"))

    def test_catalog_job_and_boundary(self):
        from unittest.mock import patch
        from datetime import datetime, UTC

        opts = dict(
            product="team",
            catalogVersion=1,
            **{"from": "2025-01-01T00:00Z", "to": "2090-01-01T00:00Z"},
        )
        preview = self.op("previewPlan", **opts)
        self.assertTrue(preview["illustrative"])
        self.op("plan", **opts)
        job = self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
        self.assertEqual(self.get("operations")["balance"]["held"], 1)
        self.op(
            "plan",
            **(
                opts
                | dict(
                    catalogVersion=2,
                    **{"from": "2090-01-01T00:00Z", "to": "2091-01-01T00:00Z"},
                )
            ),
        )
        self.assertEqual(self.get("operations")["plan"]["catalogVersion"], 1)
        with patch("studio.commerce.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2090, 1, 1, tzinfo=UTC)
            self.assertEqual(self.get("operations")["plan"]["catalogVersion"], 2)
            process(self.event(job))
            self.assertNotEqual(
                one("SELECT state FROM job WHERE id=%s", job["id"])["state"],
                "succeeded",
            )
            clock.now.return_value = datetime(2091, 1, 1, tzinfo=UTC)
            self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 403)

    def test_lifecycle_recovery(self):
        from .core import db
        from django.core import mail
        from unittest.mock import patch

        account = dict(
            email="retry@example.org",
            password="local test password",
            organization="Retry org",
            brand="Orbit",
        )
        self.post("signup", account)
        verification = dict(token=mail.outbox[-1].body)
        with patch("studio.commerce.one", side_effect=ValueError("retry")):
            self.post("verify", verification, 400)
        self.post("verify", verification)
        self.post(
            "login", dict(username=account["email"], password=account["password"])
        )
        selected = self.get("scopes")["choices"][0]
        self.post("scopes", selected)
        data = self.get("operations")
        for k in (
            "sources",
            "posts",
            "publications",
            "accounts",
            "experiments",
            "usage",
            "invoices",
            "guide",
        ):
            self.assertFalse(data[k])
        self.op("setupBrand", voice="Friendly", audience="SME", accent="#123456")
        self.assertEqual(len(self.get("operations")["guide"]), 1)
        self.op("lifecycle", state="suspended")
        self.op("lifecycle", state="export requested")
        self.op("lifecycle", state="active")
        self.assertEqual(self.get("operations")["state"], "active")
        db(
            "UPDATE journal SET data=jsonb_set(data,'{until}',to_jsonb(now()-interval '1 day')) WHERE t=%s",
            selected["t"],
        )
        self.assertEqual(self.get("operations")["state"], "restricted")
        self.op("lifecycle", state="export requested")
        self.op("lifecycle", state="active")
        self.assertEqual(self.get("operations")["state"], "restricted")

    def test_transfer(self):
        actor = one("SELECT id FROM auth_user WHERE username='creator'")["id"]
        self.op("transfer", actor=actor)
        self.op("brand", 403, name="Denied")
        self.login("creator")
        self.assertEqual(self.get("state")["role"], "owner")
        self.post("members", dict(actor=actor, role="creator"), 400)

    def test_sources_and_tombstone(self):
        base = dict(
            event="stable",
            source="site",
            measure="conversion",
            at="2026-01-02T08:00:00+01:00",
            outcome="lead-1",
            campaign="campaign",
            channel="X",
        )
        self.op("webConversion", 400, events=[base])
        self.op("webConversion", permitted=True, events=[base])
        self.op(
            "crmEvent",
            permitted=True,
            events=[base | dict(channel="Facebook", at="2026-01-02T08:30:00Z")],
        )
        self.assertEqual(
            self.get("operations?channel=Facebook")["metrics"]["current"]["conversion"],
            1,
        )
        self.op(
            "platformMetrics",
            permitted=True,
            events=[
                base | dict(measure="engagement", count=4),
                base | dict(event="2", measure="exposures", count=10),
            ],
        )
        data = self.get("operations")
        self.assertEqual(data["metrics"]["current"]["engagementRate"], 0.4)
        self.assertNotIn("lead-1", data["csv"])
        id = next(r["id"] for r in data["sources"] if r["source"] == "web/site")
        self.op("forget", id=id)
        self.assertEqual(
            self.op("webConversion", permitted=True, events=[base])["added"], 0
        )

    def test_sdk_and_signed_fixture(self):
        import hmac
        import json
        import os
        import time
        import urllib3
        from unittest.mock import patch

        ref = self.op("invoice")["id"]
        body = json.dumps(
            dict(event="charge.success", data=dict(reference=ref))
        ).encode()
        secret = "whsec_fixture"

        def post(timestamp):
            sig = hmac.digest(
                secret.encode(), str(timestamp).encode() + b"." + body, "sha512"
            ).hex()
            return self.c.post(
                "/v1/paystack/callback",
                body,
                content_type="application/json",
                HTTP_PAYSTACK_SIGNATURE=f"t={timestamp},v1=whk_old:bad,v1=whk_fixture:{sig}",
            )

        fixture = dict(
            status=True,
            message="OK",
            data=dict(
                reference=ref, domain="test", amount=5, status="success", currency="NGN"
            ),
        )
        with (
            patch.dict(
                os.environ,
                PAYSTACK_TEST_SECRET="sk_test_fixture",
                PAYSTACK_TEST_NETWORK="enabled",
                PAYSTACK_TEST_WEBHOOK_SECRET=secret,
            ),
            patch("urllib3.request") as transport,
        ):
            transport.return_value = urllib3.HTTPResponse(
                body=json.dumps(fixture).encode(),
                status=200,
                headers={"content-type": "application/json"},
            )
            now = int(time.time())
            self.assertEqual(post(now - 400).status_code, 401)
            self.assertEqual(post(now).status_code, 200)
            self.assertEqual(post(now).status_code, 200)
            self.assertEqual(transport.call_count, 1)
            self.assertEqual(
                transport.call_args.kwargs["headers"]["Authorization"],
                "Bearer sk_test_fixture",
            )
        data = self.get("operations")
        self.assertEqual(data["finance"]["NGN"]["difference"], 5)
        self.op(
            "resolveException",
            seq=data["exceptions"][0]["seq"],
            reason="Reconciled in test ledger",
        )
        self.assertFalse(self.get("operations")["exceptions"])

    def test_private_rehearsal(self):
        from .core import db, pack
        from unittest.mock import patch
        from pathlib import Path
        from tempfile import TemporaryDirectory

        t, b = self.choice["t"], self.choice["b"]
        stages = [f"Stage {i}" for i in range(8)]
        hashes = {"fixture": "v1"}
        db("UPDATE tenant SET private=true WHERE id=%s", t)
        db(
            "INSERT INTO policy(t,b,data,digest) VALUES(%s,%s,%s,%s)",
            t,
            b,
            pack(dict(hashes=hashes, streams=stages)),
            uid(),
        )
        run = uid()
        manifest = dict(
            private=True,
            inputHashes=hashes,
            workstreams=dict.fromkeys(stages, "pending"),
            distribution="blocked",
            files=["fixture"],
            contacts="test@example.invalid",
        )
        with (
            TemporaryDirectory() as folder,
            patch("pilot.inspect_run", return_value=(Path(folder), manifest)),
        ):
            path = Path(folder) / "review.json"
            path.write_text("synthetic")
            self.op("openPilot", run=run)

            def step(op, status=200, **params):
                p = self.get("operations")["pilots"][0]
                self.op(
                    op,
                    status,
                    run=run,
                    base=p["version"],
                    digest=p["data"]["digest"],
                    **params,
                )

            step("signPilot", 400)
            step("simulatePilot", 400)
            step(
                "reviewStage", 400, stage=stages[1], notes="fixture", decision="accept"
            )
            path.write_text("changed")
            self.op("openPilot", 400, run=run)
            path.write_text("synthetic")
            for stage in stages:
                step("reviewStage", stage=stage, notes="fixture", decision="accept")
            step("signPilot", 400, inspected=True, confirmedContacts="wrong")
            step("signPilot", inspected=True, confirmedContacts=manifest["contacts"])
            step("simulatePilot")
            step("simulatePilot", 400)
            self.assertEqual(
                len(self.get("operations")["pilots"][0]["data"]["receipts"]), 5
            )
            self.login("reviewer")
            self.op("openPilot", 403, run=run)

    def test_renewal_order_and_draft(self):
        import os
        import json
        import hmac
        from datetime import datetime, UTC, timedelta
        from unittest.mock import patch

        self.op(
            "plan",
            name="Example",
            currency="NGN",
            credits=100,
            seats=8,
            prepaid=False,
            enterprise=True,
            subscription=20,
            capabilities=["render"],
            **{"from": "2020-01-01T00:00Z", "to": "2099-01-01T00:00Z"},
        )
        ref = self.op("invoice")["id"]
        self.op("enterpriseInvoice", 400, id=ref, customer="CUS_fixture")
        plan = dict(amount=20, currency="NGN", plan_code="PLN_fixture")
        customer = dict(customer_code="CUS_fixture")
        tx = dict(
            domain="test",
            reference=ref,
            status="success",
            amount=20,
            currency="NGN",
            customer=customer,
            plan="PLN_fixture",
        )
        sub = dict(
            subscription_code="SUB_fixture",
            status="active",
            customer=customer,
            plan=plan,
        )
        secret = "sk_test_fixture"
        with (
            patch.dict(
                os.environ,
                PAYSTACK_TEST_SECRET=secret,
                PAYSTACK_TEST_WEBHOOK_SECRET="",
                PAYSTACK_TEST_PLAN="PLN_fixture",
                PAYSTACK_TEST_CUSTOMER="CUS_fixture",
            ),
            patch("studio.payments.call") as call,
        ):
            call.side_effect = [
                plan,
                dict(
                    authorization_url="https://checkout.paystack.com/test",
                    reference=ref,
                ),
                tx,
                tx,
                sub,
            ]
            self.op("checkout", id=ref, email="fixture@example.invalid", recurring=True)
            self.op("sync", id=ref)
            self.op("subscription", id=ref, code="SUB_fixture")
            now = datetime.now(UTC)
            for offset, status in [(30, "failed"), (10, "success"), (50, "success")]:
                renewal = uid()
                call.side_effect = [
                    sub,
                    tx
                    | dict(
                        reference=renewal,
                        status=status,
                        created_at=(now + timedelta(seconds=offset)).isoformat(),
                    ),
                ]
                body = json.dumps(
                    dict(
                        event="invoice.update",
                        data=dict(
                            subscription=sub, transaction=dict(reference=renewal)
                        ),
                    )
                ).encode()
                for _ in range(2):
                    res = self.c.post(
                        "/v1/paystack/callback",
                        body,
                        content_type="application/json",
                        HTTP_X_PAYSTACK_SIGNATURE=hmac.digest(
                            secret.encode(), body, "sha512"
                        ).hex(),
                    )
                    self.assertEqual(res.status_code, 200)
                self.assertEqual(
                    self.get("operations")["state"],
                    "active" if offset == 50 else "grace",
                )
            self.op(
                "plan",
                name="Example 2",
                currency="NGN",
                credits=100,
                seats=8,
                prepaid=False,
                enterprise=True,
                subscription=25,
                capabilities=["render"],
                **{"from": "2020-01-01T00:00Z", "to": "2099-01-01T00:00Z"},
            )
            draft = self.op("invoice")["id"]
            call.side_effect = [dict(request_code="PRQ_fixture")]
            self.op("enterpriseInvoice", id=draft, customer="CUS_fixture")
            self.assertFalse(call.call_args.args[1]["send_notification"])
            self.assertTrue(call.call_args.args[1]["draft"])

    def test_exhausted_replay(self):
        self.op(
            "plan",
            name="One credit",
            currency="NGN",
            credits=1,
            seats=8,
            prepaid=True,
            enterprise=False,
            subscription=0,
            capabilities=["render"],
            **{"from": "2020-01-01T00:00Z", "to": "2099-01-01T00:00Z"},
        )
        request = dict(kind="thumbnail", idempotencyKey=uid())
        first = self.post("jobs", request, 202)
        self.assertEqual(self.post("jobs", request, 202)["id"], first["id"])
        self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 403)
        self.assertEqual(self.get("operations")["balance"]["held"], 1)
