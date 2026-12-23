#!/usr/bin/env python3
"""Run HTTP smoke checks against UAT after deploying a remediation candidate."""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def check_url(url: str, timeout: int = 12, retries: int = 3) -> tuple[bool, int, float, str]:
    last_err = ""
    for attempt in range(1, retries + 1):
        start = time.monotonic()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "codexrelic-uat-smoke/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                elapsed_ms = (time.monotonic() - start) * 1000
                body = resp.read(2048).decode("utf-8", errors="ignore")
                if url.endswith("/api/cves"):
                    json.loads(body)  # Validate JSON health
                return (200 <= resp.status < 400), resp.status, elapsed_ms, "OK"
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_err = str(exc)
            if attempt < retries:
                time.sleep(3)
    return False, 0, 0.0, last_err


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify UAT endpoints are healthy.")
    parser.add_argument("--config", default="automation/08-auto-vuln-remediation/config.json")
    parser.add_argument("--base-url", help="Override UAT base URL from config.")
    parser.add_argument("--out-json", default="uat-smoke-report.json")
    args = parser.parse_args()

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    base_url = (args.base_url or config["uat_base_url"]).rstrip("/")
    paths = config.get("uat_health_paths", ["/"])

    results = []
    all_ok = True
    for p in paths:
        url = f"{base_url}{p}"
        ok, status, ms, msg = check_url(url)
        results.append({"url": url, "ok": ok, "status": status, "latency_ms": round(ms, 1), "detail": msg})
        state = "PASS" if ok else "FAIL"
        print(f"[{state}] {url} (status={status}, {ms:.0f}ms) {msg}")
        if not ok:
            all_ok = False

    Path(args.out_json).write_text(json.dumps({"base_url": base_url, "healthy": all_ok, "checks": results}, indent=2) + "\n", encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
