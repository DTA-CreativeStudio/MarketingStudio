"""Local sample. Credentials are supplied by the calling process."""

import os
import json
import http.client
import sys


def request(path, body=None, key=None):
    c = http.client.HTTPConnection(
        "127.0.0.1", int(os.getenv("STUDIO_PORT", "8031")), timeout=15
    )
    headers = {
        "Authorization": "Bearer " + os.environ["STUDIO_TOKEN"],
        "Content-Type": "application/json",
        "Studio-Version": "v1",
    }
    if key:
        headers["Idempotency-Key"] = key
    try:
        c.request(
            "POST" if body else "GET",
            "/v1/developer/" + path,
            json.dumps(body) if body else None,
            headers,
        )
        r = c.getresponse()
        if r.status != 200:
            raise ValueError(r.status)
        return json.loads(r.read())
    finally:
        c.close()


if __name__ == "__main__":
    revision, key = sys.argv[1:]
    print(request("campaigns", dict(name="Sample draft"), key))
    job = request("renders", dict(revisionId=revision), key)
    print(request("renders?id=" + job["id"]))
