import asyncio
import html
import json
import os
import re
import smtplib
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from fastapi import Request, WebSocket

from api.core.config import (
    BANNED_IPS_FILE,
    CONTACT_RECIPIENT_EMAIL,
    SMTP_HOST,
    SMTP_PASS,
    SMTP_PORT,
    SMTP_USER,
    THREAT_EVENTS_FILE,
)
from api.core.database import DB_CONNECTED, db
from api.core.logger import logger
from api.tasks.visitor_digest import _lookup_ip_geo_sync, _now_local, extract_client_ip

# ── Vector & Target Classification Rules ──
SECRETS_PATH_RE = re.compile(
    r"(?:/\.env|/\.git|/\.svn|/\.hg|/\.ds_store|/\.aws|/\.ssh|/\.htaccess|/\.htpasswd|/\.vscode|/\.idea|/config\.json|/secrets|/Dockerfile|/docker-compose|/package\.json|\.(?:sql|bak|tar\.gz|zip|old|swp)$)",
    re.IGNORECASE,
)
CMS_ADMIN_PATH_RE = re.compile(
    r"(?:/wp-login\.php|/wp-admin|/wp-content|/wp-includes|/xmlrpc\.php|/wordpress|/phpmyadmin|/pma|/myadmin|/adminer|/mysql|/manager/html|/console|/autodiscover|/owa/|/ecp/|\.(?:php|asp|aspx|jsp)$)",
    re.IGNORECASE,
)
RCE_EXPLOIT_PATH_RE = re.compile(
    r"(?:/actuator|/jolokia|/solr|/jenkins|/hudson|/cgi-bin|/boaform|/HNAP1|/sdk|/vendor/phpunit|/phpunit|/eval-stdin\.php|/telescope|/debug/default/view|/server-status|/server-info|\$\{jndi:)",
    re.IGNORECASE,
)
TRAVERSAL_PATH_RE = re.compile(
    r"(?:\.\./|\.\.%2f|\.\.%5c|/etc/passwd|/etc/shadow|/proc/self)",
    re.IGNORECASE,
)
INJECTION_RE = re.compile(
    r"(?:union\s+select|;\s*drop\s+table|'\s*or\s+1=1|<\s*script|javascript:|onerror\s*=|onload\s*=|xp_cmdshell)",
    re.IGNORECASE,
)

# Offensive / recon scanner User-Agents
RECON_UA_RE = re.compile(
    r"(?:"
    r"nuclei|nikto|sqlmap|gobuster|dirbuster|dirsearch|ffuf|feroxbuster|wfuzz|"
    r"masscan|zgrab|nmap|acunetix|nessus|openvas|wpscan|havij|commix|"
    r"censysinspect|shodan|expanse|internetmeasurement|paloaltonetworks|"
    r"python-requests|go-http-client|libwww-perl|scrapy"
    r")",
    re.IGNORECASE,
)

AUTO_BAN_THRESHOLD = 3
AUTO_BAN_WINDOW_SECONDS = 3600      # 1 hour
AUTO_BAN_DURATION_SECONDS = 172800  # 48 hours
MAX_THREAT_EVENTS = 500

_offense_timestamps: dict[str, list[float]] = defaultdict(list)
_threat_ws_clients: set[WebSocket] = set()


