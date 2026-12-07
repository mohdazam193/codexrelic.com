import asyncio
import html
import json
import os
import re
import traceback
import urllib.request
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

from api.core.config import (
    CISA_KEV_URL,
    CVE_FEED_FILE,
    CVE_FEED_URL,
    RAPID7_MAIN_RSS_URL,
    RAPID7_RSS_URL,
)
from api.core.logger import logger
from api.core.rss import fetch_rss_entries

FETCH_INTERVAL_HOURS = 3
MANUAL_REFRESH_COOLDOWN_SECONDS = 300  # 5 minutes

CVE_ID_RE = re.compile(r"CVE-\d{4}-\d{4,19}", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s;,\)\"'>]+")
CVSS_RE = re.compile(
    r"CVSS(?:\s*v?[234](?:\.\d)?)?(?:\s*Base)?(?:\s*Score)?[:\s]+(\d{1,2}\.\d)",
    re.IGNORECASE,
)

CRITICAL_KEYWORDS = (
    "remote code execution",
    "rce",
    "unauthenticated",
    "authentication bypass",
    "arbitrary code execution",
    "command injection",
    "os command injection",
    "sql injection",
    "buffer overflow",
    "heap overflow",
    "stack overflow",
    "use-after-free",
    "deserialization",
    "zero-day",
    "0-day",
    "critical",
)

HIGH_KEYWORDS = (
    "privilege escalation",
    "elevation of privilege",
    "path traversal",
    "directory traversal",
    "arbitrary file",
    "ssrf",
    "server-side request forgery",
    "cross-site scripting",
    "xss",
    "denial of service",
    "dos",
    "information disclosure",
    "improper access control",
    "high",
)

_fetch_lock = asyncio.Lock()


def _empty_feed() -> dict:
    return {
        "last_fetch": None,
        "catalog_version": None,
        "date_released": None,
        "total_kev_count": 0,
        "stats": {
            "total_priority": 0,
            "kev_count": 0,
            "critical_count": 0,
            "high_count": 0,
            "ransomware_count": 0,
            "rapid7_count": 0,
        },
        "cves": [],
    }


