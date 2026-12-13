import json
import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Query

from api.core.bot_guard import get_attack_matrix_data
from api.core.config import DAILY_LEARNINGS_FILE
from api.core.logger import logger

from api.tasks.cve_feed import (
    MANUAL_REFRESH_COOLDOWN_SECONDS,
    load_cve_feed,
    refresh_cve_feed,
)
from api.tasks.tech_news import load_tech_news

router = APIRouter(prefix="/api")


async def _get_or_populate_cves() -> dict:
    data = load_cve_feed()
    if not data.get("cves"):
        data = await refresh_cve_feed(force=True)
    return data


@router.get("/cve-news")
async def get_cve_news():
    """Return top 15 highest-priority CVEs for the bottom ticker."""
    data = await _get_or_populate_cves()
    cves = data.get("cves", [])

    # Prioritize actively exploited & highest priority score for ticker
    ranked = sorted(
        cves,
        key=lambda c: (
            1 if c.get("actively_exploited") else 0,
            c.get("priority_score", 0),
            c.get("date_added", ""),
        ),
        reverse=True,
    )[:15]

    return [
        {
            "id": item.get("id"),
            "title": f"{item.get('id')} [{item.get('severity')}] — {item.get('title')}",
            "link": item.get("nvd_link") or "cve.html",
            "score": item.get("priority_score", 0),
            "severity": item.get("severity", "HIGH"),
            "actively_exploited": item.get("actively_exploited", False),
        }
        for item in ranked
    ]


@router.get("/cves")
async def get_priority_cves(
    severity: Optional[str] = Query(default=None, description="Filter by CRITICAL or HIGH"),
    kev_only: bool = Query(default=False, description="Only CISA Known Exploited Vulnerabilities"),
    rapid7_only: bool = Query(default=False, description="Only Rapid7 advisories"),
    ransomware_only: bool = Query(default=False, description="Only ransomware-linked CVEs"),
    q: Optional[str] = Query(default=None, description="Search query for CVE ID, vendor, product, or description"),
):
    """Return high-priority CVEs with summary stats and optional filtering."""
    data = await _get_or_populate_cves()
    items = data.get("cves", [])

    if severity:
        sev_upper = severity.upper().strip()
        items = [c for c in items if (c.get("severity") or "").upper() == sev_upper]

    if kev_only:
        items = [c for c in items if c.get("actively_exploited")]

    if rapid7_only:
        items = [c for c in items if c.get("rapid7_advisory") or c.get("source") == "Rapid7"]

    if ransomware_only:
        items = [c for c in items if (c.get("ransomware_use") or "").lower() == "known"]

    if q and q.strip():
        needle = q.strip().lower()
        items = [
            c for c in items
            if needle in (c.get("id") or "").lower()
            or needle in (c.get("title") or "").lower()
            or needle in (c.get("vendor") or "").lower()
            or needle in (c.get("product") or "").lower()
            or needle in (c.get("description") or "").lower()
            or any(needle in cwe.lower() for cwe in (c.get("cwes") or []))
        ]

    return {
        "last_fetch": data.get("last_fetch"),
        "catalog_version": data.get("catalog_version"),
        "date_released": data.get("date_released"),
        "total_kev_count": data.get("total_kev_count", 0),
        "stats": data.get("stats", {}),
        "count": len(items),
        "cves": items,
    }


@router.post("/cves/refresh")
async def trigger_cve_refresh():
    """Refresh priority CVE feed if cooldown period has elapsed."""
    data = load_cve_feed()
    last_fetch = data.get("last_fetch")
    if last_fetch:
        try:
            elapsed = (datetime.utcnow() - datetime.fromisoformat(last_fetch)).total_seconds()
            if elapsed < MANUAL_REFRESH_COOLDOWN_SECONDS:
                remaining = int(MANUAL_REFRESH_COOLDOWN_SECONDS - elapsed)
                return {
                    "refreshed": False,
                    "message": f"Feed was updated recently. Next manual refresh allowed in {remaining}s.",
                    "data": data,
                }
        except (ValueError, TypeError):
            pass

    updated = await refresh_cve_feed(force=True)
    return {
        "refreshed": True,
        "message": "Priority CVE feed refreshed successfully.",
        "data": updated,
    }


@router.get("/tech-news")
def get_tech_news():
    data = load_tech_news()
    return data.get("current_news", [])


@router.get("/tech-news/archive")
def get_tech_news_archive():
    data = load_tech_news()
    return data.get("archive", [])


@router.get("/daily-learnings")
def get_daily_learnings():
    """Return daily technical learnings sorted newest-date first."""
    if not os.path.exists(DAILY_LEARNINGS_FILE):
        return []
    try:
        with open(DAILY_LEARNINGS_FILE, "r", encoding="utf-8") as f:
            entries = json.load(f)
            if isinstance(entries, list):
                entries.sort(key=lambda x: x.get("date", ""), reverse=True)
                return entries
    except Exception as e:
        logger.error(f"Error loading daily learnings JSON: {e}")
    return []


@router.get("/threats")
def get_attack_matrix(
    vector: Optional[str] = Query(default=None, description="Filter by attack vector or 'banned'"),
    q: Optional[str] = Query(default=None, description="Search by IP, country, city, path, or target"),
):
    """Return real-time Attack Matrix stats, vectors, targeted surfaces, origins, and events."""
    return get_attack_matrix_data(vector_filter=vector, q=q)