def _load_local_bans() -> dict[str, dict]:
    if not os.path.exists(BANNED_IPS_FILE):
        return {}
    try:
        with open(BANNED_IPS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.error(f"Error loading banned IPs JSON: {e}")
    return {}


def _save_local_bans(bans: dict[str, dict]) -> None:
    try:
        os.makedirs(os.path.dirname(BANNED_IPS_FILE), exist_ok=True)
        with open(BANNED_IPS_FILE, "w", encoding="utf-8") as f:
            json.dump(bans, f, indent=2)
    except Exception as e:
        logger.error(f"Error saving banned IPs JSON: {e}")


def _load_initial_bans() -> dict[str, dict]:
    bans = _load_local_bans()
    if DB_CONNECTED and db is not None:
        try:
            for doc in db.get_collection("banned_ips").find({}, {"_id": 0}):
                ip = doc.get("ip")
                if ip:
                    bans[ip] = doc
        except Exception as e:
            logger.warning(f"Failed to load banned_ips from MongoDB: {e}")
    return bans


_banned_ips: dict[str, dict] = _load_initial_bans()


def _persist_ban(ip: str, record: dict) -> None:
    _banned_ips[ip] = record
    _save_local_bans(_banned_ips)
    if DB_CONNECTED and db is not None:
        try:
            db.get_collection("banned_ips").update_one(
                {"ip": ip},
                {"$set": dict(record)},
                upsert=True,
            )
        except Exception as e:
            logger.warning(f"Failed to persist ban for {ip} to MongoDB: {e}")


def _load_local_threats() -> list[dict]:
    if not os.path.exists(THREAT_EVENTS_FILE):
        return []
    try:
        with open(THREAT_EVENTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as e:
        logger.error(f"Error loading threat events JSON: {e}")
    return []


def _save_local_threats(events: list[dict]) -> None:
    try:
        os.makedirs(os.path.dirname(THREAT_EVENTS_FILE), exist_ok=True)
        with open(THREAT_EVENTS_FILE, "w", encoding="utf-8") as f:
            json.dump(events[-MAX_THREAT_EVENTS:], f, indent=2)
    except Exception as e:
        logger.error(f"Error saving threat events JSON: {e}")


_recon_events: list[dict] = _load_local_threats()


def is_ip_banned(ip: str) -> bool:
    entry = _banned_ips.get(ip)
    if not entry:
        return False
    if entry.get("permanent"):
        return True
    expiry = entry.get("expires_at")
    if expiry and time.time() < expiry:
        return True
    # 48h ban has expired; keep record (ban_count >= 1) so any future attempt escalates to permanent ban
    return False


def _infer_target_surface(path: str, vector: str) -> str:
    low = path.lower()
    if "/.git" in low or "/.svn" in low or "/.hg" in low:
        return "Source Code & Git History"
    if "/.env" in low or "/.aws" in low or "/.ssh" in low or "secret" in low:
        return "Environment & Cloud Credentials"
    if "wp-" in low or "xmlrpc" in low or "wordpress" in low:
        return "WordPress / CMS Endpoints"
    if "phpmyadmin" in low or "adminer" in low or "/pma" in low or "mysql" in low:
        return "Database Admin Console"
    if "actuator" in low or "jolokia" in low or "solr" in low or "jndi" in low:
        return "Java / Spring Boot Runtime"
    if "phpunit" in low or "eval-stdin" in low or "cgi-bin" in low:
        return "PHP / CGI Execution Engine"
    if "/etc/passwd" in low or "/proc/self" in low or ".." in low:
        return "OS Filesystem & Config"
    if "/api/login" in low or "/admin" in low:
        return "Admin Authentication Portal"
    if vector == "SQL Injection / XSS Probe":
        return "Web Query & API Input Layer"
    return "Web Application Surface"


def classify_threat(path: str, query: str, user_agent: str) -> tuple[str, str, str] | None:
    """Return (attack_vector, target_surface, severity) or None if benign."""
    if path.startswith("/.well-known/acme-challenge"):
        return None

    full_target = f"{path}?{query}" if query else path

    if SECRETS_PATH_RE.search(full_target):
        vector = "Credential & Secret Harvesting"
        return vector, _infer_target_surface(full_target, vector), "CRITICAL"

    if RCE_EXPLOIT_PATH_RE.search(full_target):
        vector = "RCE & Framework Exploit Probe"
        return vector, _infer_target_surface(full_target, vector), "CRITICAL"

    if TRAVERSAL_PATH_RE.search(full_target):
        vector = "Path Traversal & LFI"
        return vector, _infer_target_surface(full_target, vector), "CRITICAL"

    if INJECTION_RE.search(full_target):
        vector = "SQL Injection / XSS Probe"
        return vector, _infer_target_surface(full_target, vector), "HIGH"

    if CMS_ADMIN_PATH_RE.search(full_target):
        vector = "CMS & Admin Panel Exploitation"
        return vector, _infer_target_surface(full_target, vector), "HIGH"

    if user_agent and RECON_UA_RE.search(user_agent):
        vector = "Automated Vulnerability Scanner"
        return vector, _infer_target_surface(full_target, vector), "HIGH"

    return None


def classify_recon_request(path: str, user_agent: str) -> str | None:
    """Backward-compatible wrapper returning attack vector string or None."""
    res = classify_threat(path, "", user_agent)
    return res[0] if res else None


async def _broadcast_threat(event: dict) -> None:
    if not _threat_ws_clients:
        return
    dead: list[WebSocket] = []
    for ws in list(_threat_ws_clients):
        try:
            await ws.send_json({"type": "threat_event", "event": event})
        except Exception:
            dead.append(ws)
    for ws in dead:
        _threat_ws_clients.discard(ws)


def register_threat_ws(ws: WebSocket) -> None:
    _threat_ws_clients.add(ws)


def unregister_threat_ws(ws: WebSocket) -> None:
    _threat_ws_clients.discard(ws)


def record_recon_attempt(
    request: Request,
    vector: str,
    target_surface: str | None = None,
    severity: str = "HIGH",
    force_ban_hit: bool = False,
    custom_action: str | None = None,
) -> dict:
    """Record a blocked or reached threat event, auto-ban repeat offenders, persist, and broadcast."""
    ip = extract_client_ip(request)
    now_ts = time.time()
    now_local = _now_local()

    recent = [t for t in _offense_timestamps[ip] if now_ts - t < AUTO_BAN_WINDOW_SECONDS]
    recent.append(now_ts)
    _offense_timestamps[ip] = recent

    auto_banned = False
    existing_ban = _banned_ips.get(ip)

    if custom_action:
        action = custom_action
    elif force_ban_hit:
        action = "PERMANENTLY BANNED (403)" if (existing_ban and existing_ban.get("permanent")) else "BANNED IP REJECTED (403)"
    elif existing_ban and existing_ban.get("ban_count", 0) >= 1 and not is_ip_banned(ip):
        # Prior 48h ban expired, and IP made an additional attempt -> ban forever!
        ban_record = {
            "ip": ip,
            "ban_count": existing_ban.get("ban_count", 1) + 1,
            "permanent": True,
            "expires_at": None,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        _persist_ban(ip, ban_record)
        auto_banned = True
        action = "PERMANENTLY BANNED"
        logger.warning(f"PERMANENTLY BANNED repeat recon IP {ip} after post-48h offense")
    elif len(recent) >= AUTO_BAN_THRESHOLD and not is_ip_banned(ip):
        ban_record = {
            "ip": ip,
            "ban_count": 1,
            "permanent": False,
            "expires_at": now_ts + AUTO_BAN_DURATION_SECONDS,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        _persist_ban(ip, ban_record)
        auto_banned = True
        action = "AUTO-BANNED (48h)"
        logger.warning(f"Auto-banned recon IP {ip} for 48h after {len(recent)} probes")
    elif is_ip_banned(ip):
        action = "PERMANENTLY BANNED (403)" if (existing_ban and existing_ban.get("permanent")) else "BANNED IP REJECTED (403)"
    else:
        action = "BLOCKED (403)"

    geo = _lookup_ip_geo_sync(ip)
    raw_path = str(request.url.path)[:200]
    raw_query = str(request.url.query or "")[:120]
    full_path = f"{raw_path}?{raw_query}" if raw_query else raw_path

    event = {
        "date": now_local.strftime("%Y-%m-%d"),
        "time": now_local.strftime("%H:%M:%S"),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "ip": ip,
        "country": geo.get("country", "Unknown"),
        "country_code": geo.get("country_code", ""),
        "region": geo.get("region", ""),
        "city": geo.get("city", "Unknown"),
        "lat": geo.get("lat"),
        "lon": geo.get("lon"),
        "isp": geo.get("isp", "Unknown"),
        "asn": geo.get("asn", ""),
        "method": request.method,
        "path": full_path[:220],
        "user_agent": (request.headers.get("user-agent") or "Unknown")[:220],
        "vector": vector,
        "reason": vector,
        "target_surface": target_surface or _infer_target_surface(full_path, vector),
        "severity": severity,
        "action": action,
        "auto_banned": auto_banned,
    }

    _recon_events.append(event)
    if len(_recon_events) > MAX_THREAT_EVENTS:
        del _recon_events[:-MAX_THREAT_EVENTS]
    _save_local_threats(_recon_events)

    if DB_CONNECTED and db is not None:
        try:
            db.get_collection("threat_events").insert_one(dict(event))
        except Exception as e:
            logger.warning(f"Failed to persist threat event to MongoDB: {e}")

    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_broadcast_threat(event))
    except RuntimeError:
        pass

    return event


def _get_all_threat_events(limit: int = 300) -> list[dict]:
    if DB_CONNECTED and db is not None:
        try:
            docs = list(
                db.get_collection("threat_events")
                .find({}, {"_id": 0})
                .sort("timestamp_utc", -1)
                .limit(limit)
            )
            if docs:
                return docs
        except Exception as e:
            logger.warning(f"Failed to query threat_events from MongoDB: {e}")

    return list(reversed(_recon_events[-limit:]))


def get_recon_events_for_date(target_date: str) -> list[dict]:
    events = _get_all_threat_events(limit=500)
    return [e for e in events if e.get("date") == target_date]


def get_active_bans() -> dict[str, dict]:
    now_ts = time.time()
    return {
        ip: rec
        for ip, rec in _banned_ips.items()
        if rec.get("permanent") or (rec.get("expires_at") and rec["expires_at"] > now_ts)
    }


def _send_breach_email_sync(event: dict) -> None:
    if not (SMTP_USER and SMTP_PASS and CONTACT_RECIPIENT_EMAIL):
        return
    try:
        subject = (
            f"[URGENT SECURITY ALERT] {event.get('vector')} — "
            f"{event.get('action')} from {event.get('ip')} ({event.get('country')})"
        )
        plain = (
            f"CodexRelic Security Alert\n"
            f"Time: {event.get('date')} {event.get('time')}\n"
            f"IP: {event.get('ip')} ({event.get('city')}, {event.get('country')} | ISP: {event.get('isp')})\n"
            f"Vector: {event.get('vector')}\n"
            f"Target: {event.get('target_surface')}\n"
            f"Request: {event.get('method')} {event.get('path')}\n"
            f"Status/Action: {event.get('action')}\n"
            f"User-Agent: {event.get('user_agent')}\n"
        )
        html_body = f"""
        <html><body style="font-family:Inter,Arial,sans-serif;background:#fef2f2;padding:20px;">
          <div style="max-width:640px;margin:0 auto;background:#ffffff;border:2px solid #ef4444;border-radius:10px;padding:20px;">
            <h2 style="margin:0 0 8px;color:#b91c1c;">CodexRelic Security Alert — {html.escape(event.get('action', ''))}</h2>
            <p style="margin:0 0 16px;color:#475569;font-size:14px;">An event indicating potential breach, sensitive access, or server error occurred.</p>
            <table style="width:100%;border-collapse:collapse;font-size:13px;">
              <tr><td style="padding:6px;font-weight:700;">Time</td><td style="padding:6px;">{html.escape(event.get('date', ''))} {html.escape(event.get('time', ''))}</td></tr>
              <tr><td style="padding:6px;font-weight:700;">IP &amp; Origin</td><td style="padding:6px;">{html.escape(event.get('ip', ''))} — {html.escape(event.get('city', ''))}, {html.escape(event.get('country', ''))} ({html.escape(event.get('isp', ''))})</td></tr>
              <tr><td style="padding:6px;font-weight:700;">Attack Vector</td><td style="padding:6px;">{html.escape(event.get('vector', ''))}</td></tr>
              <tr><td style="padding:6px;font-weight:700;">Target Surface</td><td style="padding:6px;">{html.escape(event.get('target_surface', ''))}</td></tr>
              <tr><td style="padding:6px;font-weight:700;">Request</td><td style="padding:6px;"><code>{html.escape(event.get('method', ''))} {html.escape(event.get('path', ''))}</code></td></tr>
              <tr><td style="padding:6px;font-weight:700;">User-Agent</td><td style="padding:6px;">{html.escape(event.get('user_agent', ''))}</td></tr>
            </table>
          </div>
        </body></html>
        """
        msg = MIMEMultipart("alternative")
        msg["From"] = f"CodexRelic Security <{SMTP_USER}>"
        msg["To"] = CONTACT_RECIPIENT_EMAIL
        msg["Subject"] = subject
        msg.attach(MIMEText(plain, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg)
        logger.warning(f"Dispatched urgent security alert email to {CONTACT_RECIPIENT_EMAIL}")
    except Exception as e:
        logger.error(f"Failed to send breach alert email: {e}")


def trigger_breach_alert(
    request: Request,
    vector: str,
    target_surface: str,
    status_code: int,
    label: str = "BREACH / SUCCESS ALERT",
) -> dict:
    """Record a CRITICAL breach/success event and dispatch an immediate SMTP alert."""
    event = record_recon_attempt(
        request,
        vector,
        target_surface=target_surface,
        severity="CRITICAL",
        custom_action=f"{label} (HTTP {status_code})",
    )
    try:
        loop = asyncio.get_running_loop()
        loop.run_in_executor(None, _send_breach_email_sync, event)
    except RuntimeError:
        pass
    return event


def backfill_threats_from_visitor_logs() -> int:
    """Import any historical recon/scanner hits already stored in MongoDB visitor_logs."""
    if not (DB_CONNECTED and db is not None):
        return 0
    try:
        threat_col = db.get_collection("threat_events")
        if threat_col.count_documents({}, limit=1) > 0:
            return 0  # Already populated

        visitor_col = db.get_collection("visitor_logs")
        imported = 0
        for doc in visitor_col.find({}, {"_id": 0}).sort("timestamp_utc", -1).limit(1000):
            page = doc.get("page") or "/"
            ua = doc.get("user_agent") or ""
            threat = classify_threat(page, "", ua)
            if not threat:
                continue
            vec, surf, sev = threat
            loc = doc.get("location") or {}
            event = {
                "date": doc.get("date", ""),
                "time": doc.get("time", ""),
                "timestamp_utc": doc.get("timestamp_utc", ""),
                "ip": doc.get("ip", "unknown"),
                "country": loc.get("country", "Unknown"),
                "country_code": loc.get("country_code", ""),
                "region": loc.get("region", ""),
                "city": loc.get("city", "Unknown"),
                "lat": loc.get("lat"),
                "lon": loc.get("lon"),
                "isp": loc.get("isp", "Unknown"),
                "asn": loc.get("asn", ""),
                "method": "GET",
                "path": page[:220],
                "user_agent": ua[:220],
                "vector": vec,
                "reason": vec,
                "target_surface": surf,
                "severity": sev,
                "action": "HISTORICAL (LOGGED)",
                "auto_banned": False,
            }
            threat_col.insert_one(event)
            imported += 1

        if imported:
            logger.info(f"Backfilled {imported} historical threat events from visitor_logs.")
        return imported
    except Exception as e:
        logger.warning(f"Failed to backfill historical threats: {e}")
        return 0


def get_attack_matrix_data(
    vector_filter: str | None = None,
    q: str | None = None,
) -> dict:
    """Build real-time Attack Matrix summary, distributions, and filtered threat stream."""
    all_events = _get_all_threat_events(limit=300)
    active_bans = get_active_bans()

    vector_counts = Counter(e.get("vector", "Unknown") for e in all_events)
    target_counts = Counter(e.get("target_surface", "Web Application Surface") for e in all_events)
    origin_counts = Counter(
        f"{e.get('country', 'Unknown')}|{e.get('city', 'Unknown')}|{e.get('country_code', '')}"
        for e in all_events
    )
    unique_ips = {e.get("ip") for e in all_events if e.get("ip")}

    filtered = all_events
    if vector_filter and vector_filter.lower() != "all":
        vf = vector_filter.lower().strip()
        if vf == "banned":
            filtered = [e for e in filtered if "BANNED" in (e.get("action") or "")]
        else:
            filtered = [e for e in filtered if vf in (e.get("vector") or "").lower()]

    if q and q.strip():
        needle = q.strip().lower()
        filtered = [
            e
            for e in filtered
            if needle in (e.get("ip") or "").lower()
            or needle in (e.get("country") or "").lower()
            or needle in (e.get("city") or "").lower()
            or needle in (e.get("isp") or "").lower()
            or needle in (e.get("path") or "").lower()
            or needle in (e.get("vector") or "").lower()
            or needle in (e.get("target_surface") or "").lower()
        ]

    total = len(all_events)
    vectors = [
        {
            "name": name,
            "count": cnt,
            "percent": round((cnt / total) * 100, 1) if total else 0,
        }
        for name, cnt in vector_counts.most_common()
    ]
    targets = [
        {
            "name": name,
            "count": cnt,
            "percent": round((cnt / total) * 100, 1) if total else 0,
        }
        for name, cnt in target_counts.most_common(8)
    ]
    origins = []
    for key, cnt in origin_counts.most_common(10):
        country, city, cc = key.split("|", 2)
        origins.append(
            {
                "country": country,
                "city": city,
                "country_code": cc,
                "count": cnt,
            }
        )

    return {
        "stats": {
            "total_blocked": total,
            "unique_attackers": len(unique_ips),
            "active_bans": len(active_bans),
            "top_vector": vectors[0]["name"] if vectors else "None",
            "top_country": origins[0]["country"] if origins else "None",
        },
        "vectors": vectors,
        "targets": targets,
        "origins": origins,
        "events": filtered[:120],
    }