def load_cve_feed() -> dict:
    """Load persisted priority CVE feed from disk."""
    if not os.path.exists(CVE_FEED_FILE):
        return _empty_feed()
    try:
        with open(CVE_FEED_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and "cves" in data:
                return data
    except Exception as e:
        logger.error(f"Error loading CVE feed JSON: {e}")
    return _empty_feed()


def save_cve_feed(data: dict) -> None:
    """Persist priority CVE feed to disk."""
    try:
        os.makedirs(os.path.dirname(CVE_FEED_FILE), exist_ok=True)
        with open(CVE_FEED_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.error(f"Error saving CVE feed JSON: {e}")


def _should_fetch(data: dict, interval_hours: float = FETCH_INTERVAL_HOURS) -> bool:
    last = data.get("last_fetch")
    if not last or not data.get("cves"):
        return True
    try:
        last_dt = datetime.fromisoformat(last)
        return datetime.utcnow() - last_dt >= timedelta(hours=interval_hours)
    except (ValueError, TypeError):
        return True


def _clean_text(value: str) -> str:
    if not value:
        return ""
    stripped = re.sub(r"<[^>]+>", " ", value)
    return html.unescape(" ".join(stripped.split()))


def _classify_text_priority(text: str, cvss_score: float | None = None) -> tuple[str | None, int]:
    """Classify severity and base priority score from CVSS score or text indicators."""
    lower = text.lower()
    if cvss_score is not None:
        if cvss_score >= 9.0:
            return "CRITICAL", min(95, int(75 + cvss_score * 2))
        if cvss_score >= 7.0:
            return "HIGH", min(82, int(60 + cvss_score * 2))
        return None, 0

    if any(kw in lower for kw in CRITICAL_KEYWORDS):
        return "CRITICAL", 82
    if any(kw in lower for kw in HIGH_KEYWORDS):
        return "HIGH", 70
    return None, 0


def _build_cve_links(cve_id: str, extra_links: list[str] | None = None) -> dict:
    """Build standard NVD, CVE.org, Rapid7 DB, and advisory links for a CVE ID."""
    advisories = []
    for link in extra_links or []:
        if link.startswith(("http://", "https://")) and link not in advisories:
            advisories.append(link)
    return {
        "nvd_link": f"https://nvd.nist.gov/vuln/detail/{cve_id}",
        "cve_org_link": f"https://www.cve.org/CVERecord?id={cve_id}",
        "rapid7_db_link": f"https://www.rapid7.com/db/?q={cve_id}",
        "advisory_links": advisories[:4],
    }


def _fetch_cisa_kev_sync(limit: int = 35) -> tuple[dict, list[dict]]:
    """Fetch latest CISA Known Exploited Vulnerabilities catalog."""
    req = urllib.request.Request(
        CISA_KEV_URL,
        headers={
            "User-Agent": "CodexRelic-SecurityMonitor/1.0 (+https://codexrelic.com)"
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    vulns = payload.get("vulnerabilities", [])
    # Sort newest additions first
    vulns.sort(key=lambda v: v.get("dateAdded", ""), reverse=True)

    items = []
    for v in vulns[:limit]:
        cve_id = (v.get("cveID") or "").upper().strip()
        if not cve_id:
            continue

        title = v.get("vulnerabilityName") or cve_id
        desc = _clean_text(v.get("shortDescription", ""))
        ransomware = v.get("knownRansomwareCampaignUse") or "Unknown"
        combined_text = f"{title} {desc}"

        text_sev, _ = _classify_text_priority(combined_text)
        is_critical = ransomware.lower() == "known" or text_sev == "CRITICAL"
        severity = "CRITICAL" if is_critical else "HIGH"

        priority_score = 88
        if ransomware.lower() == "known":
            priority_score += 8
        if text_sev == "CRITICAL":
            priority_score += 4
        priority_score = min(100, priority_score)

        notes_urls = URL_RE.findall(v.get("notes") or "")
        links = _build_cve_links(cve_id, notes_urls)

        items.append(
            {
                "id": cve_id,
                "title": title,
                "vendor": v.get("vendorProject") or "Multiple",
                "product": v.get("product") or "Affected Component",
                "severity": severity,
                "cvss_score": None,
                "priority_score": priority_score,
                "actively_exploited": True,
                "ransomware_use": ransomware,
                "date_added": v.get("dateAdded") or "",
                "due_date": v.get("dueDate") or "",
                "description": desc,
                "required_action": _clean_text(v.get("requiredAction", "")),
                "cwes": v.get("cwes") or [],
                "source": "CISA KEV",
                **links,
            }
        )

    meta = {
        "catalog_version": payload.get("catalogVersion"),
        "date_released": payload.get("dateReleased"),
        "total_kev_count": payload.get("count", len(vulns)),
    }
    return meta, items


def _parse_entry_date(entry) -> str:
    published = entry.get("published") or entry.get("updated") or ""
    if not published:
        return datetime.utcnow().strftime("%Y-%m-%d")
    try:
        return parsedate_to_datetime(published).strftime("%Y-%m-%d")
    except Exception:
        pass
    match = re.search(r"\d{4}-\d{2}-\d{2}", published)
    return match.group(0) if match else datetime.utcnow().strftime("%Y-%m-%d")


def _fetch_cve_rss_sync(limit: int = 25) -> list[dict]:
    """Fetch and filter recent high-priority CVEs from the CVE RSS feed."""
    entries = fetch_rss_entries(CVE_FEED_URL)
    items = []

    for entry in entries:
        raw_title = _clean_text(entry.get("title", ""))
        raw_desc = _clean_text(entry.get("description", entry.get("summary", "")))
        combined = f"{raw_title} {raw_desc}"

        cve_match = CVE_ID_RE.search(combined) or CVE_ID_RE.search(entry.get("link", ""))
        if not cve_match:
            continue
        cve_id = cve_match.group(0).upper()

        cvss_match = CVSS_RE.search(combined)
        cvss_score = float(cvss_match.group(1)) if cvss_match else None
        if cvss_score is not None and cvss_score > 10.0:
            cvss_score = None

        severity, score = _classify_text_priority(combined, cvss_score)
        if not severity:
            continue

        entry_link = entry.get("link", "")
        links = _build_cve_links(cve_id, [entry_link] if entry_link else [])

        short_title = raw_title
        if short_title.upper() == cve_id and raw_desc:
            short_title = raw_desc.split(". ")[0][:110]

        items.append(
            {
                "id": cve_id,
                "title": short_title,
                "vendor": "Advisory Feed",
                "product": "See NVD Details",
                "severity": severity,
                "cvss_score": cvss_score,
                "priority_score": score,
                "actively_exploited": False,
                "ransomware_use": None,
                "date_added": _parse_entry_date(entry),
                "due_date": "",
                "description": raw_desc[:450] + ("..." if len(raw_desc) > 450 else ""),
                "required_action": "Review vendor advisory and apply available security patches immediately.",
                "cwes": [],
                "source": "CVE.REPORT",
                **links,
            }
        )

    items.sort(key=lambda x: (x["priority_score"], x["date_added"]), reverse=True)
    return items[:limit]


def _fetch_rapid7_rss_sync(limit: int = 25) -> list[dict]:
    """Fetch Rapid7 vulnerability management & research advisories referencing CVEs."""
    items = []
    seen_cves: set[str] = set()

    for feed_url in (RAPID7_RSS_URL, RAPID7_MAIN_RSS_URL):
        if len(items) >= limit:
            break
        try:
            entries = fetch_rss_entries(feed_url)
        except Exception as e:
            logger.warning(f"Failed to fetch Rapid7 RSS {feed_url}: {e}")
            continue
        for entry in entries:
            raw_title = _clean_text(entry.get("title", ""))
            raw_desc = _clean_text(entry.get("description", entry.get("summary", "")))
            combined = f"{raw_title} {raw_desc}"
            cve_ids = [c.upper() for c in CVE_ID_RE.findall(combined)]
            if not cve_ids:
                continue

            cvss_match = CVSS_RE.search(combined)
            cvss_score = float(cvss_match.group(1)) if cvss_match else None
            if cvss_score is not None and cvss_score > 10.0:
                cvss_score = None

            severity, score = _classify_text_priority(combined, cvss_score)
            # Rapid7 vulnerability blog highlights notable/high-risk disclosures
            if not severity:
                severity, score = "HIGH", 76
            else:
                score = min(98, score + 6)

            entry_link = entry.get("link", "")
            date_str = _parse_entry_date(entry)

            for cve_id in dict.fromkeys(cve_ids):
                if cve_id in seen_cves:
                    continue
                seen_cves.add(cve_id)
                links = _build_cve_links(cve_id, [entry_link] if entry_link else [])
                items.append(
                    {
                        "id": cve_id,
                        "title": raw_title[:140],
                        "vendor": "Rapid7 Intel",
                        "product": "See Rapid7 Advisory",
                        "severity": severity,
                        "cvss_score": cvss_score,
                        "priority_score": score,
                        "actively_exploited": False,
                        "rapid7_advisory": True,
                        "ransomware_use": None,
                        "date_added": date_str,
                        "due_date": "",
                        "description": raw_desc[:450] + ("..." if len(raw_desc) > 450 else ""),
                        "required_action": "Review Rapid7 technical analysis and apply vendor-recommended patches.",
                        "cwes": [],
                        "source": "Rapid7",
                        **links,
                    }
                )
                if len(items) >= limit:
                    break

    items.sort(key=lambda x: (x["priority_score"], x["date_added"]), reverse=True)
    return items[:limit]


def _merge_cve_items(
    kev_items: list[dict],
    rss_items: list[dict],
    rapid7_items: list[dict] | None = None,
) -> list[dict]:
    """Merge KEV, Rapid7, and RSS items, prioritizing KEV & Rapid7 enrichment on duplicates."""
    merged: dict[str, dict] = {}
    for item in kev_items:
        merged[item["id"]] = item

    for item in rapid7_items or []:
        cve_id = item["id"]
        if cve_id in merged:
            existing = merged[cve_id]
            existing["rapid7_advisory"] = True
            for link in item.get("advisory_links", []):
                if link not in existing["advisory_links"] and len(existing["advisory_links"]) < 4:
                    existing["advisory_links"].insert(0, link)
            if existing.get("cvss_score") is None and item.get("cvss_score") is not None:
                existing["cvss_score"] = item["cvss_score"]
        else:
            merged[cve_id] = item

    for item in rss_items:
        cve_id = item["id"]
        if cve_id in merged:
            existing = merged[cve_id]
            for link in item.get("advisory_links", []):
                if link not in existing["advisory_links"] and len(existing["advisory_links"]) < 4:
                    existing["advisory_links"].append(link)
            if existing.get("cvss_score") is None and item.get("cvss_score") is not None:
                existing["cvss_score"] = item["cvss_score"]
        else:
            merged[cve_id] = item

    combined = list(merged.values())
    combined.sort(
        key=lambda x: (x.get("date_added", ""), x.get("priority_score", 0)),
        reverse=True,
    )
    return combined[:60]


async def refresh_cve_feed(force: bool = False) -> dict:
    """Refresh priority CVE feed from upstream sources and persist to disk."""
    async with _fetch_lock:
        current_data = load_cve_feed()
        if not force and not _should_fetch(current_data):
            return current_data

        now = datetime.utcnow()
        loop = asyncio.get_event_loop()

        kev_meta: dict = {}
        kev_items: list[dict] = []
        rapid7_items: list[dict] = []
        rss_items: list[dict] = []

        kev_task = loop.run_in_executor(None, _fetch_cisa_kev_sync)
        rapid7_task = loop.run_in_executor(None, _fetch_rapid7_rss_sync)
        rss_task = loop.run_in_executor(None, _fetch_cve_rss_sync)

        kev_res, rapid7_res, rss_res = await asyncio.gather(
            kev_task, rapid7_task, rss_task, return_exceptions=True
        )

        if isinstance(kev_res, Exception):
            logger.error(f"Error fetching CISA KEV catalog: {kev_res}")
        else:
            kev_meta, kev_items = kev_res

        if isinstance(rapid7_res, Exception):
            logger.error(f"Error fetching Rapid7 RSS feed: {rapid7_res}")
        else:
            rapid7_items = rapid7_res

        if isinstance(rss_res, Exception):
            logger.error(f"Error fetching CVE RSS feed: {rss_res}")
        else:
            rss_items = rss_res

        combined = _merge_cve_items(kev_items, rss_items, rapid7_items)
        if not combined:
            logger.warning("Upstream CVE feeds returned 0 items; keeping cached feed.")
            return current_data

        stats = {
            "total_priority": len(combined),
            "kev_count": sum(1 for c in combined if c.get("actively_exploited")),
            "critical_count": sum(1 for c in combined if c.get("severity") == "CRITICAL"),
            "high_count": sum(1 for c in combined if c.get("severity") == "HIGH"),
            "ransomware_count": sum(1 for c in combined if (c.get("ransomware_use") or "").lower() == "known"),
            "rapid7_count": sum(1 for c in combined if c.get("rapid7_advisory") or c.get("source") == "Rapid7"),
        }

        updated = {
            "last_fetch": now.isoformat(),
            "catalog_version": kev_meta.get("catalog_version") or current_data.get("catalog_version"),
            "date_released": kev_meta.get("date_released") or current_data.get("date_released"),
            "total_kev_count": kev_meta.get("total_kev_count") or current_data.get("total_kev_count", 0),
            "stats": stats,
            "cves": combined,
        }
        save_cve_feed(updated)
        logger.info(
            f"Refreshed priority CVE feed: {stats['total_priority']} items "
            f"({stats['kev_count']} KEV, {stats['critical_count']} Critical)."
        )
        return updated


async def fetch_cve_feed_task() -> None:
    """Background loop to keep high-priority CVEs updated every FETCH_INTERVAL_HOURS."""
    logger.info(f"Starting Priority CVE Feed background loop (every {FETCH_INTERVAL_HOURS}h)...")
    while True:
        try:
            await refresh_cve_feed(force=False)
        except Exception as e:
            logger.error(f"Error in CVE feed background task: {e}\n{traceback.format_exc()}")
        await asyncio.sleep(FETCH_INTERVAL_HOURS * 3600)
