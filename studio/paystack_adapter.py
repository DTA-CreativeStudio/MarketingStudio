"""The official server SDK verifies the transaction. Validate the envelope
first, using the provider's timestamped webhook protocol on the exact bytes.
"""

import hmac
import os
import re
import time
import urllib3
from paystack.api_client import ApiClient
from paystack.api.transaction_ import Transaction
from paystack.rest import RESTResponse
from .core import require


class TestClient(ApiClient):
    def request(self, method, url, **options):
        require(
            method == "GET"
            and url.startswith("https://api.paystack.co/transaction/verify/")
        )
        res = urllib3.request(
            method,
            url,
            headers=options["headers"],
            timeout=8,
            retries=False,
            redirect=False,
        )
        require(res.status == 200, "Transaction verification failed")
        return RESTResponse(res)


def verify_reference(secret, ref):
    require(
        secret.startswith(b"sk_test_") and re.fullmatch(r"[A-Za-z0-9.=\-]{1,150}", ref)
    )
    client = TestClient()
    client.configuration.api_key = secret.decode()

    # The SDK's classmethod constructs a fresh client by default. Bind this
    # request's client without changing the process-wide API key.
    class ScopedTransaction(Transaction):
        def __init__(self):
            super().__init__(api_client=client)

    result = ScopedTransaction.verify(ref)
    require(
        result.status is True and isinstance(result.data, dict),
        "Invalid processor response",
    )
    return result.data


def authentic(headers, body, api_secret):
    signing = os.getenv("PAYSTACK_TEST_WEBHOOK_SECRET", "")
    header = headers.get("Paystack-Signature", "")
    if signing or header:
        if not signing.startswith("whsec_") or not header.isascii():
            return False
        fields = [field.strip().partition("=") for field in header.split(",")]
        stamps = [v for k, _, v in fields if k == "t"]
        if (
            len(stamps) != 1
            or not re.fullmatch("[0-9]{1,12}", stamps[0])
            or abs(int(time.time()) - int(stamps[0])) > 300
        ):
            return False
        expected = hmac.digest(
            signing.encode(), stamps[0].encode() + b"." + body, "sha512"
        ).hex()
        return any(
            hmac.compare_digest(expected, v.partition(":")[2])
            for k, _, v in fields
            if k == "v1" and re.fullmatch(r"whk_[a-zA-Z0-9]+:[0-9a-f]{128}", v)
        )
    legacy = headers.get("x-paystack-signature", "")
    return legacy.isascii() and hmac.compare_digest(
        hmac.digest(api_secret, body, "sha512").hex(), legacy
    )
