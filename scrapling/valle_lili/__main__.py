"""
Valle del Lili website scraper.

Extracts all content from valledellili.org (via its sitemaps) and saves
each page as a Markdown file organised by content type:

  output/valle_lili/
    posts/           — artículos y noticias  (~1 600 páginas)
    pages/           — páginas institucionales (~87)
    eventos/         — eventos académicos (~11)
    pda/             — ayudas para toma de decisiones (~2)
    especialistas/   — directorio médico (~1 073)
    sedes/           — sedes físicas (~5)
    servicios/       — especialidades y servicios (~111)
    investigacion/   — estudios clínicos (~20)
    categorias/      — categorías del blog (~16)

Usage:
    uv run python -m scrapling.valle_lili
    uv run python -m scrapling.valle_lili --output output/valle_lili
    uv run python -m scrapling.valle_lili --workers 10 --delay 0.3
    uv run python -m scrapling.valle_lili --resume          # skip already-downloaded files
"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .config import DEFAULT_WORKERS, REQUEST_DELAY
from .extractor import extract_page
from .fetcher import _make_session, collect_all_urls, fetch_html
from .writer import output_path_for, write_page

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# Thread-local session so each worker has its own connection pool
_local = threading.local()


def _get_session():
    if not hasattr(_local, "session"):
        _local.session = _make_session()
    return _local.session


def _process_url(
    url: str,
    folder: str,
    output_root: Path,
    resume: bool,
    delay: float,
) -> tuple[str, str]:
    """
    Fetch one URL, extract content, write Markdown.
    Returns (url, status) where status is 'ok', 'skipped', or 'error'.
    """
    out_path = output_path_for(url, folder, output_root)
    if resume and out_path.exists():
        return url, "skipped"

    try:
        time.sleep(delay)
        session = _get_session()
        html = fetch_html(session, url)
        if html is None:
            return url, "not_found"

        data = extract_page(url, folder, html)
        write_page(data, output_root)
        return url, "ok"
    except Exception as exc:
        log.debug("Error processing %s: %s", url, exc)
        return url, f"error: {exc}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scrape valledellili.org into Markdown files."
    )
    parser.add_argument(
        "--output", default="output/valle_lili",
        help="Output root directory (default: output/valle_lili)"
    )
    parser.add_argument(
        "--workers", type=int, default=DEFAULT_WORKERS,
        help=f"Parallel workers (default: {DEFAULT_WORKERS})"
    )
    parser.add_argument(
        "--delay", type=float, default=REQUEST_DELAY,
        help=f"Seconds to sleep between requests per worker (default: {REQUEST_DELAY})"
    )
    parser.add_argument(
        "--resume", action="store_true",
        help="Skip URLs whose Markdown file already exists"
    )
    parser.add_argument(
        "--folder", default=None,
        help="Only scrape a specific folder (e.g. servicios, especialistas)"
    )
    parser.add_argument(
        "--limit", type=int, default=None,
        help="Maximum number of URLs to process (useful for testing)"
    )
    args = parser.parse_args(argv)

    output_root = Path(args.output)
    output_root.mkdir(parents=True, exist_ok=True)

    log.info("Collecting sitemap URLs from valledellili.org …")
    session = _make_session()
    all_urls = collect_all_urls(session)

    if args.folder:
        all_urls = [(u, f) for u, f in all_urls if f == args.folder]
        log.info("Filtered to folder '%s': %d URLs", args.folder, len(all_urls))

    if args.limit:
        all_urls = all_urls[: args.limit]

    total = len(all_urls)
    log.info("Total URLs to process: %d | workers: %d | delay: %.1fs | resume: %s",
             total, args.workers, args.delay, args.resume)

    counters = {"ok": 0, "skipped": 0, "not_found": 0, "error": 0}
    lock = threading.Lock()
    start = time.time()

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(_process_url, url, folder, output_root, args.resume, args.delay): (url, folder)
            for url, folder in all_urls
        }
        for i, future in enumerate(as_completed(futures), 1):
            url, status = future.result()
            key = "error" if status.startswith("error") else status
            with lock:
                counters[key] = counters.get(key, 0) + 1

            if i % 50 == 0 or i == total:
                elapsed = time.time() - start
                rate = i / elapsed if elapsed else 0
                eta = (total - i) / rate if rate else 0
                log.info(
                    "[%d/%d] ok=%d skip=%d 404=%d err=%d | %.1f p/s | ETA %.0fs",
                    i, total,
                    counters["ok"], counters["skipped"],
                    counters["not_found"], counters["error"],
                    rate, eta,
                )
            elif status.startswith("error"):
                log.warning("FAILED %s — %s", url, status)

    elapsed = time.time() - start
    log.info(
        "Done in %.0fs — ok=%d skipped=%d not_found=%d error=%d",
        elapsed, counters["ok"], counters["skipped"],
        counters["not_found"], counters["error"],
    )
    return 0 if counters["error"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
