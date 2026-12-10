#!/usr/bin/env python3
"""Render entries.json into the compliance-matrix workbook.

Usage:
    python build_xlsx.py --entries entries.json --out out.xlsx
    python build_xlsx.py --entries entries.json --out out.xlsx --profile mono
    python build_xlsx.py --entries entries.json --out out.xlsx --profile audit

Everything visual comes from `_styles.py`; the shipped template is generated
from this same module by `make_template.py`, so they cannot drift apart.

Sheets produced
---------------
Cover              document metadata + status legend
Compliance Matrix  the matrix itself (column set depends on the profile)
Table_Index        index of every detail-table sheet (when tables exist)
<detail sheets>    one sheet per complex table, with a back link to the matrix
Figures            one row per figure, image embedded (unless figure_inline)
Change_History     revision log, first row pre-filled
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path

try:
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.page import PageMargins
    from openpyxl.worksheet.properties import PageSetupProperties
except ImportError:  # pragma: no cover
    sys.exit("缺少依赖 openpyxl，请先执行: python -m pip install openpyxl")

from _common import clean_xlsx_props, col_letter, estimate_rows, load_json, safe_sheet_name
from _styles import (
    ALT_FILL, BORDER_ALL, BRAND, CENTER, COLUMNS, FONT_NAME, HEADER_ALIGN, HEADER_FILL,
    HEADER_FONT, L1_FILL, L1_FONT, L2_FONT, L3_FONT, LINK_FILL, LINK_FONT,
    LOGO_FILE, LOGO_WIDTH_PX, MAX_IMAGE_WIDTH_PX, NOTE_FONT, PROFILES, RULE_FILL,
    STATUS_COLOURS, STATUS_OPTIONS, SUBTITLE_FONT, TAB_COLOURS, TAB_DEFAULT,
    TINT, TITLE_FONT, WRAP_TOP, header_for,
)

MAIN_SHEET = "Compliance Matrix"
ROW_HEIGHT_BASE = 15
ROW_HEIGHT_MAX = 160


# ------------------------------------------------------------------ utilities
def _header(profile: str, key: str) -> str:
    return header_for(profile, key)


def _width(key: str) -> int:
    return COLUMNS[key][1]


def _align(key: str):
    return COLUMNS[key][2]


def _row_font_fill(level: int, zebra: bool):
    if level == 1:
        return L1_FONT, L1_FILL
    if level == 3:
        return L3_FONT, (ALT_FILL if zebra else None)
    return L2_FONT, (ALT_FILL if zebra else None)


def _row_height(values: dict, keys: list[str]) -> int:
    lines = 1
    for key in ("text_en", "text_zh", "title_en", "evidence"):
        if key in values and values[key]:
            lines = max(lines, estimate_rows(str(values[key]), _width(key)))
    return min(ROW_HEIGHT_MAX, max(ROW_HEIGHT_BASE, lines * ROW_HEIGHT_BASE))


def _sheet_name_for(table: dict) -> str:
    return safe_sheet_name(table.get("sheet") or table.get("table_no") or "Detail")


def _apply_tab(ws, name: str) -> None:
    """Colour the sheet tab with the brand palette."""
    if name not in (MAIN_SHEET, "Cover", "Table_Index", "Figures", "Change_History"):
        ws.sheet_properties.tabColor = TAB_DEFAULT
        return
    ws.sheet_properties.tabColor = TAB_COLOURS.get(name, TAB_DEFAULT)


def _label_style():
    return Font(name=FONT_NAME, size=10, bold=True, color=BRAND["forest"])


def _page(ws, landscape: bool = True, titles: str | None = "1:1") -> None:
    """Print setup: A4, fit to one page wide, repeated header, page footer.

    Without this, a 11-column matrix exports to a dozen portrait pages in PDF —
    which is exactly what people do before sending it to a reviewer.
    """
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.5, bottom=0.5,
                                  header=0.2, footer=0.2)
    if titles:
        ws.print_title_rows = titles
    ws.oddFooter.center.text = "&A  ·  page &P / &N"


# --------------------------------------------------------------------- sheets
def _cover(wb: Workbook, data: dict, profile: str, stats: dict) -> None:
    ws = wb.create_sheet("Cover")
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 72
    _apply_tab(ws, "Cover")
    _page(ws, landscape=False, titles=None)

    # brand logo (rasterised from the corporate SVG, see _styles.LOGO_FILE)
    ws.row_dimensions[1].height = 46
    logo = Path(__file__).resolve().parent.parent / LOGO_FILE
    if logo.exists():
        img = XLImage(str(logo))
        ratio = LOGO_WIDTH_PX / img.width if img.width else 1
        img.width = LOGO_WIDTH_PX
        img.height = int(img.height * ratio)
        ws.add_image(img, "A1")

    ws["A3"] = "Compliance Matrix"
    ws["A3"].font = TITLE_FONT
    ws["A4"] = "合规矩阵 · 由技术规范 PDF 转换生成"
    ws["A4"].font = SUBTITLE_FONT
    ws.row_dimensions[5].height = 5
    for col in ("A", "B"):
        ws[f"{col}5"].fill = RULE_FILL

    source = data.get("source", {})
    rows = [
        ("Document", source.get("title", "")),
        ("Document No.", source.get("doc_no", "")),
        ("Revision", source.get("revision", "")),
        ("Source PDF", Path(source.get("pdf", "")).name),
        ("PDF type", source.get("pdf_type", "")),
        ("Source language", source.get("language", "")),
        ("Column profile", profile),
        ("Entries", stats.get("entries", 0)),
        ("Atomic split items", stats.get("atomic", 0)),
        ("Detail tables", stats.get("tables", 0)),
        ("Figures", stats.get("figures", 0)),
        ("Generated", dt.datetime.now().strftime("%Y-%m-%d %H:%M")),
    ]
    label_font = _label_style()
    label_fill = PatternFill("solid", fgColor=TINT["primary"])
    for index, (label, value) in enumerate(rows, start=7):
        label_cell = ws.cell(row=index, column=1, value=label)
        label_cell.font = label_font
        label_cell.fill = label_fill
        label_cell.alignment = CENTER
        label_cell.border = BORDER_ALL
        cell = ws.cell(row=index, column=2, value=value)
        cell.alignment = WRAP_TOP
        cell.font = L2_FONT
        cell.border = BORDER_ALL

    legend_row = 7 + len(rows) + 1
    head = ws.cell(row=legend_row, column=1, value="Compliance Status")
    head.font = label_font
    head.fill = label_fill
    head.alignment = CENTER
    head.border = BORDER_ALL
    for offset, option in enumerate(STATUS_OPTIONS, start=1):
        cell = ws.cell(row=legend_row + offset, column=1, value=option)
        fill_hex, font_hex = STATUS_COLOURS[option]
        cell.fill = PatternFill("solid", fgColor=fill_hex)
        cell.font = Font(name=FONT_NAME, size=10, bold=True, color=font_hex)
        cell.alignment = CENTER
        cell.border = BORDER_ALL
        note = ws.cell(row=legend_row + offset, column=2,
                       value="下拉可选值，状态列已启用条件格式" if offset == 1 else "")
        note.font = NOTE_FONT

    tail = legend_row + len(STATUS_OPTIONS) + 2
    ws.cell(row=tail, column=1, value="Generated with ReqPilot Skill").font = NOTE_FONT


def _main(wb: Workbook, data: dict, profile: str, base_dir: Path) -> tuple[int, int, dict]:
    keys = PROFILES[profile]
    ws = wb.create_sheet(MAIN_SHEET)
    _apply_tab(ws, MAIN_SHEET)
    _page(ws)

    for index, key in enumerate(keys, start=1):
        cell = ws.cell(row=1, column=index, value=_header(profile, key))
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGN
        cell.border = BORDER_ALL
        ws.column_dimensions[col_letter(index)].width = _width(key)
    ws.row_dimensions[1].height = 32

    tables = {_sheet_name_for(t): t for t in data.get("detail_tables", [])}
    figures = {f.get("id"): f for f in data.get("figures", [])}
    # Figures sheet starts at row 2, in declaration order — known before it is written
    figure_rows: dict[str, int] = {
        item.get("id"): index + 2 for index, item in enumerate(data.get("figures", []))
    }
    inline = bool(data.get("figure_inline"))
    col_index = {key: i + 1 for i, key in enumerate(keys)}
    status_col = col_index.get("status")
    link_col = col_index.get("link")
    evidence_col = col_index.get("evidence")

    zebra = False
    for offset, entry in enumerate(data.get("entries", []), start=1):
        row = offset + 1
        level = int(entry.get("level", 2))
        zebra = not zebra if level >= 2 else False
        font, fill = _row_font_fill(level, zebra)

        page = entry.get("page")
        if entry.get("page_end") and entry.get("page_end") != page:
            page_text = f"{page}-{entry['page_end']}"
        else:
            page_text = page

        values = {
            "no": offset,
            "section_no": entry.get("section_no", ""),
            "title_en": entry.get("title_en", ""),
            "title_zh": entry.get("title_zh", ""),
            "page": page_text,
            "text_en": entry.get("text_en", ""),
            "text_zh": entry.get("text_zh", ""),
            "link": None,
            "status": None,
            "evidence": entry.get("evidence", ""),
            "locator": entry.get("locator", ""),
            "owner": entry.get("owner", ""),
        }

        for key in keys:
            cell = ws.cell(row=row, column=col_index[key], value=values.get(key))
            if cell.data_type == "f":
                cell.data_type = "s"
            cell.font = font
            cell.alignment = _align(key)
            cell.border = BORDER_ALL
            if fill is not None:
                cell.fill = fill

        # ---- hyperlink to the detail table
        ref = entry.get("table_ref") or ""
        if ref and link_col:
            table = tables.get(safe_sheet_name(ref))
            if table:
                target = _sheet_name_for(table)
                cell = ws.cell(row=row, column=link_col,
                               value=f"→ {table.get('caption') or target}")
                cell.hyperlink = f"#'{target}'!A1"
                cell.font = LINK_FONT
                cell.alignment = WRAP_TOP
                cell.border = BORDER_ALL

        # ---- figure reference
        fig_id = entry.get("figure_ref") or ""
        if fig_id and evidence_col:
            figure = figures.get(fig_id)
            if figure and inline:
                file_path = (base_dir / figure.get("file", "")).resolve()
                if file_path.exists():
                    img = XLImage(str(file_path))
                    ratio = MAX_IMAGE_WIDTH_PX / img.width if img.width else 1
                    img.width = min(MAX_IMAGE_WIDTH_PX, img.width)
                    img.height = int(img.height * ratio)
                    ws.add_image(img, f"{col_letter(evidence_col)}{row}")
                    ws.row_dimensions[row].height = max(
                        ws.row_dimensions[row].height or 0,
                        math.ceil(img.height * 0.75) + 4,
                    )
            elif figure:
                cell = ws.cell(row=row, column=evidence_col, value=f"→ 图: {fig_id}")
                cell.hyperlink = f"#'Figures'!A{figure_rows.get(fig_id, 2)}"
                cell.font = LINK_FONT
                cell.alignment = WRAP_TOP
                cell.border = BORDER_ALL

        ws.row_dimensions[row].height = _row_height(values, keys)

    last_row = len(data.get("entries", [])) + 1
    last_col = len(keys)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{col_letter(last_col)}{last_row}"

    # status dropdown + colours (hard requirement, see SKILL.md H8)
    if status_col:
        letter = col_letter(status_col)
        dv = DataValidation(
            type="list",
            formula1='"' + ",".join(STATUS_OPTIONS) + '"',
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="Compliance Status",
            error="请从下拉列表中选择状态值",
            promptTitle="Compliance Status",
            prompt=", ".join(STATUS_OPTIONS),
            showInputMessage=True,
        )
        ws.add_data_validation(dv)
        dv.add(f"{letter}2:{letter}{max(last_row, 2)}")

        for option, (fill_hex, font_hex) in STATUS_COLOURS.items():
            ws.conditional_formatting.add(
                f"{letter}2:{letter}{max(last_row, 200)}",
                FormulaRule(
                    formula=[f'${letter}2="{option}"'],
                    fill=PatternFill("solid", fgColor=fill_hex, bgColor=fill_hex),
                    font=Font(name=L2_FONT.name, size=L2_FONT.size, color=font_hex),
                    stopIfTrue=False,
                ),
            )

    return last_row, last_col, figure_rows


def _table_index(wb: Workbook, data: dict) -> None:
    tables = data.get("detail_tables", [])
    if not tables:
        return
    ws = wb.create_sheet("Table_Index")
    _apply_tab(ws, "Table_Index")
    _page(ws)
    headers = ["Table No", "Caption", "Sheet", "Source Page", "Related Section", "Go"]
    for index, title in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=index, value=title)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGN
        cell.border = BORDER_ALL
        ws.column_dimensions[col_letter(index)].width = [14, 46, 22, 12, 16, 14][index - 1]
    ws.row_dimensions[1].height = 28

    for offset, table in enumerate(tables, start=1):
        row = offset + 1
        sheet = _sheet_name_for(table)
        values = [
            table.get("table_no", ""),
            table.get("caption", ""),
            sheet,
            table.get("source_page", ""),
            table.get("entry_ref", ""),
            None,
        ]
        for index, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=index, value=value)
            cell.font = L2_FONT
            cell.alignment = WRAP_TOP if index == 2 else CENTER
            cell.border = BORDER_ALL
            if offset % 2 == 0:
                cell.fill = ALT_FILL
        link = ws.cell(row=row, column=6, value="→ 跳转")
        link.hyperlink = f"#'{sheet}'!A1"
        link.font = LINK_FONT
        link.alignment = CENTER
        link.border = BORDER_ALL
        ws.row_dimensions[row].height = _row_height({"title_en": table.get("caption", "")},
                                                    ["title_en"])

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{len(tables) + 1}"


def _detail_sheets(wb: Workbook, data: dict) -> None:
    for table in data.get("detail_tables", []):
        sheet = _sheet_name_for(table)
        ws = wb.create_sheet(sheet)
        _apply_tab(ws, sheet)
        _page(ws, titles="1:3")

        columns = table.get("columns", [])
        rows = table.get("rows", [])
        ncols = max(1, len(columns))

        # row 1 — caption spans the whole table so it never collides with the header
        caption = " ".join(x for x in [table.get("table_no", ""), table.get("caption", "")] if x)
        title = ws.cell(row=1, column=1, value=caption)
        title.font = Font(name=FONT_NAME, size=12, bold=True, color=BRAND["forest"])
        title.alignment = Alignment(vertical="center", horizontal="left")
        if ncols > 1:
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
        ws.row_dimensions[1].height = 22

        # row 2 — back link on the left, source note on the right
        back = ws.cell(row=2, column=1, value="← 返回主表")
        back.hyperlink = f"#'{MAIN_SHEET}'!A1"
        back.font = LINK_FONT
        back.alignment = Alignment(vertical="center", horizontal="left")
        if table.get("source_page"):
            note = ws.cell(row=2, column=ncols, value=f"Source: p{table['source_page']}")
            note.font = NOTE_FONT
            note.alignment = Alignment(vertical="center", horizontal="right")
        ws.row_dimensions[2].height = 16

        # row 3 — table header
        header_row = 3
        for index, name in enumerate(columns, start=1):
            cell = ws.cell(row=header_row, column=index, value=name)
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.alignment = HEADER_ALIGN
            cell.border = BORDER_ALL

        for r, row_values in enumerate(rows, start=header_row + 1):
            for index, value in enumerate(row_values, start=1):
                cell = ws.cell(row=r, column=index, value=value)
                cell.font = L3_FONT
                cell.alignment = CENTER if len(str(value)) <= 16 else WRAP_TOP
                cell.border = BORDER_ALL
                if (r - header_row - 1) % 2 == 1:
                    cell.fill = ALT_FILL

        for index, name in enumerate(columns, start=1):
            sample = max([len(str(name))] + [len(str(r[index - 1])) for r in rows if len(r) >= index])
            ws.column_dimensions[col_letter(index)].width = max(12, min(40, sample + 4))

        ws.freeze_panes = f"A{header_row + 1}"
        if columns and rows:
            ws.auto_filter.ref = f"A{header_row}:{col_letter(len(columns))}{len(rows) + header_row}"


def _figures(wb: Workbook, data: dict, base_dir: Path) -> dict:
    figures = data.get("figures", [])
    mapping = {}
    if not figures:
        return mapping
    ws = wb.create_sheet("Figures")
    _apply_tab(ws, "Figures")
    _page(ws)
    headers = ["Figure ID", "Caption", "Source Page", "Used In", "Image"]
    widths = [12, 46, 12, 16, 60]
    for index, title in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=index, value=title)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGN
        cell.border = BORDER_ALL
        ws.column_dimensions[col_letter(index)].width = widths[index - 1]
    ws.row_dimensions[1].height = 28

    for offset, item in enumerate(figures, start=1):
        row = offset + 1
        mapping[item.get("id")] = row
        for index, value in enumerate(
                [item.get("id", ""), item.get("caption", ""), item.get("page", ""),
                 item.get("entry_ref", ""), None], start=1):
            cell = ws.cell(row=row, column=index, value=value)
            cell.font = L2_FONT
            cell.alignment = WRAP_TOP if index == 2 else CENTER
            cell.border = BORDER_ALL
        file_path = (base_dir / item.get("file", "")).resolve()
        if file_path.exists():
            img = XLImage(str(file_path))
            ratio = MAX_IMAGE_WIDTH_PX / img.width if img.width else 1
            img.width = min(MAX_IMAGE_WIDTH_PX, img.width)
            img.height = int(img.height * ratio)
            ws.add_image(img, f"E{row}")
            ws.row_dimensions[row].height = max(60, math.ceil(img.height * 0.75) + 4)
        else:
            ws.cell(row=row, column=5, value=f"缺失图片: {item.get('file','')}").font = NOTE_FONT
    ws.freeze_panes = "A2"
    return mapping


def _change_history(wb: Workbook) -> None:
    ws = wb.create_sheet("Change_History")
    _apply_tab(ws, "Change_History")
    _page(ws)
    headers = ["Date", "Version", "Change", "Author"]
    widths = [12, 10, 60, 16]
    for index, title in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=index, value=title)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGN
        cell.border = BORDER_ALL
        ws.column_dimensions[col_letter(index)].width = widths[index - 1]
    ws.row_dimensions[1].height = 28
    values = [dt.date.today().isoformat(), "V1", "首版生成（由 PDF 转换）", ""]
    for index, value in enumerate(values, start=1):
        cell = ws.cell(row=2, column=index, value=value)
        cell.font = L2_FONT
        cell.alignment = CENTER if index != 3 else WRAP_TOP
        cell.border = BORDER_ALL
    ws.row_dimensions[2].height = 24


# ------------------------------------------------------------------- assembly
def _source_grids(wb, data, restoration, pdf_path):
    """Place bound source tables in separate evidence sheets with physical segments."""
    from io import BytesIO
    import hashlib
    import pymupdf
    from source_restoration import bound_table_groups

    groups = bound_table_groups(data["entries"], restoration)
    if not groups:
        return {}
    source = Path(pdf_path).read_bytes() if pdf_path else None
    if source and hashlib.sha256(source).hexdigest() != restoration["source_sha256"]:
        raise ValueError("PDF does not match source-table evidence")
    original = pymupdf.open(stream=source, filetype="pdf") if source else None
    blocks = {block["id"]: block for block in restoration["blocks"]}
    targets = {}
    try:
        for logical_id, segments in groups.items():
            ws = wb.create_sheet("Source " + logical_id)
            ws.freeze_panes = "A3"
            row = 1
            for block in segments:
                table = block["table"]
                caption = blocks.get(block.get("caption_id"), {}).get("text")
                title = ws.cell(row, 1, caption or f"Source table · P{table['page']}")
                title.font = HEADER_FONT
                title.fill = HEADER_FILL
                title.alignment = WRAP_TOP
                targets[block["id"]] = (ws.title, row)
                ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=table["columnCount"])
                source_page = ws.cell(row + 1, 1, f"Physical page {table['page']} · {block['id']}")
                source_page.font = NOTE_FONT
                first = row + 2
                for index, width in enumerate(table["columnWidthsPoints"], 1):
                    dimension = ws.column_dimensions[col_letter(index)]
                    dimension.width = max(dimension.width, round(min(50, width / 6), 1))
                for index, height in enumerate(table["rowHeightsPoints"]):
                    ws.row_dimensions[first + index].height = max(18, height)
                for item in table["cells"]:
                    r, c = first + item["row"], 1 + item["column"]
                    cell = ws.cell(r, c, item["text"])
                    if cell.data_type == "f":
                        cell.data_type = "s"
                    cell.font = HEADER_FONT if item["header"] else L3_FONT
                    if item["header"]:
                        cell.fill = HEADER_FILL
                    cell.alignment, cell.border = WRAP_TOP, BORDER_ALL
                    if item["rowSpan"] > 1 or item["columnSpan"] > 1:
                        ws.merge_cells(start_row=r, start_column=c, end_row=r + item["rowSpan"] - 1,
                                       end_column=c + item["columnSpan"] - 1)
                    images = item["images"]
                    if original and len(images) == 1 and not item["text"]:
                        region = images[0]
                        crop = pymupdf.Rect(region["bbox"])
                        page = original[region["page"] - 1]
                        picture = XLImage(BytesIO(page.get_pixmap(
                            matrix=pymupdf.Matrix(2, 2), clip=crop, alpha=False,
                        ).tobytes("png")))
                        picture.width, picture.height = round(crop.width * 1.33), round(crop.height * 1.33)
                        ws.add_image(picture, cell.coordinate)
                row = first + table["rowCount"] + 1
    finally:
        if original:
            original.close()
    return targets


def build_workbook(data: dict, profile: str, base_dir: Path, restoration: dict | None = None, pdf_path: Path | None = None) -> tuple[Workbook, dict]:
    wb = Workbook()
    wb.remove(wb.active)
    stamp = dt.datetime.now()
    wb.properties.creator = "ReqPilot Skill"
    wb.properties.lastModifiedBy = "ReqPilot Skill"
    wb.properties.title = "Compliance Matrix"
    wb.properties.created = stamp
    wb.properties.modified = stamp

    tables = data.get("detail_tables", [])
    stats = {
        "entries": len(data.get("entries", [])),
        "atomic": sum(1 for e in data.get("entries", []) if "-" in str(e.get("section_no", ""))),
        "tables": len(tables),
        "figures": len(data.get("figures", [])),
    }

    _cover(wb, data, profile, stats)
    last_row, last_col, _ = _main(wb, data, profile, base_dir)
    _table_index(wb, data)
    _detail_sheets(wb, data)
    _figures(wb, data, base_dir)
    _change_history(wb)
    if restoration is not None:
        from quality_gate import trace_rows
        trace = wb.create_sheet("Source Trace")
        targets = _source_grids(wb, data, restoration, pdf_path)
        trace.freeze_panes = "A2"
        for values in trace_rows(data, restoration):
            trace.append(values)
            target = targets.get(values[1])
            if target:
                link = trace.cell(trace.max_row, 2)
                link.hyperlink = f"#'{target[0]}'!A{target[1]}"
                link.font = LINK_FONT
            for cell in trace[trace.max_row]:
                if cell.data_type == "f":
                    cell.data_type = "s"
                cell.alignment = WRAP_TOP
        trace.auto_filter.ref = trace.dimensions
        for cell in trace[1]:
            cell.font, cell.fill = HEADER_FONT, HEADER_FILL
        for index, width in enumerate((18, 30, 69, 16, 39, 17, 25), 1):
            trace.column_dimensions[col_letter(index)].width = width
    return wb, stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entries", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--restoration", help="Source-bound restoration JSON for source evidence sheets")
    parser.add_argument("--pdf", type=Path, help="Immutable PDF for source-table image evidence")
    parser.add_argument("--profile", choices=sorted(PROFILES), default="")
    args = parser.parse_args()

    entries_path = Path(args.entries).resolve()
    data = load_json(entries_path)
    profile = args.profile or data.get("profile") or "bilingual"
    if profile not in PROFILES:
        sys.exit(f"未知的 profile: {profile}")

    restoration = load_json(Path(args.restoration)) if args.restoration else None
    if restoration and restoration.get("source_sha256") != data.get("source", {}).get("sha256"):
        sys.exit("Restoration and entries source PDF SHA-256 differ")
    wb, stats = build_workbook(data, profile, entries_path.parent, restoration, args.pdf)

    missing = 0
    if profile != "mono":
        for entry in data.get("entries", []):
            if entry.get("text_en") and not entry.get("text_zh"):
                missing += 1
            if entry.get("title_en") and not entry.get("title_zh"):
                missing += 1
    if missing:
        print(f"[警告] {profile} 档位下有 {missing} 处中文字段为空，"
              f"交付前必须补齐（validate_matrix.py 会阻断）", file=sys.stderr)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    clean_xlsx_props(out)
    print(json.dumps({
        "out": str(out),
        "profile": profile,
        "sheets": len(wb.sheetnames),
        "sheet_names": wb.sheetnames,
        **stats,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
