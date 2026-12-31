"""Provider-specific wire contracts. Transports are injected by the test harness.
No application path supplies an external publishing transport.
"""

import base64
import hashlib
import json
import os
from urllib.parse import quote
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from .core import check, require, db, one, uid, pack, sha


def cipher(simulated):
    if simulated:
        # Fixture credentials cannot be opened as staging grants.
        return Fernet(
            base64.urlsafe_b64encode(
                hashlib.sha256(
                    ("local-channel:" + settings.SECRET_KEY).encode()
                ).digest()
            )
        )
    key = os.environ.get("STUDIO_CHANNEL_KEY")
    require(key, "Configure a dedicated channel encryption key")
    return Fernet(key)


def seal(s, grant, credentials):
    ref = uid()
    payload = pack(
        dict(
            t=s.t,
            b=s.b,
            ref=ref,
            account=grant["account"],
            channel=grant["channel"],
            credentials=credentials,
        )
    ).encode()
    db(
        "INSERT INTO channel_secret VALUES(%s,%s,%s,%s)",
        s.t,
        s.b,
        ref,
        cipher(grant["simulated"]).encrypt(payload),
    )
    return ref


def unlock(s, grant):
    ref = grant.get("reference")
    require(ref, "Reconnect this account")
    row = one(
        "SELECT secret FROM channel_secret WHERE t=%s AND b=%s AND id=%s", s.t, s.b, ref
    )
    try:
        data = json.loads(cipher(grant["simulated"]).decrypt(row["secret"]))
    except InvalidToken:
        raise ValueError("Channel key changed. Reconnect account.")
    check(
        (data["t"], data["b"], data["ref"], data["channel"], data["account"])
        == (s.t, s.b, ref, grant["channel"], grant["account"])
    )
    return data["credentials"]


def discard(s, grant):
    if grant.get("reference"):
        db(
            "DELETE FROM channel_secret WHERE t=%s AND b=%s AND id=%s",
            s.t,
            s.b,
            grant["reference"],
        )


class LinkedIn:
    def publish(self, send, account, caption, body):
        author = "urn:li:person:" + account
        image = send(
            "POST",
            "/rest/images?action=initializeUpload",
            {"initializeUploadRequest": {"owner": author}},
        )["value"]
        send("PUT", image["uploadUrl"], body)
        status = send("GET", "/rest/images/" + quote(image["image"], safe=""), None)
        require(status["status"] == "AVAILABLE", "LinkedIn image is processing")
        return send(
            "POST",
            "/rest/posts",
            dict(
                author=author,
                commentary=caption,
                visibility="CONNECTIONS",
                distribution=dict(feedDistribution="MAIN_FEED"),
                content=dict(media=dict(id=image["image"])),
                lifecycleState="PUBLISHED",
            ),
        )["x-restli-id"]


class Instagram:
    def publish(self, send, account, caption, body):
        # Only a test harness can supply an approved media URL.
        url = send("MEDIA", "approved-image", body)["url"]
        require(url.startswith("https://"))
        container = send(
            "POST", f"/{account}/media", dict(image_url=url, caption=caption)
        )["id"]
        require(
            send("GET", f"/{container}?fields=status_code", None)["status_code"]
            == "FINISHED",
            "Instagram container is processing",
        )
        return send("POST", f"/{account}/media_publish", dict(creation_id=container))[
            "id"
        ]


class Facebook:
    def publish(self, send, account, caption, body):
        return send(
            "POST",
            f"/{account}/photos",
            dict(source=body, caption=caption, published=False),
        )["id"]


class X:
    def publish(self, send, account, caption, body):
        media = send(
            "POST",
            "/2/media/upload",
            dict(
                media=base64.b64encode(body).decode(),
                media_category="tweet_image",
                media_type="image/png",
            ),
        )["data"]
        require(
            media.get("processing_info", {}).get("state", "succeeded") == "succeeded",
            "X media is processing",
        )
        return send(
            "POST", "/2/tweets", dict(text=caption, media=dict(media_ids=[media["id"]]))
        )["data"]["id"]


class YouTube:
    def publish(self, send, account, caption, body):
        session = send(
            "POST",
            "/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
            dict(
                snippet=dict(title=caption[:100], description=caption),
                status=dict(privacyStatus="private"),
            ),
        )["location"]
        for start in range(0, len(body), 262144):
            part = body[start : start + 262144]
            result = send(
                "PUT",
                session,
                {
                    "Content-Range": f"bytes {start}-{start + len(part) - 1}/{len(body)}",
                    "body": part,
                },
            )
            if start + len(part) < len(body):
                require(result["status"] == 308, "Unexpected upload status")
        return result["id"]


providers = {
    "LinkedIn": LinkedIn(),
    "Instagram": Instagram(),
    "Facebook": Facebook(),
    "X": X(),
    "YouTube": YouTube(),
}


def simulate(channel, account, caption, body):
    """Run the actual protocol builder against a closed local transport."""
    trace = []
    token = uid()

    def send(method, path, params):
        trace.append(dict(method=method, path=path))
        if method == "MEDIA":
            return dict(url="https://media.example.invalid/" + sha(body))
        if "initializeUpload" in path:
            return dict(
                value=dict(image="urn:li:image:" + token, uploadUrl="fixture/upload")
            )
        if method == "GET":
            return dict(status="AVAILABLE", status_code="FINISHED")
        if "uploadType=resumable" in path:
            return dict(location="fixture/session")
        if path == "/2/media/upload":
            return dict(data=dict(id=token))
        return {"id": token, "data": {"id": token}, "x-restli-id": token, "status": 308}

    result = providers[channel].publish(send, quote(account, safe=""), caption, body)
    return dict(externalId=result, requests=trace)
