import base64
import io
from django.test import TransactionTestCase, override_settings
from . import tests
from .exports import take_export
from .core import sha
from PIL import Image
from .preflight import report


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Exports(TransactionTestCase):
    post, get, login, setUp = (
        tests.Flow.post,
        tests.Flow.get,
        tests.Flow.login,
        tests.Flow.setUp,
    )
    _fixture_teardown = tests.Flow._fixture_teardown

    def draft(self, **kw):
        return self.post(
            "formats",
            dict(
                op="save",
                source=dict(
                    title="Design", width=480, height=320, kind="art", share=True
                )
                | kw,
            ),
        )

    def file(self, row, fmt):
        job = self.post(
            "formats", dict(op="queue", id=row["id"], base=row["version"], fmt=fmt)
        )
        self.assertTrue(take_export())
        item = self.get("formats")["jobs"][0]
        self.assertEqual(item["state"], "succeeded", item)
        path = "/v1/formats/" + job["id"] + "?ticket="
        self.assertEqual(self.c.get(path + "bad").status_code, 403)
        res = self.c.get(path + item["ticket"])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(sha(res.content), item["checksum"])
        return res.content

    def test_render(self):
        r = self.draft()
        for fmt in ("png", "jpeg", "webp"):
            data = self.file(r, fmt)
            self.assertEqual(Image.open(io.BytesIO(data)).size, (480, 320))
        job = self.post("formats", dict(op="queue", id=r["id"], base=1, fmt="png"))
        self.post("formats", dict(op="cancel", id=job["id"]))
        self.assertFalse(take_export())
        self.login("reviewer")
        self.post(
            "formats",
            dict(
                op="adjudicate",
                id=r["id"],
                base=1,
                decision="disputed",
                note="contrast",
            ),
        )
        self.assertFalse(self.get("formats")["jobs"])
        self.post("formats", dict(op="save"), 403)

    def test_campaign(self):
        art = self.draft()
        scene = self.post(
            "production",
            dict(op="migrate", scene=self.get("state")["projects"][0]["scene"]),
        )
        r = self.draft(
            kind="scene",
            scene=scene.get("scene", scene),
            include=[art],
            acceptLowDetail=True,
        )
        self.assertIn(b"<text", self.file(r, "svg"))
        data = self.file(r, "native")
        self.post(
            "scopes",
            next(x for x in self.get("scopes")["choices"] if x["name"] == "Blank"),
        )
        self.post(
            "formats",
            dict(op="import", archive=base64.b64encode(data[:500]).decode()),
            400,
        )
        result = self.post(
            "formats", dict(op="import", archive=base64.b64encode(data).decode())
        )
        self.assertEqual(len(result["imported"]), 2)
        self.assertIn(b"<text", self.file(result["imported"][0], "svg"))

    def test_quality(self):
        source = dict(title="wrong@example.org", kind="art", width=360, height=480)
        qa = report(source, dict(brand=dict(email="right@example.org")))
        self.assertEqual(qa["score"], 98)
        self.assertEqual(qa["deterministic"], "blocked")
        self.assertEqual(qa["model"], "unavailable")
        r = self.draft(**source)
        source["share"] = True
        for v in range(1, 5):
            source["title"] = str(v)
            self.post(
                "formats",
                dict(op="save", id=r["id"], base=v, target=["title"], source=source),
                400 if v == 4 else 200,
            )

    def test_parallel_queue_and_expiry(self):
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections
        from django.test import Client
        from unittest.mock import patch
        import time

        r = self.draft()

        def enqueue(_):
            client = Client()
            client.cookies = self.c.cookies.copy()
            try:
                response = client.post(
                    "/v1/formats",
                    dict(op="queue", id=r["id"], base=1, fmt="png"),
                    content_type="application/json",
                )
                return response.json()["id"]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            jobs = list(pool.map(enqueue, [1, 2]))
        self.assertEqual(jobs[0], jobs[1])
        take_export()
        self.assertFalse(take_export())
        j = self.get("formats")["jobs"][0]
        path = "/v1/formats/" + j["id"] + "?ticket=" + j["ticket"]
        with patch("django.core.signing.time.time", return_value=time.time() + 301):
            self.assertEqual(self.c.get(path).status_code, 403)
        self.post(
            "scopes",
            next(x for x in self.get("scopes")["choices"] if x["name"] == "Blank"),
        )
        self.assertEqual(self.c.get(path).status_code, 404)

    def test_transfer_omissions(self):
        from zipfile import ZipFile
        import json
        from .formats import archive
        from .test_media import movie

        a = self.get("state")["assets"][0]
        self.post(
            "assets/" + a["id"] + "/rights",
            dict(
                rights=a["rights"] | dict(portable=False),
                version=a["version"],
                reason="No transfer",
            ),
        )
        x = movie()
        x.update(reveal=False, logo="", tracks=dict(narration=True, captions=True))
        x["shots"][-1].pop("asset")
        video = self.draft(kind="video", **x)
        art = self.draft(
            reference=a["id"],
            permission=True,
            include=[video],
            customerContext="must not appear",
        )
        raw = self.file(art, "native")
        self.assertNotIn(b"must not appear", raw)
        with ZipFile(io.BytesIO(raw)) as z:
            files = {key: z.read(key) for key in z.namelist()}
        self.assertNotIn("assets/" + a["id"], files)
        self.assertIn(a["id"], json.loads(files["manifest.json"])["missing"])
        tampered = archive(files | {"source/001.json": b"{}"})
        self.post(
            "formats",
            dict(op="import", archive=base64.b64encode(tampered).decode()),
            400,
        )
        self.post(
            "scopes",
            next(x for x in self.get("scopes")["choices"] if x["name"] == "Blank"),
        )
        result = self.post(
            "formats", dict(op="import", archive=base64.b64encode(raw).decode())
        )
        self.assertEqual(len(result["imported"]), 1)
        draft = self.get("formats")["drafts"][0]["data"]
        self.assertEqual(draft["source"]["tracks"], x["tracks"])
        self.assertEqual(draft["qa"]["human"], "required")
        self.assertEqual(
            [r["kind"] for r in draft["source"]["shots"]],
            ["presenter", "diagram", "b-roll"],
        )

    def test_cited_chart_and_reopen(self):
        from .test_media import example
        from . import test_production

        self.run_op = lambda op, **kw: self.post("production", dict(op=op, **kw))
        text = "2021: 1 hour. 2022: 2 hours. 2023: 3 hours."
        src = self.run_op(
            "source",
            title="Study",
            text=text,
            url="https://example.org/report",
            publisher="Lab",
            visibility="team",
        )
        claim = self.run_op(
            "claim",
            kind="fact",
            text=text,
            refs=[src],
            brief=test_production.Production.new_brief(self),
        )
        self.login("reviewer")
        self.run_op("verify", id=claim["id"], base=1)
        self.login("owner")
        d = example() | dict(
            kind="diagram",
            illustrative=False,
            claim=claim["id"],
            version=2,
            width=1080,
            height=720,
            title="Trend",
        )
        r = self.draft(**d)
        svg = self.file(r, "svg")
        for tag in (b"Source: Lab", b"Year", b"Hours", b"2023"):
            self.assertIn(tag, svg)
        d["nodes"][0]["value"] = 999
        self.post("formats", dict(op="save", id=r["id"], base=1, source=d), 400)
        d["nodes"][0]["value"] = 1
        d["legend"] = "Edited"
        rev = self.post("formats", dict(op="save", id=r["id"], base=1, source=d))
        self.assertIn(b"Edited", self.file(rev, "svg"))
        for kind, w, h, n, fmt in [
            ("deck", 1280, 720, 6, "pptx"),
            ("document", 816, 1056, 3, "docx"),
        ]:
            page = dict(
                heading="Quarterly activity across the company",
                items=["Highlights"],
                caption="Trend",
                diagram=d,
                table=[["1", "2", "3", "4", "5", "6"]],
            )
            draft = self.draft(
                kind=kind,
                width=w,
                height=h,
                theme="#123456",
                header="Header",
                footer="Footer",
                pages=[page] * n,
            )
            self.file(draft, fmt)
            self.file(draft, "pdf")
        self.run_op("delete", id=src["id"], base=1)
        self.post("formats", dict(op="queue", id=r["id"], base=2, fmt="svg"), 400)

    def test_scene_parity(self):
        from PIL import ImageChops

        scene = self.post(
            "production",
            dict(op="migrate", scene=self.get("state")["projects"][0]["scene"]),
        )["scene"]
        client = Image.open(
            io.BytesIO(
                base64.b64decode(
                    self.post("production", dict(op="proof", scene=scene, page=0))[
                        "png"
                    ]
                )
            )
        )
        r = self.draft(
            kind="scene", scene=scene, width=1080, height=1350, acceptLowDetail=True
        )
        rendered = Image.open(io.BytesIO(self.file(r, "png")))
        self.assertIsNone(ImageChops.difference(client, rendered).getbbox())
        scene["pages"][0]["layers"][0]["locked"] = True
        r = self.draft(
            kind="scene",
            scene=scene,
            width=540,
            height=675,
            alpha=True,
            acceptLowDetail=True,
        )
        scaled = Image.open(io.BytesIO(self.file(r, "png")))
        self.assertEqual(scaled.size, (540, 675))
        self.assertEqual(scaled.getpixel((0, 0))[3], 0)
        self.assertIsNotNone(scaled.crop((31, 25, 131, 83)).getbbox())
        scene["pages"][0]["layers"][0]["box"][0] += 10
        self.post(
            "formats",
            dict(
                op="save",
                id=r["id"],
                base=1,
                source=dict(
                    kind="scene", scene=scene, width=540, height=675, title="Move"
                ),
            ),
            400,
        )

    def test_consent_and_proof(self):
        from .test_media import movie

        a = self.get("state")["assets"][0]
        d = movie()
        d.update(
            logo="",
            reveal=False,
            presenter=dict(kind="real", asset=a["id"], name="Consented"),
        )
        d["shots"][-1]["asset"] = a["id"]
        self.post(
            "formats",
            dict(op="save", source=d | dict(kind="video", title="Consent")),
            403,
        )
        self.post(
            "assets/" + a["id"] + "/rights",
            dict(
                rights=a["rights"] | dict(presenter=True),
                version=a["version"],
                reason="Synthetic permission",
            ),
        )
        row = self.draft(kind="video", **d)
        self.file(row, "poster")
        report = self.get("formats")["reports"][0]
        self.login("reviewer")
        self.post(
            "formats",
            dict(
                op="adjudicate",
                id=row["id"],
                base=1,
                job=report["job"],
                decision="reviewed",
                note="Checked",
            ),
        )
        self.assertEqual(
            self.get("formats")["reviews"][0]["data"]["artifact"], report["checksum"]
        )
        self.login("owner")
        self.post("assets/" + a["id"] + "/revoke", {})
        self.post("formats", dict(op="queue", id=row["id"], base=1, fmt="poster"), 403)

    def test_native_mask_history(self):
        r = self.draft(subject="Before")
        src = dict(
            title="Changed",
            kind="art",
            width=480,
            height=320,
            subject="After",
            mask=[[20, 120, 240, 260]],
            share=True,
        )
        rev = self.post("formats", dict(op="save", source=src, id=r["id"], base=1))
        expected = self.file(rev, "png")
        data = self.file(rev, "native")
        self.post(
            "scopes",
            next(x for x in self.get("scopes")["choices"] if x["name"] == "Blank"),
        )
        imported = self.post(
            "formats", dict(op="import", archive=base64.b64encode(data).decode())
        )["imported"][0]
        self.assertEqual(self.file(imported, "png"), expected)

    def test_revoked_reference(self):
        asset = self.get("state")["projects"][0]["scene"]["image"]
        src = dict(
            width=1080, height=1350, kind="art", title="Portrait", reference=asset
        )
        self.post("formats", dict(op="save", source=src), 400)
        r = self.draft(**src, permission=True)
        args = dict(op="queue", id=r["id"], base=1, fmt="png")
        self.post("formats", args)
        take_export()
        self.assertIn("Low resolution", self.get("formats")["jobs"][0]["error"])
        r = self.draft(**src, permission=True, acceptLowDetail=True)
        self.file(r, "png")
        j = self.get("formats")["jobs"][0]
        self.post("assets/" + asset + "/revoke", {})
        self.assertIn(
            self.c.get("/v1/formats/" + j["id"] + "?ticket=" + j["ticket"]).status_code,
            [403, 404],
        )

    def test_worker_families(self):
        from .test_media import movie, example

        x = movie()
        x.update(logo="", reveal=False)
        x["shots"][-1].pop("asset")
        self.file(self.draft(kind="video", **x), "mp4")
        self.file(self.draft(kind="diagram", **example()), "svg")
        r = self.draft(kind="carousel", slides=[dict(text="A", footer="B")] * 3)
        self.file(r, "swipe")
        self.file(r, "zip")
        self.file(r, "pdf")
        self.file(
            self.draft(
                kind="landing",
                blocks=[
                    dict(
                        heading="Start",
                        body="Hello",
                        url="https://example.org",
                        cta="Open",
                    )
                ],
            ),
            "html",
        )
        self.file(
            self.draft(
                kind="deck",
                width=1280,
                height=720,
                header="Pitch",
                footer="Draft",
                theme="#123456",
                pages=[dict(heading="Plan", items=[])],
            ),
            "pptx",
        )
