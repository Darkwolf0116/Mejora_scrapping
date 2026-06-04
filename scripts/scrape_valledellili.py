"""
Scraper completo para valledellili.org usando Scrapling.

Extrae todo el contenido del sitemap y lo convierte a Markdown limpio,
organizado por categorías en output/valledellili/.
"""

import asyncio
import json
import logging
import random
import re
import ssl
import time
import unicodedata
from pathlib import Path
from typing import Optional
from urllib.request import urlopen
from urllib.parse import urlparse

import lxml.etree as etree

from scrapling.fetchers import AsyncFetcher

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("scraper")

OUTPUT_DIR = Path("output") / "valledellili"
CHECKPOINT_FILE = OUTPUT_DIR / "checkpoint.json"

SITEMAP_INDEX = "https://valledellili.org/sitemap_index.xml"

CATEGORY_MAP = {
    "post-sitemap": "posts",
    "post-sitemap2": "posts",
    "page-sitemap": "pages",
    "eventos-sitemap": "eventos",
    "pda-sitemap": "pda",
    "especialistas-sitemap": "especialistas",
    "sedes-sitemap": "sedes",
    "servicios-sitemap": "servicios",
    "investigacion-sitemap": "investigacion",
}

TAG_BLOCKLIST = {"script", "style", "noscript", "svg", "iframe", "nav", "footer", "header"}

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
]

IMPRESS = ["chrome", "chrome124", "chrome131", "chrome136", "chrome145"]


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def extract_title(page) -> str:
    title_el = page.css("title").first
    if title_el:
        return title_el.get_all_text(strip=True)
    h1 = page.css("h1").first
    if h1:
        return h1.get_all_text(strip=True)
    return ""


def extract_content(page) -> Optional[str]:
    main = page.css("main").first

    if main:
        content_post = main.css(".content-post").first
        if content_post:
            html = content_post.html_content
            if len(html) > 200:
                return html
        children = main.css(":scope > *")
        if children:
            largest = max(children, key=lambda c: len(c.html_content))
            txt = largest.get_all_text(strip=True)
            if len(txt) > 100:
                html = largest.html_content
                return html
        return main.html_content

    body = page.css("body").first
    if body:
        parts = []
        for child in body.css(":scope > *"):
            tag = child.tag
            cls = child.attrib.get("class", "")
            if tag in ("header", "footer", "noscript", "script", "style"):
                continue
            if "wrapper-modal" in cls or "backdrop" in cls:
                continue
            txt = child.get_all_text(strip=True)
            if len(txt) > 80:
                parts.append(child.html_content)
        if parts:
            combined = "\n".join(parts)
            if len(combined) > 200:
                return combined

    if body:
        return body.html_content
    return None


def clean_html(html: str) -> str:
    try:
        from lxml.html import fromstring, tostring
        root = fromstring(html)
        for tag in TAG_BLOCKLIST:
            for el in root.iter(tag):
                el.drop_tree()
        side_classes = ("sidebar", "widget", "menu", "comments")
        for el in root.iter():
            for cls_name in side_classes:
                if cls_name in (el.get("class") or "").lower():
                    el.drop_tree()
                    break
        result = tostring(root, encoding="unicode", method="html")
        return result
    except Exception:
        return html


def html_to_markdown(html: str) -> str:
    try:
        from markdownify import markdownify
        md = markdownify(html, heading_style="ATX", bullets="-", strip=["img", "hr", "iframe"])
        md = re.sub(r"\n{3,}", "\n\n", md)
        md = md.strip()
        return md
    except ImportError:
        log.warning("markdownify no instalado, guardando HTML plano")
        return html


