"""Synthetic, disposable queue drain. Never contacts a provider."""

from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from pathlib import Path
import json
import os
import tracemalloc
import statistics
from django.test import TransactionTestCase, Client, override_settings
from django.db import connections
from studio import tests
from studio.core import uid, one
from worker import process
from threading import Lock


def resident_peak():
    if os.name != "nt":
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    import ctypes as c

    class Counters(c.Structure):
        _fields_ = [
            ("size", c.c_ulong),
            ("faults", c.c_ulong),
            ("peak", c.c_size_t),
            ("rest", c.c_size_t * 7),
        ]

    counters = Counters()
    counters.size = c.sizeof(counters)
    if not c.windll.psapi.GetProcessMemoryInfo(
        c.c_void_p(-1), c.byref(counters), counters.size
    ):
        raise c.WinError()
    return counters.peak


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Capacity(TransactionTestCase):
    setUp, login, get, post, event, _fixture_teardown = (
        tests.Flow.setUp,
        tests.Flow.login,
        tests.Flow.get,
        tests.Flow.post,
        tests.Flow.event,
        tests.Flow._fixture_teardown,
    )

    def test_drain(self):
        size = int(os.getenv("STUDIO_SAMPLES", "12"))
        self.assertTrue(8 <= size <= 128)
        clients = [self.c]
        head = self.get("state")["projects"][0]["head"]
        self.login("owner")
        self.post("scopes", self.get("scopes")["choices"][-1])
        clients.append(self.c)
        results = []
        completed = []
        lock = Lock()

        def mixed():
            from PIL import Image
            from studio.test_media import movie
            from studio.motion import timeline
            import io

            c = Client()
            c.cookies = clients[0].cookies.copy()

            def post(route, body):
                response = c.post("/v1/" + route, body, content_type="application/json")
                self.assertEqual(response.status_code, 200, response.content[:150])
                return response.json()

            try:
                start = perf_counter()
                rights = c.get("/v1/state").json()["assets"][0]["rights"]
                a = post("assets", dict(name="Load sample", rights=rights))
                buf = io.BytesIO()
                Image.frombytes("RGB", (1400, 1400), os.urandom(5880000)).save(
                    buf, "PNG"
                )
                self.assertEqual(
                    c.post(
                        "/v1/assets/" + a["id"] + "/upload",
                        buf.getvalue(),
                        content_type="application/octet-stream",
                    ).status_code,
                    200,
                )
                brief = post(
                    "production",
                    dict(
                        op="brief",
                        form="guided",
                        scope="batch",
                        mode="manual",
                        limit=20,
                        risk="high",
                        constraints="offline",
                        rights="licensed",
                        success="responses",
                        csv="objective,audience,channel\n" + "Test,Ops,X\n" * 18,
                    ),
                )
                post(
                    "production",
                    dict(op="process", id=brief["id"], base=1, rows=list(range(1, 19))),
                )
                movie_bytes = timeline(
                    None,
                    movie(),
                    {"clip": Image.new("RGB", (160, 160), "red")},
                    "mp4",
                    lambda: None,
                )
                results.append(
                    dict(
                        seconds=perf_counter() - start,
                        uploadBytes=buf.tell(),
                        batchRows=18,
                        mediaBytes=len(movie_bytes),
                    )
                )
            finally:
                connections.close_all()

        def submit(i):
            try:
                c = Client()
                c.cookies = clients[i % 4 == 0].cookies.copy()
                start = perf_counter()
                payload = dict(kind="thumbnail", idempotencyKey=uid())
                if i % 4 == 1:
                    payload.update(kind="render", revisionId=head)
                j = c.post("/v1/jobs", payload, content_type="application/json").json()
                return self.event(j), perf_counter() - start
            finally:
                connections.close_all()

        def drain(event):
            try:
                done = process(event)
                if done:
                    with lock:
                        completed.append(event["tenantId"])
                return done
            finally:
                connections.close_all()

        tracemalloc.start()
        try:
            with ThreadPoolExecutor(4) as pool:
                mix = pool.submit(mixed)
                jobs, secs = zip(*pool.map(submit, range(size)))
                start = perf_counter()
                # A refused claim is backpressure. Redeliver unacknowledged events
                # in rounds so waiting tenants still receive their next turn.
                waiting = list(jobs)
                retries = 0
                for _ in range(size):
                    waiting = [
                        event
                        for event, done in zip(waiting, pool.map(drain, waiting))
                        if not done
                    ]
                    if not waiting:
                        break
                    retries += len(waiting)
                elapsed = perf_counter() - start
                mix.result()
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        report = dict(
            n=size,
            mixed=results,
            peakProcessBytes=resident_peak(),
            paidCost=0,
            firstCompletionRanks=sorted(completed.index(t) + 1 for t in set(completed)),
            failedJourneys=[r["jobId"] for r in waiting],
            threads=4,
            retries=retries,
            peakPythonBytes=peak,
            p50=statistics.median(secs),
            p95=statistics.quantiles(secs, n=100, method="inclusive")[94],
            drainSeconds=elapsed,
            errorRate=len(waiting) / size,
            **one(
                "SELECT count(DISTINCT t) AS tenants,count(*) FILTER(WHERE state!='succeeded') AS unfinished FROM job"
            ),
        )
        Path(".local").mkdir(exist_ok=True)
        Path(".local/capacity.json").write_text(json.dumps(report, indent=2))
        self.assertEqual(len(report["firstCompletionRanks"]), 2)
        self.assertLessEqual(max(report["firstCompletionRanks"]), max(8, size // 2))
        self.assertEqual(
            (report["tenants"], report["unfinished"], report["errorRate"]), (2, 0, 0)
        )
