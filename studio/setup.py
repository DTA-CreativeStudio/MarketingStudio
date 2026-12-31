import os
import io
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
import django

django.setup()
from django.contrib.auth.models import User
from django.db import transaction
from django.conf import settings
from PIL import Image, ImageDraw
from sources import validate, read, changes
from .core import db, one, pack, version, digest, validate_scene
from .assets import start, upload


def brand(t, name):
    return one(
        "INSERT INTO brand(t,name) VALUES(%s,%s) ON CONFLICT(t,name) DO UPDATE SET name=excluded.name RETURNING id",
        t,
        name,
    )["id"]


def sample(t, b, u):
    if db("SELECT id FROM project WHERE t=%s AND b=%s", t, b):
        return
    scene = dict(
        text="Ideas in motion", footer="FIELD NOTES    /    01", background="#19372f"
    )
    for key in ("image", "logo"):
        logo = key == "logo"
        im = Image.new("RGBA", (960, 640), (0, 0, 0, 0) if logo else "#e3b5fd")
        draw = ImageDraw.Draw(im)
        for i in range(12):
            x = 30 + i * 50
            draw.ellipse(
                (x, 40 + i * 12, x + 345, 385 + i * 12),
                fill=("#ffffff" if logo else "#ff633a")
                if i % 2 == 0
                else ("#cef879" if logo else "#442366"),
            )
        out = io.BytesIO()
        im.save(out, "PNG")
        id = start(
            t,
            b,
            dict(
                name="Orbit " + key,
                rights=dict(
                    owner="Studio",
                    license="Synthetic",
                    consent=True,
                    territory="Worldwide",
                    expiry="2099-01-01",
                ),
            ),
        )["id"]
        upload(t, b, id, out.getvalue())
        scene[key] = id
    p = one(
        "INSERT INTO project(t,b,name) VALUES(%s,%s,'Orbit collection') RETURNING id",
        t,
        b,
    )["id"]
    r = one(
        "INSERT INTO revision(t,b,p,scene,digest,author,version) VALUES(%s,%s,%s,%s,%s,%s,1) RETURNING id",
        t,
        b,
        p,
        pack(scene),
        digest([scene, validate_scene(t, b, scene)]),
        u,
    )["id"]
    db("UPDATE project SET head=%s WHERE id=%s", r, p)


@transaction.atomic
def setup(private=False, folder=None):
    if private:
        data = validate(read(folder or os.environ["DTA_INPUT_DIR"]))
        name = "Private studio"
    else:
        name = "Orbit"
    t = one(
        "INSERT INTO tenant(name,private) VALUES(%s,%s) ON CONFLICT(name) DO UPDATE SET name=excluded.name RETURNING id",
        name,
        private,
    )["id"]
    if one("SELECT private FROM tenant WHERE id=%s", t)["private"] != private:
        raise ValueError("Tenant track mismatch")
    b = brand(t, "Main")
    if private:
        owner = User.objects.get(username=os.environ["STUDIO_OWNER"], is_active=True)
        if owner.username in {"owner", "creator", "reviewer", "guest", "revoked"}:
            raise ValueError("A dedicated private operator is required")
        owners = db("SELECT actor FROM membership WHERE t=%s AND role='owner'", t)
        if owners and not any(x["actor"] == owner.id for x in owners):
            raise ValueError("Existing private owner required")
        db(
            "INSERT INTO membership(t,actor,role) VALUES(%s,%s,'owner') ON CONFLICT DO NOTHING",
            t,
            owner.id,
        )
        last = db(
            "SELECT data FROM policy WHERE t=%s AND b=%s ORDER BY created DESC LIMIT 1",
            t,
            b,
        )
        previous = last[0]["data"] if last else {}
        diff = changes(previous, data)
        if not diff["changed"]:
            print(pack(diff))
            return
        logos = previous.get("logos", {})
        from .assets import bind_logos

        refs = bind_logos(t, b, logos)
        result = version(
            t, b, data | dict(logos=logos, references=refs, provisional=True)
        )
        print(
            pack(
                dict(
                    **diff,
                    state=result["state"],
                    unresolved=[
                        k for k, v in refs.items() if v["status"] == "unresolved"
                    ],
                )
            )
        )
        return
    second = one(
        "INSERT INTO tenant(name) VALUES('Blank') ON CONFLICT(name) DO UPDATE SET name=excluded.name RETURNING id"
    )["id"]
    brand(second, "Main")
    brand(t, "Research")
    for name in ("owner", "creator", "reviewer", "revoked", "guest"):
        user, new = User.objects.get_or_create(username=name)
        if new:
            user.set_password(settings.ENV["DEMO_PASSWORD"])
            user.save()
        db(
            "INSERT INTO membership(t,actor,role,limited) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            t,
            user.id,
            name,
            b if name == "reviewer" else None,
        )
        if name == "owner":
            db(
                "INSERT INTO membership(t,actor,role) VALUES(%s,%s,'owner') ON CONFLICT DO NOTHING",
                second,
                user.id,
            )
            sample(t, b, user.id)


if __name__ == "__main__":
    try:
        setup("private" in sys.argv)
    except (ValueError, KeyError, User.DoesNotExist) as e:
        sys.exit(pack({"error": str(e)}))
