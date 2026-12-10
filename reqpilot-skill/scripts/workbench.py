"""Local-only ReqPilot review workbench. Run from any working directory."""
from __future__ import annotations
import argparse, copy, hashlib, json, re, secrets, subprocess, sys, tempfile, threading, webbrowser
from functools import lru_cache
from zipfile import ZipFile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import pymupdf
from quality_gate import inspect
from source_restoration import ENGINE, SCHEMA, restore, valid_rect

SCRIPTS = Path(__file__).resolve().parent
UI = SCRIPTS.parent / 'workbench'
STATIC = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/workbench.js': ('workbench.js', 'text/javascript; charset=utf-8'),
    '/workbench.css': ('workbench.css', 'text/css; charset=utf-8'),
    '/pdf-viewer': ('pdf-viewer.html', 'text/html; charset=utf-8'),
}
RUNTIME_TYPES = {'.js': 'text/javascript', '.css': 'text/css', '.mjs': 'text/javascript',
                 '.bcmap': 'application/octet-stream', '.pfb': 'application/octet-stream',
                 '.ttf': 'font/ttf'}
BYTE_RANGE = re.compile(r'bytes=(\d+)-(\d*)')


@lru_cache(maxsize=48)
def runtime_asset(name):
    mime = RUNTIME_TYPES.get(Path(name).suffix)
    if not mime:
        raise KeyError(name)
    with ZipFile(UI / 'runtime.zip') as archive:
        return archive.read(name), mime



def save_json(path, obj):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(obj, stream, ensure_ascii=False, indent=2)
            stream.close()
            temp.replace(path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)


