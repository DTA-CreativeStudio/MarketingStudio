"""Local-only rehearsal. Private policy and contacts require an explicit path."""

import io
import json
import time
from datetime import datetime, UTC
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from studio.fidelity import verify
from studio.formats import carousel, encode
from studio.office import collateral
from studio.outreach import outreach
from studio.motion import timeline
from studio.diagram import graph
from studio.core import sha, uid


def build(folder=None):
    from sources import read, validate

    policy = validate(read(folder)) if folder else {}
    config = policy.get("config", {})
    brand = config.get("brand", {})
    contacts = (
        "  /  ".join(brand[k] for k in ("website", "email"))
        if brand
        else "Internal draft"
    )
    if brand and ("@" not in brand["email"] or "." not in brand["website"]):
        raise ValueError("Check brand contacts")
    themes = config.get("themes", {})
    checks = {}
    startfile = time.monotonic()
    root = Path(".local/pilot") / uid()
    root.mkdir(parents=True)
    start = time.monotonic()
    files = {}

    def save(name, raw, d=None):
        if d is not None:
            verify(raw, name.split(".")[-1], d)
        (root / name).write_bytes(raw)
        nonlocal startfile
        files[name] = sha(raw)
        checks[name] = dict(
            seconds=time.monotonic() - startfile,
            bytes=len(raw),
            formatVerified=d is not None,
        )
        startfile = time.monotonic()

    title = "The Execution Gap"
    service = "Digital Transformation Delivery"
    points = [
        "Where does work stall?",
        "Trace a customer request",
        "Find the longest wait",
        "Name one accountable owner",
        "Agree a baseline",
        "Trial a smaller handoff",
        "Measure time to delivery",
        "Review results weekly",
        "Book a delivery review",
    ]
    for name, brief in [
        (
            "SME",
            "Trace a delayed order from quote to cash. Ask the founder to pick one handoff to test this week.",
        ),
        (
            "Enterprise",
            "Trace an approval across operations, finance and IT. Ask the sponsor to assign a process owner and review cycle time.",
        ),
    ]:
        save(
            name + ".txt",
            f"{title} / {service}\n{name}\n{brief}\nObjective: Request a consultation.\nMeasure: Qualified requests from this audience.\n{contacts}".encode(),
            {},
        )
    styles = ["Grid", "Orbit", "Steps", "Signal", "Bridge", "Timeline"]
    styles = config.get("styles", styles)
    if len(styles) != 6:
        raise ValueError("Six style directions required")
    for i, style in enumerate(styles):
        for theme, bg, fg in [
            ("dark", "#092735", "#f8f3de"),
            ("light", "#f8f3de", "#092735"),
        ]:
            bg = themes.get(theme, {}).get("background", bg)
            fg = themes.get(theme, {}).get("text", fg)
            im = Image.new("RGB", (720, 900), bg)
            a = ImageDraw.Draw(im)
            for y, text, size in [
                (48, "INTERNAL PROOF    /    " + style, 22),
                (128, title, 60),
                (228, points[i], 34),
                (760, service, 26),
                (825, contacts, 20),
                (865, "INTERNAL ONLY   /   LOGO AND TYPE PENDING", 14),
            ]:
                font = ImageFont.load_default(size=size)
                if a.textlength(text, font=font) > 630:
                    raise ValueError("Proof text exceeds safe area")
                a.text((48, y), text, fill=fg, font=font)
            for j in range(8):
                x = 50 + j * 78
                ink = "#da6431" if j == 4 else fg
                if i == 0:
                    for k in range(4):
                        a.rectangle((x, 380 + k * 80, x + 60, 440 + k * 80), fill=ink)
                elif i == 1:
                    a.ellipse((x, 370, x + 75, 710), outline=ink, width=5)
                elif i == 2:
                    a.rectangle((x, 660 - j * 45, x + 65, 710), fill=ink)
                elif i == 3:
                    a.line(
                        (x, 540, x + 38, 370 + 80 * (j % 4), x + 75, 540),
                        fill=ink,
                        width=8,
                    )
                elif i == 4:
                    a.arc((x, 400, x + 80, 700), 180, 360, fill=ink, width=8)
                else:
                    a.line((x, 540, x + 78, 540), fill=ink, width=4)
                    a.ellipse((x, 525, x + 30, 555), fill=ink)
            buf = io.BytesIO()
            im.save(buf, "PNG")
            save(
                f"style-{i + 1}-{theme}.png",
                buf.getvalue(),
                dict(width=720, height=900),
            )
    d = dict(
        kind="carousel",
        width=540,
        height=675,
        background="strip",
        slides=[dict(text=p, footer="Internal draft") for p in points],
    )
    strip = Image.new("RGB", (4860, 675), "#092735")
    ImageDraw.Draw(strip).arc((0, 220, 4860, 1250), 180, 360, fill="#da6431", width=18)
    pages = list(carousel(d, dict(strip=strip), lambda: None))
    for page in pages:
        ImageDraw.Draw(page).text(
            (28, 650), contacts, font=ImageFont.load_default(size=14), fill="white"
        )
    save("panorama.zip", encode(pages, "zip", d), d)
    for page in pages:
        verify(encode([page], "png", d), "png", d)
    g = dict(
        legend=service,
        illustrative=True,
        template="process",
        nodes=[
            dict(id=str(i), x=40 + 330 * i, y=120, label=p)
            for i, p in enumerate(["Baseline", "Trial", "Review"])
        ],
        edges=[{"from": str(i), "to": str(i + 1), "label": "then"} for i in range(2)],
    )
    from html import escape

    svg = (
        graph(None, g)
        .svg()
        .replace(
            b"</svg>",
            f'<text x="44" y="694" font-size="17">{escape(contacts)}</text></svg>'.encode(),
        )
    )
    save("process.svg", svg, g)
    v = dict(
        kind="video",
        width=960,
        height=540,
        fps=6,
        shots=[
            dict(kind="presenter", seconds=3, caption=p, script=p) for p in points[:3]
        ],
        presenter=dict(kind="fictional", name="Ayo"),
        disclose=True,
        outro=contacts,
        logo="",
        reveal=False,
    )
    save("presenter.mp4", timeline(None, v, {}, "mp4", lambda: None), v)
    for channel, copy in zip(
        ["LinkedIn", "Instagram", "X", "Facebook", "YouTube"],
        [
            "Which approval adds the most waiting time to your process?",
            "Swipe to follow an order from quote to cash.",
            "One delay. One owner. One week to test a fix.",
            "Where does your team lose time between departments?",
            "Watch the delivery walkthrough and map your first handoff.",
        ],
    ):
        save(
            channel + ".txt",
            (title + "\n" + copy + "\n" + points[-1] + "\n" + contacts).encode(),
            {},
        )
    for kind, fmt, w, h in [
        ("deck", "pptx", 1280, 720),
        ("document", "docx", 816, 1056),
    ]:
        d = dict(
            kind=kind,
            pages=[
                dict(heading=p, items=[points[i + 1]], notes=service)
                for i, p in enumerate(points[:-1])
                if i % 2 == 0
            ],
            width=w,
            height=h,
            header=service,
            footer=contacts,
            theme="#092735",
        )
        save(kind + "." + fmt, collateral(None, d, {}, fmt), d)
    for kind in ("email", "landing"):
        d = dict(
            kind=kind,
            blocks=[
                dict(
                    heading=title,
                    body=service
                    + ". "
                    + points[1]
                    + ". "
                    + points[2]
                    + ". "
                    + contacts,
                    cta=points[-1],
                    url=(
                        brand["website"]
                        if brand["website"].startswith("https://")
                        else "https://" + brand["website"]
                    )
                    if brand
                    else "https://example.org/review",
                )
            ],
            consent=True,
            unsubscribe="https://example.org/remove",
            tracking="pilot",
        )
        save(kind + ".html", outreach(d, {}, "html"), d)
    from pptx import Presentation
    from docx import Document
    from zipfile import ZipFile
    from html import unescape
    from xml.etree.ElementTree import fromstring
    from studio.core import require

    # Reopen the delivered artifacts, including every numbered tile and
    # every editable Office slide, before presenting them to the owner.
    for name in files:
        path = root / name
        if path.suffix in (".txt", ".html"):
            require(
                contacts in unescape(path.read_text(encoding="utf8")),
                "Missing contact line",
            )
    require(
        contacts in "".join(fromstring((root / "process.svg").read_bytes()).itertext())
    )
    for slide in Presentation(root / "deck.pptx").slides:
        require(
            any(
                contacts in shape.text for shape in slide.shapes if shape.has_text_frame
            ),
            "Missing deck contacts",
        )
    require(
        contacts
        in Document(root / "document.docx").sections[0].footer.paragraphs[0].text
    )
    with ZipFile(root / "panorama.zip") as z:
        for i, page in enumerate(pages, 1):
            tile = Image.open(io.BytesIO(z.read(f"{i:02}.png")))
            require(
                tile.convert("RGB").tobytes() == page.convert("RGB").tobytes(),
                "Slide mismatch",
            )
    (root / "review.json").write_text(
        json.dumps(
            dict(
                files=files,
                checks=checks,
                private=bool(policy),
                placeholders=[
                    "Unlicensed type replaced by local fallback",
                    "Original logos absent",
                    "Fictional presenter and draft audio",
                    "Test-only unsubscribe URL",
                ],
                approval="DTA owner only" if policy else "synthetic",
                inputHashes=policy.get("hashes"),
                styles=styles,
                typography=config.get("typography"),
                seconds=time.monotonic() - start,
                manualFixes=0,
                providerCost=0,
                defects=[],
                humanInspection="pending",
                ownerSignoff=None,
                contacts=contacts,
                distribution="blocked",
                workstreams={
                    k: "pending"
                    for k in policy.get(
                        "streams",
                        [
                            "Strategy",
                            "Campaigns",
                            "Concepts",
                            "Visuals",
                            "Professional social",
                            "Photo stories",
                            "Motion",
                            "Performance",
                        ],
                    )
                },
            ),
            indent=2,
        )
    )
    print(root, len(files))
    return root


