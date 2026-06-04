"""HTTP fetching and sitemap parsing for Valle del Lili."""
from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

import requests

from .config import (
    REQUEST_TIMEOUT,
    MAX_RETRIES,
    RETRY_DELAY,
    USER_AGENT,
    SITEMAP_INDEX,
    SITEMAP_FOLDERS,
)

_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def _make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Accept-Language": "es-CO,es;q=0.9,en;q=0.8",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    })
    return s


def fetch_html(session: requests.Session, url: str) -> str | None:
    """Fetch a URL and return the HTML string, with retries. Returns None on failure."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = session.get(url, timeout=REQUEST_TIMEOUT, allow_redirects=True)
            resp.encoding = "utf-8"
            if resp.status_code == 200:
                return resp.text
            if resp.status_code in (404, 410):
                return None
        except requests.exceptions.RequestException as exc:
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY * attempt)
            else:
                raise RuntimeError(f"Failed to fetch {url}: {exc}") from exc
    return None


def fetch_xml(session: requests.Session, url: str) -> str | None:
    """Fetch an XML sitemap. Returns raw text."""
    try:
        resp = session.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        return resp.text
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"Failed to fetch sitemap {url}: {exc}") from exc


def parse_sitemap_urls(xml_text: str) -> list[str]:
    """Parse a <urlset> sitemap and return all <loc> URLs."""
    root = ET.fromstring(xml_text)
    return [loc.text.strip() for loc in root.findall("sm:url/sm:loc", _NS) if loc.text]


def parse_sitemap_index(xml_text: str) -> list[str]:
    """Parse a <sitemapindex> and return all child sitemap URLs."""
    root = ET.fromstring(xml_text)
    return [loc.text.strip() for loc in root.findall("sm:sitemap/sm:loc", _NS) if loc.text]


def collect_all_urls(session: requests.Session | None = None) -> list[tuple[str, str]]:
    """
    Fetch the sitemap index and all child sitemaps.
    Returns list of (page_url, folder_name) tuples.
    """
    if session is None:
        session = _make_session()

    index_xml = fetch_xml(session, SITEMAP_INDEX)
    child_sitemaps = parse_sitemap_index(index_xml)

    results: list[tuple[str, str]] = []
    for sitemap_url in child_sitemaps:
        filename = urlparse(sitemap_url).path.lstrip("/")
        folder = SITEMAP_FOLDERS.get(filename, "otros")
        xml_text = fetch_xml(session, sitemap_url)
        urls = parse_sitemap_urls(xml_text)
        for url in urls:
            results.append((url, folder))

    return results
