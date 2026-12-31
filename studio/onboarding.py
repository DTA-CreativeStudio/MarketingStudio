"""Commercial brand setup with wholly synthetic optional artwork."""

import re
from .core import require, db, one, version
from .records import Records


def configure(s, d):
    require(
        d["audience"].strip()
        and d["voice"].strip()
        and re.fullmatch("#[a-fA-F0-9]{6}", d["accent"])
    )
    brand = one("SELECT name FROM brand WHERE t=%s AND id=%s", s.t, s.b)
    profile = dict(
        name=brand["name"],
        audience=d["audience"][:200],
        voice=d["voice"][:200],
        accent=d["accent"],
    )
    result = version(s.t, s.b, dict(brand=profile, logos={}, provisional=True))
    return s.save(
        "brandGuide",
        profile
        | dict(
            policy=result["id"],
            next="Review the draft policy and supply licensed assets.",
        ),
    )


def sample(t, b, user):
    from .setup import sample as artwork

    artwork(t, b, user)
    db("UPDATE project SET name='Sample launch' WHERE t=%s AND b=%s", t, b)
    s = Records(t, b, user, dict(private=False), dict(active=None), [])
    configure(
        s,
        dict(
            audience="Local businesses",
            voice="Clear and conversational",
            accent="#19372f",
        ),
    )
