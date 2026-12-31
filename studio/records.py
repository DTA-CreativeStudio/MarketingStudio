"""Immutable brand records. Writes run inside the API's scoped transaction."""

from datetime import datetime, UTC
from .core import db, one, require, check, uid, pack, Conflict


def today():
    return datetime.now(UTC).date().isoformat()


class Records:
    def __init__(self, t, b, user, m, brand, actions):
        self.role = m.get("role")
        self.limited = m.get("limited")
        self.dual = m.get("dual", True)
        self.brand_version = brand.get("version")
        self.t, self.b, self.user, self.private, self.active, self.actions = (
            t,
            b,
            user,
            m["private"],
            brand["active"],
            actions,
        )

    def get(self, kind, id, version=None):
        return one(
            "SELECT id,version,data,actor,created FROM production WHERE b=%s AND kind=%s AND id=%s AND (%s::int IS NULL OR version=%s) ORDER BY version DESC LIMIT 1",
            self.b,
            kind,
            id,
            version,
            version,
        )

    def items(self, kind, q="", related=False):
        require(isinstance(q, str) and len(q) <= 300)
        return db(
            """SELECT id,version,data,actor,created FROM production p
          WHERE b=%s AND kind=%s AND NOT EXISTS
          (SELECT FROM production n WHERE (n.t,n.b,n.kind,n.id)=(p.t,p.b,p.kind,p.id) AND n.version>p.version)
          AND (%s='' OR search @@ websearch_to_tsquery('english',%s) OR (%s AND (data->'metadata'->'concepts') ? %s))
          AND NOT data ? 'deleted' ORDER BY created DESC,id""",
            self.b,
            kind,
            q,
            q,
            related,
            q.strip().casefold(),
        )

    def save(self, kind, data, id=None, base=None):
        if id:
            current = self.get(kind, id)
            if current["version"] != base or current["data"].get("deleted"):
                raise Conflict()
        else:
            id, base = uid(), 0
        require(len(pack(data)) <= 2000000, "Record too large")
        return one(
            "INSERT INTO production(t,b,kind,id,version,actor,data) VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id,version",
            self.t,
            self.b,
            kind,
            id,
            base + 1,
            self.user,
            pack(data),
        )

    def policy(self, id):
        if not id:
            return {}
        return one("SELECT data FROM policy WHERE b=%s AND id=%s", self.b, id)["data"]

    def owner(self, actor):
        one(
            "SELECT actor FROM membership WHERE t=%s AND actor=%s AND role IN ('owner','admin','creator','strategist') AND (limited IS NULL OR limited=%s) AND (until_at IS NULL OR until_at>now())",
            self.t,
            actor,
            self.b,
        )
        return actor

    def allow(self, action):
        check(action in self.actions)
