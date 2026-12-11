import re
import time
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import Request

from api.core.logger import logger
from api.tasks.visitor_digest import _lookup_ip_geo_sync, _now_local, extract_client_ip

# Paths commonly probed by automated vulnerability scanners & recon bots
RECON_PATH_RE = re.compile(
    r"(?:"
    r"/\.env|/\.git|/\.svn|/\.hg|/\.ds_store|/\.aws|/\.ssh|/\.htaccess|/\.htpasswd|"
    r"/wp-login\.php|/wp-admin|/wp-content|/wp-includes|/xmlrpc\.php|/wordpress|"
    r"/phpmyadmin|/pma|/myadmin|/adminer|/mysql|"
    r"/actuator|/jolokia|/solr|/jenkins|/hudson|/console|/manager/html|"
    r"/cgi-bin|/boaform|/HNAP1|/sdk|/vendor/phpunit|/phpunit|/eval-stdin\.php|"
    r"/telescope|/debug/default/view|/server-status|/server-info|"
    r"/etc/passwd|/proc/self|\.\./|\.\.%2f"
    r")",
    re.IGNORECASE,
)

# Offensive / recon scanner User-Agents (never used by normal browsers or search engines)
RECON_UA_RE = re.compile(
    r"(?:"
    r"nuclei|nikto|sqlmap|gobuster|dirbuster|dirsearch|ffuf|feroxbuster|wfuzz|"
    r"masscan|zgrab|nmap|acunetix|nessus|openvas|wpscan|havij|commix|"
    r"censysinspect|shodan|expanse|internetmeasurement|paloaltonetworks"
    r")",
    re.IGNORECASE,
)

# Legitimate search/social crawlers (allowed, not blocked)
SEARCH_CRAWLER_RE = re.compile(
    r"(?:googlebot|bingbot|duckduckbot|yandexbot|baiduspider|applebot|linkedinbot|twitterbot|facebookexternalhit|slackbot|discordbot)",
    re.IGNORECASE,
)

AUTO_BAN_THRESHOLD = 3
AUTO_BAN_WINDOW_SECONDS = 3600   # 1 hour
AUTO_BAN_DURATION_SECONDS = 21600  # 6 hours

_offense_timestamps: dict[str, list[float]] = defaultdict(list)
_banned_ips: dict[str, float] = {}  # ip -> ban_expiry_epoch
_recon_events: list[dict] = []
MAX_RECON_EVENTS = 500


def is_ip_banned(ip: str) -> bool:
    expiry = _banned_ips.get(ip)
    if not expiry:
        return False
    if time.time() < expiry:
        return True
    _banned_ips.pop(ip, None)
    return False


def classify_recon_request(path: str, user_agent: str) -> str | None:
    """Return recon reason string if request is a scanner/recon probe, else None."""
    # Never interfere with ACME SSL challenges
    if path.startswith("/.well-known/acme-challenge"):
        return None
    if RECON_PATH_RE.search(path):
        return "Sensitive/Recon Path Probe"
    if user_agent and RECON_UA_RE.search(user_agent):
        return "Recon Scanner User-Agent"
    return None


def record_recon_attempt(request: Request, reason: str) -> dict:
    """Record a blocked recon probe and auto-ban repeat offenders."""
    ip = extract_client_ip(request)
    now_ts = time.time()
    now_local = _now_local()

    # Track repeat offenses in sliding 1h window
    recent = [t for t in _offense_timestamps[ip] if now_ts - t < AUTO_BAN_WINDOW_SECONDS]
    recent.append(now_ts)
    _offense_timestamps[ip] = recent

    auto_banned = False
    if len(recent) >= AUTO_BAN_THRESHOLD and not is_ip_banned(ip):
        _banned_ips[ip] = now_ts + AUTO_BAN_DURATION_SECONDS
        auto_banned = True
        logger.warning(f"Auto-banned recon IP {ip} for 6h after {len(recent)} probes")

    geo = _lookup_ip_geo_sync(ip)
    event = {
        "date": now_local.strftime("%Y-%m-%d"),
        "time": now_local.strftime("%H:%M:%S"),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "ip": ip,
        "country": geo.get("country", "Unknown"),
        "city": geo.get("city", "Unknown"),
        "isp": geo.get("isp", "Unknown"),
        "asn": geo.get("asn", ""),
        "path": str(request.url.path)[:200],
        "user_agent": (request.headers.get("user-agent") or "")[:200],
        "reason": reason,
        "action": "AUTO-BANNED (6h)" if auto_banned else "BLOCKED (403)",
    }

    _recon_events.append(event)
    if len(_recon_events) > MAX_RECON_EVENTS:
        del _recon_events[:-MAX_RECON_EVENTS]

    return event


def get_recon_events_for_date(target_date: str) -> list[dict]:
    return [e for e in _recon_events if e.get("date") == target_date]


def get_active_bans() -> dict[str, float]:
    now_ts = time.time()
    return {ip: exp for ip, exp in _banned_ips.items() if exp > now_ts}
