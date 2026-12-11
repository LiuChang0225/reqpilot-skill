#!/usr/bin/env python3
"""Build a *draft* entries.json from a text-based PDF.

Usage:
    python extract_entries.py input.pdf --out entries.json [--pages 1-30]

This is a drafting tool, not an oracle. It finds numbered clause headings,
attaches the body text, records the physical page and a locator, and flags
table-like pages. Everything it emits has needs_review=true — the model (or a
human) must still split atomic requirements per entry-splitting-rules.md and
fill the translation columns.

The JSON it writes is the single intermediate representation: build_xlsx.py
renders it, validate_matrix.py checks it. Nothing downstream re-parses the PDF.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from statistics import median

try:
    import pymupdf
except ImportError:  # pragma: no cover
    sys.exit("缺少依赖 pymupdf，请先执行: python -m pip install pymupdf")

from _common import cjk_ratio, normalize, write_json

NUM_HEADING = re.compile(r"^(\d+(?:\.\d+){0,3})[\s\u3000]+([A-Za-z\u4e00-\u9fff].{0,100})$")
NUM_ONLY = re.compile(r"^(\d+(?:\.\d+){0,3})$")
ANNEX_HEADING = re.compile(r"^(ANNEX|APPENDIX|Annex|Appendix|附录)\s*([A-Z0-9]+)\b(.*)$")
SUB_MARKER = re.compile(r"(?:^|\n)\s*(?:\(?[a-z]\)|[•·]|[-–]|\d+\))\s+")
DOC_NO_RE = re.compile(r"\b(?:STD|TB|TR|PR|SPEC|SOR|PD|TA)[\s-]?\d{3,5}\b", re.IGNORECASE)
# running-header labels must never be mistaken for a clause title
METADATA_RE = re.compile(
    r"^(?:page|date|issue|info\s*class|standard|approved|distribution|revision|"
    r"prepared|checked|owner|department)\b|\d+\s*\(\s*\d+\s*\)",
    re.IGNORECASE,
)
PAGE_STAMP_RE = re.compile(r"^(?:page\s*)?\d+\s*\(\s*\d+\s*\)$|^page$", re.IGNORECASE)


def _strip_furniture(text: str, doc_no: str) -> str:
    """Drop running-header/footer fragments that survived block filtering.

    Real PDFs print the document number, the word "Page" and "3(10)" as three
    separate lines of one footer block; per-page the combination is unique, so
    repetition filtering never fires. Those lines must not reach clause text —
    they pollute the original-text columns and the number list.
    """
    keep = []
    for line in text.split("\n"):
        stripped = line.strip()
        if doc_no and stripped.upper().replace(" ", "") == doc_no.upper().replace(" ", ""):
            continue
        if PAGE_STAMP_RE.match(stripped):
            continue
        keep.append(line)
    return re.sub(r"\n{2,}", "\n", "\n".join(keep)).strip()


def _line_text(line) -> str:
    """Join spans, inserting a space only where there is a real horizontal gap.

    Table cells and bold/normal pairs sit in adjacent spans; without the gap
    test "1" + "Scope" would fuse into "1Scope" and no heading would be found.
    """
    parts = []
    previous_x1 = None
    for span in line.get("spans", []):
        text = span.get("text", "")
        if not text:
            continue
        x0 = float(span.get("bbox", (0, 0, 0, 0))[0])
        if previous_x1 is not None and x0 - previous_x1 > 1.0 and not parts[-1].endswith(" "):
            parts.append(" ")
        parts.append(text)
        previous_x1 = float(span.get("bbox", (0, 0, 0, 0))[2])
    return "".join(parts)


def _blocks(page):
    """Return [{text, size, bbox, index}] for every non-empty block, in reading order."""
    data = page.get_text("dict", sort=True)
    out = []
    for index, block in enumerate(data.get("blocks", [])):
        if block.get("type") != 0:
            continue
        lines = []
        sizes = []
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            lines.append(_line_text(line).strip())
            sizes.extend(float(s.get("size", 0)) for s in spans)
        text = "\n".join(lines).strip()
        if not text:
            continue
        out.append({
            "text": text,
            "size": round(max(sizes), 1) if sizes else 0.0,
            "bbox": [round(v, 1) for v in block.get("bbox", (0, 0, 0, 0))],
            "index": index,
        })
    return out


def _is_heading(block, body_size: float, page_height: float = 0.0):
    """Return (section_no, title) when the block looks like a clause heading."""
    lines = block["text"].split("\n")
    first = lines[0].strip()
    if len(lines) > 3 or len(first) > 110:
        return None
    if page_height and block["bbox"][1] < page_height * 0.05:
        return None  # inside the running header band
    if METADATA_RE.search(first):
        return None
    # A cover/document identifier (for example "SAMPLE SPECIFICATION STD9001")
    # is furniture, not an unnumbered clause heading.
    if DOC_NO_RE.search(first):
        return None

    match = NUM_HEADING.match(first)
    if match and block["size"] >= body_size * 0.95:
        return match.group(1), match.group(2).strip()

    match = NUM_ONLY.match(first)
    if match and block["size"] >= body_size * 1.02:
        return match.group(1), ""

    match = ANNEX_HEADING.match(first)
    if match:
        tag = match.group(1).upper()
        prefix = "APP" if tag.startswith(("ANNEX", "APPENDIX")) else "APP"
        return f"{prefix}{match.group(2)}", match.group(3).strip()

    # all-caps short line, noticeably larger than body text
    letters = [c for c in first if c.isalpha()]
    if (len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) >= 0.85
            and len(first) <= 70 and block["size"] >= body_size * 1.05):
        return first, ""

    return None


def _looks_like_table(block) -> int:
    """Rough table score: many lines, each splitting into 4+ fragments."""
    score = 0
    for line in block["text"].split("\n"):
        if len(re.split(r"\s{2,}", line.strip())) >= 4:
            score += 1
    return score


def _norm_section(raw: str) -> str:
    """A bare chapter number is stored as N.0 so the hierarchy stays uniform."""
    if NUM_ONLY.match(raw) and "." not in raw:
        return f"{raw}.0"
    return raw


def extract(pdf_path: str, pages: list[int] | None = None) -> dict:
    doc = pymupdf.open(pdf_path)
    if doc.needs_pass:
        doc.close()
        raise SystemExit("PDF 已加密，需要密码；请先提供可读副本。")

    all_pages = list(range(1, doc.page_count + 1))
    target = [p for p in (pages or all_pages) if 1 <= p <= doc.page_count]

    # body font size of the whole document drives heading detection
    sizes = []
    page_cache = {}
    for number in target:
        page = doc[number - 1]
        blocks = _blocks(page)
        page_cache[number] = blocks
        sizes.extend(b["size"] for b in blocks if b["size"] > 0)
    body_size = float(median(sizes)) if sizes else 10.0

    # header / footer blocks repeat on every page; keep them out of clause text
    repetitions: dict[str, int] = {}
    for blocks in page_cache.values():
        for block in blocks:
            key = normalize(block["text"])[:60]
            if len(key) >= 8:
                repetitions[key] = repetitions.get(key, 0) + 1
    repeated = {k for k, v in repetitions.items() if v >= 3} if len(page_cache) >= 4 else set()

    entries = []
    current = None
    awaiting_title = None
    table_pages = []

    def flush():
        nonlocal current
        if current:
            entries.append(current)
        current = None

    for number in target:
        page = doc[number - 1]
        table_score = sum(_looks_like_table(b) for b in page_cache[number])
        if table_score >= 3:
            table_pages.append(number)

        for block in page_cache[number]:
            heading = _is_heading(block, body_size, page.rect.height)
            if heading:
                section_no, title = heading
                flush()
                raw = section_no
                section_no = _norm_section(raw)
                parts = section_no.split(".") if "." in section_no else []
                if raw.startswith(("APP", "INTRO")):
                    level = 1
                elif len(parts) == 1 or (len(parts) == 2 and parts[1] == "0"):
                    level = 1
                else:
                    level = 2
                current = {
                    "section_no": section_no,
                    "level": level,
                    "title_en": title,
                    "title_zh": "",
                    "page": number,
                    "page_end": number,
                    "text_en": "",
                    "text_zh": "",
                    "locator": f"p{number} \u00b6{block['index']}",
                    "table_ref": "",
                    "figure_ref": "",
                    "needs_review": True,
                }
                if title and block["text"].split("\n")[1:]:
                    extra = "\n".join(block["text"].split("\n")[1:]).strip()
                    if extra:
                        current["text_en"] = extra
                if not title:
                    # the title may sit on the next line of the same block ("1" / "Scope")
                    tail = block["text"].split("\n")[1:]
                    candidate = tail[0].strip() if tail else ""
                    if candidate and len(candidate) <= 110 and not METADATA_RE.search(candidate):
                        current["title_en"] = candidate
                        rest = "\n".join(tail[1:]).strip()
                        current["text_en"] = (current["text_en"] + "\n" + rest).strip() if rest else current["text_en"]
                # a bare "3" heading usually carries its title on the next block
                awaiting_title = current if not current["title_en"] else None
                continue

            if awaiting_title is not None:
                lines = block["text"].split("\n")
                y_top = block["bbox"][1]
                usable = (not METADATA_RE.search(lines[0])
                          and y_top > page.rect.height * 0.08
                          and len(lines) <= 3 and len(lines[0]) <= 110
                          and block["size"] >= body_size * 0.9)
                if usable:
                    awaiting_title["title_en"] = lines[0].strip()
                    rest = "\n".join(lines[1:]).strip()
                    if rest:
                        awaiting_title["text_en"] = rest
                    awaiting_title = None
                    continue
                awaiting_title = None  # no title line: fall through to body text

            if current and normalize(block["text"])[:60] not in repeated:
                current["text_en"] = (current["text_en"] + "\n" + block["text"]).strip()
                current["page_end"] = number

    flush()

    # first page metadata
    first_text = doc[0].get_text("text") if doc.page_count else ""
    title_line = ""
    for block in (page_cache.get(1) or []):
        if len(block["text"]) > 8 and block["size"] >= body_size * 1.2:
            title_line = block["text"].split("\n")[0]
            break
    doc_no = ""
    match = DOC_NO_RE.search(first_text)
    if match:
        doc_no = match.group(0).upper().replace(" ", "")

    language = "zh" if cjk_ratio(" ".join(e["text_en"] for e in entries)) >= 0.6 else "en"

    for entry in entries:
        entry["text_en"] = _strip_furniture(entry["text_en"], doc_no)
        entry["split_hints"] = len(SUB_MARKER.findall(entry["text_en"]))
        entry["numbers"] = re.findall(r"[+-]?\d+(?:[.,]\d+)*", entry["text_en"])

    doc.close()

    return {
        "schema": "reqpilot-skill/entries@2",
        "source": {
            "pdf": str(pdf_path),
            "title": title_line,
            "doc_no": doc_no,
            "revision": "",
            "language": language,
            "pdf_type": "text-based",
            "pages": len(target),
        },
        "profile": "bilingual" if language != "zh" else "mono",
        "extractor": {
            "tool": "extract_entries.py (heuristic draft)",
            "needs_review": True,
            "note": "所有条目均为草稿：需按拆分规则原子化、补译中文、核对表格与图",
            "table_candidate_pages": table_pages,
        },
        "figures": [],
        "detail_tables": [],
        "entries": entries,
    }


def _parse_pages(spec: str) -> list[int] | None:
    if not spec:
        return None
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
    return pages


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("--out", required=True)
    parser.add_argument("--pages", default="")
    args = parser.parse_args()

    result = extract(args.pdf, _parse_pages(args.pages))
    write_json(args.out, result)
    print(json.dumps({
        "entries": len(result["entries"]),
        "language": result["source"]["language"],
        "profile_suggestion": result["profile"],
        "table_candidate_pages": result["extractor"]["table_candidate_pages"],
        "out": args.out,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
