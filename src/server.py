import os
import asyncio
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

# Core imports
from api.core.config import BASE_DIR
from api.core.logger import logger
from api.core.bot_guard import (
    backfill_threats_from_visitor_logs,
    classify_threat,
    is_ip_banned,
    record_recon_attempt,
    trigger_breach_alert,
)
from api.tasks.visitor_digest import extract_client_ip

# Routers
from api.routers import public, admin, news, telemetry
from api.tasks.tech_news import fetch_tech_news_task
from api.tasks.cve_feed import fetch_cve_feed_task
from api.tasks.visitor_digest import visitor_digest_task

app = FastAPI(title="codexrelic API (Modular)")

# ── HTTP Security Headers Middleware ──
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: https:; "
        "connect-src 'self';"
    )
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

# ── Cache Control for Development ──
@app.middleware("http")
async def disable_cache_for_development(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path.lower()
    if path.endswith((".html", ".css", ".js", ".png", ".jpg", ".svg")) or path == "/" or path == "/index.html":
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# ── Recon & Scanner Protection Middleware ──
@app.middleware("http")
async def bot_guard_middleware(request: Request, call_next):
    client_ip = extract_client_ip(request)
    ua = request.headers.get("user-agent", "")
    threat = classify_threat(request.url.path, request.url.query, ua)

    if is_ip_banned(client_ip):
        vec, surf, sev = threat if threat else ("Repeat Banned IP Access", "Protected Site Perimeter", "HIGH")
        record_recon_attempt(request, vec, target_surface=surf, severity=sev, force_ban_hit=True)
        return JSONResponse(status_code=403, content={"detail": "Forbidden"})

    if threat:
        vec, surf, sev = threat
        record_recon_attempt(request, vec, target_surface=surf, severity=sev)
        return JSONResponse(status_code=403, content={"detail": "Forbidden"})

    response = await call_next(request)
    path = request.url.path
    status = response.status_code

    # Audit anomalous/bypass/success events that reached the application
    if status >= 500:
        trigger_breach_alert(
            request,
            "Unhandled Server Error / Potential Exploit",
            f"Application Endpoint ({path})",
            status,
            label="WENT THROUGH · BREACH ALERT",
        )
    elif path in ("/api/login", "/api/upload") and request.method == "POST" and status < 400:
        trigger_breach_alert(
            request,
            "Sensitive Admin Action Succeeded",
            f"Admin Endpoint ({path})",
            status,
            label="SUCCESS ALERT",
        )
    elif path == "/api/login" and status in (401, 429):
        record_recon_attempt(
            request,
            "Admin Brute-Force Attempt",
            target_surface="Admin Authentication Portal",
            severity="HIGH",
            custom_action=f"REJECTED (HTTP {status})",
        )
    elif status == 404 and not path.startswith(("/favicon", "/apple-touch-icon", "/.well-known", "/assets")):
        if not path.endswith((".html", ".css", ".js", ".png", ".jpg", ".svg", ".ico")):
            record_recon_attempt(
                request,
                "Unmapped Endpoint Probe",
                target_surface="Web Application Surface",
                severity="MEDIUM",
                custom_action="REACHED APP (HTTP 404)",
            )

    return response


# ── Include Modular Routers ──
app.include_router(public.router)
app.include_router(news.router)
app.include_router(telemetry.router)
app.include_router(admin.router)

# ── Startup Events ──
@app.on_event("startup")
async def startup_event():
    logger.info("Server starting up...")
    backfill_threats_from_visitor_logs()
    asyncio.create_task(fetch_tech_news_task())
    asyncio.create_task(fetch_cve_feed_task())
    asyncio.create_task(visitor_digest_task())

# ── Serve Static Assets ──
app.mount("/assets", StaticFiles(directory=os.path.join(BASE_DIR, "public", "assets")), name="assets")

# Fallback to serve static root HTML files (must be defined LAST)
app.mount("/", StaticFiles(directory=os.path.join(BASE_DIR, "public"), html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)
