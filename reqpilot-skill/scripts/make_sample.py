#!/usr/bin/env python3
"""Create the regression fixture: a small 5-page specification PDF + entries.json.

Page 1  cover (text)
Page 2  chapter 1 (text)
Page 3  chapter 2 + a drawn table (text)
Page 4  chapter 3 + a drawn figure (text)
Page 5  chapter 4 rendered as an image only (simulates a scanned page)

Usage:  python make_sample.py [--outdir assets/samples]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf

from _common import write_json

FIG_TEXT = [
    ("1 Scope", "This specification defines the requirements for the exhaust gas sensor used in the aftertreatment system."),
    ("1.1 General", "All values in this document are valid at an ambient temperature of 23 degrees C unless stated otherwise."),
    ("2 Performance", "Performance requirements depend on the mounting position of the sensor."),
    ("2.1 Measuring range and accuracy", "Measurement range is 0 to 3000 ppm for both mounting positions."),
]

BODY_2 = ("Accuracy is +/- 3 ppm in the range 0 to 100 ppm when the sensor is mounted at the ATS.",
          "Accuracy is +/- 5 ppm in the range 0 to 100 ppm when the sensor is mounted at the EO.")

BODY_3 = ("The sensor signals are defined in Table 1.",
          "Environmental requirements are verified according to Table 2.",
          "The sensor shall withstand 40 cycles between -40 degrees C and 125 degrees C.")

SCAN_LINES = [
    "4 Documentation",
    "4.1 Retention",
    "Test reports shall be retained for 12 years.",
]


def _text(page, x, y, text, size=11, bold=False):
    page.insert_text((x, y), text, fontsize=size,
                     fontname="helv" if not bold else "hebo", color=(0, 0, 0))


def _wrap(page, rect, text, size=11):
    page.insert_textbox(rect, text, fontsize=size, fontname="helv", color=(0, 0, 0))


def build_pdf(out: Path) -> None:
    doc = pymupdf.open()

    # ---- page 1 cover
    page = doc.new_page()
    _text(page, 60, 120, "SAMPLE SPECIFICATION STD9001", 20, bold=True)
    _text(page, 60, 150, "Exhaust Gas Sensor - Technical Requirements", 13)
    _text(page, 60, 185, "Revision: A", 11)
    _text(page, 60, 205, "Status: sample document for regression testing", 11)

    # ---- page 2 chapter 1
    page = doc.new_page()
    _text(page, 60, 70, FIG_TEXT[0][0], 14, bold=True)
    _wrap(page, pymupdf.Rect(60, 90, 520, 150), FIG_TEXT[0][1])
    _text(page, 60, 180, FIG_TEXT[1][0], 12, bold=True)
    _wrap(page, pymupdf.Rect(60, 200, 520, 260), FIG_TEXT[1][1])

    # ---- page 3 chapter 2 + table
    page = doc.new_page()
    _text(page, 60, 70, FIG_TEXT[2][0], 14, bold=True)
    _wrap(page, pymupdf.Rect(60, 90, 520, 140), FIG_TEXT[2][1])
    _text(page, 60, 170, FIG_TEXT[3][0], 12, bold=True)
    _wrap(page, pymupdf.Rect(60, 190, 520, 230), FIG_TEXT[3][1])
    _wrap(page, pymupdf.Rect(60, 250, 520, 300), BODY_2[0])
    _wrap(page, pymupdf.Rect(60, 310, 520, 360), BODY_2[1])
    _wrap(page, pymupdf.Rect(60, 380, 520, 420), BODY_3[0])

    # table 1
    rows = [("Byte", "Signal", "Range"),
            ("0", "Sensor status", "0 to 3"),
            ("1", "NOx value", "0 to 3000 ppm"),
            ("2", "Supply voltage", "9 to 32 V")]
    top, left, row_h, col_w = 440, 60, 22, 150
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            x0, y0 = left + c * col_w, top + r * row_h
            page.draw_rect(pymupdf.Rect(x0, y0, x0 + col_w, y0 + row_h), color=(0, 0, 0), width=0.7)
            _text(page, x0 + 5, y0 + 15, value, 10, bold=(r == 0))
    _text(page, 60, 430, "Table 1 Signal definition", 9)

    # ---- page 4 chapter 3 + figure
    page = doc.new_page()
    _text(page, 60, 70, "3 Environmental", 14, bold=True)
    _wrap(page, pymupdf.Rect(60, 90, 520, 140), BODY_3[1])
    _text(page, 60, 180, "3.1 Temperature cycling", 12, bold=True)
    _wrap(page, pymupdf.Rect(60, 200, 520, 250), BODY_3[2])
    # drawn figure: temperature profile
    page.draw_rect(pymupdf.Rect(80, 300, 480, 430), color=(0.2, 0.2, 0.2), width=1)
    points = [(80, 420), (160, 320), (240, 320), (320, 420), (400, 420), (480, 320)]
    for start, end in zip(points, points[1:]):
        page.draw_line(pymupdf.Point(*start), pymupdf.Point(*end), color=(0, 0, 0.6), width=1.6)
    _text(page, 80, 280, "Fig. 1 Temperature profile", 9)

    # ---- page 5 scanned page (image only)
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    try:
        font_big = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 40)
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 28)
    except OSError:  # pragma: no cover
        font_big = font = ImageFont.load_default(size=28)
    draw.text((110, 150), SCAN_LINES[0], fill="black", font=font_big)
    draw.text((110, 260), SCAN_LINES[1], fill="black", font=font)
    draw.text((110, 340), SCAN_LINES[2], fill="black", font=font)
    image_path = out.parent / "figures" / "scan_page.jpg"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(image_path, format="JPEG", quality=80, optimize=True)
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(0, 0, 595, 842), filename=str(image_path))

    out.parent.mkdir(parents=True, exist_ok=True)
    doc.set_metadata({
        "title": "Sample Specification — ReqPilot Skill",
        "author": "ReqPilot Skill",
        "creator": "ReqPilot Skill",
        "producer": "ReqPilot Skill",
        "subject": "Hypothetical supplier specification used as a pipeline sample",
    })
    doc.save(out, garbage=3, deflate=True)
    doc.close()


def build_entries(pdf: Path, outdir: Path) -> dict:
    from PIL import Image, ImageDraw

    # a small standalone figure used by the Figures sheet
    figure_path = outdir / "figures" / "fig_temperature.png"
    figure_path.parent.mkdir(parents=True, exist_ok=True)
    canvas = Image.new("RGB", (900, 380), "white")
    pen = ImageDraw.Draw(canvas)
    pen.rectangle([20, 20, 880, 360], outline=(40, 40, 40), width=3)
    pen.line([(60, 300), (240, 80), (420, 80), (600, 300), (780, 80)], fill=(10, 60, 160), width=6)
    canvas.save(figure_path)

    entries = [
        {
            "section_no": "1.0", "level": 1, "page": 2,
            "title_en": "Scope",
            "title_zh": "范围",
            "text_en": FIG_TEXT[0][1],
            "text_zh": "本规范规定了用于后处理系统的排气传感器要求。",
            "locator": "p2 ¶1",
        },
        {
            "section_no": "1.1", "level": 2, "page": 2,
            "title_en": "General",
            "title_zh": "总则",
            "text_en": FIG_TEXT[1][1],
            "text_zh": "除另有说明外，本文件所有数值均在环境温度 23 摄氏度 下有效。",
            "locator": "p2 ¶3",
        },
        {
            "section_no": "2.0", "level": 1, "page": 3,
            "title_en": "Performance",
            "title_zh": "性能",
            "text_en": FIG_TEXT[2][1],
            "text_zh": "性能要求取决于传感器的安装位置。",
            "locator": "p3 ¶1",
        },
        {
            "section_no": "2.1", "level": 2, "page": 3,
            "title_en": "Measuring range and accuracy",
            "title_zh": "量程与精度",
            "text_en": FIG_TEXT[3][1],
            "text_zh": "两种安装位置的测量范围均为 0 至 3000 ppm。",
            "locator": "p3 ¶3",
        },
        {
            "section_no": "2.1-1", "level": 3, "page": 3,
            "title_en": "Accuracy at ATS mounting position",
            "title_zh": "ATS 安装位置的精度",
            "text_en": BODY_2[0],
            "text_zh": "传感器安装在 ATS 时，在 0 至 100 ppm 范围内精度为 +/- 3 ppm。",
            "locator": "p3 ¶4",
        },
        {
            "section_no": "2.1-2", "level": 3, "page": 3,
            "title_en": "Accuracy at EO mounting position",
            "title_zh": "EO 安装位置的精度",
            "text_en": BODY_2[1],
            "text_zh": "传感器安装在 EO 时，在 0 至 100 ppm 范围内精度为 +/- 5 ppm。",
            "locator": "p3 ¶5",
        },
        {
            "section_no": "2.2", "level": 2, "page": 3,
            "title_en": "Signal interface",
            "title_zh": "信号接口",
            "text_en": BODY_3[0],
            "text_zh": "传感器信号的字节定义见表 1。",
            "locator": "p3 ¶6",
            "table_ref": "TB1_Signal",
        },
        {
            "section_no": "3.0", "level": 1, "page": 4,
            "title_en": "Environmental",
            "title_zh": "环境",
            "text_en": BODY_3[1],
            "text_zh": "环境要求按表 2 进行验证。",
            "locator": "p4 ¶1",
        },
        {
            "section_no": "3.1", "level": 2, "page": 4,
            "title_en": "Temperature cycling",
            "title_zh": "温度循环",
            "text_en": BODY_3[2],
            "text_zh": "传感器应承受 -40 摄氏度 至 125 摄氏度 之间的 40 个循环。",
            "locator": "p4 ¶3",
            "figure_ref": "Fig1",
        },
        {
            "section_no": "4.0", "level": 1, "page": 5,
            "title_en": "Documentation",
            "title_zh": "文档",
            "text_en": "",
            "text_zh": "",
            "locator": "p5",
        },
        {
            "section_no": "4.1", "level": 2, "page": 5,
            "title_en": "Retention",
            "title_zh": "留存",
            "text_en": SCAN_LINES[2],
            "text_zh": "试验报告应留存 12 年。",
            "locator": "p5",
        },
    ]

    return {
        "schema": "reqpilot-skill/entries@2",
        "source": {
            "pdf": pdf.name,
            "title": "Exhaust Gas Sensor - Technical Requirements",
            "doc_no": "STD9001",
            "revision": "A",
            "language": "en",
            "pdf_type": "mixed",
            "pages": 5,
        },
        "profile": "bilingual",
        "extractor": {"tool": "make_sample.py", "needs_review": False},
        "figures": [{
            "id": "Fig1",
            "caption": "Temperature profile",
            "page": 4,
            "entry_ref": "3.1",
            "file": "figures/fig_temperature.png",
        }],
        "detail_tables": [{
            "sheet": "TB1_Signal",
            "table_no": "TB1",
            "caption": "Signal definition",
            "source_page": 3,
            "entry_ref": "2.2",
            "columns": ["Byte", "Signal", "Range"],
            "rows": [
                ["0", "Sensor status", "0 to 3"],
                ["1", "NOx value", "0 to 3000 ppm"],
                ["2", "Supply voltage", "9 to 32 V"],
            ],
        }],
        "entries": entries,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", default="")
    args = parser.parse_args()

    outdir = Path(args.outdir) if args.outdir else Path(__file__).resolve().parents[1] / "assets" / "samples"
    pdf = outdir / "sample_spec.pdf"
    build_pdf(pdf)
    data = build_entries(pdf, outdir)
    write_json(outdir / "sample_entries.json", data)
    print(f"sample pdf  : {pdf}")
    print(f"sample data : {outdir / 'sample_entries.json'}")
    print(f"entries     : {len(data['entries'])}, tables: {len(data['detail_tables'])}, figures: {len(data['figures'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
