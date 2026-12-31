"""Paystack test adapter. Only verified references may change access."""

from .delivery import instant
from .paystack_adapter import authentic, verify_reference
import re
import os
import json
from datetime import datetime, UTC, timedelta
from urllib.parse import urlparse
import urllib3
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.db import transaction
from .core import uid, check, require, db, access, sha
from .records import Records
from .commerce import append, events, contract, lifecycle


def key():
    secret = os.getenv("PAYSTACK_TEST_SECRET", "")
    require(secret.startswith("sk_test_"), "Paystack test mode is not configured")
    return secret.encode()


def call(path, body=None):
    require(
        os.getenv("PAYSTACK_TEST_NETWORK") == "enabled",
        "Paystack network disabled. Local fixtures only.",
    )
    try:
        if path.startswith("transaction/verify/"):
            return verify_reference(key(), path.removeprefix("transaction/verify/"))
        r = urllib3.request(
            "POST" if body else "GET",
            "https://api.paystack.co/" + path,
            json=body,
            headers={"Authorization": "Bearer " + key().decode()},
            timeout=8,
            retries=False,
            redirect=False,
        )
        require(
            r.status == 200 and r.json()["status"] is True,
            "Paystack test request failed",
        )
        return r.json().get("data", {})
    except (urllib3.exceptions.HTTPError, TimeoutError, json.JSONDecodeError):
        raise ValueError("Unknown Paystack outcome. Verify before retry.")


def current(s, ref):
    row = next((r for r in events(s, "invoice") if r["ref"] == ref), None)
    check(row and row["b"] == s.b)
    return row["data"]


def totals(s):
    """Latest authoritative result per invoice, never a sum of webhook history."""
    by_currency = {}
    seen = set()
    for row in events(s, "invoice"):
        if row["b"] != s.b or row["ref"] in seen:
            continue
        seen.add(row["ref"])
        x = row["data"]
        item = by_currency.setdefault(
            x["currency"],
            dict(settled=0, provider=0, outstanding=0, credit=0, difference=0),
        )
        if x["state"] == "success":
            item["settled"] += x["amount"]
            item["provider"] += x.get("providerAmount", 0)
        elif x["state"] == "exception":
            item["provider"] += x.get("providerAmount", 0)
        elif x["state"] == "credit":
            item["credit"] -= x["amount"]
        elif x["state"] not in ("refunded", "reversed", "cancelled"):
            item["outstanding"] += x["amount"]
        item["difference"] = item["provider"] - item["settled"]
    return by_currency


def latest_order(s):
    # Use verified renewal time, never the order in which notifications arrived.
    orders = events(s, "order")
    return max(
        orders,
        key=lambda r: (
            instant(r["data"]["renewalAt"])
            if r["data"].get("renewalAt")
            else r["created"],
            r["ref"],
        ),
    )["ref"]


def sync(s, ref, verified=None):
    x = current(s, ref)
    verified = verified or call("transaction/verify/" + ref)
    require(
        verified["domain"] == "test" and verified["reference"] == ref,
        "Unverified transaction",
    )
    state = verified["status"]
    if verified["amount"] != x["amount"] or verified["currency"] != x["currency"]:
        state = "exception"
    if x["state"] in ("refund pending", "disputed") and state == "success":
        return dict(state=x["state"])
    if (
        state == x["state"]
        or x["state"] in ("reversed", "refunded")
        or (
            x["state"] == "success"
            and state in ("pending", "failed", "abandoned", "cancelled")
        )
    ):
        return dict(state=x["state"])
    append(s, "invoice", ref, x | dict(state=state, providerAmount=verified["amount"]))
    newest = latest_order(s)
    access_kind = (
        "deferredAccess"
        if lifecycle(s) in ("suspended", "export requested")
        else "lifecycle"
    )
    if (
        newest == ref
        and contract(s)["version"] == x["version"]
        and lifecycle(s) != "closed"
    ):
        if state == "success":
            plan = contract(s)
            if plan["version"] == x["version"]:
                append(s, access_kind, ref, dict(state="active", until=plan.get("to")))
        elif state == "failed":
            append(
                s,
                access_kind,
                ref,
                dict(
                    state="grace",
                    until=(datetime.now(UTC) + timedelta(days=3)).isoformat(),
                ),
            )
        elif state in ("reversed", "refunded", "disputed", "cancelled"):
            append(s, access_kind, ref, dict(state="restricted"))
    if state not in ("success", "pending"):
        append(s, "exception", ref, dict(state=state))
    return dict(state=state)


