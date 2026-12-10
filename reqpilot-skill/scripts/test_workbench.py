"""Core and optional Chromium smoke tests; no real customer data or network."""
import argparse, base64, copy, hashlib, json, os, tempfile, threading, unittest, urllib.request, urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
import pymupdf
from workbench import Workspace, handler
from quality_gate import inspect

BROWSER = False
SCREENSHOT = None
BRIDGE = False


def fixture(root):
    pdf = root / 'SYNTHETIC_CDC_Specification_RevA.pdf'
    doc = pymupdf.open()
    for title, lines in [
        ('1  System performance', ['1.1 Operating temperature', 'The sensor shall operate from -40 C to +125 C.', '1.2 Supply voltage', 'The control unit shall operate at 9 to 16 V.', '1.3 Response time', 'The control unit shall respond within 10 ms.']),
        ('2  Environmental validation', ['2.1 Vibration resistance', 'The assembly shall withstand 20 g vibration.', '2.2 Traceability', 'The supplier shall record each test result.'])]:
        p = doc.new_page(width=595, height=842)
        p.insert_text((48,52),'SYNTHETIC ENGINEERING SAMPLE',fontsize=10,color=(.05,.45,.25))
        p.draw_line((48,68),(547,68),color=(.1,.45,.3))
        p.insert_text((48,102),title,fontsize=20)
        y=150
        for j,line in enumerate(lines):
            p.insert_text((48,y),line,fontsize=13 if j%2==0 else 11,color=(.12,.20,.16)); y+=35
        p.insert_text((48,790),'Illustrative values only. Not a customer specification.',fontsize=9,color=(.4,.4,.4))
    # Raster-only page, deliberately missing OCR.
    tmp=pymupdf.open(); pp=tmp.new_page(width=595,height=842); pp.insert_text((48,80),'3  Scanned annex',fontsize=20); pp.insert_text((48,130),'The connector must withstand 100 mating cycles.',fontsize=11)
    png=pp.get_pixmap().tobytes('png'); p=doc.new_page(width=595,height=842); p.insert_image(p.rect,stream=png); tmp.close()
    doc.save(pdf); doc.close()
    def e(no,p,title,txt,zh):
        return dict(section_no=no,level=2,page=p,page_end=p,title_en=title,title_zh=zh,text_en=txt,text_zh='示例译文：'+zh,locator=f'p{p}',needs_review=True)
    entries=[e('1.1',1,'Operating temperature','The sensor shall operate from -40 C to +125 C.','工作温度'),e('1.2',1,'Supply voltage','The control unit shall operate at 9 to 16 V.','供电电压'),e('2.1',2,'Vibration resistance','The assembly shall withstand 20 g vibration.','耐振动性'),e('2.2',2,'Traceability','The supplier shall record each test result.','试验追溯')]
    draft={'source':{'pdf':pdf.name,'doc_no':'SYNTH-CDC-001','title':'Synthetic specification','revision':'A','language':'en','pdf_type':'mixed'},'profile':'bilingual','entries':entries,'detail_tables':[],'figures':[]}
    path=root/'entries.json';path.write_text(json.dumps(draft,ensure_ascii=False),encoding='utf-8');return pdf,path,draft


