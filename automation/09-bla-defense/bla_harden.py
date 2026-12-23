#!/usr/bin/env python3
"""Safe BLA-style defensive audit & hardening helper for static web assets.

Features:
- Detects exposed *.map source map files and sourceMappingURL= comments.
- Scans ONLY HTML/JS/CSS comments (not prose) with strict word boundaries.
- Optional --strip-sourcemaps flag safely removes sourceMappingURL= comments.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

HTML_COMMENT_RE = re.compile(r"<!--(.*?)-->", re.DOTALL)
CSS_JS_BLOCK_COMMENT_RE = re.compile(r"/\*(.*?)\*/", re.DOTALL)
JS_LINE_COMMENT_RE = re.compile(r"(?<!:)//(.*)$", re.MULTILINE)
SOURCEMAP_COMMENT_RE = re.compile(
    r"(?://[#@]\s*sourceMappingURL=[^\s]+|/\*[#@]\s*sourceMappingURL=.*?\*/)",
    re.IGNORECASE,
)
DEBUG_KEYWORD_RE = re.compile(r"\b(TODO|FIXME|HACK|DEBUG|INTERNAL_KEY)\b", re.IGNORECASE)


def iter_comments(text: str, suffix: str) -> list[tuple[int, str]]:
    comments: list[tuple[int, str]] = []
    if suffix == ".html":
        for m in HTML_COMMENT_RE.finditer(text):
            comments.append((text.count("\n", 0, m.start()) + 1, m.group(1)))
    else:
        for m in CSS_JS_BLOCK_COMMENT_RE.finditer(text):
            comments.append((text.count("\n", 0, m.start()) + 1, m.group(1)))
        if suffix == ".js":
            for m in JS_LINE_COMMENT_RE.finditer(text):
                comments.append((text.count("\n", 0, m.start()) + 1, m.group(1)))
    return comments


def audit_and_harden(target_dir: Path, strip_sourcemaps: bool = False) -> dict:
    findings: list[dict] = []
    stripped_files: list[str] = []
    scanned = 0

    for path in sorted(target_dir.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix not in {".html", ".js", ".css", ".map"}:
            continue
        scanned += 1
        rel = str(path.relative_to(target_dir))

        if suffix == ".map":
            findings.append({"file": rel, "type": "source_map_file", "severity": "HIGH"})
            continue

        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        if SOURCEMAP_COMMENT_RE.search(text):
            findings.append({"file": rel, "type": "sourcemap_comment", "severity": "MEDIUM"})
            if strip_sourcemaps:
                cleaned = SOURCEMAP_COMMENT_RE.sub("", text)
                path.write_text(cleaned, encoding="utf-8")
                stripped_files.append(rel)

        for line_no, body in iter_comments(text, suffix):
            m = DEBUG_KEYWORD_RE.search(body)
            if m:
                findings.append({
                    "file": rel,
                    "line": line_no,
                    "type": "comment_debug_keyword",
                    "keyword": m.group(1).upper(),
                    "severity": "LOW",
                })
                break

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target_dir": str(target_dir),
        "files_scanned": scanned,
        "findings_count": len(findings),
        "stripped_sourcemaps": stripped_files,
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="BLA-style comment & sourcemap audit/hardener.")
    parser.add_argument("target_dir", nargs="?", default="src/public")
    parser.add_argument("--out-json", default="bla-defense-report.json")
    parser.add_argument("--strip-sourcemaps", action="store_true")
    args = parser.parse_args()

    target = Path(args.target_dir)
    if not target.exists():
        print(f"[ERROR] Target directory not found: {target}")
        return 1

    report = audit_and_harden(target, strip_sourcemaps=args.strip_sourcemaps)
    Path(args.out_json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"BLA Audit complete: scanned={report['files_scanned']} files "
        f"| findings={report['findings_count']} "
        f"| stripped={len(report['stripped_sourcemaps'])} | report={args.out_json}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
