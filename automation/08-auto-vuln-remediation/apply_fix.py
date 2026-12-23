#!/usr/bin/env python3
"""Apply allowlist-guarded minimal fixes from vuln-plan.json to requirements.txt."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

REQ_RE = re.compile(
    r"^(\s*)([A-Za-z0-9_.\-]+(?:\[[^\]]+\])?)(\s*(?:>=|==|~=|<=|>|<)\s*)([0-9]+(?:\.[0-9]+)*)(.*)$"
)


def apply_upgrades(
    req_path: Path,
    auto_fixes: list[dict],
    allowlisted: set[str],
    dry_run: bool = False,
) -> list[str]:
    rel = str(req_path).replace("\\", "/")
    if rel not in allowlisted:
        raise PermissionError(f"Refusing to edit non-allowlisted file: {rel}")

    fix_map = {f["normalized"]: f for f in auto_fixes}
    lines = req_path.read_text(encoding="utf-8").splitlines(keepends=True)
    updated: list[str] = []
    changes: list[str] = []

    for line in lines:
        m = REQ_RE.match(line.rstrip("\r\n"))
        if not m:
            updated.append(line)
            continue
        indent, pkg_full, op, cur_ver, rest = m.groups()
        base_name = pkg_full.split("[")[0].lower().replace("_", "-")
        fix = fix_map.get(base_name)
        if not fix:
            updated.append(line)
            continue
        target_ver = fix["target_version"]
        if target_ver == cur_ver:
            updated.append(line)
            continue
        ending = "\n" if line.endswith("\n") else ""
        updated.append(f"{indent}{pkg_full}{op}{target_ver}{rest}{ending}")
        changes.append(f"{pkg_full}: {cur_ver} -> {target_ver}")

    if changes and not dry_run:
        req_path.write_text("".join(updated), encoding="utf-8")

    return changes


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply safe vulnerability fixes.")
    parser.add_argument("--config", default="automation/08-auto-vuln-remediation/config.json")
    parser.add_argument("--plan", default="vuln-plan.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    allowlisted = set(config.get("allowlisted_files", []))
    req_path = Path(config["requirements_file"])

    changes = apply_upgrades(req_path, plan.get("auto_fixes", []), allowlisted, dry_run=args.dry_run)
    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    if not changes:
        print(f"[{mode}] No changes required.")
        return 0
    for c in changes:
        print(f"[{mode}] {c}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