class TestWorkbench(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name); self.pdf,self.initial,self.data=fixture(self.root)
        self.ws=Workspace(self.pdf,self.initial,self.root/'output')
    def tearDown(self): self.temp.cleanup()
    def test_01_reverse_coverage(self):
        q=inspect(self.pdf,self.data);self.assertEqual(q['verdict'],'REVIEW_REQUIRED');self.assertTrue(any('10 ms' in s for s in q['pages'][0]['unmatched']));self.assertFalse(q['pages'][2]['text_layer']);self.assertTrue(any('Page 3: no text layer' in s for s in q['pending']))
    def test_02_no_review_false_pass(self):
        for e in self.data['entries']:e['needs_review']=False
        q=inspect(self.pdf,self.data);self.assertEqual(q['verdict'],'REVIEW_REQUIRED')
        self.data['entries'][0]['text_zh']='';self.assertTrue(any('missing text_zh' in p for p in inspect(self.pdf,self.data)['pending']))
    def test_03_hash_and_range(self):
        self.data['source']['sha256']='wrong';self.assertEqual(inspect(self.pdf,self.data)['verdict'],'FAIL');self.data['source'].pop('sha256');self.data['entries'][0]['page_end']=9;self.assertEqual(inspect(self.pdf,self.data)['verdict'],'FAIL')
    def test_04_exact_highlight_and_immutable(self):
        before=self.pdf.read_bytes(); png,n=self.ws.render(1,self.data['entries'][0]['text_en']);self.assertTrue(png.startswith(b'\x89PNG'));self.assertGreater(n,0);self.assertEqual(self.ws.render(1,'not present anywhere')[1],0);self.assertEqual(before,self.pdf.read_bytes())
    def test_05_version_and_resume(self):
        before=self.initial.read_bytes();s=self.ws.state();s['data']['entries'][0]['needs_review']=False;ss=self.ws.save(s['data'],0);self.assertEqual(ss['revision'],1);self.assertEqual(before,self.initial.read_bytes());self.assertNotEqual(Path(ss['saved']),self.initial);self.assertEqual(Workspace(self.pdf,ss['saved'],self.root/'resume').data['entries'][0]['needs_review'],False)
        with self.assertRaises(ValueError):self.ws.save(s['data'],0)
    def test_06_page_review_and_duplicates(self):
        s=self.ws.state();data=s['data'];data['page_reviews']['1']={'checked':True,'note':'Reviewed physical page; fixture omission deliberately noted.','source_sha256':s['quality']['source_sha256']};q=self.ws.save(data,0)['quality'];self.assertTrue(q['pages'][0]['reviewed']);self.assertTrue(q['pages'][0]['unresolved']);data['entries'].append(copy.deepcopy(data['entries'][0]));self.assertRaises(ValueError,self.ws.save,data,1)
    def test_07_http_and_browser(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),handler(self.ws));t=threading.Thread(target=server.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{server.server_port}'
        try:
            with self.assertRaises(urllib.error.HTTPError) as exc:urllib.request.urlopen(url+'/api/state')
            self.assertEqual(exc.exception.code,403)
            with urllib.request.urlopen(url+'/api/state?token='+self.ws.token) as r:self.assertEqual(json.load(r)['name'],self.pdf.name)
            if BROWSER:
                from playwright.sync_api import sync_playwright,expect
                with sync_playwright() as pw:
                    path=os.environ.get('CHROMIUM_PATH') or '/usr/bin/chromium'
                    browser=pw.chromium.launch(executable_path=path if Path(path).exists() else None,headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':900},device_scale_factor=1)
                    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    if BRIDGE:
                        # In locked-down CI browsers, exercise real UI JS with a test-only
                        # HTTP bridge to the actual loopback server (not browser networking).
                        def bridge(path, options):
                            req=urllib.request.Request(url+path,data=(options.get('body') or '').encode() if options.get('method')=='POST' else None,headers=options.get('headers') or {},method=options.get('method','GET'))
                            try: response=urllib.request.urlopen(req)
                            except urllib.error.HTTPError as err: response=err
                            with response: return {'body':base64.b64encode(response.read()).decode(),'status':response.status,'headers':dict(response.headers)}
                        page.expose_function('__reqpilot_test_http',bridge)
                        page.evaluate('t=>{location.hash="token="+t;window.fetch=async(p,o={})=>{const r=await window.__reqpilot_test_http(p,o);return new Response(Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)),{status:r.status,headers:r.headers})}}',self.ws.token)
                        page.set_content((Path(__file__).resolve().parent.parent/'workbench'/'index.html').read_text(encoding='utf-8'))
                    else: page.goto(url+'/#token='+self.ws.token)
                    expect(page.locator('#count')).to_have_text('4');page.locator('.item').first.click();expect(page.locator('#sourceInfo')).to_contain_text('真实文字匹配');expect(page.locator('#text_en')).to_have_value(self.data['entries'][0]['text_en']);page.locator('#confirm').click();expect(page.locator('#reviewed')).to_have_text('1');page.locator('#pageNote').fill('Synthetic page reviewed for browser smoke; omitted response time intentionally visible.');page.locator('#confirmPage').click();page.locator('#save').click();expect(page.locator('#revision')).to_have_text('已保存 r1');expect(page.locator('#coverage')).to_have_text('1/3');page.locator('#next').click();expect(page.locator('#sourceInfo')).to_contain_text('P2');page.locator('#next').click();expect(page.locator('#pageIssues')).to_contain_text('无文字层');page.locator('[data-filter=pending]').click();expect(page.locator('.item')).to_have_count(3);page.locator('[data-filter=all]').click();page.locator('.item').first.click();expect(page.locator('#sourceInfo')).to_contain_text('真实文字匹配');self.assertFalse(errors,errors)
                    # ReqPilotX layout contract: tree, editable detail, immutable PDF.
                    x=[page.locator('#'+i).bounding_box()['x'] for i in ('treePane','reviewPane','pdfPane')];self.assertLess(x[0],x[1]);self.assertLess(x[1],x[2])
                    bar=page.locator('[data-side=left]');w=page.locator('#treePane').bounding_box()['width'];bar.focus();bar.press('ArrowRight');self.assertGreater(page.locator('#treePane').bounding_box()['width'],w);bar.dblclick();self.assertAlmostEqual(page.locator('#treePane').bounding_box()['width'],w,delta=2)
                    page.locator('#search').fill('voltage');expect(page.locator('.item')).to_have_count(1);page.locator('#search').press('Enter');expect(page.locator('#reviewTitle')).to_contain_text('1.2');page.locator('#search').fill('')
                    page.set_viewport_size({'width':1024,'height':768});self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'));page.set_viewport_size({'width':760,'height':900});self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'));page.set_viewport_size({'width':1440,'height':900});page.locator('.item').first.click();expect(page.locator('#sourceInfo')).to_contain_text('真实文字匹配');self.assertFalse(errors,errors)
                    if SCREENSHOT:
                        page.evaluate("document.querySelector('.right .scroll').scrollTop=0;document.getElementById('toast').style.display='none'")
                        page.screenshot(path=SCREENSHOT,full_page=True)
                    browser.close()
        finally:server.shutdown();server.server_close();t.join()
    def test_08_original_builder_integration(self):
        # Executes the actual original repository scripts when overlay is installed.
        scripts=Path(__file__).resolve().parent
        if not (scripts/'build_xlsx.py').exists() or not (scripts/'validate_matrix.py').exists():self.skipTest('Original repository scripts unavailable in overlay-only environment')
        s=self.ws.state();self.ws.save(s['data'],0);r=self.ws.export(1);self.assertTrue(Path(r['path']).is_file());self.assertTrue(Path(r['report']).is_file());self.assertTrue(r['path'].endswith('_DRAFT.xlsx'));self.assertIn(r['verdict'],('REVIEW_REQUIRED','FAIL'))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--browser',action='store_true');p.add_argument('--screenshot');p.add_argument('--http-bridge',action='store_true');a=p.parse_args();BROWSER=a.browser;SCREENSHOT=a.screenshot;BRIDGE=a.http_bridge;unittest.main(argv=['test_workbench.py'],verbosity=2)
