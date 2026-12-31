"""Run with manage.py test operations_browser on a disposable test database."""

from django.test import LiveServerTestCase, override_settings
from django.conf import settings
from playwright.sync_api import sync_playwright, expect
from studio.setup import setup
from studio import tests
from studio.core import db
from django.db import transaction


@override_settings(
    STATIC_URL="/static/",
    MEDIA_URL="/media/",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class Browser(LiveServerTestCase):
    host = "127.0.0.1"
    _fixture_teardown = tests.Flow._fixture_teardown

    def test_console(self):
        setup()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(self.live_server_url + "/operations")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("Password", exact=True).fill(
                settings.ENV["DEMO_PASSWORD"]
            )
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_role("heading", name="Outcomes")).to_be_visible()
            page.get_by_label("Exact account").fill("@demo")
            page.get_by_role("button", name="Connect test account").click()
            expect(page.get_by_text("LinkedIn · @demo", exact=False)).to_be_visible()
            page.set_viewport_size({"width": 390, "height": 850})
            page.get_by_role("button", name="Compare periods").click()
            expect(page.get_by_text("Download metrics.csv")).to_be_visible()
            self.assertFalse(errors)
            browser.close()

    def test_gateway(self):
        setup()
        from studio.api import handle
        from django.test import RequestFactory
        from django.contrib.auth.models import User
        from studio.core import uid

        actor = User.objects.get(username="owner")
        choice = db(
            "SELECT t,id b FROM brand WHERE name='Main' AND t IN (SELECT id FROM tenant WHERE name='Orbit')"
        )[0]
        for payload in [dict(op="brand", name="Demo"), dict(op="invoice")]:
            with transaction.atomic():
                db("SET LOCAL ROLE studio_gateway")
                req = RequestFactory().post(
                    "/v1/operations", payload, content_type="application/json"
                )
                req.user = actor
                req.session = {"scope": [choice["t"], choice["b"]]}
                handle(req, "operations", uid())
