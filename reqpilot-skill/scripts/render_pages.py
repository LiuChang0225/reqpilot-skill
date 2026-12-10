#!/usr/bin/env python3
"""Render PDF pages to PNG for visual reading, at a controllable resolution.

Usage:
    python render_pages.py input.pdf --outdir pages            # all pages, auto zoom
    python render_pages.py input.pdf --outdir pages --pages 1-6 --zoom 3
    python render_pages.py input.pdf --outdir pages --dpi 300
    python render_pages.py input.pdf --outdir pages --crop 8.0,12.0,60.0,40.0 --pages 7

Output: page_001.png ... plus a manifest.json describing zoom, size and batch plan.
`--crop` uses PDF points (origin top-left) and is the way to cut one figure out
of a page without a separate cropping script.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import pymupdf
except ImportError:  # pragma: no cover
    sys.exit("缺少依赖 pymupdf，请先执行: python -m pip install pymupdf")

from _common import write_json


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


def _parse_crop(spec: str | None):
    if not spec:
        return None
    parts = [float(p) for p in spec.split(",")]
    if len(parts) != 4:
        raise SystemExit("--crop 需要 4 个数字: x0,y0,x1,y1（单位 pt，左上角原点）")
    return parts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--pages", default="")
    parser.add_argument("--zoom", type=float, default=0)
    parser.add_argument("--dpi", type=int, default=0)
    parser.add_argument("--crop", default="")
    parser.add_argument("--quality", type=int, default=0,
                        help="若 >0 输出 JPEG（用于图片裁切，体积更小）")
    args = parser.parse_args()

    zoom = args.zoom
    if not zoom:
        zoom = (args.dpi / 72.0) if args.dpi else 2.0

    doc = pymupdf.open(args.pdf)
    total = doc.page_count
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    crop = _parse_crop(args.crop)

    produced = []
    for number in _parse_pages(args.pages, total):
        page = doc[number - 1]
        matrix = pymupdf.Matrix(zoom, zoom)
        if crop:
            clip = pymupdf.Rect(crop[0], crop[1], crop[2], crop[3])
            pix = page.get_pixmap(matrix=matrix, clip=clip, alpha=False)
        else:
            pix = page.get_pixmap(matrix=matrix, alpha=False)
        suffix = ".jpg" if args.quality else ".png"
        name = f"page_{number:03d}{suffix}" if not crop else f"crop_{number:03d}{suffix}"
        out = outdir / name
        if args.quality:
            pix.pil_save(str(out), format="JPEG", quality=args.quality, optimize=True)
        else:
            pix.save(str(out))
        produced.append({"page": number, "file": str(out), "width": pix.width, "height": pix.height})

    manifest = {
        "pdf": args.pdf,
        "total_pages": total,
        "zoom": zoom,
        "dpi": round(zoom * 72),
        "crop": crop,
        "files": produced,
        "batch_plan": [
            [p["page"] for p in produced[i:i + 5]] for i in range(0, len(produced), 5)
        ],
    }
    write_json(outdir / "manifest.json", manifest)
    print(json.dumps({"rendered": len(produced), "outdir": str(outdir),
                      "zoom": zoom, "dpi": manifest["dpi"]}, ensure_ascii=False))
    doc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
