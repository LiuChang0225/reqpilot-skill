"""Engineering PDF restoration, matrix trace and browser fixture assertions."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import pymupdf
from openpyxl import load_workbook

from source_restoration import restore
from workbench import Workspace

SAMPLE = Path(__file__).resolve().parents[1] / "assets" / "samples"


def engineering_pdf(root):
    pdf = root / "SYNTHETIC_Valve_Engineering_Specification_RevB.pdf"
    entries = root / "engineering-entries.json"
    blue, ink, green = (.08, .32, .49), (.12, .20, .16), (.03, .49, .29)
    with pymupdf.open() as icon:
        p = icon.new_page(width=96, height=54)
        p.draw_rect((1, 1, 95, 53), color=blue, fill=(.90, .96, .97))
        p.draw_circle((24, 27), 10, color=ink, width=2)
        p.draw_line((34, 27), (76, 27), color=green, width=3)
        icon_png = p.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")

    def write(p, x, y, value, *, size=11, bold=False):
        tw = pymupdf.TextWriter(p.rect)
        tw.append((x, y), value, font=pymupdf.Font("hebo" if bold else "helv"), fontsize=size)
        tw.write_text(p, color=ink)

    def matrix(p, top, continuation=False):
        x = [55, 182, 292, 402, 540]
        y = [top, top + 25, top + 50, top + 100, top + 130]
        color = (.30, .44, .38)
        # One explicit row merge at each edge and one two-column header.
        p.draw_rect((x[0], y[0], x[-1], y[-1]), color=color)
        for i in (1, 3):
            p.draw_line((x[i], y[0]), (x[i], y[-1]), color=color)
        p.draw_line((x[2], y[1]), (x[2], y[-1]), color=color)
        p.draw_line((x[1], y[1]), (x[3], y[1]), color=color)
        for j in (2, 3):
            p.draw_line((x[0], y[j]), (x[-1], y[j]), color=color)
        labels = [
            (x[0] + 7, y[0] + 18, "Characteristic", True),
            (x[1] + 7, y[0] + 18, "Acceptance envelope", True),
            (x[3] + 7, y[0] + 18, "Evidence", True),
            (x[1] + 7, y[1] + 17, "Minimum", True),
            (x[2] + 7, y[1] + 17, "Maximum", True),
            (x[0] + 7, y[2] + 18, "Supply [V]" if not continuation else "Vibration [g]", False),
            (x[1] + 7, y[2] + 18, "9.0" if not continuation else "6.0", False),
            (x[2] + 7, y[2] + 18, "16.0" if not continuation else "12.0", False),
            (x[0] + 7, y[3] + 17, "Temperature [°C]", False),
            (x[1] + 7, y[3] + 17, "−40", False),
            (x[2] + 7, y[3] + 17, "+125", False),
            (x[3] + 7, y[3] + 17, "Bench measurement", False),
        ]
        for px, py, value, bold in labels:
            write(p, px, py, value, size=10, bold=bold)
        p.insert_image((x[3] + 15, y[2] + 5, x[3] + 79, y[3] - 6), stream=icon_png)

    opening = "The actuator shall operate at 9–16 V."
    carry = "The assembly shall retain its calibration"
    next_line = "after 100 cycles at ±2 °C."
    with pymupdf.open() as doc:
        p = doc.new_page(width=595, height=842)
        write(p, 55, 40, "ELECTROMAGNETIC ACTUATOR / TEST SPECIFICATION", size=10, bold=True)
        write(p, 55, 85, "3  Performance and validation", size=22, bold=True)
        write(p, 55, 127, "3.1 Electrical acceptance", size=15, bold=True)
        write(p, 55, 154, opening)
        write(p, 68, 177, "• Ambient tolerance ±2 °C; current ≥ 1.2 µA.")
        p.insert_text((68, 201), "Acceleration 20 m/s", fontsize=11)
        p.insert_text((163, 196), "2", fontsize=7)
        write(p, 55, 237, "Table 3 Electrical and environmental limits", size=11, bold=True)
        matrix(p, 250)
        p.insert_image((62, 426, 230, 520), stream=icon_png)
        write(p, 62, 541, "Figure 4 Connector orientation", size=11, bold=True)
        write(p, 55, 761, carry)

        p = doc.new_page(width=595, height=842)
        write(p, 55, 82, next_line)
        write(p, 55, 128, "Table 3 (continued) Environmental limits", size=11, bold=True)
        matrix(p, 142, True)
        write(p, 55, 328, "3.2 Validation notes", size=15, bold=True)
        for x, side in [(55, "Left"), (325, "Right")]:
            for row in range(3):
                write(p, x, 370 + 23 * row, side + " column record " + str(row + 1) + " verified.")
        write(p, 55, 550, "4  Connector annex", size=18, bold=True)
        write(p, 55, 576, "The scan on the next physical page is an evidence exhibit.")
        with pymupdf.open() as scanned:
            src = scanned.new_page(width=595, height=842)
            write(src, 55, 132, "Connector annex / raster-only exhibit", size=20, bold=True)
            write(src, 55, 174, "Photographic source available for manual inspection.")
            src.insert_image((55, 218, 330, 375), stream=icon_png)
            crop = src.get_pixmap(matrix=pymupdf.Matrix(1.3, 1.3)).tobytes("png")
        p = doc.new_page(width=595, height=842)
        p.insert_image(p.rect, stream=crop)
        doc.save(pdf, garbage=4, deflate=True)
    data = {
        "schema": "reqpilot-skill/entries@2", "profile": "bilingual",
        "source": {"pdf": pdf.name, "title": "Synthetic actuator specification",
                   "revision": "B", "language": "en", "doc_no": "SYNTH-ACT-003", "pdf_type": "mixed"},
        "entries": [
            {"section_no": "3.1", "level": 2, "page": 1, "page_end": 1,
             "title_en": "Electrical acceptance", "title_zh": "电气验收",
             "text_en": opening, "text_zh": "执行器应在 9–16 V 下工作。",
             "locator": "P1 / 3.1", "needs_review": True},
            {"section_no": "3.1-1", "level": 3, "page": 1, "page_end": 2,
             "title_en": "Calibration retention", "title_zh": "校准保持",
             "text_en": carry + "\n" + next_line, "text_zh": "组件应在 ±2 °C 下完成 100 次循环后保持校准。",
             "locator": "P1–P2 / 3.1", "needs_review": True},
        ],
    }
    entries.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return pdf, entries


class TestSourceRestoration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.pdf, self.entries = engineering_pdf(self.root)
        self.pdf_bytes = self.pdf.read_bytes()
        self.source = restore(self.pdf_bytes)

    def tearDown(self):
        self.temp.cleanup()

    def test_original_repository_sample(self):
        restored = restore((SAMPLE / "sample_spec.pdf").read_bytes())
        self.assertEqual(len(restored["pages"]), 5)
        self.assertTrue(any(b["kind"] == "table" for b in restored["blocks"]))
        self.assertTrue(any(b["kind"] == "figure" and b["caption_id"] for b in restored["blocks"]))
        self.assertEqual(restored["pages"][4]["reading_order"], "scan")

    def test_order_styles_and_provenance(self):
        blocks = self.source["blocks"]
        headings = {b["number"]: b for b in blocks if b["kind"] == "heading"}
        self.assertEqual(headings["3.1"]["parent_id"], headings["3"]["id"])
        captions = [b for b in blocks if b["kind"] == "caption"]
        figure_caption = next(b for b in captions if b["text"].startswith("Figure 4"))
        figure = next(b for b in blocks if b["id"] == figure_caption["target_id"])
        self.assertLess(figure["order"], figure_caption["order"])
        text = "\n".join(b.get("text", "") for b in blocks)
        for value in ("±2 °C", "≥ 1.2 µA", "9–16 V"):
            self.assertIn(value, text)
        self.assertTrue(any(r["superscript"] and r["text"] == "2" for b in blocks
                            for line in b.get("lines", []) for r in line["runs"]))
        self.assertEqual(self.source["pages"][1]["reading_order"], "two-column-inferred")
        self.assertLess(text.index("Left column record 3"), text.index("Right column record 1"))
        self.assertLess(text.index("Right column record 3"), text.index("4  Connector annex"))
        right_end = next(b for b in blocks if "Right column record 3" in b.get("text", ""))
        self.assertEqual(right_end["parent_id"], headings["3.2"]["id"])
        for block in blocks:
            for anchor in block["anchors"]:
                self.assertEqual(anchor["source_sha256"], hashlib.sha256(self.pdf_bytes).hexdigest())

    def test_complex_grid_and_cross_page(self):
        blocks = self.source["blocks"]
        tables = [b["table"] for b in blocks if b["kind"] == "table"]
        self.assertEqual(len(tables), 2)
        self.assertEqual([t["segmentIndex"] for t in tables], [1, 2])
        self.assertEqual(tables[0]["logicalTableId"], tables[1]["logicalTableId"])
        for tab in tables:
            self.assertEqual((tab["rowCount"], tab["columnCount"]), (4, 4))
            self.assertTrue(any(c["columnSpan"] == 2 and c["header"] for c in tab["cells"]))
            self.assertTrue(any(c["rowSpan"] == 2 and c["header"] for c in tab["cells"]))
            self.assertTrue(any(c["images"] for c in tab["cells"]))
        self.assertTrue(any(link["kind"] == "paragraph" for link in self.source["continuations"]))
        self.assertEqual(self.source["pages"][2]["reading_order"], "scan")
        scan = next(b for b in blocks if b["kind"] == "uncertain" and b["anchors"][0]["page"] == 3)
        self.assertNotIn("text", scan)

    def test_save_export_and_resume(self):
        workspace = Workspace(self.pdf, self.entries, self.root / "output")
        original = self.entries.read_bytes()
        cached = workspace.restoration_path.stat().st_mtime_ns
        state = workspace.state()
        self.assertEqual(state["quality"]["verdict"], "REVIEW_REQUIRED")
        first_table = next(b for b in self.source["blocks"] if b["kind"] == "table")
        state["data"]["entries"][0]["source_ids"].append(first_table["id"])
        saved = workspace.save(state["data"], 0)
        exported = workspace.export(saved["revision"])
        self.assertEqual(workspace.export(saved["revision"]), exported)
        self.assertEqual(exported["verdict"], "REVIEW_REQUIRED", exported)
        workbook = load_workbook(exported["path"], data_only=True)
        try:
            trace = list(workbook["Source Trace"].values)[1:]
            self.assertEqual({row[3] for row in trace if row[0] == "3.1-1"}, {1, 2})
            self.assertTrue(all(row[2] == workspace.source_hash for row in trace))
            self.assertIn(first_table["id"], {row[1] for row in trace})
            grid = workbook["Source " + first_table["id"]]
            merges = {str(region) for region in grid.merged_cells.ranges}
            self.assertIn("B3:C3", merges)
            self.assertIn("A3:A4", merges)
            self.assertEqual(grid["B3"].value, "Acceptance envelope")
            self.assertIn("Vibration [g]", {cell.value for row in grid for cell in row})
            self.assertEqual(len(grid._images), 2)
        finally:
            workbook.close()
        resumed = Workspace(self.pdf, saved["saved"], workspace.output)
        self.assertEqual(cached, resumed.restoration_path.stat().st_mtime_ns)
        self.assertEqual(self.pdf_bytes, self.pdf.read_bytes())
        self.assertEqual(original, self.entries.read_bytes())
        bad = workspace.state()["data"]
        bad["entries"][0]["source_ids"] = ["unverified-id"]
        with self.assertRaisesRegex(ValueError, "invalid source object binding"):
            workspace.save(bad, 1)
        figure = next(b for b in workspace.restoration["blocks"] if b["kind"] == "figure")
        anchor = figure["anchors"][0]
        self.assertTrue(workspace.crop(anchor["page"], tuple(anchor["bbox"]), workspace.source_hash).startswith(b"\x89PNG"))
        with self.assertRaises(ValueError):
            workspace.crop(anchor["page"], tuple(anchor["bbox"]), "different source")


if __name__ == "__main__":
    unittest.main(verbosity=2)
