import re
import urllib.request
import xml.etree.ElementTree as ET


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _child_text(elem: ET.Element, *names: str) -> str:
    for child in elem:
        if _strip_ns(child.tag).lower() in names:
            return (child.text or "").strip()
    return ""


def _atom_link(elem: ET.Element) -> str:
    fallback = ""
    for child in elem:
        if _strip_ns(child.tag).lower() == "link":
            href = (child.attrib.get("href") or "").strip()
            rel = (child.attrib.get("rel") or "alternate").lower()
            if href:
                if rel == "alternate":
                    return href
                if not fallback:
                    fallback = href
            elif child.text and child.text.strip():
                return child.text.strip()
    return fallback


def parse_rss_xml(xml_bytes: bytes) -> list[dict]:
    """Parse RSS 2.0 or Atom XML bytes into a normalized list of feed entries."""
    # Reject DTD/entity declarations to prevent XML entity expansion issues
    cleaned = re.sub(rb"<!DOCTYPE[^>]*>", b"", xml_bytes, flags=re.IGNORECASE)
    root = ET.fromstring(cleaned)
    root_name = _strip_ns(root.tag).lower()

    entries: list[dict] = []
    if root_name == "feed":
        # Atom feed
        for entry in root:
            if _strip_ns(entry.tag).lower() != "entry":
                continue
            desc = _child_text(entry, "summary", "content")
            entries.append(
                {
                    "title": _child_text(entry, "title"),
                    "link": _atom_link(entry),
                    "published": _child_text(entry, "published", "updated"),
                    "description": desc,
                    "summary": desc,
                }
            )
    else:
        # RSS 2.0 / RDF
        for item in root.iter():
            if _strip_ns(item.tag).lower() != "item":
                continue
            desc = _child_text(item, "description", "summary", "encoded")
            entries.append(
                {
                    "title": _child_text(item, "title"),
                    "link": _child_text(item, "link"),
                    "published": _child_text(item, "pubdate", "published", "date"),
                    "description": desc,
                    "summary": desc,
                }
            )

    return entries


def fetch_rss_entries(url: str, timeout: int = 15) -> list[dict]:
    """Fetch and parse an RSS/Atom feed URL using Python's standard library."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "CodexRelic-FeedReader/1.0 (+https://codexrelic.com)"
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        xml_bytes = resp.read(2 * 1024 * 1024)  # Cap at 2 MB
    return parse_rss_xml(xml_bytes)