class Workspace:
    def __init__(self, pdf, entries, output):
        self.pdf = Path(pdf).resolve(); self.output = Path(output).resolve()
        self.output.mkdir(parents=True, exist_ok=True)
        self.source_bytes = self.pdf.read_bytes()
        self.source_hash = hashlib.sha256(self.source_bytes).hexdigest()
        self.token = secrets.token_urlsafe(24); self.lock = threading.RLock()
        self.revision = 0
        if entries is None:
            draft = self.output / 'initial-draft.json'
            draft = draft.with_name(f'initial-draft-{self.source_hash[:16]}.json')
            if not draft.exists():
                subprocess.run([sys.executable, str(SCRIPTS/'extract_entries.py'), str(self.pdf), '--out', str(draft)], check=True)
            entries = draft
        self.entries_path = Path(entries).resolve()
        self.data = json.loads(self.entries_path.read_text(encoding='utf-8'))
        src = self.data.setdefault('source', {})
        if src.get('sha256') and src['sha256'] != self.source_hash: raise ValueError('PDF identity mismatch')
        src['sha256'] = self.source_hash
        self.data.setdefault('page_reviews', {})
        self.data.setdefault('profile', 'bilingual')
        self.latest = None
        self.restoration_path = self.output / f'restoration-{self.source_hash[:16]}.json'
        self.restoration = self.load_restoration()
        self.blocks = {block['id']: block for block in self.restoration['blocks']}
        self.data.setdefault('source_reviews', {})
        previous_engine = self.data.get('restoration', {}).get('engine')
        if previous_engine and previous_engine != ENGINE:
            # Block IDs belong to a particular restoration engine. Preserve prior notes
            # in the old revision and require confirmation against the new object index.
            self.data['source_reviews'] = {}
            self.data['page_reviews'] = {}
            for entry in self.data['entries']:
                entry.pop('source_ids', None)
                entry.pop('human_review', None)
                entry['needs_review'] = True
        self.prepare_links(self.data)
        self.quality = inspect(self.pdf, self.data, self.restoration)

    def load_restoration(self):
        try:
            cached = json.loads(self.restoration_path.read_text(encoding='utf-8'))
            if (cached['schema'], cached['source_sha256'], cached['engine']) == (SCHEMA, self.source_hash, ENGINE):
                return cached
        except (OSError, ValueError, KeyError, TypeError):
            pass
        restored = restore(self.source_bytes)
        save_json(self.restoration_path, restored)
        return restored

    def prepare_links(self, data):
        data['restoration'] = {'schema': SCHEMA, 'engine': ENGINE, 'source_sha256': self.source_hash,
                               'file': self.restoration_path.name}
        for entry in data['entries']:
            if 'source_ids' in entry:
                continue
            page, end = entry.get('page'), entry.get('page_end') or entry.get('page')
            text = ' '.join(str(entry.get('text_en') or '').split()).casefold()
            matches = []
            if type(page) is int and type(end) is int:
                for block in self.blocks.values():
                    if not page <= block['anchors'][0]['page'] <= end:
                        continue
                    original = ' '.join(block.get('text', '').split()).casefold()
                    if block.get('number', '').rstrip('.') == str(entry.get('section_no', '')).rstrip('.') and block['kind'] == 'heading':
                        matches.append(block['id'])
                    elif block['kind'] == 'text' and original and text and (original in text or text in original):
                        matches.append(block['id'])
            entry['source_ids'] = matches
            entry['source_binding'] = 'native-text-match' if matches else 'manual-review-required'

    def source_unchanged(self):
        if hashlib.sha256(self.pdf.read_bytes()).hexdigest() != self.source_hash:
            raise ValueError('Source PDF changed')


    def state(self):
        with self.lock:
            return dict(revision=self.revision, name=self.pdf.name, source_path=str(self.pdf), entries_path=str(self.latest or self.entries_path), data=copy.deepcopy(self.data), quality=self.quality, saved=str(self.latest) if self.latest else None)

    def save(self, data, revision):
        with self.lock:
            if revision != self.revision: raise ValueError('Stale revision; reload workspace')
            self.source_unchanged()
            if not isinstance(data, dict) or not isinstance(data.get('entries'), list): raise ValueError('Invalid entries')
            data = copy.deepcopy(data)
            data['source'] = copy.deepcopy(self.data['source'])
            if data.get('profile') not in ('mono','bilingual','bilingual_rev','audit'): raise ValueError('Invalid profile')
            # Keep relative figure paths valid after saving to a new directory.
            for figure in data.get('figures', []):
                f = Path(figure.get('file',''))
                if not f.is_absolute(): figure['file'] = str((self.entries_path.parent/f).resolve())
            self.prepare_links(data)
            report = inspect(self.pdf, data, self.restoration)
            errors = [error for error in report['errors'] if error != 'No entries']
            if errors: raise ValueError('; '.join(errors))
            revision = self.revision + 1
            latest = self.output / f'entries-r{revision:03d}-{self.token[:8]}.json'
            save_json(latest, data)
            self.revision, self.latest, self.data, self.quality = revision, latest, data, report
            return self.state()

    def render(self, page, quote=''):
        self.source_unchanged()
        with pymupdf.open(stream=self.source_bytes, filetype='pdf') as doc:
            pg = doc[page-1] if 1 <= page <= len(doc) else None
            if pg is None: raise ValueError('Invalid page')
            # Highlight exact text if located. No invented bounding box or PDF write.
            boxes = pg.search_for(quote[:350]) if quote else []
            for box in boxes[:100]:
                a = pg.add_highlight_annot(box); a.set_opacity(.35); a.update()
            return pg.get_pixmap(matrix=pymupdf.Matrix(1.6,1.6), alpha=False).tobytes('png'), len(boxes)

    @lru_cache(maxsize=64)
    def crop(self, page_number, coordinates, digest):
        if digest != self.source_hash:
            raise ValueError('Source PDF identity mismatch')
        if not 1 <= page_number <= len(self.restoration['pages']):
            raise ValueError('Invalid physical page')
        bounds = self.restoration['pages'][page_number - 1]['bounds']
        if not valid_rect(list(coordinates), bounds):
            raise ValueError('Invalid source bounds')
        clip = pymupdf.Rect(coordinates) & pymupdf.Rect(bounds)
        scale = min(3, 2000 / max(clip.width, clip.height))
        with pymupdf.open(stream=self.source_bytes, filetype='pdf') as doc:
            return doc[page_number - 1].get_pixmap(
                matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False
            ).tobytes('png')

    def export(self, revision):
        with self.lock:
            if revision != self.revision or self.latest is None: raise ValueError('Save current review first')
            if not self.data['entries']: raise ValueError('Add at least one matrix entry before exporting')
            self.source_unchanged()
            base = self.latest.stem
            xlsx = self.output / (base + '_DRAFT.xlsx')
            gate = self.output / (base + '_quality.json')
            if not xlsx.exists() or not gate.exists():
                self.build_export(xlsx, gate)
            result = json.loads(gate.read_text(encoding='utf-8'))
            return dict(path=str(xlsx), report=str(gate), verdict=result['verdict'],
                        errors=result['errors'], pending=result['pending'])

    def build_export(self, xlsx, gate):
        options = dict(capture_output=True, text=True, encoding='utf-8', errors='replace')
        source_options = ['--entries', str(self.latest), '--pdf', str(self.pdf),
                          '--restoration', str(self.restoration_path)]
        with tempfile.TemporaryDirectory(prefix='xlsx-build-', dir=self.output) as directory:
            directory = Path(directory)
            draft, report = directory / xlsx.name, directory / gate.name
            run = subprocess.run([sys.executable, str(SCRIPTS/'build_xlsx.py'), *source_options,
                                  '--out', str(draft), '--profile', self.data['profile']], **options)
            if run.returncode:
                raise ValueError('Build failed: ' + run.stderr[-1000:])
            run = subprocess.run([sys.executable, str(SCRIPTS/'quality_gate.py'), *source_options,
                                  '--xlsx', str(draft), '--out', str(report)], **options)
            if not report.is_file():
                raise ValueError('Validation execution failed: ' + run.stderr[-1000:])
            self.source_unchanged()
            verification = directory / (draft.stem + '_verification.md')
            if verification.is_file():
                verification.replace(self.output / verification.name)
            draft.replace(xlsx)
            report.replace(gate)


