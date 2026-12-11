import asyncio
import html
import ipaddress
import json
import os
import smtplib
import time
import traceback
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from fastapi import Request

from api.core.config import (
    CONTACT_RECIPIENT_EMAIL,
    SMTP_HOST,
    SMTP_PASS,
    SMTP_PORT,
    SMTP_USER,
    VISITOR_DIGEST_HOUR,
    VISITOR_DIGEST_MINUTE,
    VISITOR_DIGEST_TZ_OFFSET_HOURS,
    VISITOR_LOGS_FILE,
)
from api.core.database import DB_CONNECTED, db
from api.core.logger import logger

LOCAL_TZ = timezone(timedelta(hours=VISITOR_DIGEST_TZ_OFFSET_HOURS))
GEO_CACHE_TTL_SECONDS = 86400  # 24 hours
MAX_LOCAL_LOGS = 2000

_geo_cache: dict[str, tuple[float, dict]] = {}
_file_lock = asyncio.Lock()


def _now_local() -> datetime:
    return datetime.now(timezone.utc).astimezone(LOCAL_TZ)


def extract_client_ip(request: Request) -> str:
    """Extract the real public client IP behind Cloudflare, Traefik, Nginx, or K8s proxies."""
    candidates: list[str] = []

    for header in ("cf-connecting-ip", "true-client-ip", "x-real-ip", "x-client-ip"):
        val = request.headers.get(header)
        if val:
            candidates.append(val.strip())

    xff = request.headers.get("x-forwarded-for")
    if xff:
        for part in xff.split(","):
            ip = part.strip()
            if ip:
                candidates.append(ip)

    fwd = request.headers.get("forwarded")
    if fwd:
        for segment in fwd.split(";"):
            segment = segment.strip()
            if segment.lower().startswith("for="):
                ip = segment[4:].strip().strip('"').strip("[]")
                # Strip optional :port on IPv4
                if ":" in ip and ip.count(":") == 1:
                    ip = ip.split(":", 1)[0]
                if ip:
                    candidates.append(ip)

    if request.client and request.client.host:
        candidates.append(request.client.host)

    # Prefer the first valid public (non-private) IP
    for ip in candidates:
        if not _is_private_ip(ip):
            return ip

    return candidates[0] if candidates else "unknown"


def _is_private_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
        return ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_reserved
    except ValueError:
        return True


def _lookup_ip_geo_sync(ip_str: str) -> dict:
    """Look up country, city, postal, coordinates, ISP, ASN, and network type for a public IP."""
    if not ip_str or ip_str == "unknown" or _is_private_ip(ip_str):
        return {
            "city": "Local / Internal",
            "region": "",
            "country": "Private Network",
            "country_code": "",
            "zip": "",
            "lat": None,
            "lon": None,
            "isp": "Local",
            "org": "",
            "asn": "",
            "mobile": False,
            "proxy": False,
            "hosting": False,
        }

    now_ts = time.time()
    cached = _geo_cache.get(ip_str)
    if cached and (now_ts - cached[0] < GEO_CACHE_TTL_SECONDS):
        return cached[1]

    default_geo = {
        "city": "Unknown",
        "region": "",
        "country": "Unknown",
        "country_code": "",
        "zip": "",
        "lat": None,
        "lon": None,
        "isp": "Unknown",
        "org": "",
        "asn": "",
        "mobile": False,
        "proxy": False,
        "hosting": False,
    }

    try:
        url = (
            f"http://ip-api.com/json/{ip_str}"
            "?fields=status,country,countryCode,regionName,city,zip,lat,lon,isp,org,as,mobile,proxy,hosting"
        )
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "CodexRelic-VisitorMonitor/1.0"},
        )
        with urllib.request.urlopen(req, timeout=4) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            if payload.get("status") == "success":
                geo = {
                    "city": payload.get("city") or "Unknown",
                    "region": payload.get("regionName") or "",
                    "country": payload.get("country") or "Unknown",
                    "country_code": payload.get("countryCode") or "",
                    "zip": payload.get("zip") or "",
                    "lat": payload.get("lat"),
                    "lon": payload.get("lon"),
                    "isp": payload.get("isp") or "Unknown",
                    "org": payload.get("org") or "",
                    "asn": payload.get("as") or "",
                    "mobile": bool(payload.get("mobile", False)),
                    "proxy": bool(payload.get("proxy", False)),
                    "hosting": bool(payload.get("hosting", False)),
                }
                _geo_cache[ip_str] = (now_ts, geo)
                return geo
    except Exception as e:
        logger.debug(f"GeoIP lookup failed for {ip_str}: {e}")

    return default_geo


