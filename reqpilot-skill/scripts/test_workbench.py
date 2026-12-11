"""Core and optional Chromium smoke tests; no real customer data or network."""
import argparse, base64, copy, io, json, os, tempfile, threading, unittest, urllib.request, urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
import pymupdf
from workbench import Workspace, handler
from quality_gate import inspect
from test_source_restoration import TestSourceRestoration, engineering_pdf

BROWSER = False
SCREENSHOT = None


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
        pdf, entries = engineering_pdf(self.root)
        workspace = Workspace(pdf, entries, self.root / "engineering-review")
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(workspace))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        url = f"http://127.0.0.1:{server.server_port}"
        token = workspace.token
        try:
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(url + "/api/source.pdf")
            self.assertEqual(caught.exception.code, 403)
            with urllib.request.urlopen(url + "/api/source.pdf?token=" + token) as response:
                self.assertEqual(response.read(), pdf.read_bytes())
                self.assertEqual(response.headers["Content-Type"], "application/pdf")
            request = urllib.request.Request(url + "/api/source.pdf?token=" + token,
                                             headers={"Range": "bytes=0-15"})
            with urllib.request.urlopen(request) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.read(), pdf.read_bytes()[:16])
            with urllib.request.urlopen(url + "/runtime/pdf.worker.min.mjs") as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers["Content-Type"], "text/javascript")
                self.assertGreater(len(response.read()), 100_000)
            if BROWSER:
                self.check_browser(url + "/#token=" + token, workspace)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def check_browser(self, url, workspace):
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
            page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda e: errors.append(e.text) if e.type == "error" else None)
            page.goto(url)
            expect(page).to_have_title("ReqPilot Skill · 原文审阅")
            viewer = page.frame_locator("#viewer")
            expect(viewer.locator("canvas")).to_be_visible()
            expect(viewer.locator(".pdf-text-layer.is-native")).to_contain_text("Performance and validation")
            expect(page.locator("#count")).to_have_text("2")
            expect(page.locator("#fields")).to_be_hidden()
            page.get_by_role("button", name="折叠全部", exact=True).click()
            expect(page.get_by_role("button", name="展开全部", exact=True)).to_be_visible()
            page.get_by_role("button", name="展开全部", exact=True).click()
            page.locator("#search").fill("Electrical acceptance")
            page.locator("#entries button.item").filter(has_text="3.1 Electrical acceptance").click()
            expect(page.locator("#reviewTitle")).to_have_text("3.1 Electrical acceptance")
            expect(page.locator(".origin-lines").filter(has_text="Ambient tolerance ±2 °C")).to_be_visible()
            expect(page.locator(".origin-lines sup").first).to_have_text("2")
            page.locator("#search").fill("")
            page.locator("[data-filter=visual]").click()
            page.locator("#entries button.item").filter(has_text="Table 3 Electrical").click()
            tables = page.locator(".source-object[data-kind=table]")
            expect(tables).to_have_count(2)
            expect(tables.first.locator("th[colspan='2']")).to_have_text("Acceptance envelope")
            expect(tables.first.locator("th[rowspan='2']")).to_have_count(2)
            expect(tables.first.locator("td img")).to_be_visible()
            expect(tables.first.locator("td img")).not_to_have_js_property("naturalWidth", 0)
            tables.first.get_by_text("9.0", exact=True).click()
            expect(viewer.locator(".pdf-overlay.is-focus")).to_have_count(1)
            expect(page.locator("#sourceInfo")).to_contain_text("精确定位")
            tables.first.get_by_role("button", name="展开表格").click()
            expect(page.get_by_role("dialog")).to_be_visible()
            page.get_by_role("button", name="关闭表格完整视图").click()
            if SCREENSHOT:
                tables.first.scroll_into_view_if_needed()
                self.capture_browser(page, SCREENSHOT, "review")
            tables.first.get_by_role("button", name="关联续表 · P2").click()
            expect(page.locator("#sourceInfo")).to_contain_text("P2")
            expect(viewer.get_by_role("spinbutton")).to_have_value("2")
            viewer.get_by_role("button", name="放大", exact=True).click()
            viewer.get_by_role("button", name="下一页").click()
            expect(page.locator("#sourceInfo")).to_contain_text("P3")
            scan = page.locator("article[data-kind=uncertain] .source-crop")
            expect(scan).to_be_visible()
            expect(scan).not_to_have_js_property("naturalWidth", 0)
            expect(page.get_by_text("扫描图像没有可核验的文字层", exact=False)).to_be_visible()
            expect(viewer.get_by_role("spinbutton")).to_have_value("3")
            viewer.get_by_role("button", name="显示整页", exact=True).click()
            expect(viewer.get_by_role("button", name="按宽度放大", exact=True)).to_be_visible()
            frame = page.locator("#viewer").element_handle().content_frame()
            frame.wait_for_function("""() => {
                const stage = document.querySelector('.pdf-stage');
                const canvas = document.querySelector('.pdf-canvas-wrap');
                return canvas.clientWidth > 0 && canvas.clientWidth <= stage.clientWidth;
            }""")
            if SCREENSHOT:
                path = Path(SCREENSHOT)
                self.capture_browser(page, path.with_name(path.stem + "-scan.png"), "scan")
            page.locator("#pageReview summary").click()
            expect(page.locator("#pageIssues")).to_contain_text("无文字层")
            page.locator("#pageNote").fill("逐页核对原文、页眉页脚与原文结构，未发现遗漏候选。")
            page.once("dialog", lambda dialog: dialog.accept())
            page.get_by_role("button", name="批量确认未复核页", exact=True).click()
            expect(page.locator("#coverage")).to_have_text("3/3")
            page.locator("#matrixTab").click()
            page.locator("[data-filter=all]").click()
            page.locator("#entries button.item").filter(has_text="Electrical acceptance").click()
            page.locator("#bilingual").click()
            expect(page.locator(".parallel-text").first).to_be_visible()
            expect(page.locator("#text_en")).to_be_hidden()
            page.locator("#editEntry").click()
            expect(page.locator("#text_en")).to_have_value("The actuator shall operate at 9–16 V.")
            page.locator("#title_zh").fill("执行器电气验收")
            page.locator("#editEntry").click()
            page.locator("#confirm").click()
            page.locator("#save").click()
            expect(page.locator("#revision")).to_have_text("已保存 r1")
            page.locator("#export").click()
            expect(page.locator("#result")).to_contain_text("REVIEW_REQUIRED")
            self.assertEqual(workspace.data["entries"][0]["title_zh"], "执行器电气验收")
            # Editing an entry on page 1 invalidates that page's coverage record; pages 2 and 3 remain.
            self.assertEqual(sorted(workspace.data["page_reviews"]), ["2", "3"])
            self.assertIn("第 2 页", workspace.data["page_reviews"]["2"]["note"])
            self.assertFalse(errors, errors)
            x = [page.locator("#" + pane).bounding_box()["x"] for pane in ("treePane", "reviewPane", "pdfPane")]
            self.assertLess(x[0], x[1])
            self.assertLess(x[1], x[2])
            bar = page.locator("[data-side=left]")
            width = page.locator("#treePane").bounding_box()["width"]
            bar.focus()
            bar.press("ArrowRight")
            self.assertGreater(page.locator("#treePane").bounding_box()["width"], width)
            bar.dblclick()
            self.assertAlmostEqual(page.locator("#treePane").bounding_box()["width"], width, delta=2)
            for width in (1024, 760):
                page.set_viewport_size({"width": width, "height": 900})
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
            page.set_viewport_size({"width": 1440, "height": 900})
            page.locator("#editEntry").click()
            page.locator("#entryPage").fill("3")
            page.locator("#entryPage").press("Tab")
            expect(page.locator("#sourceInfo")).to_contain_text("P3 · 未定位")
            expect(page.locator("#originalObjects .source-object")).to_have_count(0)
            browser.close()

    @staticmethod
    def capture_browser(page, path, name):
        page.screenshot(path=path, animations="disabled")
        if os.environ.get("REQPILOT_VISUAL_PROOF") == "1":
            # A compact preview also works in sessions without Actions artifact download access.
            from PIL import Image
            preview = io.BytesIO()
            with Image.open(path) as screenshot:
                screenshot.convert("RGB").save(preview, "JPEG", quality=76, optimize=True)
            encoded = base64.b64encode(preview.getvalue()).decode("ascii")
            for offset in range(0, len(encoded), 1800):
                print("VISUAL_PROOF " + name + " " + encoded[offset:offset + 1800], flush=True)

    def test_08_original_builder_integration(self):
        # Executes the actual original repository scripts when overlay is installed.
        scripts=Path(__file__).resolve().parent
        if not (scripts/'build_xlsx.py').exists() or not (scripts/'validate_matrix.py').exists():self.skipTest('Original repository scripts unavailable in overlay-only environment')
        s=self.ws.state();self.ws.save(s['data'],0);r=self.ws.export(1);self.assertTrue(Path(r['path']).is_file());self.assertTrue(Path(r['report']).is_file());self.assertTrue(r['path'].endswith('_DRAFT.xlsx'));self.assertIn(r['verdict'],('REVIEW_REQUIRED','FAIL'))

    def test_09_margin_and_cover_metadata_are_not_candidates(self):
        pdf = self.root / 'margins.pdf'
        doc = pymupdf.open()
        for number in (1, 2):
            p = doc.new_page(width=595, height=842)
            p.insert_text((48, 30), 'ACME DOCUMENT SHALL BE CONTROLLED', fontsize=8)
            if number == 1:
                p.insert_text((48, 90), 'ACME-QMS-1234 Technical Specification', fontsize=18)
                p.insert_text((48, 120), 'Revision: B', fontsize=9)
                p.insert_text((48, 150), 'Status: released', fontsize=9)
            p.insert_text((48, 240), f'{number}.1 Temperature', fontsize=13)
            p.insert_text((48, 270), 'The sensor shall operate from -40 C to +125 C.', fontsize=11)
            p.insert_text((48, 810), 'The requirement text shall apply.', fontsize=8)
        doc.save(pdf)
        doc.close()
        data = {'source': {'pdf': pdf.name}, 'profile': 'mono', 'entries': [
            {'section_no': '1.1', 'level': 2, 'page': 1, 'page_end': 1, 'title_en': 'Temperature',
             'text_en': 'The sensor shall operate from -40 C to +125 C.', 'needs_review': False}]}
        q = inspect(pdf, data)
        self.assertEqual(q['pages'][0]['candidates'], 1)
        self.assertEqual(q['pages'][0]['unmatched'], [])
        self.assertGreaterEqual(q['pages'][0]['header_footer_excluded'], 2)
        self.assertGreaterEqual(q['pages'][0]['cover_metadata_excluded'], 2)
        self.assertTrue(any('shall operate' in line for line in q['pages'][1]['unmatched']))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--browser',action='store_true');p.add_argument('--screenshot');a=p.parse_args();BROWSER=a.browser;SCREENSHOT=a.screenshot;unittest.main(argv=['test_workbench.py'],verbosity=2)
