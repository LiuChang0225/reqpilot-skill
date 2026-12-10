#!/usr/bin/env python3
"""Block the delivery until the matrix is structurally sound.

Usage:
    python validate_matrix.py --entries entries.json --xlsx out.xlsx \
        [--pdf input.pdf] [--log verification.md] [--strict]

Exit code 0 = deliverable may be handed over. Anything else = fix and rebuild.

Checks
------
E1  entries.json schema, numbering conventions, parent/ordinal integrity
E2  column profile detected from the header row matches a known profile
E3  header row and column count match that profile exactly
E4  row count and Section No. sequence match entries.json
E5  translation completeness (bilingual/audit profiles)
E6  status column has validation + conditional format + autofilter + freeze
E7  internal hyperlinks resolve; every detail sheet has a way back
E8  detail-table sheets exist with the documented header and row count
E9  figures exist on disk, are embedded, and stay within the width limit
E10 verbatim match of every entry against the source PDF text layer
E11 page numbers inside the PDF and non-decreasing
E12 glossary consistency (WARN by default, ERROR with --strict)
E13 numeric spot-check sheet is produced for the human review pass
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover
    sys.exit("缺少依赖 openpyxl，请先执行: python -m pip install openpyxl")

from _common import (ATOMIC_RE, ROOT, SOURCE_ID_RE, load_json, normalize,
                     numbers_in, safe_sheet_name, section_parts)
from _styles import (COLUMNS, MAX_IMAGE_WIDTH_PX, MAX_SHEETS_PER_WORKBOOK, PROFILES,
                     STATUS_OPTIONS, header_for, profile_headers)

MAIN_SHEET = "Compliance Matrix"


class Report:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, severity: str, code: str, message: str, detail: str = "") -> None:
        self.items.append({"severity": severity, "code": code,
                           "message": message, "detail": detail})

    def error(self, code: str, message: str, detail: str = "") -> None:
        self.add("ERROR", code, message, detail)

    def warn(self, code: str, message: str, detail: str = "") -> None:
        self.add("WARN", code, message, detail)

    @property
    def errors(self) -> list[dict]:
        return [i for i in self.items if i["severity"] == "ERROR"]

    @property
    def warnings(self) -> list[dict]:
        return [i for i in self.items if i["severity"] == "WARN"]


# ------------------------------------------------------------------ helpers
def _header_text(key: str) -> str:
    return COLUMNS[key][0]


def _link_target(cell) -> str:
    hyperlink = getattr(cell, "hyperlink", None)
    if not hyperlink:
        return ""
    for attr in ("location", "target"):
        value = getattr(hyperlink, attr, None)
        if value:
            return str(value)
    return str(hyperlink)


SHEET_IN_LINK = re.compile(r"#'?([^'!]+)'?!")


def _linked_sheet(cell) -> str:
    match = SHEET_IN_LINK.search(_link_target(cell))
    return match.group(1) if match else ""


def _detect_profile(header_cells: list[str]) -> str | None:
    for name, keys in PROFILES.items():
        expected = profile_headers(name)
        if [h.strip() for h in header_cells] == [h.strip() for h in expected]:
            return name
    return None


# ------------------------------------------------------------------- checks
def check_entries(data: dict, report: Report) -> dict:
    entries = data.get("entries", [])
    if not entries:
        report.error("E1", "entries.json 中没有任何条目")
        return {}

    seen: dict[str, dict] = {}
    order: list[str] = []
    atomic_groups: dict[str, list[int]] = {}

    for index, entry in enumerate(entries, start=1):
        where = f"第{index}条 {entry.get('section_no', '?')}"
        section_no = str(entry.get("section_no", "")).strip()
        if not (ATOMIC_RE.match(section_no) or SOURCE_ID_RE.match(section_no)):
            report.error("E1", f"{where}: 编号格式非法（只允许 2.1 / 3.3.1 / APP1 / 2.1-1 形式）",
                         section_no)
        if section_no in seen:
            report.error("E1", f"{where}: 编号重复", section_no)
        seen[section_no] = entry
        order.append(section_no)

        level = int(entry.get("level", 0))
        if level not in (1, 2, 3):
            report.error("E1", f"{where}: level 必须是 1/2/3，实际 {level}")
        is_atomic = bool(ATOMIC_RE.match(section_no))
        if level == 3 and not is_atomic:
            report.error("E1", f"{where}: level=3 但编号不是短横线原子编号")
        if level < 3 and is_atomic:
            report.error("E1", f"{where}: 短横线原子编号必须标 level=3")
        if level == 3:
            parent, ordinal = section_parts(section_no)
            if parent not in seen:
                report.error("E1", f"{where}: 父条目 {parent} 不在子条目之前出现")
            atomic_groups.setdefault(parent, []).append(ordinal)
        if level == 1 and not re.match(r"^(\d+\.0|APP[A-Z0-9]*|INTRO)$", section_no):
            report.warn("E1", f"{where}: level=1 建议用 N.0 或 APPn 形式", section_no)

        page = entry.get("page")
        if not isinstance(page, int) or page < 1:
            report.error("E1", f"{where}: page 必须是 >=1 的整数", str(page))
        page_end = entry.get("page_end")
        if page_end is not None and isinstance(page, int) and page_end < page:
            report.error("E1", f"{where}: page_end 小于 page")
        if not str(entry.get("title_en", "")).strip():
            report.warn("E1", f"{where}: 标题为空", section_no)

    for parent, ordinals in atomic_groups.items():
        if ordinals != list(range(1, len(ordinals) + 1)):
            report.error("E1", f"{parent} 下的原子编号不连续或乱序: {ordinals}")

    # parent must precede its children in document order
    for index, section_no in enumerate(order):
        match = ATOMIC_RE.match(section_no)
        if not match:
            continue
        parent = match.group(1)
        if parent in seen and order.index(parent) > index:
            report.error("E1", f"{section_no}: 子条目出现在父条目 {parent} 之前")

    # page monotonicity
    pages = [e.get("page") for e in entries if isinstance(e.get("page"), int)]
    for previous, current in zip(pages, pages[1:]):
        if current < previous:
            report.warn("E1", f"页码出现回退: {previous} → {current}",
                        "条目顺序或页归属可能有误")
            break

    return {"entries": entries, "seen": seen}


def check_workbook(path: Path, data: dict, report: Report, base_dir: Path | None = None) -> dict:
    if not path.exists():
        report.error("E2", f"找不到 Excel: {path}")
        return {}
    base_dir = base_dir or path.parent

    wb = load_workbook(path)
    names = wb.sheetnames
    if MAIN_SHEET not in names:
        report.error("E2", f"缺少主表 Sheet 「{MAIN_SHEET}」", ", ".join(names))
        return {"wb": wb}

    ws = wb[MAIN_SHEET]
    header = [str(ws.cell(row=1, column=c).value or "").strip()
              for c in range(1, ws.max_column + 1)]
    profile = _detect_profile(header)
    if profile is None:
        expected = {name: profile_headers(name) for name in PROFILES}
        report.error("E2", "表头与任何已知列档位都不匹配", json.dumps(
            {"actual": header, "expected": expected}, ensure_ascii=False))
        return {"wb": wb, "ws": ws, "profile": None}

    keys = PROFILES[profile]
    if ws.max_column != len(keys):
        report.error("E3", f"{profile} 档位应有 {len(keys)} 列，实际 {ws.max_column}")
    for index, key in enumerate(keys, start=1):
        expected_text = header_for(profile, key)
        actual = str(ws.cell(row=1, column=index).value or "").strip()
        if actual != expected_text:
            report.error("E3", f"第{index}列表头应为「{expected_text}」，实际「{actual}」")

    entries = data.get("entries", [])
    if ws.max_row != len(entries) + 1:
        report.error("E4", f"主表应有 {len(entries) + 1} 行（含表头），实际 {ws.max_row}")

    col_index = {key: i + 1 for i, key in enumerate(keys)}
    section_col = col_index.get("section_no")
    for offset, entry in enumerate(entries, start=1):
        row = offset + 1
        value = str(ws.cell(row=row, column=section_col).value or "").strip()
        expected = str(entry.get("section_no", "")).strip()
        if value != expected:
            report.error("E4", f"第{row}行 Section No. 应为 {expected}，实际 {value}")
            break

    # ---- E5 translation completeness
    if "text_zh" in keys:
        missing_text, missing_title = [], []
        for offset, entry in enumerate(entries, start=1):
            row = offset + 1
            if str(entry.get("text_en", "")).strip() and not str(
                    ws.cell(row=row, column=col_index["text_zh"]).value or "").strip():
                missing_text.append(f"{entry.get('section_no')}@row{row}")
            if str(entry.get("title_en", "")).strip() and not str(
                    ws.cell(row=row, column=col_index["title_zh"]).value or "").strip():
                missing_title.append(f"{entry.get('section_no')}@row{row}")
        if missing_text:
            report.error("E5", f"译文缺失 {len(missing_text)}/{len(entries)} 条",
                         ", ".join(missing_text[:10]))
        if missing_title:
            report.error("E5", f"译文标题缺失 {len(missing_title)}/{len(entries)} 条",
                         ", ".join(missing_title[:10]))

    # ---- E6 interactive controls
    if "status" in keys:
        letter = ws.cell(row=1, column=col_index["status"]).column_letter
        validations = list(getattr(ws.data_validations, "dataValidation", []))
        if not validations:
            report.error("E6", "状态列没有数据验证（下拉），无法保证状态取值一致")
        else:
            covered = any(
                str(letter) in str(rng) for dv in validations for rng in dv.sqref.ranges
            )
            if not covered:
                report.warn("E6", f"数据验证未覆盖状态列 {letter}")
            for dv in validations:
                formula = str(getattr(dv, "formula1", "") or "")
                for option in STATUS_OPTIONS:
                    if option not in formula:
                        report.warn("E6", f"下拉缺少状态取值「{option}」")
                        break
        if not list(ws.conditional_formatting):
            report.error("E6", "状态列没有条件格式，无法一眼识别合规状态")
        if not ws.auto_filter.ref:
            report.error("E6", "主表没有启用筛选（autofilter）")
        if not ws.freeze_panes:
            report.error("E6", "主表没有冻结窗格")

    # ---- E7 links
    detail_sheets = {safe_sheet_name(t.get("sheet") or t.get("table_no") or "Detail")
                     for t in data.get("detail_tables", [])}
    linked = set()
    if "link" in keys:
        for row in range(2, ws.max_row + 1):
            target = _linked_sheet(ws.cell(row=row, column=col_index["link"]))
            if target:
                linked.add(target)
                if target not in names:
                    report.error("E7", f"第{row}行链接指向不存在的 Sheet「{target}」")
    for sheet in detail_sheets:
        if sheet not in names:
            report.error("E7", f"表格 Sheet「{sheet}」不存在")
            continue
        if sheet not in linked:
            report.error("E7", f"表格 Sheet「{sheet}」在主表里没有入口链接")
        detail_ws = wb[sheet]
        back = False
        for row in (1, 2):
            for column in range(1, 6):
                if _linked_sheet(detail_ws.cell(row=row, column=column)) == MAIN_SHEET:
                    back = True
        if not back:
            report.error("E7", f"表格 Sheet「{sheet}」缺少返回主表的链接")

    # ---- E8 detail tables
    for table in data.get("detail_tables", []):
        sheet = safe_sheet_name(table.get("sheet") or table.get("table_no") or "Detail")
        if sheet not in names:
            continue
        detail_ws = wb[sheet]
        columns = table.get("columns", [])
        rows = table.get("rows", [])
        if detail_ws.max_row != len(rows) + 3:
            report.error("E8", f"「{sheet}」应有 {len(rows) + 3} 行，实际 {detail_ws.max_row}")
        for index, title in enumerate(columns, start=1):
            actual = str(detail_ws.cell(row=3, column=index).value or "").strip()
            if actual != str(title).strip():
                report.error("E8", f"「{sheet}」第{index}列表头应为「{title}」，实际「{actual}」")

    # ---- E9 figures
    figures = data.get("figures", [])
    main_images = list(getattr(ws, "_images", []))
    if figures:
        inline = bool(data.get("figure_inline"))
        missing = [f.get("file") for f in figures
                   if not (base_dir / f.get("file", "")).resolve().exists()]
        if missing:
            report.error("E9", "图片文件不存在", ", ".join(str(m) for m in missing))
        if inline:
            if not main_images:
                report.error("E9", "声明 figure_inline 但主表没有嵌入图片")
        else:
            if "Figures" not in names:
                report.error("E9", "有图片但缺少 Figures Sheet")
            else:
                figures_ws = wb["Figures"]
                embedded = len(list(getattr(figures_ws, "_images", [])))
                if embedded < len(figures) - len(missing):
                    report.error("E9", f"Figures Sheet 只嵌入 {embedded} 张，应为 {len(figures) - len(missing)} 张")
        for image in main_images:
            if image.width and image.width > MAX_IMAGE_WIDTH_PX + 1:
                report.error("E9", f"主表图片宽度 {image.width}px 超过上限 {MAX_IMAGE_WIDTH_PX}px")
                break

    # ---- E12 sheet naming / volume
    for name in names:
        if len(name) > 31:
            report.error("E12", f"Sheet 名称超过 31 字符: {name}")
        if re.search(r"[\\/*?:\[\]]", name):
            report.error("E12", f"Sheet 名称含非法字符: {name}")
    if len(names) > MAX_SHEETS_PER_WORKBOOK:
        report.warn("E12", f"共 {len(names)} 个 Sheet，超过 {MAX_SHEETS_PER_WORKBOOK} 个，"
                          "建议按主题聚合并在 Table_Index 标注")
    if "Change_History" not in names:
        report.warn("E12", "缺少 Change_History Sheet（评审/审计场景需要）")

    return {"wb": wb, "ws": ws, "profile": profile, "col_index": col_index, "names": names}


GRAM = 5


def _grams(text: str, n: int = GRAM) -> set[str]:
    words = normalize(text).split()
    if len(words) <= n:
        return set()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def check_pdf(pdf_path: Path, data: dict, report: Report) -> dict:
    try:
        import pymupdf
    except ImportError:
        report.warn("E10", "未安装 pymupdf，跳过原文一致性比对")
        return {}

    doc = pymupdf.open(pdf_path)
    total = doc.page_count
    text_cache: dict[int, str] = {}
    gram_cache: dict[int, set[str]] = {}

    def page_text(number: int) -> str:
        if number not in text_cache:
            text_cache[number] = normalize(doc[number - 1].get_text("text", sort=True))
        return text_cache[number]

    def page_grams(number: int) -> set[str]:
        if number not in gram_cache:
            gram_cache[number] = _grams(page_text(number))
        return gram_cache[number]

    mismatched, low_recall, empty_pages, number_misses = [], [], [], []

    for entry in data.get("entries", []):
        page = entry.get("page")
        if not isinstance(page, int) or not 1 <= page <= total:
            report.error("E11", f"{entry.get('section_no')}: 页码 {page} 超出 PDF 共 {total} 页")
            continue
        page_end = entry.get("page_end") or page
        text = normalize(entry.get("text_en", ""))
        if not text:
            continue
        pages = range(page, min(page_end, total) + 1)
        haystack = " ".join(page_text(p) for p in pages)
        if not haystack.strip():
            empty_pages.append(str(page))
            continue

        # 1) numeric tokens must survive verbatim, whatever the wording
        for token in numbers_in(entry.get("text_en", "")):
            if normalize(token) not in haystack:
                number_misses.append(f"{entry.get('section_no')}: {token}")

        # 2) content match: exact slice first, then word-shingle recall.
        #    Recall rather than substring because block stitching can reorder
        #    side-by-side header cells without changing the words.
        if text in haystack:
            continue
        grams = _grams(entry.get("text_en", ""))
        if not grams:
            if text not in haystack:
                mismatched.append(entry)
            continue
        found = set()
        for p in pages:
            found |= (grams & page_grams(p))
        recall = len(found) / len(grams)
        if recall < 0.8:
            mismatched.append(entry)
        elif recall < 0.95:
            low_recall.append((entry, recall))

    if empty_pages:
        report.warn("E10", f"以下页面无文字层（扫描页），无法自动比对: {', '.join(sorted(set(empty_pages)))}")
    if mismatched:
        report.error("E10", f"{len(mismatched)} 条正文与 PDF 原文严重不符（疑似改写、漏字或串页）",
                     "; ".join(f"{e.get('section_no')}: {str(e.get('text_en'))[:40]}..." for e in mismatched[:8]))
    if low_recall:
        report.warn("E10", f"{len(low_recall)} 条正文覆盖率 80%~95%，建议逐条核对",
                    "; ".join(f"{e.get('section_no')}({r:.0%})" for e, r in low_recall[:8]))
    if number_misses:
        report.error("E10", "以下数值在原文中找不到", "; ".join(number_misses[:10]))

    doc.close()
    return {"total_pages": total}


def check_glossary(data: dict, report: Report, strict: bool, path: Path) -> list[dict]:
    if not path.exists():
        report.warn("E13", f"术语表不存在，跳过一致性问题: {path}")
        return []
    rows = []
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append(row)

    compiled = []
    for row in rows:
        term = (row.get("term_en") or "").strip().lower()
        if not term:
            continue
        # 词边界匹配：必须整词命中，"ground" 不能误命中 "grounds"/"background"
        compiled.append((
            re.compile(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])"),
            term,
            (row.get("term_zh") or "").strip(),
            (row.get("forbidden_zh") or "").strip(),
        ))

    violations = []
    for entry in data.get("entries", []):
        zh = str(entry.get("text_zh", ""))
        en = str(entry.get("text_en", "")).lower()
        if not zh:
            continue
        for pattern, term, expected, forbidden in compiled:
            if not pattern.search(en):
                continue
            if expected and expected not in zh:
                violations.append(f"{entry.get('section_no')}: 「{term}」应译作「{expected}」")
            elif forbidden and forbidden in zh:
                violations.append(f"{entry.get('section_no')}: 「{term}」不得译作「{forbidden}」")

    if violations:
        report.add("ERROR" if strict else "WARN", "E13",
                   f"术语不一致 {len(violations)} 处（--strict 时阻断）",
                   "; ".join(violations[:10]))
    return violations


# --------------------------------------------------------------------- report
def write_log(path: Path, report: Report, data: dict, workbook: dict, pdf_info: dict) -> None:
    lines = ["# 合规矩阵交付校验报告", "",
             f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
             f"- 条目数：{len(data.get('entries', []))}",
             f"- 列档位：{workbook.get('profile', '未识别')}",
             f"- PDF 页数：{pdf_info.get('total_pages', '未比对')}",
             f"- 结论：{'通过，可交付' if not report.errors else f'未通过（{len(report.errors)} 项阻断）'}",
             "", "## 阻断项", ""]
    if report.errors:
        lines += ["| 编号 | 问题 | 明细 |", "|---|---|---|"]
        for item in report.errors:
            lines.append(f"| {item['code']} | {item['message']} | {item['detail']} |")
    else:
        lines.append("无。")

    lines += ["", "## 警告项", ""]
    if report.warnings:
        lines += ["| 编号 | 提示 | 明细 |", "|---|---|---|"]
        for item in report.warnings:
            lines.append(f"| {item['code']} | {item['message']} | {item['detail']} |")
    else:
        lines.append("无。")

    lines += ["", "## 章节树", "", "| Section No. | Level | 标题 | 页码 |", "|---|---|---|---|"]
    for entry in data.get("entries", []):
        indent = "　" * max(0, int(entry.get("level", 2)) - 1)
        lines.append(
            f"| {entry.get('section_no', '')} | {entry.get('level', '')} | "
            f"{indent}{str(entry.get('title_en', '')).replace('|', '/')} | {entry.get('page', '')} |"
        )

    lines += ["", "## 逐页核对表（人工抽查用）", "", "| 页码 | 条目 | 标题 | 数值参数 |",
              "|---|---|---|---|"]
    by_page: dict[str, list[dict]] = {}
    for entry in data.get("entries", []):
        by_page.setdefault(str(entry.get("page", "")), []).append(entry)
    for page in sorted(by_page, key=lambda p: (len(p), p)):
        for entry in by_page[page]:
            nums = ", ".join(numbers_in(entry.get("text_en", ""))[:6])
            lines.append(f"| {page} | {entry.get('section_no', '')} | "
                         f"{str(entry.get('title_en', '')).replace('|', '/')} | {nums} |")

    lines += ["", "## 表格清单", "", "| 表格 | Sheet | 行数 | 源页 |", "|---|---|---|---|"]
    for table in data.get("detail_tables", []):
        lines.append(f"| {table.get('table_no', '')} {table.get('caption', '')} | "
                     f"{table.get('sheet', '')} | {len(table.get('rows', []))} | "
                     f"{table.get('source_page', '')} |")
    if not data.get("detail_tables"):
        lines.append("| — | — | — | — |")

    lines += ["", "## 图片清单", "", "| 图号 | 说明 | 源页 | 用于 |", "|---|---|---|---|"]
    for figure in data.get("figures", []):
        lines.append(f"| {figure.get('id', '')} | {figure.get('caption', '')} | "
                     f"{figure.get('page', '')} | {figure.get('entry_ref', '')} |")
    if not data.get("figures"):
        lines.append("| — | — | — | — |")

    lines += ["", "> 数值参数 100% 人工核对仍属必须：本报告只验证“与原文一致”，"
                  "不验证“原文本身是否正确”。"]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entries", required=True)
    parser.add_argument("--xlsx", required=True)
    parser.add_argument("--pdf", default="")
    parser.add_argument("--log", default="")
    parser.add_argument("--glossary", default=str(ROOT / "assets" / "glossary_automotive.csv"))
    parser.add_argument("--strict", action="store_true", help="术语不一致时阻断交付")
    args = parser.parse_args()

    entries_path = Path(args.entries).resolve()
    xlsx_path = Path(args.xlsx).resolve()
    data = load_json(entries_path)
    report = Report()

    check_entries(data, report)
    workbook = check_workbook(xlsx_path, data, report, entries_path.parent)
    pdf_info = {}
    if args.pdf:
        pdf_info = check_pdf(Path(args.pdf).resolve(), data, report)
    check_glossary(data, report, args.strict, Path(args.glossary))

    log_path = Path(args.log) if args.log else xlsx_path.with_name(
        xlsx_path.stem + "_verification.md")
    write_log(log_path, report, data, workbook, pdf_info)

    print(json.dumps({
        "errors": len(report.errors),
        "warnings": len(report.warnings),
        "profile": workbook.get("profile"),
        "log": str(log_path),
        "verdict": "PASS" if not report.errors else "FAIL",
    }, ensure_ascii=False))
    for item in report.errors[:12]:
        print(f"  [ERROR] {item['code']} {item['message']} {item['detail']}", file=sys.stderr)
    for item in report.warnings[:8]:
        print(f"  [WARN ] {item['code']} {item['message']} {item['detail']}", file=sys.stderr)
    return 0 if not report.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
