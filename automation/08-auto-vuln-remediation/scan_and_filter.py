#!/usr/bin/env python3
"""Parse codexrelic.com stack, query OSV & CISA KEV, and emit a filtered plan."""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REQ_RE = re.compile(
    r"^\s*([A-Za-z0-9_.\-]+)(?:\[([^\]]+)\])?\s*(>=|==|~=|<=|>|<)\s*([0-9]+(?:\.[0-9]+)*)\s*(.*)$"
)
FROM_RE = re.compile(r"^\s*FROM\s+([^\s]+)", re.IGNORECASE)
VER_RE = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")


def parse_version(ver: str) -> tuple[int, ...]:
    match = VER_RE.search(ver or "")
    if not match:
        return (0, 0, 0)
    return tuple(int(p) if p is not None else 0 for p in match.groups())


def is_major_bump(current: str, target: str) -> bool:
    c = parse_version(current)
    t = parse_version(target)
    return t[0] > c[0]


def parse_requirements(path: Path) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    if not path.exists():
        return deps
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = REQ_RE.match(raw)
        if not m:
            continue
        name, extras, op, version, rest = m.groups()
        deps.append({
            "line": lineno,
            "name": name,
            "normalized": name.lower().replace("_", "-"),
            "extras": extras or "",
            "operator": op,
            "version": version,
            "comment": rest.strip(),
            "ecosystem": "PyPI",
        })
    return deps


def parse_dockerfile(path: Path) -> list[str]:
    images: list[str] = []
    if not path.exists():
        return images
    for line in path.read_text(encoding="utf-8").splitlines():
        m = FROM_RE.match(line)
        if m:
            img = m.group(1)
            if img not in images:
                images.append(img)
    return images


def http_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 20) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"User-Agent": "codexrelic-auto-remediate/1.0"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def query_osv(deps: list[dict[str, Any]], osv_url: str) -> list[dict[str, Any]]:
    if not deps:
        return []
    queries = [
        {
            "package": {"name": d["name"], "ecosystem": "PyPI"},
            "version": d["version"],
        }
        for d in deps
    ]
    res = http_json(osv_url, {"queries": queries})
    return res.get("results", [])


def extract_severity(vuln: dict[str, Any]) -> str:
    db_spec = vuln.get("database_specific") or {}
    sev = str(db_spec.get("severity") or "").upper()
    if sev in {"CRITICAL", "HIGH", "MODERATE", "MEDIUM", "LOW"}:
        return "MEDIUM" if sev == "MODERATE" else sev
    for s in vuln.get("severity") or []:
        score = str(s.get("score") or "")
        # Fallback when only CVSS vector string is provided without numeric score
        if "C:H/I:H/A:H" in score:
            return "CRITICAL"
    return "HIGH"


def extract_fixed_version(vuln: dict[str, Any], pkg_norm: str) -> str | None:
    candidates: list[str] = []
    for aff in vuln.get("affected") or []:
        pkg = (aff.get("package") or {}).get("name", "").lower().replace("_", "-")
        if pkg and pkg != pkg_norm:
            continue
        for rng in aff.get("ranges") or []:
            for ev in rng.get("events") or []:
                fixed = ev.get("fixed")
                if fixed and re.match(r"^\d+(\.\d+)*$", str(fixed)):
                    candidates.append(str(fixed))
    if not candidates:
        return None
    return max(candidates, key=parse_version)


def fetch_kev_ids(kev_url: str) -> set[str]:
    try:
        data = http_json(kev_url, timeout=15)
        return {v.get("cveID", "") for v in data.get("vulnerabilities", []) if v.get("cveID")}
    except Exception:
        return set()


