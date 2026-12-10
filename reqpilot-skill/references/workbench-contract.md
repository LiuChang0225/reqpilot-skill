# Local review workbench

Run `python scripts/workbench.py INPUT.pdf --entries entries.json --outdir output` from the skill directory (or use absolute paths). Without `--entries`, the original extractor creates a draft. Open the address printed by the command. The process listens on loopback on an ephemeral port and authenticates requests with a per-session token. Stop with Ctrl+C. No cloud service, database, Node build or separate model is required. The browser shows lazily rendered pages, candidate entries, and a review inspector. Source PDF bytes are never written; exact text matches are highlighted on a temporary in-memory rendering. No match means manual location, not an inferred anchor.

The browser can add/delete/edit draft entries, change output profile, filter and navigate by physical page, record entry review and page coverage with a note, save a new version of JSON, and export an Excel **draft** through the existing builder and validator. Original entries and existing exports are not overwritten. Draft exports include the old verification log and new quality JSON. The workbench's source-only quality state does not replace the workbook gate. Reopen with `--entries` pointing to a saved revision to resume; to incorporate Agent repairs, ask the host Agent to write a new JSON file and reopen it. No autonomous model calls or genuine signed approval are implemented.

`quality_gate.py` exits 0 (PASS), 2 (REVIEW_REQUIRED), 1 (FAIL). The reverse coverage heuristic searches normative phrases in the PDF text layer and flags unmatched candidates; it cannot prove complete coverage, semantic equivalence, OCR accuracy or all table/figure requirements. All pages require real coverage inspection with a note, including blank or image-only pages. Review notes are local self-attestations, not authenticated reviewer identities. PDF identity, source pages, pending flags and translated fields are checked; workbook fields/profile are compared against JSON and the existing validator is run. A page confirmation alone never resolves unmatched normative candidates. A human can explicitly select a candidate as not requiring a separate entry and record the reason; otherwise add the missing entry and revalidate. Never add these attestations programmatically on behalf of an engineer.

## Initial acceptance

- Open a synthetic mixed PDF; navigate source pages and select a clause; exact text highlight or explicit no-match.
- Edit, add, delete, review and save new JSON; old source and draft remain byte-identical; stale revision rejected.
- Missing normative line, untranslated text, scanned page or pending entry keeps state REVIEW_REQUIRED.
- Invalid source identity/range, duplicate clause or workbook profile/content mismatch fails.
- Export uses existing builder and validator with the saved revision, and remains named DRAFT even on technical PASS.
- Restart and resume with a saved JSON version. Full Windows/Copilot acceptance and real engineering corpus testing remain required.
