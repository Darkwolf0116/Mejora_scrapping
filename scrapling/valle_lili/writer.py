"""Markdown file writer for Valle del Lili scraper."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from .extractor import PageData


def _slug_from_url(url: str) -> str:
    path = urlparse(url).path.strip("/")
    parts = [p for p in path.split("/") if p]
    # Use last non-empty path segment; strip known prefix segments
    slug = parts[-1] if parts else "index"
    slug = re.sub(r"[^\w\-]", "-", slug)[:120]
    return slug or "index"


def _frontmatter(data: PageData) -> str:
    lines = ["---"]
    lines.append(f"url: {data.url}")
    if data.title:
        safe_title = data.title.replace('"', "'")
        lines.append(f'title: "{safe_title}"')
    if data.date:
        lines.append(f"date: {data.date}")
    if data.categories:
        lines.append("categories:")
        for c in data.categories:
            lines.append(f"  - {c}")
    if data.tags:
        lines.append("tags:")
        for t in data.tags:
            lines.append(f"  - {t}")
    for key, value in data.meta.items():
        safe_val = str(value).replace('"', "'")
        lines.append(f'{key}: "{safe_val}"')
    lines.append("---")
    return "\n".join(lines)


def write_page(data: PageData, output_root: Path) -> Path:
    """Write a PageData to a Markdown file. Returns the written path."""
    folder_path = output_root / data.folder
    folder_path.mkdir(parents=True, exist_ok=True)

    slug = _slug_from_url(data.url)
    out_path = folder_path / f"{slug}.md"

    # Avoid duplicates: if file exists append a counter
    if out_path.exists():
        base = out_path.stem
        counter = 2
        while out_path.exists():
            out_path = folder_path / f"{base}-{counter}.md"
            counter += 1

    content = _frontmatter(data)
    if data.title:
        content += f"\n\n# {data.title}\n"
    if data.body_md:
        content += f"\n{data.body_md}\n"

    out_path.write_text(content, encoding="utf-8")
    return out_path


def output_path_for(url: str, folder: str, output_root: Path) -> Path:
    """Return the expected output path for a URL (used to check if already scraped)."""
    slug = _slug_from_url(url)
    return output_root / folder / f"{slug}.md"
