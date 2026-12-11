"""Conservative PDF/entries/XLSX quality gate; no model calls or network.
PASS is a technical check, not a compliance decision. Candidate detection is heuristic.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, subprocess, sys, unicodedata
from collections import Counter
from pathlib import Path
import pymupdf
from openpyxl import load_workbook

NORMATIVE = re.compile(r'\b(?:shall(?:\s+not)?|must|required|is to be|are to be)\b|必须|不得|应当|不应|应满足|应符合|应能|应具备|应进行', re.I)
CLAUSE = re.compile(r'^\s*(?:[A-Z]\.)?\d+(?:\.\d+)*[.)]?\s+\S')
META = re.compile(
    r'(?i)\b(?:doc(?:ument)?\.?\s*(?:no|number|id)|revision|rev\.?\s*[A-Z0-9]|status|date|draft|'
    r'confidential|proprietary|internal\s+use|page\s+\d+(?:\s*(?:of|/)\s*\d+)?)\b'
)
DOC_ID = re.compile(r'\b[A-Z]{2,}[-\s]?\d{3,}(?:[-\s][A-Z0-9]+)*\b')


def norm(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(s or '')).casefold())


def page_layout(page):
    """Text blocks with line boxes, and the page median glyph size for margin heuristics."""
    blocks, sizes = [], []
    for raw in page.get_text('dict', sort=True).get('blocks', []):
        if raw.get('type') != 0:
            continue
        lines = []
        for line in raw.get('lines', []):
            spans = [span for span in line.get('spans', []) if span.get('text', '').strip()]
            if not spans:
                continue
            text = ' '.join(''.join(span['text'] for span in spans).split())
            if not text:
                continue
            lines.append(dict(text=text, bbox=list(line['bbox']),
                              size=max(float(span['size']) for span in spans)))
            sizes.append(float(spans[0]['size']))
        if lines:
            blocks.append(dict(bbox=list(raw['bbox']), lines=lines))
    return blocks, (sorted(sizes)[len(sizes) // 2] if sizes else 0)


def inspect(pdf, data, restoration=None):
    """Reverse coverage candidates are advisory; all physical pages need review."""
    errors, pending, pages = [], [], []
    digest = hashlib.sha256(Path(pdf).read_bytes()).hexdigest()
    source = data.get('source', {})
    if source.get('sha256') and source['sha256'] != digest:
        errors.append('Source PDF SHA-256 differs from entries.json')
    blocks = {}
    if restoration is not None:
        if restoration.get('source_sha256') != digest:
            errors.append('Restoration source SHA-256 mismatch')
        blocks = {block['id']: block for block in restoration.get('blocks', [])}
        reviews = data.get('source_reviews', {})
        for block in blocks.values():
            if block['kind'] != 'uncertain':
                continue
            review = reviews.get(block['id'], {})
            if review.get('source_sha256') != digest or not str(review.get('note', '')).strip():
                pending.append(f"{block['id']}: source region requires manual review")
    entries = data.get('entries', [])
    if not entries:
        errors.append('No entries')
    seen = set()
    page_reviews = data.get('page_reviews', {})
    with pymupdf.open(pdf) as doc:
        layouts = []
        for page in doc:
            text_blocks, median = page_layout(page)
            # Text boxes use unrotated page coordinates; measure margin bands in the same space.
            unrotated = page.rect * page.derotation_matrix
            layouts.append(dict(blocks=text_blocks, median=median, has_text=bool(text_blocks),
                                height=unrotated.height,
                                top=unrotated.y0 + min(54, unrotated.height * .075),
                                bottom=unrotated.y1 - min(54, unrotated.height * .075)))
        # Repeated margin text is a header/footer even when it contains normative wording.
        margin_counts = Counter()
        for layout in layouts:
            for block in layout['blocks']:
                if block['bbox'][3] <= layout['top'] or block['bbox'][1] >= layout['bottom']:
                    for line in block['lines']:
                        margin_counts[norm(line['text'])] += 1
        repeated = {text for text, count in margin_counts.items()
                    if text and count >= max(2, math.ceil(len(layouts) * .3))}
        for e in entries:
            sid = e.get('section_no')
            p, end = e.get('page'), e.get('page_end') or e.get('page')
            if not sid or sid in seen:
                errors.append(f'Missing or duplicate section: {sid}')
            seen.add(sid)
            if not isinstance(p, int) or not isinstance(end, int) or not 1 <= p <= end <= len(doc):
                errors.append(f'{sid}: invalid source page range')
            if restoration is not None:
                ids = e.get('source_ids', [])
                if not isinstance(ids, list) or any(not isinstance(i, str) or i not in blocks for i in ids):
                    errors.append(f'{sid}: invalid source object binding')
                elif ids and type(p) is int and type(end) is int and any(
                    not any(p <= a['page'] <= end for a in blocks[i]['anchors']) for i in ids
                ):
                    errors.append(f'{sid}: source object outside entry page range')
                elif not ids:
                    pending.append(f'{sid}: source object binding needs review')
            if e.get('needs_review') is not False:
                pending.append(f'{sid}: entry needs review')
            if data.get('profile') in ('bilingual','bilingual_rev','audit'):
                for original, translated in [('title_en','title_zh'),('text_en','text_zh')]:
                    if str(e.get(original) or '').strip() and not str(e.get(translated) or '').strip():
                        pending.append(f'{sid}: missing {translated}')
        for i, layout in enumerate(layouts, 1):
            local = [e for e in entries if isinstance(e.get('page'), int) and e['page'] <= i <= (e.get('page_end') or e['page'])] if not errors else []
            texts = [norm(e.get('text_en')) for e in local if e.get('text_en')]
            joined = ''.join(texts)
            headings = [line['bbox'][1] for block in layout['blocks'] for line in block['lines']
                        if CLAUSE.match(line['text'])]
            cover_y = min(headings) if i == 1 and headings else layout['height'] * .5
            lines, excluded = [], []
            for block in layout['blocks']:
                margin = block['bbox'][3] <= layout['top'] or block['bbox'][1] >= layout['bottom']
                for line in block['lines']:
                    text, size = line['text'], line['size']
                    small = bool(layout['median']) and size <= min(9.5, layout['median'] * .9)
                    if margin and (norm(text) in repeated or META.search(text)
                                   or (small and len(text) <= 120 and not CLAUSE.match(text))):
                        excluded.append(dict(text=text[:160], reason='header/footer'))
                    elif i == 1 and line['bbox'][1] < cover_y and (
                            META.search(text) or DOC_ID.search(text)
                            or (layout['median'] and size >= layout['median'] * 1.35)):
                        excluded.append(dict(text=text[:160], reason='cover metadata'))
                    else:
                        lines.append(re.sub(r'\s+', ' ', text).strip())
            candidates = [s for s in lines if NORMATIVE.search(s)]
            missing = [s for s in candidates if norm(s) not in joined]
            review = page_reviews.get(str(i), {})
            checked = review.get('checked') is True and bool(str(review.get('note', '')).strip()) and review.get('source_sha256') == digest
            if not checked:
                pending.append(f'Page {i}: coverage not manually reviewed')
            if not layout['has_text'] and not checked:
                pending.append(f'Page {i}: no text layer; inspect original image/blank page')
            exclusions = review.get('excluded_candidates', []) if checked else []
            unresolved = [candidate for candidate in missing if candidate not in exclusions]
            if unresolved:
                pending.append(f'Page {i}: {len(unresolved)} unresolved normative candidate(s)')
            pages.append(dict(page=i, entries=len(local), text_layer=layout['has_text'],
                              candidates=len(candidates), unmatched=missing, unresolved=unresolved,
                              reviewed=checked,
                              header_footer_excluded=sum(1 for item in excluded if item['reason'] == 'header/footer'),
                              cover_metadata_excluded=sum(1 for item in excluded if item['reason'] == 'cover metadata'),
                              excluded=excluded))
    return dict(source_sha256=digest, errors=errors, pending=pending, pages=pages,
                verdict='FAIL' if errors else 'REVIEW_REQUIRED' if pending else 'PASS')


def validate_xlsx(path, data, restoration=None):
    """Ensure emitted cells agree with entries, rather than only checking IDs."""
    from _styles import PROFILES
    from _styles import header_for
    wb = load_workbook(path, read_only=True, data_only=False)
    ws = wb['Compliance Matrix']
    profile = data.get('profile') or 'bilingual'
    keys = PROFILES[profile]
    actual = [c.value for c in next(ws.iter_rows())]
    errors = []
    if actual != [header_for(profile, k) for k in keys]:
        errors.append('Workbook profile/header differs from requested profile')
        wb.close()
        return errors
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    if len(rows) != len(data['entries']):
        errors.append('Workbook row count differs from entries')
    for e, row in zip(data['entries'], rows):
        if 'page' in keys:
            start, end = e.get('page'), e.get('page_end')
            expected = f'{start}-{end}' if end and end != start else start
            if row[keys.index('page')] != expected:
                errors.append(f'{e.get("section_no")}: Excel physical pages differ from entries')
        for k in ('section_no','title_en','title_zh','text_en','text_zh','locator'):
            if k in keys and str(row[keys.index(k)] or '') != str(e.get(k) or ''):
                errors.append(f'{e.get("section_no")}: Excel {k} differs from entries')
    if restoration is not None:
        expected = list(trace_rows(data, restoration))
        if 'Source Trace' not in wb.sheetnames:
            errors.append('Workbook source trace sheet is missing')
        elif list(wb['Source Trace'].values) != expected:
            errors.append('Workbook source trace differs from restoration and entries')
        from source_restoration import bound_table_groups
        for identity, segments in bound_table_groups(data['entries'], restoration).items():
            sheet = 'Source ' + identity
            if sheet not in wb.sheetnames:
                errors.append(f'{identity}: workbook source grid missing')
                continue
            first = 3
            for block in segments:
                table = block['table']
                rows = list(wb[sheet].iter_rows(min_row=first, max_row=first + table['rowCount'] - 1,
                                                max_col=table['columnCount'], values_only=True))
                for cell in table['cells']:
                    if str(rows[cell['row']][cell['column']] or '') != cell['text']:
                        errors.append(f"{cell['id']}: workbook source grid differs from restoration")
                first += table['rowCount'] + 3
    wb.close()
    return errors


def trace_rows(data, restoration):
    yield ('Clause', 'Source object', 'PDF SHA-256', 'Physical page', 'Bounds (pt)', 'Precision', 'Review binding')
    blocks = {b['id']: b for b in restoration['blocks']}
    digest = restoration['source_sha256']
    for entry in data['entries']:
        ids = entry.get('source_ids', [])
        if not ids:
            yield (entry['section_no'], None, digest, entry.get('page'), None, 'unlocated', 'review-required')
        for identity in ids:
            for anchor in blocks[identity]['anchors']:
                bbox = anchor.get('bbox')
                yield (entry['section_no'], identity, digest, anchor['page'],
                       ', '.join(str(n) for n in bbox) if bbox else None,
                       anchor['precision'], entry.get('source_binding') or None)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pdf', required=True); p.add_argument('--entries', required=True)
    p.add_argument('--xlsx'); p.add_argument('--restoration'); p.add_argument('--out', required=True)
    a = p.parse_args(); data = json.loads(Path(a.entries).read_text(encoding='utf-8'))
    restoration = json.loads(Path(a.restoration).read_text(encoding='utf-8')) if a.restoration else None
    result = inspect(a.pdf, data, restoration)
    if a.xlsx:
        result['errors'] += validate_xlsx(a.xlsx, data, restoration if not result['errors'] else None)
        run = subprocess.run([sys.executable, str(Path(__file__).with_name('validate_matrix.py')), '--pdf', a.pdf, '--entries', a.entries, '--xlsx', a.xlsx], capture_output=True, text=True, encoding='utf-8', errors='replace')
        result['legacy_validation'] = run.stdout + run.stderr
        if run.returncode: result['errors'].append('Existing validator failed')
    result['scope'] = 'source_and_workbook' if a.xlsx else 'source_only'
    result['verdict'] = 'FAIL' if result['errors'] else 'REVIEW_REQUIRED' if result['pending'] else 'PASS'
    Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(result['verdict'])
    return {'PASS':0, 'REVIEW_REQUIRED':2, 'FAIL':1}[result['verdict']]

if __name__ == '__main__':
    raise SystemExit(main())
