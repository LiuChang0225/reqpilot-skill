#!/usr/bin/env python3
"""Regenerate assets/template_compliance_matrix.xlsx from the same code path
that produces real deliverables, so the template can never drift.

Usage: python make_template.py [--out assets/template_compliance_matrix.xlsx]
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

from PIL import Image, ImageDraw

from _common import ROOT, clean_xlsx_props
from build_xlsx import build_workbook

DEMO = {
    "schema": "reqpilot-skill/entries@2",
    "source": {
        "pdf": "TEMPLATE",
        "title": "模板样例 — 结构演示（非真实文档）",
        "doc_no": "TEMPLATE",
        "revision": "-",
        "language": "en",
        "pdf_type": "text-based",
        "pages": 3,
    },
    "profile": "bilingual",
    "extractor": {"tool": "make_template.py", "needs_review": False},
    "figures": [{
        "id": "Fig1", "caption": "样例示意图", "page": 2, "entry_ref": "1.1-2",
        "file": "figures/template_figure.png",
    }],
    "detail_tables": [{
        "sheet": "TB1_Signal",
        "table_no": "TB1",
        "caption": "Signal definition",
        "source_page": 2,
        "entry_ref": "1.1-1",
        "columns": ["Byte", "Signal", "Range"],
        "rows": [
            ["0", "Sensor status", "0 to 3"],
            ["1", "NOx value", "0 to 3000 ppm"],
            ["2", "Supply voltage", "9 to 32 V"],
        ],
    }],
    "entries": [
        {"section_no": "1.0", "level": 1, "page": 1, "title_en": "Chapter Title",
         "title_zh": "章标题", "text_en": "One-line scope statement of the chapter.",
         "text_zh": "本章一句话范围说明。", "locator": "p1 ¶1"},
        {"section_no": "1.1", "level": 2, "page": 1, "title_en": "Section Title",
         "title_zh": "节标题", "text_en": "Section description text here...",
         "text_zh": "节描述文字。", "locator": "p1 ¶3"},
        {"section_no": "1.1-1", "level": 3, "page": 1,
         "title_en": "Atomic sub-item (linked to a detail table)",
         "title_zh": "原子子条目（跳转表格）",
         "text_en": "Detailed requirement text that lives in its own table.",
         "text_zh": "具体要求的详细文本，对应独立表格。",
         "locator": "p1 ¶4", "table_ref": "TB1_Signal"},
        {"section_no": "1.1-2", "level": 3, "page": 2,
         "title_en": "Atomic sub-item (linked to a figure)",
         "title_zh": "原子子条目（关联图片）",
         "text_en": "Requirement illustrated by a figure.",
         "text_zh": "配有示意图的要求。", "locator": "p2 ¶1", "figure_ref": "Fig1"},
        {"section_no": "1.1-3", "level": 3, "page": 2,
         "title_en": "Atomic sub-item (plain text)",
         "title_zh": "原子子条目（纯文本）",
         "text_en": "Parent level keeps only the overview; details sink into children.",
         "text_zh": "父级只保留概述，具体内容下沉到子条目。", "locator": "p2 ¶2"},
    ],
}


def _figure(out_dir: Path) -> None:
    path = out_dir / "figures" / "template_figure.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas = Image.new("RGB", (700, 260), "white")
    pen = ImageDraw.Draw(canvas)
    pen.rectangle([10, 10, 690, 250], outline=(30, 60, 120), width=3)
    pen.line([(40, 200), (200, 60), (360, 60), (520, 200)], fill=(10, 60, 160), width=5)
    canvas.save(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    out = Path(args.out) if args.out else ROOT / "assets" / "template_compliance_matrix.xlsx"
    _figure(out.parent)
    wb, stats = build_workbook(DEMO, "bilingual", out.parent)
    schema = "ReqPilot Skill"
    stamp = dt.datetime.now()
    wb.properties.title = "Compliance Matrix Template"
    wb.properties.creator = schema
    wb.properties.lastModifiedBy = schema
    wb.properties.created = stamp
    wb.properties.modified = stamp
    wb.save(out)
    clean_xlsx_props(out)
    print(f"template written: {out}")
    print(f"sheets: {wb.sheetnames}")
    print(f"stats : {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