class CheckpointManager:
    def __init__(self, path: Path):
        self.path = path
        self.data: dict = {"completed": [], "failed": [], "started_at": "", "total": 0}

    def load(self):
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
                log.info(f"Checkpoint: {len(self.data['completed'])} completadas, {len(self.data['failed'])} fallidas")
            except (json.JSONDecodeError, KeyError):
                log.warning("Checkpoint corrupto, empezando de cero")

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")

    def is_done(self, url: str) -> bool:
        return url in self.data["completed"] or url in self.data["failed"]

    def mark_completed(self, url: str):
        if url not in self.data["completed"]:
            self.data["completed"].append(url)

    def mark_failed(self, url: str):
        if url not in self.data["failed"]:
            self.data["failed"].append(url)


class SitemapParser:
    def __init__(self):
        self._ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        self._ctx = ssl.create_default_context()

    def _fetch(self, url: str) -> Optional[bytes]:
        try:
            req = urlopen(url, timeout=30, context=self._ctx)
            return req.read()
        except Exception as e:
            log.error(f"Error fetching {url}: {e}")
            return None

    def parse_index(self, url: str) -> list[str]:
        data = self._fetch(url)
        if not data:
            return []
        try:
            root = etree.fromstring(data)
            return [loc.strip() for loc in root.xpath("//sm:sitemap/sm:loc/text()", namespaces=self._ns)]
        except Exception as e:
            log.error(f"Error parsing sitemap index: {e}")
            return []

    def parse_urlset(self, url: str) -> list[tuple[str, str]]:
        data = self._fetch(url)
        if not data:
            return []
        try:
            root = etree.fromstring(data)
            urls = []
            for url_el in root.xpath("//sm:url", namespaces=self._ns):
                locs = url_el.xpath("sm:loc/text()", namespaces=self._ns)
                if locs:
                    urls.append((locs[0].strip(), url))
            return urls
        except Exception as e:
            log.error(f"Error parsing {url}: {e}")
            return []

    def classify(self, sitemap_url: str) -> str:
        for key, cat in CATEGORY_MAP.items():
            if key in sitemap_url:
                return cat
        return "other"

    def get_all_urls(self) -> dict[str, list[tuple[str, str]]]:
        log.info(f"Fetching sitemap index: {SITEMAP_INDEX}")
        children = self.parse_index(SITEMAP_INDEX)
        log.info(f"Found {len(children)} sub-sitemaps")

        all_urls: dict[str, list[tuple[str, str]]] = {}
        for child_url in children:
            category = self.classify(child_url)
            log.info(f"  Parsing {child_url} -> {category}")
            urls = self.parse_urlset(child_url)
            all_urls.setdefault(category, []).extend(urls)
            log.info(f"    -> {len(urls)} URLs")

        return all_urls


class ContentExtractor:
    async def fetch(self, url: str) -> Optional[dict]:
        try:
            resp = await AsyncFetcher.get(
                url,
                impersonate=random.choice(IMPRESS),
                timeout=30,
                follow_redirects=True,
                headers={"Accept-Language": "es-CO,es;q=0.9,en;q=0.8"},
            )

            if resp.status >= 400:
                log.warning(f"  HTTP {resp.status}: {url}")
                return None

            body_text = resp.body.decode("utf-8", errors="replace").lower()
            poison = ["demasiadas solicitudes", "too many requests", "página no disponible"]
            for pat in poison:
                if pat in body_text:
                    log.warning(f"  Poison pill ({pat}) en {url}")
                    return None

            title = extract_title(resp)
            raw_html = extract_content(resp)

            if not raw_html:
                log.warning(f"  Sin contenido: {url}")
                return None

            cleaned = clean_html(raw_html)
            markdown = html_to_markdown(cleaned)

            if len(markdown) < 40:
                log.warning(f"  Contenido muy corto ({len(markdown)} chars): {url}")
                return None

            return {"title": title, "markdown": markdown, "url": url}

        except Exception as e:
            log.error(f"  Error fetching {url}: {e}")
            return None

    async def fetch_with_retry(self, url: str, max_retries: int = 3) -> Optional[dict]:
        for attempt in range(max_retries):
            result = await self.fetch(url)
            if result:
                return result
            if attempt < max_retries - 1:
                delay = (attempt + 1) * 5
                log.info(f"  Reintentando en {delay}s (intento {attempt + 2}/{max_retries})")
                await asyncio.sleep(delay)
        return None


