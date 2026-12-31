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
            # The collapsed signup form also contains a password field.
            form = p.locator("form#login")
            form.get_by_label("Username", exact=True).fill(name)
            form.get_by_label("Password", exact=True).fill(env["DEMO_PASSWORD"])
            form.get_by_role("button", name="Sign in", exact=True).click()
            expect(p.locator("#search")).to_be_visible()
            return p

        p = login("creator")

        def click(label):
            p.get_by_text(label, exact=True).first.click()

        name = "Browser " + uuid4().hex[:8]
        click("Formats")
        click("+ art")
        p.locator("#source input").first.fill(name + " art")
        click("Save draft")
        click("PNG")
        for _ in range(25):
            if p.locator("#proofs").get_by_text("Compare").count():
                break
            p.wait_for_timeout(1000)
            click("Refresh proofs")
        click("Compare")
        p.wait_for_function(
            "document.querySelector('#compare img')?.naturalWidth===1080"
        )
        click("+ diagram")
        click("architecture")
        expect(p.locator("#source")).to_contain_text("nodes")
        node = p.locator(".graphStage button").first
        node.focus()
        node.press("ArrowRight")
        assert json.loads(p.locator("#rawDraft").input_value())["nodes"][0]["x"] == 60
        click("+ video")
        click("Edit subtitle timings")
        assert len(json.loads(p.locator("#rawDraft").input_value())["subtitles"]) == 3
        click("+ carousel")
        click("Use individual background tiles")
        expect(p.locator("select[name^=tile]")).to_have_count(9)
        click("+ art")
        canvas = p.locator(".draftCanvas canvas")
        canvas.scroll_into_view_if_needed()
        box = canvas.bounding_box()
        p.mouse.move(box["x"] + 20, box["y"] + 20)
        p.mouse.down()
        p.mouse.move(box["x"] + 75, box["y"] + 85)
        p.mouse.up()
        assert len(json.loads(p.locator("#rawDraft").input_value())["protect"]) == 1
        p.goto(base)
        expect(p.locator("#search")).to_be_visible()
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
        p.goto(url + "?layers=1")
        board = p.locator("#board")
        expect(board).to_be_visible()

        # Repeat toolbar operations through native keyboard activation.
        def key_tool(tool):
            p.locator(f'[data-tool="{tool}"]').press("Enter")

        for tool in (
            "group",
            "undo",
            "redo",
            "ungroup",
            "duplicate",
            "down",
            "up",
            "lock",
            "lock",
            "align",
            "left",
            "right",
            "vertical",
            "guides",
            "guides",
            "minus",
            "plus",
            "remove",
            "path",
            "remove",
            "add",
            "remove",
            "page",
            "deletePage",
            "reset",
        ):
            key_tool(tool)
        p.locator("#properties [name=layer]").select_option("0")
        click("Group with next")
        click("Undo")
        assert not json.loads(p.locator("[name=json]").input_value())["group"]
        click("Redo")
        assert json.loads(p.locator("[name=json]").input_value())["group"]
        click("Ungroup")
        board.press("ArrowRight")
        board.press("Shift+ArrowRight")
        click("Duplicate")
        click("Lower")
        click("Raise")
        click("Lock / unlock")
        click("Lock / unlock")
        click("Center")
        click("Zoom +")
        p.locator("[data-tool=minus]").click()
        board.scroll_into_view_if_needed()
        bounds = board.bounding_box()
        x = bounds["x"] + bounds["width"] * 0.45
        y = bounds["y"] + bounds["height"] * 0.48
        p.mouse.move(x, y)
        p.mouse.down()
        p.mouse.move(x + 20, y + 8)
        p.mouse.up()
        click("Align left")
        click("Align right")
        click("Center vertically")
        click("Toggle guides")
        click("Toggle guides")
        click("Add shape")
        # Resize from the bottom-right handle using the actual viewport scale.
        board.scroll_into_view_if_needed()
        rect = board.bounding_box()
        start_x = rect["x"] + 480 * rect["width"] / 1080
        start_y = rect["y"] + 230 * rect["height"] / 1350
        p.mouse.move(start_x, start_y)
        p.mouse.down()
        p.mouse.move(start_x + 18, start_y + 14)
        p.mouse.up()
        assert int(p.locator("[name=Width]").input_value()) > 400
        click("Add text")
        field = p.locator("[name=content]")
        field.select_text()
        key_tool("highlight")
        assert json.loads(p.locator("[name=json]").input_value())["runs"]
        click("Remove")
        click("Duplicate page")
        click("Remove page")
        click("Duplicate page")
        click("Reflow")
        expect(p.locator("#warnings")).not_to_be_empty()
        expect(p.locator("#sync")).to_have_text("Saved")
        p.reload()
        expect(p.locator("#properties [name=page] option")).to_have_count(2)
        left = int(p.locator("#properties [name=X]").input_value())
        # Reload in the same browser task so a slow driver cannot let autosave finish.
        with p.expect_navigation():
            board.evaluate("""el=>{
              el.dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowLeft",bubbles:true}))
              location.reload()
            }""")
        expect(p.locator("#properties [name=X]")).to_have_value(str(left - 1))
        expect(p.locator("#sync")).to_have_text("Saved")
        key_tool("proof")
        expect(p.get_by_alt_text("Measured page proof")).to_be_visible()
        click("Close")
        # Another tab saves first. Keep the local edit as a separate revision.
        other = login("creator")
        other.goto(url)
        expect(other.locator("#board")).to_be_visible()
        other.locator("#board").press("ArrowRight")
        expect(other.locator("#sync")).to_have_text("Saved")
        board.press("ArrowDown")
        expect(p.locator("#conflict")).to_contain_text("Compare revisions")
        key_tool("compare")
        expect(p.locator("dialog")).to_contain_text("Saved and local")
        click("Close")
        click("Keep local as new revision")
        expect(p.locator("#sync")).to_have_text("Saved")
        other.close()
        click("Restore revision")
        click("Restore")
        expect(p.locator("#sync")).to_have_text("Saved")
        click("Production")
        click("Add source")
        p.locator("#work > div.panel:first-child [name=title]").fill(name)
        p.locator("#work > div.panel:first-child [name=text]").fill(
            "Illustrative handoff"
        )
        p.get_by_role("button", name="Add source").click()
        expect(p.locator("#work article").first).to_contain_text(name)
        for label in [
            "Calendar",
            "Briefs",
            "Research",
            "Prompts",
            "Providers",
            "Concepts",
            "Copy",
            "Templates",
        ]:
            p.locator(".tools").get_by_text(label, exact=True).click()
            expect(p.locator("#work .panel").first).to_be_visible()
        p.goto(base + "/production/brief")
        click("Preview CSV")
        p.locator("#work > div.panel:first-child [name=csv]").fill(
            f"objective,audience,channel\n{name},Operators,X\n,Broken,X\n"
        )
        p.get_by_role("button", name="Preview CSV").click()
        article = p.locator("#work article").filter(has_text=name)
        expect(article).to_contain_text("Invalid objective")
        article.get_by_text("Process valid rows", exact=True).first.click()
        article.get_by_role("button", name="Process valid rows").click()
        expect(article).to_contain_text("partial")
        p = login("owner")

        # Seed only synthetic inputs via the public CSRF-protected API. Drive
        # the real worker and human decision through the production controls.
        def production_post(page, op, **fields):
            token = next(
                c["value"] for c in page.context.cookies() if c["name"] == "csrftoken"
            )
            response = page.request.post(
                base + "/v1/production",
                data=dict(op=op, **fields),
                headers={"X-CSRFToken": token, "Idempotency-Key": uuid4().hex},
            )
            assert response.ok, (response.status, response.text()[:160])
            return response.json()

        prompt = production_post(
            p,
            "prompt",
            task="graphic",
            title=name,
            fragment="Explore {{audience}}",
            variables={},
            channels={},
            constraints=[],
            schema={},
            examples=[],
            negative=[],
            visibility="team",
        )
        reviewer = login("reviewer")
        production_post(reviewer, "approvePrompt", id=prompt["id"], base=1)
        reviewer.close()
        brief = production_post(
            p,
            "brief",
            scope="single",
            form="guided",
            mode="automated",
            risk="medium",
            limit=1,
            items=[
                dict(objective="Workflow bottleneck", channel="X", audience="Teams")
            ],
        )
        production_post(p, "process", id=brief["id"], base=1, rows=[1])
        graph = production_post(
            p,
            "workflow",
            brief=brief["id"],
            row=1,
            budget=6,
            prompt=dict(
                id=prompt["id"],
                base=2,
                inputs=dict(task="graphic", channel="X", audience="Teams", budget=6),
            ),
        )
        p.goto(base + "/production/workflow")
        graph_card = p.locator("#work article").filter(has_text=graph["id"])
        graph_card.get_by_text("Run to checkpoint", exact=True).click()
        graph_card.get_by_text("Lock metaphor", exact=True).first.click()
        graph_card.get_by_text("Run to checkpoint", exact=True).click()
        with p.expect_response(
            lambda r: r.url.endswith("/v1/production") and r.request.method == "POST"
        ) as created:
            graph_card.get_by_text("Create five drafts", exact=True).click()
        assert created.value.ok, created.value.text()[:100]
        p.goto(base + "/production/copy")
        expect(
            p.locator("#work article").first.locator(".compare section")
        ).to_have_count(5)
        p.goto(base + "/production/schedule")
        click("Plan four weeks")
        entry = p.locator("#work > div.panel:first-child")
        for field in (
            "objective",
            "persona",
            "industry",
            "offer",
            "service",
            "pain",
            "cta",
            "metric",
        ):
            entry.locator("[name=" + field + "]").fill(name)
        from datetime import datetime

        entry.locator("[name=start]").fill(datetime.now().isoformat())
        entry.get_by_role("button", name="Plan four weeks").click()
        expect(p.locator("#work article").first).to_contain_text(name)
        click("calendar")
        expect(p.locator(".month .slot").first).to_be_visible()
        click("board")
        expect(p.locator("#work article .compare").first).to_be_visible()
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
