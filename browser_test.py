"""Run with system Python + Playwright and local Podman services."""

import os
import sys
import hashlib
import subprocess
import time
import urllib.request
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from PIL import Image
from uuid import uuid4

out = Path(".local")
out.mkdir(exist_ok=True)
python = (
    str(Path(".venv/Scripts/python.exe").resolve())
    if os.name == "nt"
    else sys.executable
)
base = "http://127.0.0.1:8039"
env = dict(line.split("=", 1) for line in Path(".env").read_text().splitlines())
processes = []


def start(name, args):
    log = (out / (name + ".log")).open("w")
    processes.append(subprocess.Popen(args, stdout=log, stderr=log))


def run():
    start("web", [python, "manage.py", "runserver", "127.0.0.1:8039", "--noreload"])
    start("worker", [python, "worker.py"])

    for _ in range(60):
        try:
            if json.load(urllib.request.urlopen(base + "/v1/health", timeout=4))[
                "worker"
            ]:
                break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("services unavailable")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        expect.set_options(timeout=30000)

        def login(name):
            p = browser.new_page(viewport={"width": 1360, "height": 920})
            p.on("pageerror", lambda e: print("browser", e))
            p.goto(base)
            p.locator("[name=username]").fill(name)
            p.locator("[name=password]").fill(env["DEMO_PASSWORD"])
            p.get_by_text("Sign in", exact=True).click()
            expect(p.locator("#search")).to_be_visible()
            return p

        p = login("creator")

        def click(label):
            p.get_by_text(label, exact=True).first.click()

        name = "Browser " + uuid4().hex[:8]
        p.keyboard.press("Control+k")
        expect(p.locator("#search")).to_be_focused()
        p.screenshot(path=str(out / "projects.png"))
        # Hold the dispatcher until a real queued thumbnail has been canceled.
        p.get_by_role("button", name="Jobs (").click()
        click("Test thumbnail")
        click("Cancel")
        expect(p.locator("dialog .panel").first).to_contain_text("canceled")
        click("Retry")
        start("dispatch", ["node", "--env-file=.env", "dispatcher.mjs"])
        expect(p.locator("dialog .panel").first).to_contain_text("succeeded")
        click("Close")
        p.get_by_text("New project").click()
        p.locator("[name=name]").fill(name)
        click("Create project")
        p.locator("[name=text]").fill("New dimensions")
        p.locator("[name=footer]").fill("Studio 01")
        assert (
            p.locator("[name=image]").input_value()
            != p.locator("[name=logo]").input_value()
        )
        click("Save revision")
        expect(p.get_by_text("Render saved PNG")).to_be_visible()
        url = p.url
        p.reload()
        expect(p.locator("[name=text]")).to_have_value("New dimensions")
        p.route("**/v1/jobs", lambda route: route.continue_())
        click("Render saved PNG")
        click("Close")
        expect(p.get_by_text("Request review")).to_be_visible()
        with p.expect_download() as download:
            click("Download draft PNG")
        download.value.save_as(out / "proof.png")
        im = Image.open(out / "proof.png")
        assert (
            im.size == (1080, 1350)
            and len(im.crop((0, 1230, 1080, 1350)).getcolors(99999)) > 1
        )
        proof = p.locator("#output img")
        expect(proof).to_be_visible()
        assert proof.get_attribute("src").endswith("/preview")
        assert p.request.get(base + proof.get_attribute("src")).status == 200
        state = p.request.get(base + "/v1/state?project=" + url.split("/")[-1]).json()
        head = state["projects"][0]
        assert head["scene"]["footer"] == "Studio 01"
        assert (
            head["proof_hash"]
            == hashlib.sha256((out / "proof.png").read_bytes()).hexdigest()
        )
        for layer in ("logo", "image"):
            item = next(a for a in state["assets"] if a["id"] == head["scene"][layer])
            assert item["hash"] == head[layer + "_hash"]
        click("Request review")
        expect(p.get_by_text("pending", exact=False).first).to_be_visible()
        p = login("reviewer")
        p.goto(url)
        click("Approve")
        expect(p.get_by_text("approved", exact=False).first).to_be_visible()
        p = login("creator")
        p.goto(url)
        p.locator("[name=text]").fill("Changed")
        click("Save revision")
        expect(p.get_by_text("1080 × 1350 · Draft", exact=False)).to_be_visible()
        p.set_viewport_size({"width": 390, "height": 844})
        p.screenshot(path=str(out / "mobile.png"), full_page=True)
        p = login("owner")
        # Hold a real response from the old workspace across the tenant switch.
        p.goto(base + "/settings")
        click("Invitations")
        click("Close")
        click("Members")
        click("Close")
        p.goto(base + "/brand")
        click("Set up a brand draft")
        click("Continue")
        p.locator('[data-stage="2"]').get_by_text("Continue", exact=True).click()
        click("Validate and save draft")
        expect(p.get_by_text("Validate policy").first).to_be_visible()
        p.goto(base + "/settings")
        p.evaluate("""() => {
          const realFetch=window.fetch.bind(window);
          let release;
          const hold=new Promise(resolve=>{release=resolve});
          window.fetch=async (url,options)=>{
            if(url==='/v1/audit'){
              const response=await realFetch(url,options);
              window.auditReady=true;
              await hold;
              return response;
            }
            if(url==='/v1/scopes'&&options.method==='POST'){
              release();
              await new Promise(resolve=>setTimeout(resolve,150));
              if(!document.body.innerText.includes('Switching workspace'))throw Error('Stale content');
            }
            return realFetch(url,options);
          }
        }""")
        click("Audit trail")
        p.wait_for_function("window.auditReady===true")
        p.locator("[name=workspace]").select_option(index=2)
        expect(p.get_by_text("No projects here yet.")).to_be_visible()
        p.screenshot(path=str(out / "blank.png"))
        for route in [
            "assets",
            "brand",
            "inbox",
            "settings",
            *(f"stream/{i}" for i in range(8)),
        ]:
            anchor = p.locator(f'a[href="/{route}"]').first
            anchor.focus()
            anchor.press("Enter")
            p.wait_for_url(base + "/" + route)
            expect(p.locator("main h1")).to_be_visible()
        p.route(
            "**/v1/state*",
            lambda route: route.fulfill(status=503, json={"error": "Unavailable"}),
        )
        p.reload()
        expect(p.get_by_text("Retry", exact=True)).to_be_visible()
        p.screenshot(path=str(out / "error.png"))
        p.unroute("**/v1/state*")
        click("Retry")
        expect(p.locator("main h1")).to_be_visible()
        p.goto(base + "/")
        p.locator("[name=workspace]").select_option(index=0)
        expect(p.get_by_text("Orbit collection", exact=True).first).to_be_visible()
        p.locator("#search").fill("Orbit collection")
        expect(p.locator("#results a").first).to_be_visible()
        p.locator("#search").press("Enter")
        expect(p.locator("#scene")).to_be_visible()
        browser.close()
        print("Browser flow passed")


if __name__ == "__main__":
    try:
        run()
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
