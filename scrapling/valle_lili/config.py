"""Configuration for the Valle del Lili scraper."""
from __future__ import annotations

BASE_URL = "https://valledellili.org"
SITEMAP_INDEX = f"{BASE_URL}/sitemap_index.xml"

# Sitemap URL → output subfolder
SITEMAP_FOLDERS: dict[str, str] = {
    "post-sitemap.xml": "posts",
    "post-sitemap2.xml": "posts",
    "page-sitemap.xml": "pages",
    "eventos-sitemap.xml": "eventos",
    "pda-sitemap.xml": "pda",
    "especialistas-sitemap.xml": "especialistas",
    "sedes-sitemap.xml": "sedes",
    "servicios-sitemap.xml": "servicios",
    "investigacion-sitemap.xml": "investigacion",
    "category-sitemap.xml": "categorias",
}

# URL path prefix → output subfolder (fallback for pages that have no known sitemap)
PATH_FOLDERS: dict[str, str] = {
    "/directorio-medico/": "especialistas",
    "/servicios/": "servicios",
    "/eventos/": "eventos",
    "/investigacion/": "investigacion",
    "/sedes/": "sedes",
    "/pda/": "pda",
    "/fvl-al-dia/": "posts",
}

# HTML elements to remove before converting to Markdown
NOISE_SELECTORS = [
    "header", "footer", "nav", "aside",
    ".breadcrumb", ".breadcrumbs", ".share-buttons", ".social-share",
    ".related-content", ".related-posts", ".related-articles",
    ".sidebar", ".widget", "#sidebar",
    ".newsletter", ".subscribe",
    ".menu", ".navbar", ".top-bar",
    ".cookie", ".cookie-notice",
    "script", "style", "noscript",
    "form", ".wpcf7",
    ".wp-block-button",
    ".elementor-button-wrapper",
]

# Candidate selectors for main content area (tried in order)
CONTENT_SELECTORS = [
    "article .entry-content",
    "article .post-content",
    ".entry-content",
    ".post-content",
    ".page-content",
    "main article",
    "main",
    "#content",
    ".content-area",
    ".elementor-section",
]

REQUEST_TIMEOUT = 20  # seconds
MAX_RETRIES = 3
RETRY_DELAY = 2.0   # seconds between retries
REQUEST_DELAY = 0.4  # seconds between requests (per worker)
DEFAULT_WORKERS = 8
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