def build_plan(
    config: dict[str, Any],
    deps: list[dict[str, Any]],
    images: list[str],
    osv_results: list[dict[str, Any]],
    kev_ids: set[str],
) -> dict[str, Any]:
    thresholds = {s.upper() for s in config.get("severity_threshold", ["CRITICAL", "HIGH"])}
    ignored = set(config.get("ignored_advisories", []))
    allow_major = bool(config.get("allow_major_upgrades", False))
    max_prs = int(config.get("max_prs_per_run", 2))

    findings: list[dict[str, Any]] = []
    manual_review: list[dict[str, Any]] = []
    best_fix_by_pkg: dict[str, dict[str, Any]] = {}

    for dep, res in zip(deps, osv_results):
        for vuln in res.get("vulns") or []:
            vid = vuln.get("id", "UNKNOWN")
            aliases = [a for a in (vuln.get("aliases") or []) if a.startswith("CVE-")]
            if vid in ignored or any(a in ignored for a in aliases):
                continue

            severity = extract_severity(vuln)
            is_kev = config.get("include_cisa_kev", True) and any(a in kev_ids for a in aliases)
            if severity not in thresholds and not is_kev:
                continue

            fixed = extract_fixed_version(vuln, dep["normalized"])
            record = {
                "id": vid,
                "aliases": aliases,
                "package": dep["name"],
                "normalized": dep["normalized"],
                "current_version": dep["version"],
                "fixed_version": fixed,
                "severity": severity,
                "cisa_kev": is_kev,
                "summary": (vuln.get("summary") or "")[:180],
            }
            findings.append(record)

            if not fixed or parse_version(fixed) <= parse_version(dep["version"]):
                record["reason"] = "no_newer_fixed_version"
                manual_review.append(record)
                continue

            if is_major_bump(dep["version"], fixed) and not allow_major:
                record["reason"] = "major_version_bump_requires_human_review"
                manual_review.append(record)
                continue

            existing = best_fix_by_pkg.get(dep["normalized"])
            if not existing or parse_version(fixed) > parse_version(existing["target_version"]):
                best_fix_by_pkg[dep["normalized"]] = {
                    "package": dep["name"],
                    "normalized": dep["normalized"],
                    "current_version": dep["version"],
                    "target_version": fixed,
                    "severity": severity,
                    "cisa_kev": is_kev,
                    "advisories": sorted({vid, *aliases}),
                    "file": config["requirements_file"],
                }

    # Prioritize KEV first, then CRITICAL, then HIGH; cap PRs per run
    sev_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    auto_fixes = sorted(
        best_fix_by_pkg.values(),
        key=lambda x: (0 if x["cisa_kev"] else 1, sev_rank.get(x["severity"], 9), x["package"].lower()),
    )[:max_prs]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": config.get("project_name", "codexrelic.com"),
        "scanned_python_packages": len(deps),
        "container_base_images": images,
        "total_actionable_findings": len(findings),
        "auto_fixes": auto_fixes,
        "manual_review": manual_review,
        "rate_cap": max_prs,
    }


def render_markdown(plan: dict[str, Any]) -> str:
    lines = [
        "# Automated Vulnerability Scan Report",
        "",
        f"- **Generated:** `{plan['generated_at']}`",
        f"- **Python packages scanned:** `{plan['scanned_python_packages']}`",
        f"- **Base images:** `{', '.join(plan['container_base_images']) or 'none'}`",
        f"- **Actionable findings:** `{plan['total_actionable_findings']}`",
        f"- **Safe auto-fixes selected (cap {plan['rate_cap']}):** `{len(plan['auto_fixes'])}`",
        f"- **Manual review required:** `{len(plan['manual_review'])}`",
        "",
    ]
    if plan["auto_fixes"]:
        lines += [
            "## Safe Auto-Fixes",
            "",
            "| Package | From | To | Severity | KEV | Advisories |",
            "|---|---|---|---|---|---|",
        ]
        for fix in plan["auto_fixes"]:
            adv = ", ".join(fix["advisories"][:3])
            lines.append(
                f"| `{fix['package']}` | `{fix['current_version']}` | `{fix['target_version']}` "
                f"| `{fix['severity']}` | `{'YES' if fix['cisa_kev'] else 'NO'}` | `{adv}` |"
            )
        lines.append("")
    if plan["manual_review"]:
        lines += [
            "## Flagged for Manual Review",
            "",
            "| Package | Advisory | Current | Fixed | Reason |",
            "|---|---|---|---|---|",
        ]
        for item in plan["manual_review"]:
            lines.append(
                f"| `{item['package']}` | `{item['id']}` | `{item['current_version']}` "
                f"| `{item['fixed_version'] or 'N/A'}` | `{item.get('reason', 'review')}` |"
            )
        lines.append("")
    if not plan["auto_fixes"] and not plan["manual_review"]:
        lines.append("No actionable vulnerabilities found affecting the current stack.")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan stack and filter vulnerabilities.")
    parser.add_argument("--config", default="automation/08-auto-vuln-remediation/config.json")
    parser.add_argument("--out-json", default="vuln-plan.json")
    parser.add_argument("--out-md", default="vuln-report.md")
    parser.add_argument("--offline-mock", help="Optional path to mocked OSV results JSON for local tests.")
    args = parser.parse_args()

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    deps = parse_requirements(Path(config["requirements_file"]))
    images = parse_dockerfile(Path(config["dockerfile"]))

    if args.offline_mock:
        mock = json.loads(Path(args.offline_mock).read_text(encoding="utf-8"))
        osv_results = mock.get("results", [])
        kev_ids = set(mock.get("kev_ids", []))
    else:
        try:
            osv_results = query_osv(deps, config["osv_api_url"])
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"[WARN] OSV query failed: {exc}", file=sys.stderr)
            osv_results = [{"vulns": []} for _ in deps]
        kev_ids = fetch_kev_ids(config["cisa_kev_url"]) if config.get("include_cisa_kev", True) else set()

    plan = build_plan(config, deps, images, osv_results, kev_ids)
    Path(args.out_json).write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    Path(args.out_md).write_text(render_markdown(plan), encoding="utf-8")

    print(
        f"Scanned {len(deps)} packages | actionable={plan['total_actionable_findings']} "
        f"| auto_fixes={len(plan['auto_fixes'])} | manual_review={len(plan['manual_review'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