def generate_readme(results: dict, checkpoint: CheckpointManager) -> str:
    cat_names = {
        "posts": "Artículos y Noticias",
        "pages": "Páginas Institucionales",
        "servicios": "Servicios Médicos",
        "especialistas": "Directorio Médico",
        "sedes": "Sedes",
        "eventos": "Eventos",
        "investigacion": "Investigación",
        "pda": "PDA",
        "other": "Otros",
    }

    lines = [
        "# Fundación Valle del Lili — Contenido Extraído\n",
        f"Extraído desde {SITEMAP_INDEX}\n",
        f"**Total de páginas extraídas:** {len(checkpoint.data['completed'])}\n",
        "---\n",
    ]

    for category, items in results.items():
        if not items:
            continue
        label = cat_names.get(category, category)
        lines.append(f"\n## {label} ({len(items)} páginas)\n")
        for item in sorted(items, key=lambda x: x.get("title", "")):
            lines.append(f"- [{item.get('title', 'Sin título')}]({category}/{item.get('filename', '')})")

    lines.append("\n---\n")
    lines.append(f"*Generado el {time.strftime('%Y-%m-%d %H:%M:%S')}*\n")
    return "\n".join(lines)


async def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for cat in list(CATEGORY_MAP.values()) + ["other"]:
        (OUTPUT_DIR / cat).mkdir(exist_ok=True)

    checkpoint = CheckpointManager(CHECKPOINT_FILE)
    checkpoint.load()

    log.info("=" * 50)
    log.info("SCRAPING: valledellili.org")
    log.info("=" * 50)

    sm = SitemapParser()
    all_urls = sm.get_all_urls()

    total = sum(len(urls) for urls in all_urls.values())
    checkpoint.data["total"] = total
    log.info(f"Total: {total} URLs")

    extractor = ContentExtractor()
    results: dict[str, list[dict]] = {}
    processed = 0

    for category, urls in all_urls.items():
        log.info(f"\n--- {category} ({len(urls)} URLs) ---")
        results.setdefault(category, [])

        for url, source_sitemap in urls:
            processed += 1
            if checkpoint.is_done(url):
                continue

            log.info(f"[{processed}/{total}] {url[:100]}")

            result = await extractor.fetch_with_retry(url)

            if result:
                path = urlparse(url).path.strip("/")
                segments = [s for s in path.split("/") if s]
                slug = slugify(segments[-1]) if segments else slugify(result["title"][:60])
                if not slug or slug == "":
                    slug = f"page-{random.randint(1000,9999)}"
                filename = f"{slug}.md"

                md_content = result["markdown"]
                if result["title"]:
                    md_content = f"# {result['title']}\n\n> Fuente: [{url}]({url})\n\n---\n\n{md_content}"
                else:
                    md_content = f"> Fuente: [{url}]({url})\n\n---\n\n{md_content}"

                filepath = OUTPUT_DIR / category / filename
                filepath.write_text(md_content, encoding="utf-8")

                result["filename"] = filename
                results[category].append(result)
                checkpoint.mark_completed(url)
            else:
                checkpoint.mark_failed(url)

            checkpoint.save()
            await asyncio.sleep(random.uniform(1.2, 3.0))

    log.info(f"\nCOMPLETADO: {len(checkpoint.data['completed'])} ok, {len(checkpoint.data['failed'])} failed")

    readme = generate_readme(results, checkpoint)
    (OUTPUT_DIR / "README.md").write_text(readme, encoding="utf-8")
    log.info(f"README -> {OUTPUT_DIR / 'README.md'}")

    failed = checkpoint.data.get("failed", [])
    if failed:
        (OUTPUT_DIR / "failed_urls.txt").write_text("\n".join(failed), encoding="utf-8")
        log.info(f"Fallidas guardadas en failed_urls.txt")


if __name__ == "__main__":
    asyncio.run(main())
