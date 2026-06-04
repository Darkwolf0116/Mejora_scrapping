"""HTML → Markdown extractor for Valle del Lili pages."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag
import markdownify

from .config import BASE_URL


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class PageData:
    url: str
    folder: str
    title: str = ""
    date: str = ""
    categories: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    body_md: str = ""
    meta: dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _slug_from_url(url: str) -> str:
    path = urlparse(url).path.strip("/")
    parts = [p for p in path.split("/") if p]
    slug = parts[-1] if parts else "index"
    slug = re.sub(r"[^\w\-]", "-", slug)[:120]
    return slug or "index"


_TITLE_NOISE = re.compile(
    r"^(\d+\.|Extensi[oó]n\s*\d|Solicita|Menu$|Citas y servicios|"
    r"Comparte|Suscr|Newsletter|FVL al D)",
    re.IGNORECASE,
)


def _title_from_meta(soup: BeautifulSoup) -> str:
    """Extract title from OG meta or <title> tag."""
    og = soup.find("meta", {"property": "og:title"})
    if og and og.get("content"):
        return og["content"].strip()
    t = soup.find("title")
    if t:
        text = t.get_text(strip=True)
        for sep in [" - Fundación", " | Fundación", " – Fundación", " - FVL"]:
            if sep in text:
                return text.split(sep)[0].strip()
        return text.split(" - ")[0].strip()
    return ""


def _extract_title(soup: BeautifulSoup, folder: str = "") -> str:
    """Extract page title."""
    # Specialist: prefer h1/h2 that is NOT 'Extensión' or other noise
    if folder == "especialistas":
        for el in soup.find_all(["h1", "h2"]):
            text = el.get_text(" ", strip=True)
            if text and not _TITLE_NOISE.match(text) and len(text) < 200:
                return text
        return _title_from_meta(soup)

    # Try standard heading selectors
    for sel in [
        "h1.entry-title", "h1.post-title", "h1.page-title",
        ".text-txt-head1", ".borde-titulo", "h1",
    ]:
        el = soup.select_one(sel)
        if el:
            text = el.get_text(" ", strip=True)
            if text and len(text) < 300 and not _TITLE_NOISE.match(text):
                return text

    # Fallback: OG meta / <title> tag
    return _title_from_meta(soup)


def _extract_date(soup: BeautifulSoup) -> str:
    """Extract publication date."""
    for sel in ["time[datetime]", "time.entry-date", ".post-date", "time"]:
        el = soup.select_one(sel)
        if el:
            dt = el.get("datetime", "")
            if dt:
                return dt
            txt = el.get_text(strip=True)
            if txt:
                return txt
    # Heuristic: look for Spanish date pattern in text
    date_pattern = re.compile(
        r"\b(\d{1,2}\s+(?:enero|febrero|marzo|abril|mayo|junio|"
        r"julio|agosto|septiembre|octubre|noviembre|diciembre)\s+\d{4})\b",
        re.IGNORECASE,
    )
    text = soup.get_text(" ")
    m = date_pattern.search(text)
    return m.group(1) if m else ""


def _extract_categories(soup: BeautifulSoup) -> list[str]:
    cats: list[str] = []
    for sel in [
        ".cat-links a", ".entry-categories a", ".post-categories a",
        "[rel='category tag']", ".category a", ".taxonomy a",
    ]:
        for el in soup.select(sel):
            text = el.get_text(strip=True)
            if text and text not in cats:
                cats.append(text)
    return cats


def _extract_tags(soup: BeautifulSoup) -> list[str]:
    tags: list[str] = []
    for sel in [".tags-links a", ".entry-tags a", ".post-tags a", "[rel='tag']"]:
        for el in soup.select(sel):
            text = el.get_text(strip=True)
            if text and text not in tags:
                tags.append(text)
    return tags


# ---------------------------------------------------------------------------
# Content isolation — based on actual vstheme structure
# ---------------------------------------------------------------------------

def _isolate_content(soup: BeautifulSoup) -> Tag | None:
    """
    The vstheme structure inside <main>:
      [0] div.print:hidden.bg-bg2.shadow-xs  → sticky category nav bar (NOISE)
      [1] div.bg-white                        → breadcrumbs + REAL CONTENT
      [2] div.print:hidden                    → CTA "¿Necesitas valoración?" (NOISE)
      [3] div.py-6.print:hidden               → newsletter signup (NOISE)

    Strategy:
      1. Find <main>.
      2. Decompose direct-child divs that have "print:hidden" in their class list.
      3. Return the first remaining div (which is div.bg-white = the content).
    """
    main = soup.find("main")
    if not main:
        return soup.find("body")

    # Remove noise: direct-child divs with print:hidden
    for div in list(main.find_all("div", recursive=False)):
        if "print:hidden" in (div.get("class") or []):
            div.decompose()

    # Also remove share-button widgets, forms, modals, navigation
    for sel in [
        ".heateor_sss_sharing_container",  # social share plugin
        ".vs_forms_newsletter",            # newsletter form
        ".vs-pre-footer-container",        # pre-footer
        ".banner-cta",                     # CTA banners
        ".wrapper-modal",                  # modals
        ".vs-modal-block",
        ".cnt_breadcrumbs",                # breadcrumb trail
        ".navigation-menu-header",
        ".navigation-menu-megamenu",
        ".content-menu",
        ".content-dropdown",
        ".content-dropdown-responsive",
        ".gtranslate_wrapper",             # translation widget
        ".sidebar",
        ".backdrop-overlay",
        "form",
        "script", "style", "noscript",
    ]:
        for el in main.select(sel):
            el.decompose()

    # Try specific content containers first
    for sel in [".content-post", ".wysing-html", ".ma-content", ".text-content"]:
        el = main.select_one(sel)
        if el and len(el.get_text(strip=True)) > 100:
            return el

    # Fall back to div.bg-white (the whole content block)
    bg_white = main.select_one("div.bg-white")
    if bg_white and len(bg_white.get_text(strip=True)) > 50:
        return bg_white

    # Last resort: everything left in main
    return main if len(main.get_text(strip=True)) > 50 else None


def _isolate_specialist(soup: BeautifulSoup) -> Tag | None:
    """For /directorio-medico/ pages, extract the profile section."""
    main = soup.find("main")
    if not main:
        return None
    for sel in [".ma-content", ".ma-body-cnt", ".content-post", "div.bg-white"]:
        el = main.select_one(sel)
        if el:
            return el
    return main


# ---------------------------------------------------------------------------
# HTML → Markdown conversion
# ---------------------------------------------------------------------------

_NOISE_LINES = re.compile(
    r"^(?:Comparte este contenido|Compartir|"
    r"Suscr(?:i|í)bete|"
    r"(?:¡|!)Al d(?:i|í)a con|Al d(?:i|í)a con|Solicita tu cita|"
    r"Fundaci(?:o|ó)n Valle del Lili\s*→|"
    r"!\[\]\(https://valledellili\.org/wp-content/themes/vstheme/assets/)",
    re.IGNORECASE,
)

_EMPTY_LINK = re.compile(r"^\[!\[\]\([^)]+\)\]\([^)]+\)\s*$")
_THEME_IMG = re.compile(r"!\[\]\(https://valledellili\.org/wp-content/themes/vstheme/")


def _clean_markdown(md: str) -> str:
    """Remove noise lines from the final markdown."""
    lines = md.split("\n")
    cleaned: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            cleaned.append("")
            continue
        if _NOISE_LINES.match(stripped):
            continue
        if _EMPTY_LINK.match(stripped):
            continue
        if _THEME_IMG.search(stripped):
            continue
        cleaned.append(line)

    # Collapse 3+ blank lines into 2
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(cleaned))
    return result.strip()


_INNER_NOISE_SELECTORS = [
    "script", "style", "noscript",
    "nav", "header", "footer",
    ".navigation-menu-header",
    ".navigation-menu-megamenu",
    ".content-menu",
    ".content-dropdown",
    ".content-dropdown-responsive",
    ".wrapper-items-menu",
    ".wrapper-item-parent",
    ".menu-item-megamenu",
    ".gtranslate_wrapper",
    ".heateor_sss_sharing_container",
    ".vs_forms_newsletter",
    ".vs-pre-footer-container",
    ".banner-cta",
    ".wrapper-modal",
    ".vs-modal-block",
    ".yoast-schema-graph",
    "form",
]


def _deep_clean(element: Tag) -> None:
    """Remove all inner noise from a content element, in-place."""
    for sel in _INNER_NOISE_SELECTORS:
        for el in element.select(sel):
            el.decompose()
    # Also remove any script/style still in the tree
    for tag_name in ["script", "style", "noscript", "iframe"]:
        for el in element.find_all(tag_name):
            el.decompose()


def _html_to_md(element: Tag) -> str:
    _deep_clean(element)
    html = str(element)
    md = markdownify.markdownify(
        html,
        heading_style="ATX",
        bullets="-",
        strip=["script", "style", "form", "nav", "noscript"],
    )
    return _clean_markdown(md)


# ---------------------------------------------------------------------------
# Specialist meta extraction
# ---------------------------------------------------------------------------

def _extract_specialist_meta(soup: BeautifulSoup) -> dict[str, str]:
    meta: dict[str, str] = {}
    text = soup.get_text(" ", strip=True)

    # Specialty
    for label in ["Especialidad:", "Especialidades:"]:
        if label in text:
            idx = text.index(label) + len(label)
            value = text[idx:idx+150].split("  ")[0].strip().rstrip(".")
            meta["especialidad"] = value[:100]
            break

    # Phone
    m = re.search(r"\(\+57\)\s*[\d\s\-]+", text)
    if m:
        meta["telefono"] = m.group(0).strip()

    # Extension
    m = re.search(r"[Ee]xt[.\s:]*(\d+)", text)
    if m:
        meta["extension"] = m.group(1)

    # Location/Sede
    for label in ["Sede:", "Ubicación:", "Sede principal"]:
        if label in text:
            idx = text.index(label)
            if ":" in label:
                idx += len(label)
                meta["sede"] = text[idx:idx+80].split("  ")[0].strip()
            else:
                meta["sede"] = label
            break

    # Languages (stop before "Otros especialistas" or similar noise)
    m = re.search(r"[Ii]diomas?[:\s]+([^\n]{3,120})", text)
    if m:
        lang_text = m.group(1).strip().rstrip(".")
        # Truncate at noise patterns
        for noise in ["Otros especialistas", "Palabras clave", "Formación", "Sede"]:
            if noise in lang_text:
                lang_text = lang_text[:lang_text.index(noise)].strip()
        if lang_text:
            meta["idiomas"] = lang_text[:80]

    return meta


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def extract_page(url: str, folder: str, html: str) -> PageData:
    """Parse HTML and produce a PageData object."""
    soup = BeautifulSoup(html, "lxml")

    title = _extract_title(soup, folder)
    date = _extract_date(soup)
    categories = _extract_categories(soup)
    tags = _extract_tags(soup)

    meta: dict[str, str] = {}
    if folder == "especialistas":
        meta = _extract_specialist_meta(soup)
        content_el = _isolate_specialist(soup)
    else:
        content_el = _isolate_content(soup)

    body_md = _html_to_md(content_el) if content_el else ""

    return PageData(
        url=url,
        folder=folder,
        title=title,
        date=date,
        categories=categories,
        tags=tags,
        body_md=body_md,
        meta=meta,
    )
