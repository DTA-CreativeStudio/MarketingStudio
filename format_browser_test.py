"""Independent Chrome decoding of synthetic proofs. No network requests."""

import io
from pathlib import Path
from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright
from studio.formats import art, uri, Board, png
from studio.scene import render_page, layer
from studio.diagram import graph
from studio.test_media import example
from studio.outreach import outreach


def vectors(page):
    logo = layer("logo", [18, 18, 64, 32], asset="logo", crop=[0.5, 0.5])
    copy = layer("text", [18, 84, 434, 76], text="Quarterly review")
    copy["style"] = dict(font="Studio", color="#ffffff", size=30)
    copy["runs"] = [
        dict(text="Quarterly ", color="#ffffff"),
        dict(text="review", color="#a3e2d4"),
    ]
    scene = dict(
        background="#10283d", pages=[dict(width=480, height=240, layers=[logo, copy])]
    )
    board = Board((480, 240), scene["background"])
    render_page(
        scene,
        {"logo": png(Image.new("RGBA", (64, 32), "red"))},
        lambda: None,
        vector=board,
    )
    for source, size in [
        (board.svg(), (480, 240)),
        (graph(None, example()).svg(), (1080, 720)),
    ]:
        page.evaluate(
            """async svg=>{
          document.body.style.margin="0";
          document.body.innerHTML=svg;
          for(const node of document.querySelectorAll("svg image")){
            const picture=new Image();picture.src=node.getAttribute("href");await picture.decode();
          }
          await document.fonts.ready;
        }""",
            source.decode(),
        )
        page.wait_for_function("document.querySelectorAll('svg text').length>0")
        proof = Image.open(io.BytesIO(page.locator("svg").screenshot())).convert("RGB")
        assert proof.size == size
        if size[0] == 480:
            assert page.locator("tspan").count() == 16
            assert proof.getpixel((30, 25)) == (255, 0, 0)
            assert proof.getpixel((85, 25)) == (16, 40, 61)
            assert proof.crop((18, 84, 452, 160)).getextrema()[0][1] > 200
        else:
            assert "Illustrative" in page.locator("desc").text_content()
            assert proof.getpixel((100, 520)) == (18, 96, 104)


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.route("**/*", lambda route: route.abort())
        vectors(page)
        expected = art((480, 320), {"subject": "Studio"})
        page.set_content(
            '<body style="margin:0"><img alt="Proof" src="' + uri(expected) + '">'
        )
        decoded = Image.open(io.BytesIO(page.locator("img").screenshot())).convert(
            "RGB"
        )
        assert decoded.size == expected.size
        assert ImageChops.difference(expected, decoded).getbbox() is None
        block = dict(
            heading="Field guide",
            body="Learn about approvals",
            url="https://example.org/" + "a" * 300,
            cta="Read",
            asset="pic",
            alt="Workflow",
        )
        html = outreach(
            dict(
                kind="email",
                blocks=[block],
                consent=True,
                unsubscribe="https://example.org/unsubscribe",
            ),
            dict(pic=expected),
            "html",
        )
        for width in (375, 1280):
            page.set_viewport_size(dict(width=width, height=800))
            page.set_content(html.decode())
            assert page.get_by_role("heading", level=1).inner_text() == block["heading"]
            assert (
                page.get_by_role("link", name="Read").get_attribute("href")
                == block["url"]
            )
            assert page.get_by_alt_text("Workflow").is_visible()
            assert page.locator("form, script, button").count() == 0
            assert page.locator("body").evaluate("body => body.scrollWidth") <= width
        browser.close()
        print("Chrome RGB proof exact, narrow and desktop offline email passed")
        cache = Path.home() / "AppData/Local/ms-playwright"
        for engine, pattern in (
            (pw.firefox, "firefox-*/firefox/firefox.exe"),
            (pw.webkit, "webkit-*/Playwright.exe"),
        ):
            exe = next(iter(sorted(cache.glob(pattern), reverse=True)), None)
            browser = engine.launch(
                headless=True, **({"executable_path": str(exe)} if exe else {})
            )
            page = browser.new_page()
            page.route("**/*", lambda route: route.abort())
            vectors(page)
            print(engine.name, browser.version, "scene and chart SVG passed")
            browser.close()


if __name__ == "__main__":
    run()
