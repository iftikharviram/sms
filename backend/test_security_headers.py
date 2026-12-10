"""The hardening headers and the CORS allowlist.

Two things are being pinned down here: that every response carries the
defensive headers (nosniff, frame denial, ...) and that CORS names only the
origins the app is actually served from - the wildcard-plus-credentials
combination this replaced is both invalid and, once cookies exist, a hole.
"""

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

client = TestClient(app)
BASE = "/api/v1"
results = []


def check(label, ok, detail=""):
    results.append((label, ok, detail))
    print(f"  {'ok  ' if ok else 'FAIL'} - {label}{(' | ' + str(detail)) if detail else ''}")


def main() -> int:
    print("\n== 1. every response is hardened ==")
    r = client.get("/health")
    check("health answers", r.status_code == 200, r.status_code)
    for header, expected in (
        ("x-content-type-options", "nosniff"),
        ("x-frame-options", "DENY"),
        ("x-permitted-cross-domain-policies", "none"),
        ("cross-origin-opener-policy", "same-origin"),
    ):
        actual = r.headers.get(header)
        check(f"{header} = {expected}", actual == expected, actual)

    # Permissions-Policy is a list; just prove the dangerous features are off.
    pp = r.headers.get("permissions-policy", "")
    for feature in ("camera", "microphone", "geolocation"):
        check(f"permissions-policy disables {feature}", f"{feature}=()" in pp, pp)

    # No TLS here, so HSTS would be meaningless (and browsers ignore it).
    check("no HSTS over plain http", "strict-transport-security" not in r.headers)

    # The refusal path must be hardened too - errors are the interesting ones.
    r = client.get(f"{BASE}/exams/")
    check(
        "unauthorised response still carries the headers",
        r.headers.get("x-content-type-options") == "nosniff",
        r.status_code,
    )

    print("\n== 2. CORS allows the real origins only ==")
    allowed = settings.cors_origins[0]
    r = client.get("/health", headers={"Origin": allowed})
    check(
        "a configured origin is echoed",
        r.headers.get("access-control-allow-origin") == allowed,
        r.headers.get("access-control-allow-origin"),
    )
    check(
        "credentials are not granted",
        "access-control-allow-credentials" not in r.headers,
        r.headers.get("access-control-allow-credentials"),
    )

    r = client.get("/health", headers={"Origin": "https://attacker.example"})
    check(
        "an unknown origin gets nothing",
        "access-control-allow-origin" not in r.headers,
        r.headers.get("access-control-allow-origin"),
    )

    r = client.options(
        f"{BASE}/exams/",
        headers={
            "Origin": allowed,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    check("preflight for a configured origin passes", r.status_code == 200, r.status_code)
    check(
        "preflight allows the bearer header",
        "authorization" in r.headers.get("access-control-allow-headers", "").lower(),
        r.headers.get("access-control-allow-headers"),
    )

    r = client.options(
        f"{BASE}/exams/",
        headers={
            "Origin": "https://attacker.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    check("preflight for an unknown origin is refused", r.status_code >= 400, r.status_code)

    print("\n== 3. the list is configurable ==")
    check(
        "origins come from settings",
        settings.cors_origins == [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
        settings.cors_origins,
    )

    failed = [label for label, ok, _ in results if not ok]
    print()
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    if failed:
        print("FAILED:", failed)
        return 1
    print("ALL SECURITY-HEADER CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