def _parse_user_agent(ua: str) -> tuple[str, str]:
    """Return human-readable (browser, os_device) from a User-Agent string."""
    if not ua:
        return "Unknown", "Unknown"
    low = ua.lower()

    if any(b in low for b in ("bot", "crawler", "spider", "curl", "python-requests", "headless")):
        return "Bot / Automated", "Automated Client"

    # OS / Device
    if "iphone" in low:
        os_dev = "iOS (iPhone)"
    elif "ipad" in low:
        os_dev = "iPadOS"
    elif "android" in low:
        os_dev = "Android"
    elif "mac os x" in low or "macintosh" in low:
        os_dev = "macOS"
    elif "windows" in low:
        os_dev = "Windows"
    elif "linux" in low:
        os_dev = "Linux"
    else:
        os_dev = "Other OS"

    # Browser
    if "edg/" in low:
        browser = "Microsoft Edge"
    elif "opr/" in low or "opera" in low:
        browser = "Opera"
    elif "chrome/" in low and "chromium" not in low:
        browser = "Chrome"
    elif "firefox/" in low:
        browser = "Firefox"
    elif "safari/" in low and "chrome" not in low:
        browser = "Safari"
    else:
        browser = "Other Browser"

    return browser, os_dev


def _load_local_state() -> dict:
    if not os.path.exists(VISITOR_LOGS_FILE):
        return {"last_digest_date": None, "visits": []}
    try:
        with open(VISITOR_LOGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                data.setdefault("last_digest_date", None)
                data.setdefault("visits", [])
                return data
    except Exception as e:
        logger.error(f"Error loading local visitor logs: {e}")
    return {"last_digest_date": None, "visits": []}


def _save_local_state(data: dict) -> None:
    try:
        os.makedirs(os.path.dirname(VISITOR_LOGS_FILE), exist_ok=True)
        # Keep local fallback bounded
        if len(data.get("visits", [])) > MAX_LOCAL_LOGS:
            data["visits"] = data["visits"][-MAX_LOCAL_LOGS:]
        with open(VISITOR_LOGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.error(f"Error saving local visitor logs: {e}")


async def record_visit(request: Request, browser_data: dict) -> dict:
    """Enrich browser telemetry with IP + GeoIP and persist for EOD digest."""
    ip_addr = extract_client_ip(request)
    loop = asyncio.get_event_loop()
    geo = await loop.run_in_executor(None, _lookup_ip_geo_sync, ip_addr)

    now_local = _now_local()
    date_str = now_local.strftime("%Y-%m-%d")
    time_str = now_local.strftime("%H:%M:%S")

    page = browser_data.get("p") or browser_data.get("page") or "/"
    title = browser_data.get("t") or browser_data.get("title") or ""
    referrer = browser_data.get("r") or browser_data.get("referrer") or request.headers.get("referer") or "Direct"
    session_id = browser_data.get("s") or browser_data.get("session_id") or ""
    user_agent = browser_data.get("ua") or browser_data.get("user_agent") or request.headers.get("user-agent", "")
    platform = (
        browser_data.get("pl")
        or browser_data.get("platform")
        or request.headers.get("sec-ch-ua-platform", "").strip('"')
    )
    language = browser_data.get("l") or browser_data.get("language") or request.headers.get("accept-language", "")
    timezone_str = browser_data.get("tz") or browser_data.get("timezone") or ""
    screen = browser_data.get("sc") or browser_data.get("screen") or ""
    viewport = browser_data.get("vp") or browser_data.get("viewport") or ""
    cpu_cores = browser_data.get("c") if browser_data.get("c") is not None else browser_data.get("cpu_cores")
    device_memory = browser_data.get("m") if browser_data.get("m") is not None else browser_data.get("device_memory")
    connection = browser_data.get("n") or browser_data.get("connection") or ""
    touch_support = browser_data.get("tc") if browser_data.get("tc") is not None else browser_data.get("touch_support", False)
    dpr = browser_data.get("dpr")
    theme = str(browser_data.get("th") or "")[:20]
    browser_name, os_device = _parse_user_agent(str(user_agent))

    record = {
        "date": date_str,
        "time": time_str,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "ip": ip_addr,
        "location": {
            "city": geo.get("city", "Unknown"),
            "region": geo.get("region", ""),
            "country": geo.get("country", "Unknown"),
            "country_code": geo.get("country_code", ""),
            "zip": geo.get("zip", ""),
            "lat": geo.get("lat"),
            "lon": geo.get("lon"),
            "isp": geo.get("isp", "Unknown"),
            "org": geo.get("org", ""),
            "asn": geo.get("asn", ""),
            "mobile": geo.get("mobile", False),
            "proxy": geo.get("proxy", False),
            "hosting": geo.get("hosting", False),
        },
        "page": str(page)[:250],
        "title": str(title)[:200],
        "referrer": str(referrer)[:300],
        "session_id": str(session_id)[:64],
        "browser": browser_name,
        "os_device": os_device,
        "user_agent": str(user_agent)[:400],
        "platform": str(platform)[:80],
        "language": str(language)[:60],
        "timezone": str(timezone_str)[:80],
        "screen": str(screen)[:40],
        "viewport": str(viewport)[:40],
        "dpr": dpr,
        "theme": theme,
        "cpu_cores": cpu_cores,
        "device_memory": device_memory,
        "connection": str(connection)[:60],
        "touch_support": bool(touch_support),
    }

    # Persist to MongoDB if available
    if DB_CONNECTED and db is not None:
        try:
            db.get_collection("visitor_logs").insert_one(dict(record))
        except Exception as e:
            logger.warning(f"Failed to insert visitor log into MongoDB: {e}")

    # Also persist to local JSON state (resilient fallback + digest tracking)
    async with _file_lock:
        state = _load_local_state()
        state["visits"].append(record)
        _save_local_state(state)

    return record


def get_visits_for_date(target_date: str) -> list[dict]:
    """Fetch all recorded visits for a given YYYY-MM-DD date."""
    if DB_CONNECTED and db is not None:
        try:
            docs = list(
                db.get_collection("visitor_logs").find(
                    {"date": target_date},
                    {"_id": 0},
                )
            )
            if docs:
                return docs
        except Exception as e:
            logger.warning(f"Failed to query visitor_logs from MongoDB: {e}")

    state = _load_local_state()
    return [v for v in state.get("visits", []) if v.get("date") == target_date]


def _get_last_digest_date() -> str | None:
    if DB_CONNECTED and db is not None:
        try:
            meta = db.get_collection("visitor_digest_meta").find_one({"_id": "daily_digest"})
            if meta and meta.get("last_digest_date"):
                return meta["last_digest_date"]
        except Exception:
            pass
    return _load_local_state().get("last_digest_date")


async def _set_last_digest_date(target_date: str) -> None:
    if DB_CONNECTED and db is not None:
        try:
            db.get_collection("visitor_digest_meta").update_one(
                {"_id": "daily_digest"},
                {"$set": {"last_digest_date": target_date, "updated_at": datetime.now(timezone.utc)}},
                upsert=True,
            )
        except Exception as e:
            logger.warning(f"Failed to update visitor_digest_meta in MongoDB: {e}")

    async with _file_lock:
        state = _load_local_state()
        state["last_digest_date"] = target_date
        _save_local_state(state)


def _format_location(loc: dict) -> str:
    parts = [p for p in (loc.get("city"), loc.get("region"), loc.get("country")) if p]
    return ", ".join(parts) if parts else "Unknown"


def _build_digest_email(target_date: str, visits: list[dict]) -> tuple[str, str, str]:
    """Build subject, plain-text body, and HTML body for the EOD visitor report."""
    unique_ips = {v.get("ip", "unknown") for v in visits}
    page_counts = Counter(v.get("page", "/") for v in visits)
    country_counts = Counter((v.get("location") or {}).get("country", "Unknown") for v in visits)

    # Group visits by (ip, session_id) so one visitor browsing 5 pages appears cleanly
    sessions: dict[str, dict] = {}
    session_pages: dict[str, list[str]] = defaultdict(list)
    for v in visits:
        key = f"{v.get('ip')}|{v.get('session_id') or v.get('user_agent', '')[:40]}"
        if key not in sessions:
            sessions[key] = v
        page_label = f"{v.get('page', '/')} ({v.get('time', '')})"
        if page_label not in session_pages[key]:
            session_pages[key].append(page_label)

    subject = (
        f"[CodexRelic Daily Visitor Report] {target_date} — "
        f"{len(unique_ips)} Unique Visitors · {len(visits)} Page Views"
    )

    # Plain-text fallback
    plain_lines = [
        f"CodexRelic.com Daily Visitor Intelligence — {target_date}",
        f"Total Page Views: {len(visits)}",
        f"Unique IPs: {len(unique_ips)}",
        f"Unique Sessions: {len(sessions)}",
        "",
        "Top Pages:",
        *[f"  - {p}: {c}" for p, c in page_counts.most_common(10)],
        "",
        "Visitor Details:",
    ]
    for key, v in sessions.items():
        loc = v.get("location") or {}
        plain_lines.append(
            f"- [{v.get('time', '')}] IP: {v.get('ip')} | Loc: {_format_location(loc)} "
            f"| ISP: {loc.get('isp', 'Unknown')} | Pages: {', '.join(session_pages[key])} "
            f"| Ref: {v.get('referrer')} | Device: {v.get('platform')} {v.get('screen')} "
            f"| TZ: {v.get('timezone')} | Lang: {v.get('language')}"
        )

    # HTML report
    top_pages_html = "".join(
        f"<li><code>{html.escape(p)}</code> — <strong>{c}</strong> views</li>"
        for p, c in page_counts.most_common(8)
    ) or "<li>No page views recorded</li>"

    top_countries_html = "".join(
        f"<li>{html.escape(c)} — <strong>{n}</strong></li>"
        for c, n in country_counts.most_common(8)
    ) or "<li>None</li>"

    rows_html = []
    for key, v in sessions.items():
        loc = v.get("location") or {}
        loc_str = _format_location(loc)
        if loc.get("country_code"):
            loc_str = f"{loc_str} ({loc['country_code']})"
        if loc.get("zip"):
            loc_str = f"{loc_str} · {loc['zip']}"

        coords_html = ""
        if loc.get("lat") is not None and loc.get("lon") is not None:
            lat_v, lon_v = loc["lat"], loc["lon"]
            coords_html = (
                f"<br><small style='color:#087a6e;'>"
                f"<a href='https://maps.google.com/?q={lat_v},{lon_v}' style='color:#087a6e;text-decoration:none;'>"
                f"Coords: {lat_v}, {lon_v}</a></small>"
            )

        org_info = loc.get("isp", "Unknown")
        if loc.get("org") and loc.get("org") != loc.get("isp"):
            org_info = f"{org_info} ({loc['org']})"
        if loc.get("asn"):
            org_info = f"{org_info} · {loc['asn']}"

        ua_lower = (v.get("user_agent") or "").lower()
        is_search_crawler = any(
            bot in ua_lower
            for bot in ("googlebot", "bingbot", "duckduckbot", "applebot", "linkedinbot", "twitterbot", "slackbot")
        )

        flags = []
        if is_search_crawler:
            flags.append("SEARCH CRAWLER")
        if loc.get("mobile"):
            flags.append("MOBILE")
        if loc.get("proxy"):
            flags.append("PROXY/VPN")
        if loc.get("hosting") and not is_search_crawler:
            flags.append("CLOUD/VPN")
        flag_str = f"<br><small style='color:#d97706;font-weight:600;'>[{', '.join(flags)}]</small>" if flags else ""

        pages_str = "<br>".join(f"<code>{html.escape(p)}</code>" for p in session_pages[key][:12])
        browser_label = v.get("browser") or _parse_user_agent(v.get("user_agent", ""))[0]
        os_label = v.get("os_device") or _parse_user_agent(v.get("user_agent", ""))[1]

        hw_parts = [f"{browser_label} on {os_label}"]
        if v.get("screen"):
            hw_parts.append(f"Screen {v['screen']}")
        if v.get("viewport"):
            hw_parts.append(f"View {v['viewport']}")
        if v.get("dpr"):
            hw_parts.append(f"DPR {v['dpr']}x")
        if v.get("cpu_cores"):
            hw_parts.append(f"{v['cpu_cores']} cores")
        if v.get("device_memory"):
            hw_parts.append(f"{v['device_memory']}GB RAM")
        if v.get("connection"):
            hw_parts.append(v["connection"])
        if v.get("theme"):
            hw_parts.append(f"Theme: {v['theme']}")
        hw_str = " · ".join(hw_parts)

        rows_html.append(
            f"""
            <tr>
              <td style="padding:10px;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-family:monospace;font-size:12px;">
                {html.escape(v.get('time', ''))}
              </td>
              <td style="padding:10px;border-bottom:1px solid #e2e8f0;font-size:12px;">
                <strong>{html.escape(v.get('ip', 'unknown'))}</strong><br>
                {html.escape(loc_str)}
                {coords_html}<br>
                <small style="color:#64748b;">ISP: {html.escape(org_info)}</small>
                {flag_str}
              </td>
              <td style="padding:10px;border-bottom:1px solid #e2e8f0;font-size:12px;">
                {pages_str}<br>
                <small style="color:#64748b;">Ref: {html.escape(v.get('referrer', 'Direct'))}</small>
              </td>
              <td style="padding:10px;border-bottom:1px solid #e2e8f0;font-size:12px;">
                <strong>{html.escape(hw_str)}</strong><br>
                <small style="color:#64748b;">TZ: {html.escape(v.get('timezone') or 'N/A')} · Lang: {html.escape(v.get('language') or 'N/A')}</small><br>
                <small style="color:#94a3b8;word-break:break-all;">{html.escape((v.get('user_agent') or '')[:140])}</small>
              </td>
            </tr>
            """
        )

    table_body = "".join(rows_html) if rows_html else (
        "<tr><td colspan='4' style='padding:16px;text-align:center;color:#64748b;'>No visitors accessed the site today.</td></tr>"
    )

    from api.core.bot_guard import get_recon_events_for_date
    recon_events = get_recon_events_for_date(target_date)
    recon_rows = "".join(
        f"""
        <tr>
          <td style="padding:8px;border-bottom:1px solid #fee2e2;font-family:monospace;font-size:12px;">{html.escape(r.get('time', ''))}</td>
          <td style="padding:8px;border-bottom:1px solid #fee2e2;font-size:12px;">
            <strong>{html.escape(r.get('ip', ''))}</strong><br>
            <small style="color:#64748b;">{html.escape(r.get('city', ''))}, {html.escape(r.get('country', ''))} · {html.escape(r.get('isp', ''))}</small>
          </td>
          <td style="padding:8px;border-bottom:1px solid #fee2e2;font-size:12px;">
            <code>{html.escape(r.get('path', ''))}</code><br>
            <small style="color:#64748b;">{html.escape((r.get('user_agent') or '')[:100])}</small>
          </td>
          <td style="padding:8px;border-bottom:1px solid #fee2e2;font-size:12px;color:#b91c1c;font-weight:600;">
            {html.escape(r.get('action', 'BLOCKED'))}<br>
            <small style="color:#64748b;font-weight:400;">{html.escape(r.get('reason', ''))}</small>
          </td>
        </tr>
        """
        for r in recon_events[:30]
    )
    recon_section_html = ""
    if recon_events:
        recon_section_html = f"""
          <h4 style="margin:24px 0 10px;color:#b91c1c;">Security Watch — Blocked Recon &amp; Scanner Probes ({len(recon_events)})</h4>
          <table style="width:100%;border-collapse:collapse;text-align:left;background:#fef2f2;border:1px solid #fecaca;">
            <thead>
              <tr style="background:#fee2e2;font-size:12px;color:#7f1d1d;">
                <th style="padding:8px;border-bottom:1px solid #fca5a5;">Time</th>
                <th style="padding:8px;border-bottom:1px solid #fca5a5;">Attacker IP &amp; Origin</th>
                <th style="padding:8px;border-bottom:1px solid #fca5a5;">Probed Path &amp; UA</th>
                <th style="padding:8px;border-bottom:1px solid #fca5a5;">Action</th>
              </tr>
            </thead>
            <tbody>{recon_rows}</tbody>
          </table>
        """

    html_body = f"""
    <html>
      <body style="font-family:Inter,Arial,sans-serif;background:#f8fafc;color:#0f172a;padding:24px;">
        <div style="max-width:960px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;padding:24px;">
          <h2 style="margin:0 0 6px;color:#087a6e;">CodexRelic.com — End-of-Day Visitor Report</h2>
          <p style="margin:0 0 20px;color:#475569;font-size:14px;">Date: <strong>{html.escape(target_date)}</strong></p>

          <div style="display:flex;gap:16px;flex-wrap:wrap;margin-bottom:20px;">
            <div style="flex:1;min-width:150px;background:#f1f5f9;padding:12px 16px;border-radius:8px;">
              <div style="font-size:11px;text-transform:uppercase;color:#64748b;">Unique Visitors (IPs)</div>
              <div style="font-size:24px;font-weight:700;color:#0f172a;">{len(unique_ips)}</div>
            </div>
            <div style="flex:1;min-width:150px;background:#f1f5f9;padding:12px 16px;border-radius:8px;">
              <div style="font-size:11px;text-transform:uppercase;color:#64748b;">Sessions</div>
              <div style="font-size:24px;font-weight:700;color:#0f172a;">{len(sessions)}</div>
            </div>
            <div style="flex:1;min-width:150px;background:#f1f5f9;padding:12px 16px;border-radius:8px;">
              <div style="font-size:11px;text-transform:uppercase;color:#64748b;">Total Page Views</div>
              <div style="font-size:24px;font-weight:700;color:#0f172a;">{len(visits)}</div>
            </div>
          </div>

          <div style="display:flex;gap:24px;flex-wrap:wrap;margin-bottom:20px;font-size:13px;">
            <div style="flex:1;min-width:240px;">
              <h4 style="margin:0 0 8px;">Top Pages</h4>
              <ul style="margin:0;padding-left:18px;">{top_pages_html}</ul>
            </div>
            <div style="flex:1;min-width:240px;">
              <h4 style="margin:0 0 8px;">Countries</h4>
              <ul style="margin:0;padding-left:18px;">{top_countries_html}</ul>
            </div>
          </div>

          <h4 style="margin:0 0 10px;">Visitor Breakdown</h4>
          <table style="width:100%;border-collapse:collapse;text-align:left;">
            <thead>
              <tr style="background:#f1f5f9;font-size:12px;color:#334155;">
                <th style="padding:10px;border-bottom:2px solid #cbd5e1;">Time</th>
                <th style="padding:10px;border-bottom:2px solid #cbd5e1;">IP &amp; Location</th>
                <th style="padding:10px;border-bottom:2px solid #cbd5e1;">Pages &amp; Referrer</th>
                <th style="padding:10px;border-bottom:2px solid #cbd5e1;">Browser &amp; Device</th>
              </tr>
            </thead>
            <tbody>{table_body}</tbody>
          </table>
          {recon_section_html}
        </div>
      </body>
    </html>
    """
    return subject, "\n".join(plain_lines), html_body


def _send_email_sync(subject: str, plain_body: str, html_body: str) -> None:
    msg = MIMEMultipart("alternative")
    msg["From"] = f"CodexRelic Analytics <{SMTP_USER}>"
    msg["To"] = CONTACT_RECIPIENT_EMAIL
    msg["Subject"] = subject
    msg.attach(MIMEText(plain_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASS)
        server.send_message(msg)


async def send_daily_visitor_digest(target_date: str | None = None, force: bool = False) -> dict:
    """Compile and email the daily visitor digest for target_date (defaults to today local)."""
    date_str = target_date or _now_local().strftime("%Y-%m-%d")

    if not force and _get_last_digest_date() == date_str:
        return {"sent": False, "reason": f"Digest already sent for {date_str}"}

    if not (SMTP_USER and SMTP_PASS and CONTACT_RECIPIENT_EMAIL):
        logger.warning("SMTP credentials missing; cannot send daily visitor digest.")
        return {"sent": False, "reason": "SMTP credentials not configured"}

    visits = get_visits_for_date(date_str)
    if not visits and not force:
        # Mark day processed so we don't keep retrying an empty day
        await _set_last_digest_date(date_str)
        return {"sent": False, "reason": f"No visits recorded for {date_str}"}

    subject, plain_body, html_body = _build_digest_email(date_str, visits)
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _send_email_sync, subject, plain_body, html_body)
    await _set_last_digest_date(date_str)

    logger.info(f"Dispatched EOD visitor digest for {date_str} ({len(visits)} visits) to {CONTACT_RECIPIENT_EMAIL}")
    return {"sent": True, "date": date_str, "visit_count": len(visits)}


async def visitor_digest_task() -> None:
    """Background loop that dispatches the visitor summary email once daily at EOD."""
    logger.info(
        f"Starting Daily Visitor Digest scheduler (EOD at {VISITOR_DIGEST_HOUR:02d}:{VISITOR_DIGEST_MINUTE:02d} "
        f"UTC{VISITOR_DIGEST_TZ_OFFSET_HOURS:+.1f})..."
    )
    while True:
        try:
            now_local = _now_local()
            today_str = now_local.strftime("%Y-%m-%d")
            yesterday_str = (now_local - timedelta(days=1)).strftime("%Y-%m-%d")
            last_sent = _get_last_digest_date()

            # Catch up yesterday's EOD digest if server restarted right around midnight
            if last_sent and last_sent < yesterday_str:
                yesterday_visits = get_visits_for_date(yesterday_str)
                if yesterday_visits:
                    await send_daily_visitor_digest(yesterday_str, force=False)

            # Send today's EOD digest once local time reaches configured EOD hour:minute
            reached_eod = (
                now_local.hour > VISITOR_DIGEST_HOUR
                or (now_local.hour == VISITOR_DIGEST_HOUR and now_local.minute >= VISITOR_DIGEST_MINUTE)
            )
            if reached_eod and last_sent != today_str:
                await send_daily_visitor_digest(today_str, force=False)
        except Exception as e:
            logger.error(f"Error in visitor digest scheduler: {e}\n{traceback.format_exc()}")

        await asyncio.sleep(60)
