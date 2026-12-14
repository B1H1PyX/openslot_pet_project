"""E2E smoke check: public pages + /health + /ready must answer 200.

Also enforces RELEASE VPS content gates when checkable over HTTP:
  - /pricing: no Start forever / «0 грн назавжди»
  - / and /use-cases/shops: shops «скоро»

    python scripts/smoke.py                       # against http://127.0.0.1:8000
    python scripts/smoke.py https://your-domain   # against a deployment

Also prints a reminder to confirm platform support is online
(SUPPORT_BOT_TOKEN / SUPPORT_BOT_USERNAME → /contacts Telegram link).
See docs/RELEASE.md § VPS smoke gate.
"""

from __future__ import annotations

import json
import re
import sys

import httpx

# Public pages plus probes. Authenticated areas (/app, /admin) correctly
# redirect to /auth/login when signed out, so they are checked separately.
PUBLIC_PATHS = [
    "/",
    "/pricing",
    "/use-cases",
    "/use-cases/masters",
    "/use-cases/shops",
    "/about",
    "/contacts",
    "/migrate",
    "/health",
    "/ready",
    "/auth/login",
    "/auth/register",
]

REDIRECTING_PATHS = ["/app", "/admin"]

# Forbidden copy on public /pricing (Start forever / free forever framing).
PRICING_FORBIDDEN = (
    "0 грн назавжди",
    "назавжди",
    "Start",
)


def _check_health_payload(path: str, text: str, failed: list[str]) -> None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        failed.append(f"{path}: expected JSON, got parse error {exc!r}")
        return
    if path == "/health" and data.get("status") != "ok":
        failed.append(f"{path}: expected status=ok, got {data!r}")
    if path == "/ready":
        if data.get("status") != "ready":
            failed.append(f"{path}: expected status=ready, got {data!r}")
        if data.get("database") != "ok":
            failed.append(f"{path}: expected database=ok, got {data!r}")


def _check_pricing_body(body: str, failed: list[str]) -> None:
    for needle in PRICING_FORBIDDEN:
        if needle in body:
            failed.append(f"/pricing: forbidden copy found: {needle!r}")
    # Floor from RELEASE: min_price_uah ≥ 199 as «від N грн».
    if not re.search(r"від\s+\d{3,}\s*грн", body):
        failed.append("/pricing: missing min_price floor copy (expected від N грн ≥199)")


def _check_shops_soon(path: str, body: str, failed: list[str]) -> None:
    if "скоро" not in body:
        failed.append(f"{path}: expected «скоро» for shops/HoReCa gate")
    if path == "/":
        if 'href="/use-cases/shops"' not in body:
            failed.append("/: missing /use-cases/shops door link")
        if "mkt-v2-door-soon" not in body:
            idx = body.find('href="/use-cases/shops"')
            window = body[idx : idx + 800] if idx >= 0 else ""
            if "скоро" not in window:
                failed.append("/: shops door missing «скоро» nearby")
    if path == "/use-cases/shops":
        if 'data-cta-ready="true"' in body:
            failed.append("/use-cases/shops: cta_ready must stay false (скоро)")
        if 'data-cta-ready="false"' not in body:
            failed.append("/use-cases/shops: expected data-cta-ready=false")


def main() -> int:
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
    failed: list[str] = []
    bodies: dict[str, str] = {}

    with httpx.Client(timeout=15, follow_redirects=False) as client:
        for path in PUBLIC_PATHS:
            try:
                r = client.get(base + path)
                status = r.status_code
                text = r.text
            except Exception as exc:  # noqa: BLE001 - report, do not crash the run
                failed.append(f"{path}: {exc!r}")
                continue
            print(f"{status} {path}")
            if status != 200:
                failed.append(f"{path}: expected 200, got {status}")
                continue
            bodies[path] = text
            if path in ("/health", "/ready"):
                _check_health_payload(path, text, failed)

        for path in REDIRECTING_PATHS:
            try:
                r = client.get(base + path)
            except Exception as exc:  # noqa: BLE001
                failed.append(f"{path}: {exc!r}")
                continue
            print(f"{r.status_code} {path} -> {r.headers.get('location', '')}")
            if r.status_code not in (200, 302):
                failed.append(f"{path}: expected 200 or 302, got {r.status_code}")

    if "/pricing" in bodies:
        _check_pricing_body(bodies["/pricing"], failed)
        print("content /pricing: no Start forever / назавжди")
    if "/" in bodies:
        _check_shops_soon("/", bodies["/"], failed)
        print("content /: shops «скоро»")
    if "/use-cases/shops" in bodies:
        _check_shops_soon("/use-cases/shops", bodies["/use-cases/shops"], failed)
        print("content /use-cases/shops: «скоро»")

    print()
    print("Support online check (manual):")
    print(f"  1) Open {base}/contacts — Telegram link must open the support bot.")
    print("  2) .env has SUPPORT_BOT_TOKEN + SUPPORT_BOT_USERNAME; /admin shows support online.")
    print("  3) Tenant bots: paste BotFather token in /app/bot (not in .env).")
    print("Hard-stop reminder (RELEASE): DEBUG=false, POSTGRES_PASSWORD, ADMIN_EMAILS,")
    print("  SUPPORT_BOT_*, https BASE_URL, no --scale api|bot>1.")

    if failed:
        print("\nFAILED:")
        for line in failed:
            print(f"  - {line}")
        return 1

    print("\nAll smoke checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
