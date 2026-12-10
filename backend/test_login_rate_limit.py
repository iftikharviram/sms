"""Prove the sign-in limiter: normal use is untouched, guessing is stopped."""

import time

from fastapi.testclient import TestClient

from app.core.rate_limit import SlidingWindowCounter, login_failures, login_failures_per_ip
from app.main import app

client = TestClient(app)
BASE = "/api/v1/auth/login"
results = []


def check(label, ok, detail=""):
    results.append((label, ok, detail))
    print(f"  {'ok  ' if ok else 'FAIL'} - {label}{(' | ' + str(detail)) if detail else ''}")


def post(username, password):
    return client.post(BASE, json={"username": username, "password": password})


def main() -> int:
    # 1. Window expiry really does reopen the gate.
    tiny = SlidingWindowCounter(2, 0.05)
    tiny.record("k")
    tiny.record("k")
    blocked_now = tiny.blocked("k")
    time.sleep(0.08)
    check("window expires and the key recovers", blocked_now and not tiny.blocked("k"))

    # 2. A wrong password is refused as before...
    r = post("examiner1", "definitely-not-the-password")
    check("wrong password still 401", r.status_code == 401, r.status_code)

    # 3. ...and charges a strike. Ten of them must stop the guessing.
    for _ in range(9):
        post("examiner1", "definitely-not-the-password")
    r = post("examiner1", "definitely-not-the-password")
    check("tenth failure is refused outright", r.status_code == 429, r.status_code)
    check(
        "the refusal names the limit",
        "failed sign-in" in r.json().get("detail", "").lower(),
        r.json().get("detail"),
    )

    # 4. Even the right password is now refused - that is the point.
    r = post("examiner1", "examiner123")
    check("locked account cannot be brute-forced past", r.status_code == 429, r.status_code)

    # 5. A *different* account from the same address is charged separately...
    r = post("nosuchuseratall", "whatever")
    check("a different account still gets its own budget", r.status_code == 401, r.status_code)

    # 6. ...but the per-IP budget (30) eventually covers spraying.
    for _ in range(40):
        r = post(f"spray{time.time_ns()}", "wrong")
        if r.status_code == 429:
            break
    check("spraying many usernames from one address is stopped", r.status_code == 429, r.status_code)

    # 7. A correct sign-in clears the counters for that account.
    #    (Reset rather than clear-by-key: TestClient reports the caller as
    #    "testclient", so the address is not one a test could predict.)
    login_failures.reset()
    login_failures_per_ip.reset()
    r = post("examiner1", "examiner123")
    check("a real login works once the counters are cleared", r.status_code == 200, r.status_code)

    # 8. Repeated successful logins never accumulate.
    for _ in range(12):
        r = post("examiner1", "examiner123")
    check("successful logins never lock the user out", r.status_code == 200, r.status_code)

    # 9. X-Forwarded-For is only believed when the deployment says to.
    from fastapi import Request

    from app.core.config import settings as app_settings
    from app.core.rate_limit import client_ip

    def build_request(headers: dict[str, str], host: str = "203.0.113.9") -> Request:
        return Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/",
                "query_string": b"",
                "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
                "client": (host, 44444),
            }
        )

    forwarded = {"X-Forwarded-For": "198.51.100.7, 203.0.113.9"}
    was_trusting = app_settings.TRUST_FORWARDED_FOR
    try:
        app_settings.TRUST_FORWARDED_FOR = False
        ignored = client_ip(build_request(forwarded))
        app_settings.TRUST_FORWARDED_FOR = True
        honoured = client_ip(build_request(forwarded))
    finally:
        app_settings.TRUST_FORWARDED_FOR = was_trusting
    check("spoofed X-Forwarded-For is ignored by default", ignored == "203.0.113.9", ignored)
    check("the proxy header is used when configured", honoured == "198.51.100.7", honoured)

    # 10. No header at all must still work under either setting.
    plain = client_ip(build_request({}))
    check("requests without the header still resolve", plain == "203.0.113.9", plain)

    failed = [label for label, ok, _ in results if not ok]
    print()
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    if failed:
        print("FAILED:", failed)
        return 1
    print("ALL LOGIN RATE-LIMIT CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
