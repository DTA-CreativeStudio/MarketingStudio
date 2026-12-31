import os
import subprocess
import sys
from pathlib import Path
import json
import hashlib
from django.test import LiveServerTestCase, override_settings
from django.conf import settings
from studio import tests
from studio.core import db
from playwright.sync_api import sync_playwright, expect


@override_settings(
    STATIC_URL="/static/",
    MEDIA_URL="/media/",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class Browser(LiveServerTestCase):
    host = "127.0.0.1"
    setUp, post, get, login, _fixture_teardown = (
        tests.Flow.setUp,
        tests.Flow.post,
        tests.Flow.get,
        tests.Flow.login,
        tests.Flow._fixture_teardown,
    )

    def test_clients(self):
        paths = json.loads(Path("contracts/openapi.json").read_text())["paths"]
        for resource, method, field in (
            ("campaigns", "post", "name"),
            ("renders", "post", "revisionId"),
            ("renders", "get", None),
        ):
            operation = paths["/v1/developer/" + resource][method]
            self.assertEqual(operation["security"], [dict(credential=[])])
            if field:
                self.assertIn(
                    field,
                    operation["requestBody"]["content"]["application/json"]["schema"][
                        "required"
                    ],
                )
                self.assertTrue(
                    any(
                        p["name"] == "Idempotency-Key" and p["required"]
                        for p in operation["parameters"]
                    )
                )
        key = self.post("control", dict(op="issue", scopes=["campaigns", "renders"]))
        head = self.get("state")["projects"][0]["head"]
        for cmd in [
            [sys.executable, "examples/client.py"],
            ["node", "examples/client.ts"],
        ]:
            output = subprocess.check_output(
                [*cmd, head, "same-key"],
                env=dict(
                    os.environ,
                    STUDIO_PORT=str(self.server_thread.port),
                    STUDIO_TOKEN=key["token"],
                ),
                timeout=30,
            )
            self.assertIn(b"queued", output)
        self.assertEqual(len(db("SELECT id FROM job")), 1)
        self.assertEqual(
            len(db("SELECT id FROM campaign WHERE name='Sample draft'")), 1
        )

    def test_controls(self):
        folder = Path(".local")
        folder.mkdir(exist_ok=True)
        hashes = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(reduced_motion="reduce", forced_colors="active")
            page.goto(self.live_server_url + "/control")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("Password", exact=True).fill(
                settings.ENV["DEMO_PASSWORD"]
            )
            page.get_by_role("button", name="Sign in").press("Enter")
            expect(page.get_by_role("heading", name="Service health")).to_be_visible()
            for width in (1280, 390):
                page.set_viewport_size(dict(width=width, height=840))
                page.evaluate("document.body.style.zoom='125%'")
                self.assertTrue(
                    page.evaluate(
                        "matchMedia('(prefers-reduced-motion: reduce)').matches && matchMedia('(forced-colors: active)').matches"
                    )
                )
                self.assertEqual(
                    page.locator(
                        "main input:not([type=hidden]), main select"
                    ).evaluate_all("nodes=>nodes.filter(n=>!n.labels?.length).length"),
                    0,
                )
                page.keyboard.press("Tab")
                self.assertTrue(
                    page.evaluate("document.activeElement !== document.body")
                )
                page.get_by_role("button", name="Export audit").press("Enter")
                expect(page.get_by_role("link", name="Download report")).to_be_visible()
                # Mask the report contents, whose event timestamps change per run.
                raw = page.screenshot(
                    path=f".local/control-{width}.png",
                    full_page=True,
                    animations="disabled",
                    mask=[page.locator("#answer")],
                )
                hashes[str(width)] = hashlib.sha256(raw).hexdigest()
            browser.close()
        (folder / "visual-candidate.json").write_text(json.dumps(hashes, indent=2))
        baseline = folder / "visual-approved.json"
        if baseline.exists():
            self.assertEqual(
                json.loads(baseline.read_text()),
                hashes,
                "Visual change requires human review",
            )
