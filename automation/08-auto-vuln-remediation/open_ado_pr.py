#!/usr/bin/env python3
"""Open a deduplicated Azure DevOps Pull Request with remediation evidence."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def ado_request(url: str, token: str, payload: dict | None = None, method: str | None = None) -> dict:
    auth = base64.b64encode(f":{token}".encode("utf-8")).decode("ascii")
    headers = {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/json",
    }
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method or ("POST" if data else "GET"))
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an ADO PR for an auto-fix branch.")
    parser.add_argument("--source-branch", required=True, help="Branch name without refs/heads/ prefix.")
    parser.add_argument("--target-branch", default="main")
    parser.add_argument("--title", required=True)
    parser.add_argument("--report-md", default="vuln-report.md")
    parser.add_argument("--uat-report", default="uat-smoke-report.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    body_parts = ["## Automated Vulnerability Remediation (POC)", ""]
    if Path(args.report_md).exists():
        body_parts.append(Path(args.report_md).read_text(encoding="utf-8"))
    if Path(args.uat_report).exists():
        uat = json.loads(Path(args.uat_report).read_text(encoding="utf-8"))
        status_txt = "HEALTHY" if uat.get("healthy") else "FAILED"
        body_parts += ["", f"### UAT Smoke Test Status: **{status_txt}**", ""]
        for chk in uat.get("checks", []):
            body_parts.append(f"- `{'PASS' if chk['ok'] else 'FAIL'}` {chk['url']} (`{chk['status']}`, `{chk['latency_ms']}ms`)")
    body_parts += [
        "",
        "### Promotion Checklist",
        "- [ ] Human reviewer approved diff & advisories",
        "- [ ] Merged into `main`",
        "- [ ] Verified in `stage`",
        "- [ ] Promoted to `prod` (CloudRepo stable release)",
    ]
    description = "\n".join(body_parts)

    if args.dry_run:
        print("[DRY-RUN] Would open PR:")
        print(f"  {args.source_branch} -> {args.target_branch} | {args.title}")
        print(description)
        return 0

    token = os.environ.get("SYSTEM_ACCESSTOKEN", "").strip()
    collection = os.environ.get("SYSTEM_COLLECTIONURI", "").rstrip("/")
    project = os.environ.get("SYSTEM_TEAMPROJECT", "")
    repo = os.environ.get("BUILD_REPOSITORY_NAME", "")
    if not all([token, collection, project, repo]):
        print("Missing ADO environment variables (SYSTEM_ACCESSTOKEN, SYSTEM_COLLECTIONURI, SYSTEM_TEAMPROJECT, BUILD_REPOSITORY_NAME).", file=sys.stderr)
        return 1

    base_api = f"{collection}/{project}/_apis/git/repositories/{repo}/pullrequests"
    list_url = f"{base_api}?searchCriteria.status=active&searchCriteria.sourceRefName=refs/heads/{args.source_branch}&api-version=7.1"
    existing = ado_request(list_url, token)
    if existing.get("count", 0) > 0:
        pr_id = existing["value"][0]["pullRequestId"]
        print(f"Active PR already exists for {args.source_branch} (PR #{pr_id}); skipping duplicate.")
        return 0

    create_url = f"{base_api}?api-version=7.1"
    payload = {
        "sourceRefName": f"refs/heads/{args.source_branch}",
        "targetRefName": f"refs/heads/{args.target_branch}",
        "title": args.title,
        "description": description,
    }
    created = ado_request(create_url, token, payload=payload)
    print(f"Created PR #{created.get('pullRequestId')}: {args.title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
