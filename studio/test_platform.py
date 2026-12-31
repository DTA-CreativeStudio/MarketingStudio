from django.test import TransactionTestCase, Client, override_settings
from django.contrib.auth.models import User
from .tests import Flow as _Flow
from .core import db, one, uid


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Platform(TransactionTestCase):
    setUp, login, get, post, _fixture_teardown, event = (
        _Flow.setUp,
        _Flow.login,
        _Flow.get,
        _Flow.post,
        _Flow._fixture_teardown,
        _Flow.event,
    )

    def control(self, op, status=200, **args):
        return self.post("control", dict(op=op, **args), status)

    def test_support(self):
        job = self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 202)
        db("UPDATE job SET state='dead' WHERE id=%s", job["id"])
        staff = User.objects.create_user("operator", is_staff=True)
        c = Client()
        c.force_login(staff)
        self.assertTrue(c.get("/v1/platform").json()["tenants"])
        self.assertEqual(
            c.post(
                "/v1/platform",
                dict(
                    op="incident",
                    brand=self.choice["b"],
                    component="worker",
                    status="investigating",
                ),
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.get("control")["health"]["incidents"][0]["data"]["component"], "worker"
        )
        grant = self.control("case", job=job["id"], purpose="failure", staff=staff.pk)

        def inspect():
            return c.post(
                "/v1/platform",
                dict(op="diagnose", id=grant["id"]),
                content_type="application/json",
            )

        self.assertEqual(inspect().status_code, 403)
        self.control("approve", id=grant["id"])
        self.assertEqual(
            set(inspect().json()), {"kind", "state", "attempt", "trace", "created"}
        )
        self.assertTrue(self.get("control")["history"])
        db("UPDATE capability SET expires=now()")
        self.assertEqual(inspect().status_code, 403)
        self.assertFalse(db("SELECT 1 FROM membership WHERE actor=%s", staff.pk))
        self.assertEqual(self.c.get("/v1/platform").status_code, 403)

    def test_rollback(self):
        self.control("flag", enabled=False)
        self.control("issue", 403, scopes=["assets"])
        self.control("rollback")
        self.assertIn("token", self.control("issue", scopes=["assets"]))

    def test_one_time_key(self):
        def issue():
            return self.c.post(
                "/v1/control",
                dict(op="issue", scopes=["assets"]),
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="issue-key",
            ).json()

        first = issue()
        replay = issue()
        self.assertEqual(first["id"], replay["id"])
        self.assertNotIn("token", replay)
        self.assertNotIn(first["token"], str(db("SELECT response FROM receipt")))

    def test_gateway(self):
        from django.db import transaction
        from django.test import RequestFactory
        from .api import handle

        key = self.control("issue", scopes=["assets"])
        request = RequestFactory().get(
            "/v1/developer/assets", HTTP_AUTHORIZATION="Bearer " + key["token"]
        )
        with transaction.atomic():
            db("SET LOCAL ROLE studio_gateway")
            self.assertFalse(db("SELECT id FROM capability"))
            self.assertEqual(
                handle(request, "developer/assets", uid()).status_code, 200
            )

    def bearer(self, key, path, body=None, ref="first"):
        c = Client(
            enforce_csrf_checks=True,
            HTTP_AUTHORIZATION="Bearer " + key,
            HTTP_IDEMPOTENCY_KEY=ref,
            HTTP_STUDIO_VERSION="preview",
        )
        url = "/v1/developer/" + path
        return (
            c.post(url, body, content_type="application/json") if body else c.get(url)
        )

    def test_service(self):
        key = self.control(
            "issue", scopes=["campaigns", "renders", "approvals", "assets", "metrics"]
        )

        def call(*args):
            return self.bearer(key["token"], *args)

        first = call("campaigns", dict(name="Example"))
        self.assertIn("deprecated", first["Warning"])
        self.assertEqual(first.json(), call("campaigns", dict(name="Example")).json())
        self.assertEqual(call("campaigns", dict(name="Changed")).status_code, 409)
        self.assertEqual(call("approvals", dict(state="approved")).status_code, 403)
        head = self.get("state")["projects"][0]["head"]
        job = call("renders", dict(revisionId=head)).json()
        self.assertEqual(
            call("renders?id=" + job["id"]).json()["items"][0]["id"], job["id"]
        )
        for path in ("metrics", "assets", "campaigns"):
            self.assertEqual(call(path).status_code, 200)
        with override_settings(API_PER_MINUTE=1):
            self.assertEqual(call("assets").status_code, 429)
        self.control("revoke", id=key["id"])
        self.assertEqual(call("assets").status_code, 403)

    def test_worker(self):
        key = self.control("enroll")
        args = dict(worker=key["id"], ref="media", restricted=True, base="0" * 64)
        self.control("sync", 403, location="cloud", **args)
        job = self.control("sync", location="local", **args)

        def run(op, status=200, region="local", **args):
            res = self.bearer(
                key["token"], "worker", dict(op=op, version=1, region=region, **args)
            )
            self.assertEqual(res.status_code, status, res.content)
            return res.json()

        run("pull", 403, region="us")
        self.assertEqual(run("pull"), run("pull"))
        run("fetch", 403, **job)
        for _ in range(2):
            self.assertEqual(
                run("report", local="1" * 64, result="2" * 64, **job)["state"], "done"
            )
        self.assertIsNone(run("pull")["job"])
        self.control("revoke", id=key["id"])
        run("pull", 403)

    def test_retention(self):
        asset = self.get("state")["assets"][0]["id"]
        self.control("retain", asset=asset, days=1)
        self.control("hold", asset=asset, active=True)
        self.control("delete", 403, asset=asset)
        self.control("hold", asset=asset, active=False)
        self.control("delete", 404, asset=asset)
        self.assertTrue(self.control("audit")["events"])

    def test_identity(self):
        import os
        from unittest.mock import patch

        with patch.dict(
            os.environ,
            OIDC_ISSUER="https://id.invalid",
            VERIFIED_DOMAIN="example.invalid",
        ):
            self.post(
                "operations",
                dict(
                    op="plan",
                    product="enterprise",
                    catalogVersion=1,
                    **{"from": "2025-01-01T00:00Z", "to": "2090-01-01T00:00Z"},
                ),
            )
            actor = User.objects.get(username="creator")
            actor.email = "creator@example.invalid"
            actor.save()
            self.control("identity", actor=actor.pk, subject="staff")
            self.control("identity", 409, actor=actor.pk, subject="staff")
            owner = self.c
            self.login("creator")
            employee = self.c
            self.c = owner
            with patch.dict(os.environ, STUDIO_SCIM="1"):
                directory = self.control("directoryKey")
                result = Client(enforce_csrf_checks=True).patch(
                    "/v1/developer/scim/v2/Users/" + str(actor.pk),
                    __import__("json").dumps(
                        dict(
                            Operations=[dict(op="replace", path="active", value=False)]
                        )
                    ),
                    content_type="application/scim+json",
                    HTTP_AUTHORIZATION="Bearer " + directory["token"],
                )
                self.assertEqual(result.status_code, 200, result.content)
            self.assertIn(employee.get("/v1/state").status_code, (403, 404))
            self.control("policy", region="eu", mfa=False, seconds=300)
            self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 403)
            self.post("oidc", {})
            self.post("oidc", dict(id_token="offline"), 403)

    def test_mfa(self):
        import os
        import time
        import jwt
        from unittest.mock import patch
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives import serialization

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = (
            key.public_key()
            .public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode()
        )
        with patch.dict(
            os.environ,
            OIDC_ISSUER="https://id.invalid",
            OIDC_AUDIENCE="local",
            VERIFIED_DOMAIN="example.invalid",
            OIDC_PUBLIC_KEY=public,
        ):
            self.post(
                "operations",
                dict(
                    op="plan",
                    product="enterprise",
                    catalogVersion=1,
                    **{"from": "2025-01-01T00:00Z", "to": "2090-01-01T00:00Z"},
                ),
            )
            actor = User.objects.get(username="owner")
            actor.email = "owner@example.invalid"
            actor.save()
            self.control("identity", actor=actor.pk, subject="owner")
            self.control("policy", mfa=True, region="local", seconds=300)
            self.assertEqual(self.c.get("/v1/state").status_code, 403)
            for amr in (["pwd"], ["mfa"]):
                claims = dict(
                    amr=amr,
                    email=actor.email,
                    email_verified=True,
                    iat=int(time.time()),
                    exp=int(time.time()) + 300,
                    nonce=self.post("oidc", {})["nonce"],
                    iss=os.environ["OIDC_ISSUER"],
                    aud="local",
                    sub="owner",
                )
                token = jwt.encode(claims, key, algorithm="RS256")
                self.post("oidc", dict(id_token=token), 200 if "mfa" in amr else 403)
            self.post("scopes", self.choice)
            self.get("state")
            self.post("oidc", dict(id_token=token), 403)

    def test_callback(self):
        from .developer import deliver
        from .records import Records
        from .core import access
        from .platform import alerts
        from django.db import transaction

        key = self.control("issue", scopes=["campaigns"])
        self.bearer(key["token"], "campaigns", dict(name="Test"))
        event = self.get("control")["transfers"][0]["id"]

        def outage(message):
            raise TimeoutError()

        with transaction.atomic():
            t, b = self.choice["t"], self.choice["b"]
            actor = User.objects.get(username="owner").pk
            self.assertEqual(
                deliver(Records(t, b, actor, *access(t, b, actor)), event, outage)[
                    "state"
                ],
                "retry",
            )
        self.assertEqual(self.control("replay", id=event)["state"], "sent")
        self.assertEqual(len(alerts(dict(lag=80, billing=1, providerUnavailable=1))), 3)
        self.assertFalse(alerts(dict(lag=2)))

    def test_conflict(self):
        from private_worker import run
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from PIL import Image

        key = self.control("enroll")
        asset = self.get("state")["assets"][0]["id"]
        self.control(
            "sync",
            worker=key["id"],
            location="hybrid",
            asset=asset,
            ref="local",
            base="0" * 64,
            restricted=False,
        )
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new("RGB", (10, 10)).save(root / "local", "PNG")
            before = (root / "local").read_bytes()
            result = run(
                root, lambda path, d: self.bearer(key["token"], path, d).json()
            )
            self.assertEqual(result["state"], "conflict")
            self.assertEqual((root / "local").read_bytes(), before)
            self.assertEqual(len(list(root.glob("local.server.*"))), 1)
            conflict = self.get("control")["transfers"][0]
            self.control("resolve", id=conflict["id"], choice="server")
            self.assertEqual(
                run(root, lambda path, d: self.bearer(key["token"], path, d).json())[
                    "state"
                ],
                "resolved",
            )
            self.assertEqual((root / "local").read_bytes(), before)
            self.assertEqual(len(list(root.glob("local.*.png"))), 2)

    def test_expiry_and_delete(self):
        key = self.control("issue", scopes=["assets"])
        db("UPDATE capability SET expires=now()")
        self.assertEqual(self.bearer(key["token"], "assets").status_code, 403)
        asset = one(
            """INSERT INTO asset(t,b,name,rights,created) VALUES(%s,%s,'fixture','{"consent":false}',now()-interval '3 days') RETURNING id""",
            self.choice["t"],
            self.choice["b"],
        )["id"]
        self.control("retain", asset=asset, days=1)
        self.control("hold", asset=asset, active=True)
        self.control("delete", 403, asset=asset)
        self.control("hold", asset=asset, active=False)
        self.control("delete", asset=asset)
        self.assertFalse(db("SELECT 1 FROM asset WHERE id=%s", asset))

    def test_two_plans(self):
        from django.core import mail
        from worker import process
        from django.conf import settings
        from .delivery import tick
        from unittest.mock import patch
        import os
        from .entitlements import CATALOG

        # Illustrative enterprise normally has a zero base. Exercise the paid
        # checkout branch with a disposable price, without editing the catalog.
        pricing = patch.dict(CATALOG[("enterprise", 1)], subscription=250)
        pricing.start()
        self.addCleanup(pricing.stop)
        package = self.post(
            "production",
            dict(
                op="export",
                permission=True,
                assets=[r["id"] for r in self.get("state")["assets"]],
            ),
        )
        staff = User.objects.create_user("commercial-support", is_staff=True)
        support = Client()
        support.force_login(staff)

        previous = None
        for product in ("team", "enterprise"):
            email = product + "@example.invalid"
            password = settings.ENV["DEMO_PASSWORD"] + "123456789012"
            self.post(
                "signup",
                dict(
                    email=email, password=password, brand="First", organization=product
                ),
            )
            self.post("verify", dict(token=mail.outbox[-1].body))
            self.post("login", dict(username=email, password=password))
            self.post("scopes", self.get("scopes")["choices"][0])

            def op(action, **args):
                return self.post("operations", dict(op=action, **args))

            op(
                "plan",
                product=product,
                catalogVersion=1,
                **{"from": "2025-01-01T00:00Z", "to": "2090-01-01T00:00Z"},
            )
            brand = op("brand", name="Sample", sample=True)
            self.post(
                "scopes",
                next(c for c in self.get("scopes")["choices"] if c["b"] == brand["id"]),
            )
            preview = self.post("knowledge/imports", dict(bundle=package))
            self.post(
                "knowledge/imports",
                dict(bundle=package, confirm=preview["digest"], conflict="copy"),
            )
            self.assertTrue(
                all(r["rights"]["consent"] for r in self.get("state")["assets"])
            )
            token = self.post(
                "invite",
                dict(username="reviewer", role="reviewer", limited=brand["id"]),
            )["token"]
            reviewer = User.objects.get(username="reviewer")
            team = Client()
            team.force_login(reviewer)

            def collaborate(path, data):
                res = team.post("/v1/" + path, data, content_type="application/json")
                self.assertEqual(res.status_code, 200, res.content)

            collaborate("accept", dict(token=token))
            collaborate(
                "scopes",
                next(c for c in self.get("scopes")["choices"] if c["b"] == brand["id"]),
            )
            invoice = op("invoice")
            ref = invoice["id"]
            plan = dict(amount=invoice["amount"], currency="NGN", plan_code="PLN_local")
            customer = dict(customer_code="CUS_" + product)
            tx = dict(
                domain="test",
                reference=ref,
                status="success",
                amount=invoice["amount"],
                currency="NGN",
                customer=customer,
            )
            sub = dict(
                subscription_code="SUB_" + product,
                status="active",
                customer=customer,
                plan=plan,
                email_token="fixture",
            )
            with (
                patch.dict(os.environ, PAYSTACK_TEST_PLAN="PLN_local"),
                patch(
                    "studio.payments.call",
                    side_effect=[
                        plan,
                        dict(
                            authorization_url="https://checkout.paystack.com/test",
                            reference=ref,
                        ),
                        tx,
                    ],
                ),
            ):
                op("checkout", id=ref, email=email, recurring=True)
                self.assertEqual(self.get("control")["health"]["billing"], 1)
                self.assertEqual(op("sync", id=ref)["state"], "success")
                self.assertEqual(self.get("control")["health"]["billing"], 0)
            p = self.get("state")["projects"][0]
            if previous:
                self.post(
                    "jobs",
                    dict(kind="render", revisionId=previous, idempotencyKey=uid()),
                    404,
                )
            previous = p["head"]
            job = self.post(
                "jobs",
                dict(kind="render", revisionId=previous, idempotencyKey=uid()),
                202,
            )
            self.assertTrue(process(self.event(job)))
            self.assertEqual(
                self.control("diagnose", job=job["id"])["state"], "succeeded"
            )
            self.assertEqual(self.get("operations")["balance"]["held"], 0)
            self.assertEqual(
                self.c.get("/v1/jobs/" + job["id"] + "/download").status_code, 200
            )
            review = op(
                "review",
                job=job["id"],
                channel="X",
                account="@fixture",
                caption="Example",
                steps=[dict(reviewers=[reviewer.pk])],
                due="2099-01-01T00:00:00Z",
            )
            collaborate(
                "operations", dict(op="decide", id=review["id"], decision="approve")
            )
            op("connect", channel="X", account="@fixture")
            op("schedule", id=review["id"], zone="UTC", at="2025-01-01T00:00")
            tick()
            self.assertEqual(len(self.get("operations")["posts"]), 1)
            grant = self.control("case", job=job["id"], purpose="delay", staff=staff.pk)
            self.control("approve", id=grant["id"])
            self.assertEqual(
                support.post(
                    "/v1/platform",
                    dict(op="diagnose", id=grant["id"]),
                    content_type="application/json",
                ).json()["state"],
                "succeeded",
            )
            self.control("revoke", id=grant["id"])
            with patch("studio.payments.call", side_effect=[tx, sub, {}]):
                self.assertEqual(
                    op("cancelSubscription", id=ref, code=sub["subscription_code"])[
                        "state"
                    ],
                    "non-renewing",
                )
            totals = self.get("operations")["balance"]
            self.assertEqual(
                totals["available"] + totals["spent"] + totals["held"],
                totals["allowance"],
            )
            self.assertEqual(op("invoice")["usage"], totals["spent"])
            op("lifecycle", state="export requested")
            self.assertTrue(self.get("operations")["export"]["assets"])
            op("lifecycle", state="closed")
            self.post("jobs", dict(kind="thumbnail", idempotencyKey=uid()), 403)


del _Flow