def finance(s, d):
    op = d["op"]
    if op == "resolveException":
        require(d["reason"].strip())
        item = next(
            (
                r
                for r in events(s, "exception")
                if r["seq"] == d["seq"] and r["b"] == s.b
            ),
            None,
        )
        require(
            item
            and not any(r["ref"] == str(item["seq"]) for r in events(s, "resolution"))
        )
        return append(s, "resolution", str(item["seq"]), dict(note=d["reason"][:300]))
    if op == "invoice":
        plan = contract(s)
        orders = events(s, "order")
        matching = [
            r
            for r in orders
            if not r["data"].get("renewalOf")
            and r["data"]["currency"] == plan["currency"]
        ]
        cutoff = matching[0]["seq"] if matching else 0
        # A contract version pays its base fee once, subsequent invoices
        # collect only newly settled operations in the same currency.
        base = (
            0
            if any(r["data"]["version"] == plan["version"] for r in matching)
            else plan.get("subscription", 0)
        )
        usage = sum(
            r["data"]["price"]
            for r in events(s, "usage")
            if r["seq"] > cutoff and r["data"]["currency"] == plan["currency"]
        )
        if (
            not base
            and not usage
            and matching
            and matching[0]["b"] == s.b
            and matching[0]["data"]["version"] == plan["version"]
        ):
            return dict(id=matching[0]["ref"], **current(s, matching[0]["ref"]))
        ref = uid()
        x = dict(
            state="credit" if base + usage < 0 else "open",
            currency=plan["currency"],
            usage=usage,
            amount=base + usage,
            version=plan["version"],
            enterprise=plan.get("enterprise", False),
            illustrative=True,
        )
        append(s, "order", ref, x)
        append(s, "invoice", ref, x)
        return dict(id=ref, **x)
    require(
        op
        in (
            "checkout",
            "sync",
            "refund",
            "cancelSubscription",
            "subscription",
            "enterpriseInvoice",
        )
    )
    ref = d["id"]
    x = current(s, ref)
    if op == "enterpriseInvoice":
        require(
            x["state"] == "open"
            and x["enterprise"]
            and x["amount"] > 0
            and re.fullmatch(r"CUS_[A-Za-z0-9]+", d["customer"])
        )
        require(
            os.getenv("PAYSTACK_TEST_CUSTOMER") == d["customer"],
            "Use the configured test customer",
        )
        data = call(
            "paymentrequest",
            dict(
                customer=d["customer"],
                amount=x["amount"],
                currency=x["currency"],
                description="Illustrative enterprise invoice " + ref,
                send_notification=False,
                draft=True,
            ),
        )
        require(data.get("request_code"))
        append(
            s,
            "invoice",
            ref,
            x | dict(state="draft", processorInvoice=data["request_code"]),
        )
        return dict(id=ref, state="draft")
    if op == "sync":
        return sync(s, ref)
    if op in ("subscription", "cancelSubscription"):
        # A subscription code by itself never conveys authority.
        require(
            x["state"] == "success"
            and x.get("processorPlan")
            and re.fullmatch(r"SUB_[A-Za-z0-9]+", d["code"])
        )
        verified = call("transaction/verify/" + ref)
        sub = call("subscription/" + d["code"])
        require(
            verified["domain"] == "test"
            and verified["reference"] == ref
            and verified["status"] == "success"
        )
        check(
            sub["customer"]["customer_code"] == verified["customer"]["customer_code"]
            and sub["plan"]["plan_code"] == x["processorPlan"]
            and sub["subscription_code"] == d["code"]
        )
        alias = next(
            (a for a in events(s, "paymentAlias") if a["ref"] == d["code"]), None
        )
        if alias:
            check(alias["data"]["invoice"] == ref and alias["b"] == s.b)
        else:
            append(s, "paymentAlias", d["code"], dict(invoice=ref))
        status = sub["status"]
        if op == "cancelSubscription" and status == "active":
            call("subscription/disable", dict(code=d["code"], token=sub["email_token"]))
            status = "non-renewing"
        append(s, "subscription", ref, dict(status=status, version=x["version"]))
        return dict(state=status)
    if op == "refund":
        require(x["state"] == "success")
        try:
            call("refund", dict(transaction=ref, amount=x["amount"]))
        except ValueError as exc:
            if "Unknown Paystack" not in str(exc):
                raise
            append(s, "exception", ref, dict(state="unknown refund"))
            append(s, "invoice", ref, x | dict(state="refund pending"))
            return dict(state="refund pending")
        append(s, "invoice", ref, x | dict(state="refund pending"))
        return dict(state="refund pending")
    require(x["state"] == "open" and x["amount"] > 0)
    request = dict(
        email=d["email"], amount=x["amount"], currency=x["currency"], reference=ref
    )
    if d.get("recurring"):
        code = os.getenv("PAYSTACK_TEST_PLAN", "")
        require(
            re.fullmatch("PLN_[A-Za-z0-9]+", code) and not x["usage"],
            "Configure an isolated test plan and settle usage separately",
        )
        plan = call("plan/" + code)
        require(
            plan["amount"] == x["amount"]
            and plan["currency"] == x["currency"]
            and plan["plan_code"] == code,
            "Test plan mismatch",
        )
        request["plan"] = code
        x["processorPlan"] = code
    try:
        data = call("transaction/initialize", request)
    except ValueError as exc:
        if "Unknown Paystack" not in str(exc):
            raise
        append(s, "invoice", ref, x | dict(state="unknown"))
        append(s, "exception", ref, dict(state="unknown checkout"))
        return dict(id=ref, state="unknown")
    url = urlparse(data["authorization_url"])
    require(
        url.scheme == "https"
        and url.netloc == "checkout.paystack.com"
        and data["reference"] == ref
    )
    append(s, "invoice", ref, x | dict(state="pending"))
    return dict(id=ref, url=url.geturl())


