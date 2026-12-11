# Local source review workbench

Start `python scripts/workbench.py INPUT.pdf --entries entries.json --outdir review-output` from the skill directory. Open the loopback address printed by the process. Omit `--entries` to create or reuse a draft for the same source PDF. Point `--entries` at a saved revision to resume. The delivered UI is prebuilt and runs offline using Python and a current Chromium browser. Node.js is used only to rebuild the developer bundle.

## Data contract

| Layer | File or field | Meaning |
| --- | --- | --- |
| Source version | Original PDF and `source.sha256` | Immutable PDF bytes and SHA-256. The optional document revision is for display. |
| Source block | `restoration-<hash>.json` · `blocks[]` | Source ID, parent, zero-based reading order, physical evidence, kind and extraction provenance. Text retains glyph runs, line breaks, indentation and style hints. Captions keep their PDF reading order. |
| Source item | `restoration.items[]` | A selectable source object identified by its constituent block IDs. Related physical table segments keep their own IDs and positions. |
| Source anchor | `blocks[].anchors[]`, `table.cells[].anchor` | 1-based PDF physical page, PDF view-space bounding box in points, source SHA-256, and exact, approximate or unlocated precision. Page bounds and rotation are supplied per page. |
| Table | `blocks[].table` | Physical row/column counts, zero-based cell coordinates, spans, validated grid geometry, detected headers, in-cell image crops and segment identity. |
| Continuation | `restoration.continuations[]` | Links between physical blocks. Table links require an explicit continuing caption and compatible column widths. Paragraph links from adjacent page boundaries are suggestions for review. |
| Matrix entry | `entries.json` · `entries[]` | Existing v2 matrix contract plus optional `source_ids` and `source_binding`. The visible original and its provenance stay independent from matrix edits. |
| Review | `source_reviews`, `page_reviews`, `entries[].human_review` | Local human annotations scoped to the PDF hash. An unresolved normative candidate requires a separate entry or a reasoned human disposition. |

The generated restoration is reused by PDF hash, schema and extractor version. The workbench retains native PDF coordinates, including rotation. It renders the immutable PDF in PDF.js and serves tightly bounded crops from the same bytes. Save creates a new entries revision and checks source identity and the page range of bound objects. Opening a new session with a saved revision restores the recorded reviews. Legacy CLI clients may continue to use entries v2 without the restoration extension.

## Review and export

- Select chapters and objects in **原文结构** or double-click the PDF to locate a source region. Use source chips, zoom and the viewer's focus button to inspect coordinates. Clicking a structured table cell focuses its source rectangle.
- **显示译文** displays associated matrix translations after the source. **整理为需求** starts a matrix entry from the current source object. Edit the matrix excerpt, classification and translations on demand. To split, place the caret in the excerpt. To merge, review the next matrix row first. Every edit creates a draft until an engineer reviews it.
- The existing builder and legacy validator remain the matrix engines. Workbench export adds **Source Trace**, mapping matrix rows to the original block IDs, physical pages, bounding boxes, and SHA-256. Bound source tables also receive an evidence sheet with original cell values, merged regions and physical continuation segments. A single image in an otherwise empty cell is embedded from the PDF. The gate checks the matrix values, trace rows and evidence-grid text against the JSON files. Exports are still labeled DRAFT.
- `quality_gate.py` returns 0 for PASS, 2 for REVIEW_REQUIRED and 1 for FAIL. Source acceptance and product compliance decisions remain human responsibilities.

## Page coverage

Page notes are scoped to the PDF hash. The workbench can apply the current note as a template to every unchecked page; `{page}` and `{total}` are substituted, otherwise the physical page number is appended. Editing or re-binding an entry clears coverage records for its page range, so those pages must be reviewed again. The quality gate ignores repeated header/footer text and cover metadata (document number, revision, status, date, large title) when proposing reverse-coverage candidates; excluded lines are counted and listed in `quality.json` for audit.

## Restoration boundaries

Native ruled tables with recoverable geometry support merges and multilevel header rows. Some borderless tables, vector illustrations and unusual layouts require human judgment. An uncertain grid, scan, or undecodable direction/glyph receives source crop evidence when a region is identifiable. Image-only scans in this local workbench have no automatic OCR. Two-column ordering, inferred style and paragraph continuation remain advisory. Review the PDF before accepting a boundary, header interpretation, reading order or cross-page relationship.

The regression fixtures include the repository sample and synthetic engineering pages with merged headers, continuation, in-cell images, figure captions, scanned regions and technical glyphs. They contain no customer requirements.
