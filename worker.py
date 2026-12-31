import os
import io
import json
import time
import logging
import threading
import textwrap

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
import django

django.setup()
from django.db import transaction, close_old_connections, connections
from PIL import Image, ImageDraw, ImageFont, ImageOps
from redis import Redis, ResponseError, RedisError
from studio.core import (
    db,
    one,
    check,
    uid,
    sha,
    access,
    original,
    validate_scene,
    scope,
)
from event import validate_event
from django.http import Http404

q = Redis(port=56389, decode_responses=True)


def render(scene, images, checkpoint=lambda: None):
    if "pages" in scene:
        from studio.scene import render_page

        return render_page(scene, images, checkpoint)
    im = Image.new("RGB", (1080, 1350), scene["background"])
    draw = ImageDraw.Draw(im)

    def paste(key, box, pos):
        layer = ImageOps.exif_transpose(Image.open(io.BytesIO(images[key]))).convert(
            "RGBA"
        )
        layer = (
            ImageOps.contain(layer, box) if key == "logo" else ImageOps.fit(layer, box)
        )
        im.paste(layer, pos, layer)

    paste("logo", (200, 116), (62, 50))
    checkpoint()
    paste("image", (956, 670), (62, 540))
    checkpoint()
    color = "white" if im.convert("L").getpixel((0, 0)) < 145 else "#111111"
    for size in range(110, 19, -2):
        font = ImageFont.load_default(size=size)
        lines = textwrap.fill(scene["text"], max(10, 1550 // size))
        box = draw.multiline_textbbox((0, 0), lines, font=font)
        if box[2] <= 950 and box[3] <= 340:
            break
    draw.multiline_text((62, 175), lines, font=font, fill=color)
    for size in range(34, 10, -1):
        font = ImageFont.load_default(size=size)
        if draw.textlength(scene["footer"], font=font) <= 950:
            break
    draw.text((62, 1250), scene["footer"], font=font, fill=color)
    return im


def claim(e):
    t, b, j = e["tenantId"], e["brandId"], e["jobId"]
    with transaction.atomic():
        scope(t, b)
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
        row = one(
            "SELECT j.* FROM job j JOIN outbox o ON (j.t,j.b,j.id)=(o.t,o.b,o.j) WHERE j.b=%s AND j.id=%s AND o.generation=j.generation AND o.id=%s AND o.trace=%s AND j.key=%s AND j.kind||'.requested'=%s FOR UPDATE OF j",
            b,
            j,
            e["eventId"],
            e["traceId"],
            e["idempotencyKey"],
            e["kind"],
        )
        if row["state"] in ("dead", "canceled", "succeeded"):
            return None
        if one("SELECT active FROM studio_load()")["active"] >= 2:
            return False
        claimed = db(
            "UPDATE job SET state='running',progress=10,lease=now()+interval '15 seconds',attempt=attempt+1,version=version+1 WHERE b=%s AND id=%s AND (state='queued' OR lease<now()) AND attempt<3 RETURNING *",
            b,
            j,
        )
        if not claimed:
            db(
                "UPDATE job SET state='dead',error_code='LeaseExpired' WHERE b=%s AND id=%s AND lease<now() AND attempt>=3",
                b,
                j,
            )
            return False
        return claimed[0]


def beat(stop, row):
    try:
        while not stop.wait(4):
            with transaction.atomic():
                scope(row["t"], row["b"])
                if not db(
                    "UPDATE job SET lease=now()+interval '15 seconds' WHERE b=%s AND id=%s AND version=%s AND state='running' RETURNING id",
                    row["b"],
                    row["id"],
                    row["version"],
                ):
                    break
    finally:
        connections.close_all()


def process(e):
    validate_event(e)
    row = claim(e)
    if row is None:
        return True
    if not row:
        return False
    t, b, j, v = row["t"], row["b"], row["id"], row["version"]
    stop = threading.Event()
    threading.Thread(target=beat, args=(stop, row), daemon=True).start()
    try:
        with transaction.atomic():
            from studio.entitlements import authorize, settle, render_ref

            db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
            from studio.records import Records

            context = Records(t, b, row["actor"], *access(t, b, row["actor"]))
            context.allow("jobs")
            authorize(context, render_ref(row), "render")
            if row["r"]:
                scene = one(
                    "SELECT scene FROM revision WHERE b=%s AND id=%s", b, row["r"]
                )["scene"]
                images = {
                    k: original(t, b, scene[k])["bytes"] for k in ("logo", "image")
                }
                if "pages" in scene:
                    validate_scene(t, b, scene)
                    for layer in scene["pages"][0]["layers"]:
                        if layer["type"] == "asset":
                            images[layer["asset"]] = original(t, b, layer["asset"])[
                                "bytes"
                            ]
            if not db(
                "UPDATE job SET progress=50 WHERE b=%s AND id=%s AND state='running' AND version=%s RETURNING id",
                b,
                j,
                v,
            ):
                return True

        def checkpoint():
            # Stop CPU work when another worker owns this attempt or it was canceled.
            with transaction.atomic():
                scope(t, b)
                check(
                    db(
                        "SELECT id FROM job WHERE b=%s AND id=%s AND state='running' AND version=%s AND lease>now()",
                        b,
                        j,
                        v,
                    )
                )

        im = (
            render(scene, images, checkpoint)
            if row["r"]
            else Image.new("RGB", (128, 128), "teal")
        )
        checkpoint()
        stream = io.BytesIO()
        im.save(stream, "PNG")
        data = stream.getvalue()
        im.thumbnail((432, 540))
        proof = io.BytesIO()
        im.save(proof, "PNG")
        with transaction.atomic():
            from studio.entitlements import authorize, settle, render_ref

            db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
            from studio.records import Records

            context = Records(t, b, row["actor"], *access(t, b, row["actor"]))
            context.allow("jobs")
            authorize(context, render_ref(row), "render")
            if row["r"]:
                validate_scene(t, b, scene)
            # Fence late workers and commit usage with the immutable output.
            if not db(
                "UPDATE job SET state='succeeded',progress=100,lease=null WHERE b=%s AND id=%s AND state='running' AND version=%s AND lease>now() RETURNING id",
                b,
                j,
                v,
            ):
                return False
            db(
                "INSERT INTO result(t,b,j,step,hash,bytes,preview) VALUES(%s,%s,%s,'png',%s,%s,%s) ON CONFLICT DO NOTHING",
                t,
                b,
                j,
                sha(data),
                data,
                proof.getvalue(),
            )
            settle(context, render_ref(row))
            transaction.on_commit(
                lambda: logging.info(
                    "worker completed trace=%s job=%s artifact=%s",
                    e["traceId"],
                    j,
                    sha(data),
                )
            )
            db(
                "INSERT INTO usage_entry(t,b,j,step) VALUES(%s,%s,%s,'png') ON CONFLICT DO NOTHING",
                t,
                b,
                j,
            )
        return True
    except Exception as error:
        logging.error("job %s failed %s", j, type(error).__name__)
        with transaction.atomic():
            scope(t, b)
            db(
                "UPDATE job SET error_code=%s,state=CASE WHEN attempt>=3 THEN 'dead' ELSE 'queued' END,lease=null WHERE b=%s AND id=%s AND version=%s AND state='running'",
                type(error).__name__,
                b,
                j,
                v,
            )
        return row["attempt"] >= 3
    finally:
        stop.set()


def group_ready(stream):
    try:
        q.xgroup_create(stream, "creative", "0", mkstream=True)
    except ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise


def deliver(stream, mid, fields, after_commit=None):
    try:
        if not process(json.loads(fields["body"])):
            return False
    except (KeyError, TypeError, ValueError, Http404):
        q.xadd(
            stream + ".dead", {"source": mid, "reason": "invalid envelope"}, maxlen=1000
        )
    if after_commit:
        after_commit()
    # One consumer group owns this stream. Trim only acknowledged entries.
    with q.pipeline() as pipe:
        pipe.xack(stream, "creative", mid).xdel(stream, mid).execute()
    return True


def run():
    next_monitor = 0
    consumer = uid()
    stream = os.getenv("STUDIO_STREAM", "studio")
    cursor = "0-0"
    while True:
        try:
            group_ready(stream)
            while True:
                close_old_connections()
                if stream == "studio":
                    from studio.runner import run_one
                    from studio.exports import take_export

                    from studio.delivery import tick

                    from studio.commerce import expire_one
                    from studio.maintenance import tick as maintain

                    expire_one()
                    tick()
                    run_one()
                    take_export()
                    if time.monotonic() >= next_monitor:
                        from studio.maintenance import monitor

                        next_monitor = time.monotonic() + 15
                        monitor()
                    maintain()
                q.set(stream + ":heartbeat", consumer, ex=30)
                cursor, batch, *_ = q.xautoclaim(
                    stream, "creative", consumer, 16000, cursor, count=2
                )
                if not batch:
                    group = q.xreadgroup(
                        "creative", consumer, {stream: ">"}, count=1, block=1000
                    )
                    batch = group[0][1] if group else []
                for mid, fields in batch:
                    deliver(stream, mid, fields)
        except RedisError:
            logging.warning("Stream unavailable. Reconnecting")
            time.sleep(1)
        except Exception as error:
            logging.error("Delivery failure %s", type(error).__name__)
            time.sleep(1)


if __name__ == "__main__":
    run()
