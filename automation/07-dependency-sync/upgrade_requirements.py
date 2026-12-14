#!/usr/bin/env python3
"""Check PyPI for newer stable releases of packages in src/requirements.txt and upgrade them."""

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

REQ_LINE_RE = re.compile(r"^([A-Za-z0-9_.-]+)(\[[A-Za-z0-9_,.-]+\])?\s*>=\s*([0-9]+(?:\.[0-9]+)*)$")
PRERELEASE_RE = re.compile(r"(a|b|rc|dev|alpha|beta)\d*", re.IGNORECASE)


def parse_ver_tuple(ver_str: str) -> tuple[int, ...]:
    return tuple(int(p) for p in ver_str.split(".") if p.isdigit())


def fetch_latest_stable_version(pkg_name: str, timeout: int = 10) -> str | None:
    """Query PyPI JSON API and return the latest stable release version."""
    url = f"https://pypi.org/pypi/{pkg_name}/json"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "CodexRelic-DepSync/1.0 (+https://codexrelic.com)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    info_ver = payload.get("info", {}).get("version", "")
    if info_ver and not PRERELEASE_RE.search(info_ver) and all(p.isdigit() for p in info_ver.split(".")):
        return info_ver

    # Fallback: scan releases for highest numeric stable version
    stable_versions = []
    for ver in payload.get("releases", {}).keys():
        if not PRERELEASE_RE.search(ver) and all(p.isdigit() for p in ver.split(".")):
            stable_versions.append(ver)

    if not stable_versions:
        return None
    return max(stable_versions, key=parse_ver_tuple)


def upgrade_requirements(req_path: Path, dry_run: bool = False) -> list[tuple[str, str, str]]:
    """Upgrade >= constraints in req_path to latest stable PyPI versions. Returns list of upgrades."""
    lines = req_path.read_text(encoding="utf-8").splitlines()
    new_lines: list[str] = []
    upgrades: list[tuple[str, str, str]] = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            new_lines.append(line)
            continue

        match = REQ_LINE_RE.match(stripped)
        if not match:
            new_lines.append(line)
            continue

        pkg, extras, current_ver = match.group(1), match.group(2) or "", match.group(3)
        try:
            latest_ver = fetch_latest_stable_version(pkg)
        except Exception as exc:
            print(f"[WARN] Could not check {pkg}: {exc}", file=sys.stderr)
            new_lines.append(line)
            continue

        if latest_ver and parse_ver_tuple(latest_ver) > parse_ver_tuple(current_ver):
            upgrades.append((pkg, current_ver, latest_ver))
            new_lines.append(f"{pkg}{extras}>={latest_ver}")
        else:
            new_lines.append(line)

    if upgrades and not dry_run:
        req_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    return upgrades


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    req_path = Path(sys.argv[1]) if len(sys.argv) > 1 else repo_root / "src" / "requirements.txt"
    dry_run = "--dry-run" in sys.argv

    if not req_path.exists():
        print(f"[ERROR] Requirements file not found: {req_path}", file=sys.stderr)
        return 1

    upgrades = upgrade_requirements(req_path, dry_run=dry_run)
    if not upgrades:
        print("All libraries in requirements.txt are already at their latest stable versions.")
        summary = ""
    else:
        summary = ", ".join(f"{pkg} {old}->{new}" for pkg, old, new in upgrades)
        print(f"Upgraded {len(upgrades)} package(s): {summary}")

    # Export GitHub Actions / Azure DevOps pipeline variables if running in CI
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"upgraded={'true' if upgrades else 'false'}\n")
            f.write(f"summary={summary}\n")

    if os.environ.get("TF_BUILD"):
        print(f"##vso[task.setvariable variable=UPGRADED]{'true' if upgrades else 'false'}")
        print(f"##vso[task.setvariable variable=UPGRADE_SUMMARY]{summary}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
