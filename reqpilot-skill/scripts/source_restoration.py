"""Deterministic, source-bound PDF restoration. Matrix entries remain a separate layer."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from statistics import median

import pymupdf

SCHEMA = "reqpilot-skill/restoration@1"
ENGINE = f"native-layout-2/pymupdf-{pymupdf.VersionBind}"
NUMBER = re.compile(r"^(?P<number>(?:[A-Z]\.)?\d+(?:\.\d+)*|[A-Z]\.)(?:[.)])?\s+(?P<title>\S.*)$")
CAPTION = re.compile(r"^(?P<kind>Fig(?:ure)?\.?|Table|图|表)\s*(?P<number>[A-Z]?\d+(?:[.\-]\d+)*)\b", re.I)
CONTINUATION = re.compile(r"continu(?:ed|ation)|续表|[（(]续[）)]", re.I)
LIST = re.compile(r"^(?:[•●▪◦‣–−-]\s*|\(?[a-z0-9]+[.)]\s+)", re.I)


def box(rect):
    return [round(float(value), 4) for value in rect]


def union(rects):
    merged = pymupdf.Rect()
    for rect in rects:
        merged |= pymupdf.Rect(rect)
    return merged


def covered(inner, outer, ratio=.96):
    a, b = pymupdf.Rect(inner), pymupdf.Rect(outer)
    return a.get_area() > 0 and (a & b).get_area() / a.get_area() >= ratio


def intersects(a, b):
    return (pymupdf.Rect(a) & pymupdf.Rect(b)).get_area() > 0


def valid_rect(values, bounds):
    if not isinstance(values, list) or len(values) != 4:
        return False
    if any(type(v) not in (float, int) or not math.isfinite(v) for v in values):
        return False
    return values[0] < values[2] and values[1] < values[3] and covered(values, bounds, .9999)


class PageLayout:
    def __init__(self, page, digest):
        self.page = page
        self.number = page.number + 1
        self.digest = digest
        self.bounds = box(page.rect)
        # MuPDF text and table extraction use unrotated page coordinates.
        self.unrotated = box(page.rect * page.derotation_matrix)
        self.counter = Counter()

    def anchor(self, rect, precision="exact"):
        source = pymupdf.Rect(rect) & pymupdf.Rect(self.unrotated)
        if source.is_empty:
            return {"page": self.number, "bbox": None, "source_sha256": self.digest,
                    "precision": "unlocated"}
        return {"page": self.number, "bbox": box(source * self.page.rotation_matrix),
                "source_sha256": self.digest, "precision": precision}

    def block(self, kind, rect, **data):
        self.counter[kind] += 1
        precision = data.pop("precision", "exact")
        return {
            "id": f"p{self.number}-{kind}-{self.counter[kind]}",
            "kind": kind,
            "anchors": [self.anchor(rect, precision)],
            "provenance": {"method": data.pop("method", "native-pdf"), "engine": ENGINE},
            **data,
        }

    def text_blocks(self):
        blocks = []
        flags = (pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES) | pymupdf.TEXT_PRESERVE_WHITESPACE
        for raw in self.page.get_text("dict", flags=flags)["blocks"]:
            lines = []
            unsupported = False
            for line in raw.get("lines", []):
                if abs(line["dir"][0] - 1) > .001:
                    unsupported = True
                runs = []
                for span in line["spans"]:
                    flag = span["flags"]
                    runs.append({"text": span["text"], "size": round(span["size"], 2),
                                 "bold": bool(flag & pymupdf.TEXT_FONT_BOLD),
                                 "italic": bool(flag & pymupdf.TEXT_FONT_ITALIC),
                                 "superscript": bool(flag & pymupdf.TEXT_FONT_SUPERSCRIPT),
                                 "baseline": float(span["origin"][1])})
                # PDF has positioned glyphs. A smaller lowered run is an inferred subscript.
                baseline = max(runs, key=lambda r: r["size"], default=None)
                base_y = baseline["baseline"] if baseline else 0
                for run in runs:
                    delta = run.pop("baseline") - base_y
                    small = baseline and run["size"] < baseline["size"] * .86
                    run["subscript"] = bool(small and delta > 1.1)
                    run["superscript"] = run["superscript"] or bool(small and delta < -1.1)
                value = "".join(run["text"] for run in runs)
                if not value.strip():
                    continue
                lines.append({"text": value, "bbox": box(line["bbox"]), "runs": runs,
                              "list": bool(LIST.match(value.lstrip()))})
            if not lines:
                continue
            value = "\n".join(line["text"] for line in lines)
            if unsupported or "\ufffd" in value:
                blocks.append(self.block("uncertain", raw["bbox"], method="pdf-region",
                                         warning="文字方向或字形映射不可靠。请核对原文区域。"))
                continue
            # PyMuPDF can coalesce independent columns sharing a baseline into one block.
            # Preserve line objects so the reading-order pass can split them at a real gutter.
            blocks.append(self.block("text", raw["bbox"], text=value, lines=lines))
        return blocks

    def images(self):
        seen = set()
        figures = []
        for image in self.page.get_image_info():
            rect = box(image["bbox"])
            if tuple(rect) in seen or not valid_rect(rect, self.unrotated):
                continue
            seen.add(tuple(rect))
            figures.append(rect)
        return figures

    def tables(self, text, images):
        try:
            detected = self.page.find_tables().tables
        except (RuntimeError, ValueError):
            return [], [self.block("uncertain", self.unrotated, method="pdf-region",
                                   warning="此页的表格网格提取失败。请在原文中核对。")]
        tables = []
        for table in detected:
            if table.row_count < 2 or table.col_count < 2:
                continue
            regions = [pymupdf.Rect(c) for c in table.cells if c is not None]
            # A snapped grid retains row and column span even for header/body merges.
            x = snap(v for c in regions for v in (c.x0, c.x1))
            y = snap(v for c in regions for v in (c.y0, c.y1))
            if len(x) < 3 or len(y) < 3:
                continue
            header = table.header
            header_cells = [] if header.external else [pymupdf.Rect(c) for c in header.cells if c]
            block = self.block("table", table.bbox, method="pdf-vector-grid")
            cells = []
            occupied = set()
            unreliable = False
            for rect in sorted(regions, key=lambda c: (c.y0, c.x0)):
                col, col_end = grid_index(x, rect.x0), grid_index(x, rect.x1)
                row, row_end = grid_index(y, rect.y0), grid_index(y, rect.y1)
                slots = {(r, c) for r in range(row, row_end) for c in range(col, col_end)}
                if not slots or occupied & slots:
                    unreliable = True
                    break
                occupied.update(slots)
                cell_text = self.page.get_textbox(rect).strip()
                if "\ufffd" in cell_text or any(
                    b["kind"] == "uncertain" and intersects(
                        b["anchors"][0]["bbox"], box(rect * self.page.rotation_matrix)
                    ) for b in text if b["anchors"][0]["bbox"]
                ):
                    unreliable = True
                    break
                cell_images = [
                    self.crop_image(image, f"{block['id']}-image-{i}")
                    for i, image in enumerate(images) if covered(image, rect)
                ]
                cells.append({
                    "id": f"{block['id']}-r{row}-c{col}", "row": row, "column": col,
                    "rowSpan": row_end - row, "columnSpan": col_end - col,
                    "text": cell_text, "page": self.number,
                    "anchor": self.anchor(rect),
                    "header": rect in header_cells or (
                        row < 3 and cell_text and self.bold_header(text, rect)
                    ),
                    "images": cell_images,
                })
            if unreliable or len(occupied) != (len(x) - 1) * (len(y) - 1) or not any(c["text"] for c in cells):
                block.update(kind="uncertain", warning="检测到表格区域，单元格或合并边界无法可靠恢复。")
                block["provenance"]["method"] = "pdf-region"
            else:
                floating = [
                    self.crop_image(image, f"{block['id']}-floating-{i}")
                    for i, image in enumerate(images)
                    if covered(image, table.bbox) and not any(covered(image, rect) for rect in regions)
                ]
                block["table"] = {
                    "id": block["id"], "page": self.number, "pageEnd": self.number,
                    "rowCount": len(y) - 1, "columnCount": len(x) - 1,
                    "columnWidthsPoints": [round(b - a, 3) for a, b in zip(x, x[1:])],
                    "rowHeightsPoints": [round(b - a, 3) for a, b in zip(y, y[1:])],
                    "cells": cells, "floatingImages": floating,
                    "headerRegions": [], "notes": [],
                    "geometryPreserved": True, "reconstructionMode": "NATIVE_GRID",
                    "mergeSemantics": "PRESERVED",
                }
            tables.append((box(table.bbox), block))
        return tables, []

    @staticmethod
    def bold_header(text, rect):
        runs = [run for block in text for line in block.get("lines", [])
                if covered(line["bbox"], rect) for run in line["runs"] if run["text"].strip()]
        return bool(runs) and all(run["bold"] for run in runs)

    def crop_image(self, rect, identity):
        anchor = self.anchor(rect)
        return {"id": identity, "page": self.number, "bbox": anchor["bbox"],
                "anchor": anchor, "available": bool(anchor["bbox"])}


def snap(values, tolerance=.8):
    groups = []
    for v in sorted(values):
        if not groups or v - groups[-1][0] > tolerance:
            groups.append([v])
        else:
            groups[-1].append(v)
    return [median(group) for group in groups]


def grid_index(grid, value):
    return min(range(len(grid)), key=lambda i: abs(grid[i] - value))


def physical_rect(layout, block):
    return box(pymupdf.Rect(block["anchors"][0]["bbox"]) * layout.page.derotation_matrix)


def text_with_lines(layout, block, lines, suffix):
    rect = union(line["bbox"] for line in lines)
    return {**block, "id": block["id"] + suffix, "anchors": [layout.anchor(rect)],
            "lines": lines, "text": "\n".join(line["text"] for line in lines)}


def reading_order(layout, blocks):
    """Infer a stable two-column gutter and divide reading bands at spanning content."""
    # Reading order is measured in the content frame, even on a rotated PDF page.
    located = [(physical_rect(layout, b), b) for b in blocks if b["anchors"][0]["bbox"]]
    unlocated = [b for b in blocks if not b["anchors"][0]["bbox"]]
    width = layout.unrotated[2]
    rects = [line["bbox"] for _, b in located for line in b.get("lines", [])
             if len(line["text"].strip()) >= 8]
    best = None
    for gutter in (width * i / 100 for i in range(42, 61, 2)):
        left = [r for r in rects if r[2] <= gutter - 5 and r[2] - r[0] > width * .13]
        right = [r for r in rects if r[0] >= gutter + 5 and r[2] - r[0] > width * .13]
        if len(left) >= 2 and len(right) >= 2:
            overlap = min(max(r[3] for r in left), max(r[3] for r in right)) - max(
                min(r[1] for r in left), min(r[1] for r in right))
            if overlap > 12:
                score = (min(len(left), len(right)), -abs(gutter - width * .5))
                if not best or score > best[0]:
                    best = score, gutter, max(r[3] for r in right)
    if not best:
        return [b for _, b in sorted(located, key=top_left)] + unlocated, "top-to-bottom"
    _, gutter, right_column_end = best
    split = []
    for rect, block in located:
        lines = block.get("lines", [])
        if rect[0] < gutter < rect[2] and lines:
            left = [line for line in lines if line["bbox"][2] <= gutter]
            right = [line for line in lines if line["bbox"][0] >= gutter]
            if left and right and len(left) + len(right) == len(lines):
                for suffix, part in (("-l", left), ("-r", right)):
                    item = text_with_lines(layout, block, part, suffix)
                    split.append((physical_rect(layout, item), item))
                continue
        split.append((rect, block))
    ordered, band = [], []
    for rect, block in sorted(split, key=top_left):
        first = block.get("lines", [{}])[0]
        chapter = NUMBER.match(first.get("text", "").strip())
        # A new chapter can return to a single column even when its title is too
        # short to cross the gutter. Flush both columns before assigning children.
        next_chapter = (
            rect[1] > right_column_end + 8
            and chapter is not None
            and re.fullmatch(r"[A-Z]|[0-9]+", chapter["number"].rstrip("."))
            and any(run["bold"] for run in first.get("runs", []))
        )
        if rect[0] < gutter < rect[2] or next_chapter:
            ordered.extend(b for _, b in sorted(band, key=lambda item: (
                item[0][0] >= gutter, *top_left(item))))
            band = []
            ordered.append(block)
        else:
            band.append((rect, block))
    ordered.extend(b for _, b in sorted(band, key=lambda item: (item[0][0] >= gutter, *top_left(item))))
    return ordered + unlocated, "two-column-inferred"


def top_left(item):
    rect, _ = item
    return round(rect[1] / 3), rect[0], rect[1]


def restore_page(layout):
    native = layout.text_blocks()
    images = layout.images()
    if not native and images:
        rect = union(images)
        return [layout.block("uncertain", rect, method="scan-image",
                             warning="扫描图像没有可核验的文字层。请对照截图进行人工或 OCR 核对。")], "scan"
    tables, warnings = layout.tables(native, images)
    contents = list(warnings)
    for block in native:
        lines = block.get("lines")
        if not lines:
            contents.append(block)
            continue
        remaining = [line for line in lines if not any(covered(line["bbox"], rect, .85)
                         for rect, _ in tables)]
        if remaining:
            contents.append(block if len(remaining) == len(lines)
                            else text_with_lines(layout, block, remaining, "-outside-table"))
    contents.extend(block for _, block in tables)
    for drawing in layout.page.cluster_drawings():
        if (drawing.width >= 30 and drawing.height >= 20
            and not any(covered(drawing, rect, .85) for rect, _ in tables)
            and not any(covered(drawing, image, .85) or covered(image, drawing, .85) for image in images)):
            contents.append(layout.block("figure", drawing, method="pdf-vector-crop",
                                         precision="approximate",
                                         warning="绘图区域按 PDF 矢量边界推定，请核对截图范围。"))
    for image in images:
        if not any(covered(image, rect) for rect, _ in tables):
            contents.append(layout.block("figure", image, method="pdf-image-crop"))
    contents, order = reading_order(layout, contents)
    # Captions stay in their actual order. Linking does not move the caption or its object.
    for i, block in enumerate(contents):
        match = CAPTION.match(block.get("text", ""))
        if not match:
            continue
        block["kind"] = "caption"
        block["number"] = match["number"]
        target_kind = "table" if match["kind"].lower() in ("table", "表") else "figure"
        nearby = [b for b in contents[max(0, i - 1):i + 2]
                  if b["kind"] == target_kind or (target_kind == "table" and "table-" in b["id"])]
        if nearby:
            target = min(nearby, key=lambda b: caption_distance(block, b, target_kind))
            if caption_distance(block, target, target_kind) < 65 and not target.get("caption_id"):
                block["target_id"] = target["id"]
                target["caption_id"] = block["id"]
                target["number"] = match["number"]
    return contents, order


def caption_distance(caption, target, kind):
    a, b = [pymupdf.Rect(x["anchors"][0]["bbox"]) for x in (caption, target)]
    if not min(a.x1, b.x1) > max(a.x0, b.x0):
        return math.inf
    preferred = a.y1 <= b.y0 + 2 if kind == "table" else b.y1 <= a.y0 + 2
    return max(0., a.y0 - b.y1, b.y0 - a.y1) + (0 if preferred else 15)


def heading(block, body_size):
    if block["kind"] != "text":
        return None
    first = block["lines"][0]
    match = NUMBER.match(first["text"].strip())
    if not match:
        return None
    runs = [r for r in first["runs"] if r["text"].strip()]
    if not (any(r["bold"] or r["size"] >= body_size * 1.12 for r in runs)
            or ("." in match["number"] and len(first["text"]) < 110)):
        return None
    return match


def relate(blocks, pages):
    """Bind persistently addressable source blocks without altering their physical order."""
    by_id = {b["id"]: b for b in blocks}
    sizes = [r["size"] for b in blocks for line in b.get("lines", []) for r in line["runs"]]
    body_size = median(sizes) if sizes else 10
    headings, active, items, continuation = {}, None, [], []
    for i, block in enumerate(blocks):
        block["order"] = i
        match = heading(block, body_size)
        if match:
            number = match["number"].rstrip(".")
            parts = number.split(".")
            parent_codes = [".".join(parts[:length]) for length in range(len(parts) - 1, 0, -1)]
            if len(parts) > 1 and parts[1] != "0":
                parent_codes.append(f"{parts[0]}.0")
            parent = next((headings[c] for c in parent_codes if c in headings), None)
            if parent is None and active and len(parts) > 1:
                ancestor = by_id[active]
                if ancestor.get("number", "").split(".")[0] == parts[0]:
                    parent = ancestor["id"]
            block.update(kind="heading", number=match["number"], title=match["title"], parent_id=parent)
            headings[number] = active = block["id"]
        else:
            block["parent_id"] = active
        if block["kind"] != "caption":
            items.append({"id": block["id"], "block_ids": [block["id"]], "parent_id": block["parent_id"]})
    items_by_id = {item["id"]: item for item in items}
    tables = {}
    last_text = {}
    for block in blocks:
        p = block["anchors"][0]["page"]
        if block["kind"] == "table":
            table = block["table"]
            caption = by_id.get(block.get("caption_id"), {})
            label = block.get("number")
            prior = tables.get(label)
            if label and prior and p == prior["anchors"][0]["page"] + 1 and CONTINUATION.search(caption.get("text", "")):
                old = prior["table"]["columnWidthsPoints"]
                new = table["columnWidthsPoints"]
                if len(old) == len(new) and all(abs(a / sum(old) - b / sum(new)) < .04 for a, b in zip(old, new)):
                    continuation.append({"from": prior["id"], "to": block["id"],
                                         "kind": "table", "basis": "explicit-caption"})
            if label:
                tables[label] = block
        if block["kind"] == "text":
            previous = last_text.get(block["parent_id"])
            if previous:
                a, b = previous["anchors"][0], block["anchors"][0]
                # This is a review candidate, never an asserted semantic continuation.
                if (p == a["page"] + 1 and a["bbox"] and b["bbox"]
                    and a["bbox"][3] > pages[p - 2]["bounds"][3] * .80
                    and b["bbox"][1] < pages[p - 1]["bounds"][3] * .23
                    and re.search(r"[\w,–-]$", previous["text"])
                    and re.match(r"[a-z]", block["text"])):
                    continuation.append({"from": previous["id"], "to": block["id"],
                                         "kind": "paragraph", "basis": "inferred-review-required"})
            last_text[block["parent_id"]] = block
    owners = {}
    for relation in continuation:
        first, second = relation["from"], relation["to"]
        if relation["kind"] == "table":
            owner = owners.get(first, first)
            owners[second] = owner
            items_by_id[owner]["block_ids"].append(second)
            items_by_id[second]["continuation_of"] = owner
            by_id[second]["continuation_of"] = owner
    for item in items:
        ids = item["block_ids"]
        for index, identity in enumerate(ids, 1):
            if "table" in by_id[identity] and "continuation_of" not in item:
                by_id[identity]["table"].update(
                    logicalTableId=item["id"], segmentIndex=index, segmentCount=len(ids),
                    continuationStatus="CONTINUED" if len(ids) > 1 else "SINGLE",
                )
    return items, continuation


def restore(pdf_bytes):
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    pages, blocks = [], []
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("Encrypted PDF requires an accessible source copy")
        for page in doc:
            layout = PageLayout(page, digest)
            content, order = restore_page(layout)
            pages.append({"page": layout.number, "bounds": layout.bounds, "label": page.get_label(),
                          "rotation": page.rotation, "reading_order": order})
            blocks.extend(content)
    items, continuations = relate(blocks, pages)
    return {"schema": SCHEMA, "engine": ENGINE, "source_sha256": digest, "pages": pages,
            "blocks": blocks, "items": items, "continuations": continuations}


def bound_table_groups(entries, restoration):
    """Return only the source grids attached to a matrix entry, with physical continuation."""
    table_blocks = [block for block in restoration["blocks"] if "table" in block]
    bound_ids = {identity for entry in entries for identity in entry.get("source_ids", [])}
    logical_ids = {block["table"]["logicalTableId"] for block in table_blocks
                   if block["id"] in bound_ids}
    groups = {}
    for block in table_blocks:
        logical_id = block["table"]["logicalTableId"]
        if logical_id in logical_ids:
            groups.setdefault(logical_id, []).append(block)
    return groups
