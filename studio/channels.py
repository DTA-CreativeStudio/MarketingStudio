"""Offline contracts. A simulated grant never authorizes a network request."""

from dataclasses import dataclass
from datetime import datetime, UTC, timedelta
from .core import require, uid, sha
from .connectors import seal, unlock, discard, simulate


@dataclass(frozen=True)
class Adapter:
    scope: str
    media: str
    limit: int
    endpoint: str

    @staticmethod
    def error(status):
        if status in (401, 403):
            return "Reconnect account or request permissions"
        if status == 429:
            return "Rate limited. Respect the provider reset time"
        if status >= 500 or status == 408:
            return "Unknown outcome. Reconcile before retry"
        return "Media rejected. Use manual delivery"

    def upload(self, s, id, x, body, parts=None):
        """Exercise provider upload checkpoints without storing the media twice."""
        self.validate(s, x, body)
        checksum = sha(body)
        row = next(
            (r for r in s.items("uploadSession") if r["data"]["publication"] == id),
            None,
        )
        value = dict(
            publication=id,
            checksum=checksum,
            account=x["account"],
            endpoint=self.endpoint,
        )
        if row:
            require(
                all(row["data"][k] == v for k, v in value.items()), "Upload changed"
            )
        offset = row["data"]["offset"] if row else 0
        if offset == len(body):
            return offset
        size = 256 * 1024 if self.media == "mp4" else len(body)
        remaining = len(body) - offset
        count = (remaining + size - 1) // size if parts is None else parts
        require(type(count) is int and count > 0)
        end = min(len(body), offset + count * size)
        chunks = row["data"]["chunks"] if row else []
        chunks.extend(sha(body[i : i + size]) for i in range(offset, end, size))
        s.save(
            "uploadSession",
            value | dict(offset=end, chunks=chunks),
            row and row["id"],
            row and row["version"],
        )
        return end

    def poll(self, s, id):
        return next(
            (
                p["id"]
                for p in s.items("post")
                if p["data"]["publication"] == id
                and p["data"]["endpoint"] == self.endpoint
            ),
            None,
        )

    def validate(self, s, x, body):
        grant = lookup(s, x)
        require(
            grant
            and grant["data"]["scope"] == self.scope
            and datetime.fromisoformat(grant["data"]["expires"]) > datetime.now(UTC),
            "Grant missing or expired. Refresh or use manual delivery.",
        )
        require(
            grant["data"].get("simulated") and unlock(s, grant["data"])["access"],
            "Reconnect simulated account",
        )
        if x.get("grantId"):
            require(
                x["grantId"] == grant["data"]["identity"],
                "Account reconnected. Schedule again.",
            )
        require(
            len(body) <= self.limit
            and (
                (self.media == "png" and body.startswith(b"\x89PNG"))
                or (self.media == "jpeg" and body.startswith(b"\xff\xd8"))
                or (self.media == "mp4" and body[4:8] == b"ftyp")
            ),
            "Unsupported media. Use manual delivery.",
        )

        # A file signature alone cannot establish a decodable proof.
        from io import BytesIO
        from PIL import Image
        import subprocess

        try:
            if self.media == "mp4":
                from imageio_ffmpeg import get_ffmpeg_exe
                from tempfile import TemporaryDirectory
                from pathlib import Path

                with TemporaryDirectory() as tmp:
                    path = Path(tmp) / "proof.mp4"
                    path.write_bytes(body)
                    decoded = subprocess.run(
                        [
                            get_ffmpeg_exe(),
                            "-v",
                            "error",
                            "-nostdin",
                            "-xerror",
                            "-threads",
                            "2",
                            "-protocol_whitelist",
                            "file",
                            "-f",
                            "mov",
                            "-i",
                            str(path),
                            "-map",
                            "0:v:0",
                            "-f",
                            "null",
                            "-",
                        ],
                        timeout=35,
                        capture_output=True,
                    )
                    require(decoded.returncode == 0, "Invalid video proof")
            else:
                with Image.open(BytesIO(body)) as image:
                    require(
                        image.format == self.media.upper()
                        and image.width * image.height <= 32000000,
                        "Invalid image proof",
                    )
                    image.load()
        except (OSError, subprocess.TimeoutExpired, Image.DecompressionBombError):
            raise ValueError("Media could not be decoded. Rebuild the proof.")

    def send(self, s, id, x, body):
        receipt = self.poll(s, id)
        if receipt:
            return receipt
        require(self.upload(s, id, x, body) == len(body), "Upload incomplete")
        return s.save(
            "post",
            dict(
                publication=id,
                endpoint=self.endpoint,
                account=x["account"],
                caption=x["caption"],
                checksum=sha(body),
                simulated=True,
                **simulate(x["channel"], x["account"], x["caption"], body),
            ),
        )["id"]


channels = {
    "LinkedIn": Adapter("w_member_social", "png", 5000000, "/rest/posts"),
    "Instagram": Adapter(
        "instagram_business_content_publish", "jpeg", 8000000, "/media_publish"
    ),
    "Facebook": Adapter(
        "pages_manage_posts pages_read_engagement pages_show_list",
        "png",
        4000000,
        "/photos",
    ),
    "X": Adapter(
        "tweet.write tweet.read users.read media.write", "png", 5000000, "/2/tweets"
    ),
    "YouTube": Adapter(
        "youtube.upload", "mp4", 256 * 1024**3, "/upload/youtube/v3/videos"
    ),
}


def lookup(s, d):
    return next(
        (
            r
            for r in s.items("grant")
            if all(r["data"][k] == d[k] for k in ("channel", "account"))
        ),
        None,
    )


def account(s, d):
    require(d["channel"] in channels and d["account"].strip())
    old = lookup(s, d)
    now = datetime.now(UTC)
    if d["op"] != "connect":
        require(
            old and datetime.fromisoformat(old["data"]["expires"]) > now,
            "Reconnect account",
        )
    expires = now if d["op"] == "disconnect" else now + timedelta(hours=1)
    require(
        len(d["account"]) <= 256
        and not any(k in d for k in ("token", "access_token", "refresh_token")),
        "Only simulated grants are accepted here",
    )
    grant = dict(
        channel=d["channel"],
        account=d["account"],
        scope=channels[d["channel"]].scope,
        expires=expires,
        simulated=True,
        identity=uid(),
    )
    if old:
        if d["op"] == "refresh":
            require(unlock(s, old["data"])["refresh"], "Consent required")
            grant["identity"] = old["data"]["identity"]
        discard(s, old["data"])
    if d["op"] != "disconnect":
        grant["reference"] = seal(s, grant, dict(access=uid(), refresh=uid()))
    return s.save(
        "grant",
        grant,
        old and old["id"],
        old and old["version"],
    )