def inspect_run(run):
    """Accept a human's rehearsal notes only for the unchanged local files."""
    from uuid import UUID

    root = Path(".local/pilot") / str(UUID(run))
    if root.is_symlink() or (root / "review.json").is_symlink():
        raise ValueError("Untrusted pilot link")
    manifest = json.loads((root / "review.json").read_text())
    for name, checksum in manifest["files"].items():
        if (
            Path(name).name != name
            or (root / name).is_symlink()
            or sha((root / name).read_bytes()) != checksum
        ):
            raise ValueError("Proof changed. Generate a fresh run for review.")
    return root, manifest


def review(run):
    root, manifest = inspect_run(run)
    if manifest.get("private"):
        print("Open Operations as the private owner and enter this run ID", run)
        return
    # Keep the evidence separate from the generated manifest. No CLI action
    # confers publication authority or represents actual DTA owner signoff.
    from getpass import getuser

    for number, stage in enumerate(manifest["workstreams"], 1):
        path = root / f"stage-{number}.json"
        if path.exists():
            record = json.loads(path.read_text())
            if (
                record["manifest"] != sha((root / "review.json").read_bytes())
                or record["decision"] != "accept"
            ):
                raise ValueError("Changes requested. Correct the source and rebuild.")
            continue
        print(stage, root)
        decision = input(
            "After inspecting the relevant files, enter accept or changes: "
        )
        if decision not in ("accept", "changes"):
            return
        notes = input("Inspection evidence, fixes and defects: ").strip()
        if not notes:
            return
        with path.open("x") as output:
            json.dump(
                dict(
                    actor=getuser(),
                    at=datetime.now(UTC).isoformat(),
                    stage=stage,
                    decision=decision,
                    notes=notes,
                    manifest=sha((root / "review.json").read_bytes()),
                ),
                output,
            )
        if decision == "changes":
            return
    print("Rehearsal reviewed. Private owner signoff and distribution remain blocked.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--review", metavar="RUN_ID")
    parser.add_argument("--private", metavar="INPUT_DIRECTORY")
    args = parser.parse_args()
    if args.review:
        review(args.review)
    else:
        build(args.private)
