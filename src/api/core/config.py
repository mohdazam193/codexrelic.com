import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
JWT_SECRET = os.getenv("JWT_SECRET")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 24
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
AWS_ENDPOINT_URL_S3 = os.getenv("AWS_ENDPOINT_URL_S3")
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_DEFAULT_REGION = os.getenv("AWS_DEFAULT_REGION", "ap-hyderabad-1")
AWS_S3_BUCKET = os.getenv("AWS_S3_BUCKET")
APP_ENV = os.getenv("APP_ENV", "dev")
TECH_NEWS_FILE = os.path.join(BASE_DIR, "data", "tech_news.json")
TECH_NEWS_URL = "https://news.ycombinator.com/rss"
DAILY_LEARNINGS_FILE = os.path.join(BASE_DIR, "data", "daily_learnings.json")
CVE_FEED_URL = "https://cve.report/cve.rss"
CVE_FEED_FILE = os.path.join(BASE_DIR, "data", "cve_feed.json")
CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
RAPID7_RSS_URL = "https://www.rapid7.com/blog/tag/vulnerability-management/rss/"
RAPID7_MAIN_RSS_URL = "https://www.rapid7.com/rss.xml"

# SMTP Email Dispatch Configuration
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
CONTACT_RECIPIENT_EMAIL = os.getenv("CONTACT_RECIPIENT_EMAIL", "aazam.mohammad193@gmail.com")

# Daily Visitor Digest Configuration (defaults to 23:55 IST / UTC+5:30)
VISITOR_LOGS_FILE = os.path.join(BASE_DIR, "data", "visitor_logs.json")
THREAT_EVENTS_FILE = os.path.join(BASE_DIR, "data", "threat_events.json")
BANNED_IPS_FILE = os.path.join(BASE_DIR, "data", "banned_ips.json")
VISITOR_DIGEST_HOUR = int(os.getenv("VISITOR_DIGEST_HOUR", 23))
VISITOR_DIGEST_MINUTE = int(os.getenv("VISITOR_DIGEST_MINUTE", 55))
VISITOR_DIGEST_TZ_OFFSET_HOURS = float(os.getenv("VISITOR_DIGEST_TZ_OFFSET_HOURS", 5.5))
