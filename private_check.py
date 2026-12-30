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
        files[next(iter(files))] += "\nDraft comparison"
        with patch("studio.setup.read", return_value=files):
            setup(True)
        assert (
            one(
                "SELECT count(*) n FROM policy JOIN tenant ON t=tenant.id WHERE private"
            )["n"]
            == 2
        )
        transaction.set_rollback(True)
    print("Private round trip passed and rolled back")


if __name__ == "__main__":
    verify()