def handler(ws):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, payload, status=200, mime='application/json', extra=None):
            content = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(content)))
            self.send_header('Cache-Control',(extra or {}).get('Cache-Control','no-store')); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer')
            for k,v in (extra or {}).items():
                if k != 'Cache-Control': self.send_header(k,v)
            try:
                self.end_headers()
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                pass  # A PDF.js range request can cancel a full response after inspecting its headers.
        def do_GET(self):
            u=urlparse(self.path); q=parse_qs(u.query)
            if u.path in STATIC:
                filename, mime = STATIC[u.path]
                return self.reply((UI / filename).read_bytes(), mime=mime)
            if u.path.startswith('/runtime/'):
                try:
                    asset, mime = runtime_asset(u.path.removeprefix('/runtime/'))
                except KeyError:
                    return self.reply({'error': 'Asset not found'}, 404)
                return self.reply(asset, mime=mime, extra={'Cache-Control': 'private, max-age=3600'})
            if q.get('token',[''])[0]!=ws.token: return self.reply({'error':'Unauthorized'},403)
            try:
                if u.path=='/api/state': return self.reply(ws.state())
                if u.path=='/api/restoration': return self.reply(ws.restoration)
                if u.path=='/api/source.pdf': return self.serve_pdf()
                if u.path=='/api/crop':
                    bbox = tuple(float(q[k][0]) for k in ('x0','y0','x1','y1'))
                    png = ws.crop(int(q['page'][0]), bbox, q['source_sha256'][0])
                    return self.reply(png, mime='image/png')
                if u.path=='/api/page':
                    png, n=ws.render(int(q['page'][0]), q.get('quote',[''])[0]); return self.reply(png,mime='image/png',extra={'X-Matches':str(n)})
                return self.reply({'error':'Not found'},404)
            except (ValueError, KeyError, IndexError, OSError) as e: return self.reply({'error':str(e)},400)

        def serve_pdf(self):
            source = ws.source_bytes
            headers = {'Accept-Ranges': 'bytes', 'Content-Disposition': 'inline; filename="source.pdf"'}
            raw_range = self.headers.get('Range')
            if not raw_range:
                return self.reply(source, mime='application/pdf', extra=headers)
            match = BYTE_RANGE.fullmatch(raw_range)
            start = int(match[1]) if match else len(source)
            end = min(int(match[2]), len(source) - 1) if match and match[2] else len(source) - 1
            if start > end:
                return self.reply(b'', 416, 'application/pdf', {'Content-Range': f'bytes */{len(source)}'})
            headers['Content-Range'] = f'bytes {start}-{end}/{len(source)}'
            return self.reply(source[start:end + 1], 206, 'application/pdf', headers)
        def do_POST(self):
            if self.headers.get('X-ReqPilot-Token')!=ws.token: return self.reply({'error':'Unauthorized'},403)
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=32*1024*1024: raise ValueError('Invalid payload size')
                d=json.loads(self.rfile.read(size))
                if self.path=='/api/save': return self.reply(ws.save(d['data'],d['revision']))
                if self.path=='/api/export': return self.reply(ws.export(d['revision']))
                return self.reply({'error':'Not found'},404)
            except (ValueError, KeyError, TypeError) as e: return self.reply({'error':str(e)},400)
        def log_message(self, fmt, *args): pass  # avoid logging source text/token
    return Handler


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('pdf'); p.add_argument('--entries'); p.add_argument('--outdir'); p.add_argument('--no-browser',action='store_true')
    a=p.parse_args(); ws=Workspace(a.pdf,a.entries,a.outdir or tempfile.mkdtemp(prefix='reqpilot-', dir=str(Path.cwd())))
    server=ThreadingHTTPServer(('127.0.0.1',0),handler(ws)); url=f'http://127.0.0.1:{server.server_port}/#token={ws.token}'
    print('Output:', ws.output, flush=True)
    print(url,flush=True)
    if not a.no_browser: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__': main()
