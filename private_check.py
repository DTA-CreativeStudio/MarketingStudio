"""Exercise private import locally without keeping a private tenant in the demo DB."""

import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
django.setup()


def verify():
    from django.db import transaction
    from django.contrib.auth.models import User
    from studio.setup import setup
    from studio.core import one, uid
    from sources import read, validate
    from unittest.mock import patch

    folder = os.environ["DTA_INPUT_DIR"]
    files = read(folder)
    with transaction.atomic():
        name = uid()
        User.objects.create_user(name)
        os.environ["STUDIO_OWNER"] = name
        setup(True)
        setup(True)
        row = one(
            "SELECT data FROM policy JOIN tenant ON t=tenant.id WHERE private ORDER BY policy.created DESC LIMIT 1"
        )
        assert row["data"] == validate(files) | dict(logos={}, provisional=True)
        if run := os.getenv("DTA_PILOT_RUN"):
            from studio.rehearsal import manifest_for
            from studio.core import db, access
            from studio.records import Records

            scope = one(
                "SELECT t,b FROM policy JOIN tenant ON t=tenant.id WHERE private"
            )
            t, b = scope["t"], scope["b"]
            actor = User.objects.get(username=name).id
            snapshot = manifest_for(Records(t, b, actor, *access(t, b, actor)), run)
            assert len(snapshot["files"]) == 26 and len(snapshot["stages"]) == 8
            db("RESET ROLE")
        files[next(iter(files))] += "\nDraft comparison"
        with patch("studio.setup.read", return_value=files):
            setup(True)
        assert (
            one(
                "SELECT count(*) n FROM policy JOIN tenant ON t=tenant.id WHERE private"
            )["n"]
            == 2
        )
        from studio.setup import sample
        from studio.records import Records
        from studio.core import access, db
        from studio.intelligence import prompts
        from studio.scene import presets, layout, TEMPLATES

        actor = User.objects.get(username=name).id
        record = one(
            "SELECT t,b,policy.id,data FROM policy JOIN tenant ON t=tenant.id WHERE private ORDER BY policy.created DESC LIMIT 1"
        )
        t, b = record["t"], record["b"]
        sample(t, b, actor)
        scene = one("SELECT scene FROM revision WHERE t=%s AND b=%s", t, b)["scene"]
        scene["text"] = "A" * 96
        s = Records(t, b, actor, *access(t, b, actor))
        assert prompts(s, dict(op="modules", policy=record["id"]))["imported"] == 52
        assert prompts(s, dict(op="modules", policy=record["id"]))["imported"] == 0
        config = presets(record["data"])
        from studio.preflight import report

        policy = record["data"]["config"]
        for tier, threshold in policy["quality"]["thresholds"].items():
            qa = report(dict(kind="art", title="Check", tier=tier), policy)
            assert (
                qa["threshold"] == threshold
                and qa["weights"] == policy["quality"]["weights"]
                and not qa["release"]
            )
        contact = record["data"]["config"]["brand"]
        count = 0
        for style in config["styles"]:
            for theme in config["themes"]:
                from itertools import product

                for size, template in product(config["sizes"], TEMPLATES):
                    result = layout(
                        s,
                        dict(
                            policy=record["id"],
                            scene=scene,
                            size=size,
                            style=style,
                            theme=theme,
                            template=template,
                        ),
                    )
                    assert all(
                        contact[k] in result["scene"]["footer"]
                        for k in ("website", "email")
                    )
                    assert not result["warnings"], result["warnings"]
                    logo = result["scene"]["pages"][0]["layers"][0]
                    width, height = logo["box"][2:]
                    assert abs(width * 2 - height * 3) <= 2
                    assert result["scene"]["pages"][0]["layers"][3]["locked"]
                    count += 1
        assert count == 576
        db("RESET ROLE")
        from studio.setup import brand

        t = one("INSERT INTO tenant(name) VALUES(%s) RETURNING id", uid())["id"]
        b = brand(t, "Main")
        owner = User.objects.create_user(uid()).id
        db("INSERT INTO membership(t,actor,role) VALUES(%s,%s,'owner')", t, owner)
        assert not any(
            r["data"].get("moduleKey")
            for r in Records(t, b, owner, *access(t, b, owner)).items("prompt")
        )
        transaction.set_rollback(True)
    print("Private round trip passed and rolled back")


if __name__ == "__main__":
    verify()
