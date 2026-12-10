#!/usr/bin/env python3
"""Classify a specification PDF page by page and report its source language.

Usage:
    python detect_pdf_type.py input.pdf [--out report.json] [--pages 1-5,9]

Why this is not a single ratio
------------------------------
The earlier version used characters-per-area only, so a page with small dense
text scored "text" even when it was a scan, and a title page with one big
heading scored "image". It also dropped "mixed" pages out of every threshold.
Here three independent signals are combined:

  * text layer volume  (characters + number of text blocks)
  * image coverage     (union area of embedded images / page area)
  * font size          (median span size, drives the recommended render zoom)

Output (JSON):
  overall_type   text-based | scanned | mixed
  language       dominant source language of the document
  pages[]        per page: chars, blocks, image_ratio, median_font, type, lang
  mixed_pages    explicit list of pages that must be visually read
  recommended    render zoom / dpi per page class, and a vision batch plan
"""

from __future__ import annotations

import argparse
import json
import sys
from statistics import median

try:
    import pymupdf
except ImportError:  # pragma: no cover
    sys.exit("缺少依赖 pymupdf，请先执行: python -m pip install pymupdf")

from _common import cjk_ratio, write_json

TEXT_MIN_CHARS = 100
TEXT_MIN_BLOCKS = 4
IMAGE_MIN_RATIO = 0.45
MIXED_MIN_CHARS = 30


def _parse_pages(spec: str, total: int) -> list[int]:
    if not spec:
        return list(range(1, total + 1))
    pages: list[int] = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start, end = chunk.split("-", 1)
            pages.extend(range(int(start), int(end) + 1))
        else:
            pages.append(int(chunk))
    return [p for p in pages if 1 <= p <= total]


def _image_coverage(page) -> float:
    """Union area of embedded images, as a fraction of the page."""
    page_area = abs(page.rect.width * page.rect.height)
    if page_area <= 0:
        return 0.0
    boxes = []
    for item in page.get_images(full=True):
        try:
            bbox = page.get_image_bbox(item)
        except Exception:
            continue
        if bbox.is_empty or bbox.width <= 1 or bbox.height <= 1:
            continue
        boxes.append((bbox.x0, bbox.y0, bbox.x1, bbox.y1))
    if not boxes:
        return 0.0
    # coarse union: clip boxes against the page, then rasterise into a strip grid
    clipped = []
    for x0, y0, x1, y1 in boxes:
        x0 = max(x0, page.rect.x0)
        y0 = max(y0, page.rect.y0)
        x1 = min(x1, page.rect.x1)
        y1 = min(y1, page.rect.y1)
        if x1 > x0 and y1 > y0:
            clipped.append((x0, y0, x1, y1))
    if not clipped:
        return 0.0
    covered = 0.0
    for i, a in enumerate(clipped):
        covered += (a[2] - a[0]) * (a[3] - a[1])
    # subtract overlaps roughly: scale down when boxes overlap heavily
    total = sum((b[2] - b[0]) * (b[3] - b[1]) for b in clipped)
    if total <= 0:
        return 0.0
    overlap_factor = min(1.0, page_area / total)
    return min(1.0, covered * overlap_factor / page_area)


def _median_font(page) -> float:
    sizes = []
    try:
        data = page.get_text("dict")
    except Exception:
        return 0.0
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if span.get("text", "").strip():
                    sizes.append(round(float(span.get("size", 0)), 1))
    return float(median(sizes)) if sizes else 0.0


def classify_page(chars: int, blocks: int, image_ratio: float) -> str:
    if chars >= TEXT_MIN_CHARS and blocks >= TEXT_MIN_BLOCKS and image_ratio < 0.8:
        return "text"
    if image_ratio >= IMAGE_MIN_RATIO and chars < TEXT_MIN_CHARS:
        return "image"
    if chars >= MIXED_MIN_CHARS:
        return "mixed"
    return "image"


def detect(pdf_path: str, page_spec: str = "") -> dict:
    doc = pymupdf.open(pdf_path)
    if doc.needs_pass:
        doc.close()
        raise SystemExit(
            "PDF 已加密，需要密码。请先解密或用其他方式提供可读副本，"
            "本技能不会尝试绕过保护。"
        )

    total = doc.page_count
    pages = []
    cjk_total = 0
    latin_total = 0

    for number in _parse_pages(page_spec, total):
        page = doc[number - 1]
        text = page.get_text("text", sort=True).strip()
        blocks = [
            b for b in page.get_text("blocks", sort=True)
            if len(str(b[4]).strip()) >= 3
        ]
        image_ratio = _image_coverage(page)
        font = _median_font(page)
        page_type = classify_page(len(text), len(blocks), image_ratio)

        cjk = len([c for c in text if "\u4e00" <= c <= "\u9fff"])
        latin = sum(1 for c in text if c.isalpha() and ord(c) < 128)
        cjk_total += cjk
        latin_total += latin

        pages.append({
            "page": number,
            "chars": len(text),
            "blocks": len(blocks),
            "image_ratio": round(image_ratio, 3),
            "median_font": font,
            "type": page_type,
            "cjk_chars": cjk,
            "latin_chars": latin,
        })

    text_pages = sum(1 for p in pages if p["type"] == "text")
    image_pages = sum(1 for p in pages if p["type"] == "image")
    mixed_pages = [p["page"] for p in pages if p["type"] == "mixed"]
    counted = len(pages)

    if counted == 0:
        overall = "empty"
    elif text_pages / counted >= 0.8:
        overall = "text-based"
    elif image_pages / counted >= 0.8:
        overall = "scanned"
    else:
        overall = "mixed"

    # language: CJK share of alphabetic characters
    lang_share = cjk_total / (cjk_total + latin_total) if (cjk_total + latin_total) else 0.0
    if lang_share >= 0.6:
        language = "zh"
    elif lang_share <= 0.1:
        language = "en"
    elif lang_share >= 0.3:
        language = "bilingual"   # e.g. SV/EN double column with CJK glossary
    else:
        language = "other"

    # render advice
    fonts = [p["median_font"] for p in pages if p["type"] in ("text", "mixed") and p["median_font"] > 0]
    body_font = float(median(fonts)) if fonts else 0.0
    if body_font and body_font < 7.5:
        zoom = 4.0
    elif body_font and body_font < 9:
        zoom = 3.0
    else:
        zoom = 2.0
    image_zoom = max(3.0, zoom)  # scans need >= ~216 dpi for reliable reading

    result = {
        "pdf": str(pdf_path),
        "total_pages": total,
        "analyzed_pages": counted,
        "overall_type": overall,
        "language": language,
        "language_detail": {
            "cjk_chars": cjk_total,
            "latin_chars": latin_total,
            "cjk_share": round(lang_share, 3),
        },
        "counts": {
            "text": text_pages,
            "image": image_pages,
            "mixed": len(mixed_pages),
        },
        "mixed_pages": mixed_pages,
        "recommended": {
            "text_zoom": zoom,
            "image_zoom": image_zoom,
            "body_font_size": body_font,
            "vision_batch_pages": 5,
            "note": "视觉识读请按 vision_batch_pages 分批，避免一次读太多页丢失细节",
        },
        "pages": pages,
    }
    doc.close()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("--out", help="write the JSON report to this path")
    parser.add_argument("--pages", default="", help="page range, e.g. 1-5,9")
    parser.add_argument("--quiet", action="store_true", help="do not print the JSON")
    args = parser.parse_args()

    result = detect(args.pdf, args.pages)
    if args.out:
        write_json(args.out, result)
    if not args.quiet:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