def reconcile_event(s, event, ref, code, data):
    """Map renewal references only after verifying the subscription and customer."""
    tx = None
    order = next((r for r in events(s, "order") if r["ref"] == ref), None)
    if not order:
        alias = next(
            (
                r
                for r in events(s, "paymentAlias")
                if r["ref"] == code and r["b"] == s.b
            ),
            None,
        )
        check(alias)
        origin = alias["data"]["invoice"]
        base = current(s, origin)
        require(re.fullmatch("SUB_[A-Za-z0-9]+", code))
        sub = call("subscription/" + code)
        check(
            sub["subscription_code"] == code
            and sub["plan"]["plan_code"] == base["processorPlan"]
        )
        if not ref or ref == code:
            append(
                s,
                "subscription",
                origin,
                dict(status=sub["status"], version=base["version"]),
            )
            if sub["status"] in ("attention", "cancelled", "disabled"):
                append(s, "exception", origin, dict(state=sub["status"]))
            return
        require(re.fullmatch(r"[A-Za-z0-9.=\-]{1,150}", ref))
        tx = call("transaction/verify/" + ref)
        check(
            tx["domain"] == "test"
            and tx["reference"] == ref
            and tx["customer"]["customer_code"] == sub["customer"]["customer_code"]
        )
        require(
            tx.get("plan") == base["processorPlan"]
            or (tx.get("plan_object") or {}).get("plan_code") == base["processorPlan"]
        )
        created = instant(tx["created_at"])
        require(
            created <= datetime.now(UTC) + timedelta(minutes=5), "Invalid renewal date"
        )
        x = base | dict(
            state="pending", renewalOf=origin, renewalAt=created.isoformat(), usage=0
        )
        append(s, "order", ref, x)
        append(s, "invoice", ref, x)
    if event.startswith("charge.dispute"):
        require(type(data["id"]) is int)
        dispute = call("dispute/" + str(data["id"]))
        check(dispute["transaction"]["reference"] == ref)
        if dispute["status"] != "resolved":
            item = current(s, ref)
            append(s, "exception", ref, dict(state="disputed"))
            append(s, "invoice", ref, item | dict(state="disputed"))
            if (
                latest_order(s) == ref
                and lifecycle(s) != "closed"
                and contract(s)["version"] == item["version"]
            ):
                kind = (
                    "deferredAccess"
                    if lifecycle(s) in ("suspended", "export requested")
                    else "lifecycle"
                )
                append(s, kind, ref, dict(state="restricted"))
            return
        current_item = current(s, ref)
        if current_item["state"] == "disputed":
            append(s, "invoice", ref, current_item | dict(state="resolution pending"))
    sync(s, ref, tx)


@csrf_exempt
def callback(req):
    # Never store raw notification data or trust its status as authoritative.
    if req.method != "POST" or not os.getenv("PAYSTACK_TEST_SECRET", "").startswith(
        "sk_test_"
    ):
        return HttpResponse(status=403)
    if not authentic(req.headers, req.body, key()):
        return HttpResponse(status=401)
    try:
        payload = json.loads(req.body)
        require(
            isinstance(payload, dict)
            and isinstance(payload.get("data"), dict)
            and isinstance(payload.get("event", ""), str)
        )
        data = payload["data"]
        event = payload.get("event", "")
        tx = data.get("transaction") or {}
        sub = data.get("subscription") or {}
        if not isinstance(tx, dict):
            tx = {}
        if not isinstance(sub, dict):
            sub = {}
        ref = (
            tx.get("reference")
            or data.get("transaction_reference")
            or data.get("reference")
        )
        code = sub.get("subscription_code") or data.get("subscription_code")
        require(
            bool(ref or code)
            and (
                ref is None
                or (
                    isinstance(ref, str)
                    and re.fullmatch(r"[A-Za-z0-9.=\-]{1,150}", ref)
                )
            )
            and (
                code is None
                or (
                    isinstance(code, str)
                    and re.fullmatch("SUB_[A-Za-z0-9]{1,140}", code)
                )
            )
        )
        with transaction.atomic():
            rows = db("SELECT * FROM invoice_scope(%s)", ref)
            if not rows and code:
                rows = db("SELECT * FROM invoice_scope(%s)", code)
            if not rows:
                return HttpResponse(status=404)
            t, b, user = rows[0].values()
            db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
            s = Records(t, b, user, *access(t, b, user))
            check(s.role == "owner" and not s.private)
            fingerprint = sha(req.body)
            if not any(r["ref"] == fingerprint for r in events(s, "callback")):
                reconcile_event(s, event, ref, code, data)
                append(s, "callback", fingerprint, dict(invoice=ref, event=event[:80]))
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)
    return HttpResponse(status=200)
