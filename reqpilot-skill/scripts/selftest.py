#!/usr/bin/env python3
"""Regression self-test for the whole pipeline (run after any rule change).

Usage: python selftest.py [--keep]

It exercises the real CLI entry points, not the internals:
  T1  detect_pdf_type classifies the fixture page by page
  T2  extract_entries finds the numbered headings
  T3  bilingual build + validate + PDF verbatim check → PASS
  T4  mono build + validate → PASS
  T5  a missing Chinese translation must be blocked (negative case)
  T6  the workbook really carries dropdown / conditional format / filter
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SAMPLES = SCRIPTS.parent / "assets" / "samples"
PY = sys.executable

results: list[tuple[str, bool, str]] = []


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run([PY, *args], cwd=str(SCRIPTS), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def record(name: str, ok: bool, note: str = "") -> None:
    results.append((name, ok, note))
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {note}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="keep the temp workspace")
    args = parser.parse_args()

    work = Path(tempfile.mkdtemp(prefix="cm-selftest-"))
    pdf = SAMPLES / "sample_spec.pdf"
    entries = SAMPLES / "sample_entries.json"
    if not pdf.exists() or not entries.exists():
        code, out = run(["make_sample.py", "--outdir", str(SAMPLES)])
        print(out)
        if code:
            print("fixture generation failed")
            return 1

    # T1 -------------------------------------------------------------- detection
    report = work / "detect.json"
    code, out = run(["detect_pdf_type.py", str(pdf), "--out", str(report), "--quiet"])
    ok = code == 0 and report.exists()
    note = ""
    if ok:
        data = json.loads(report.read_text(encoding="utf-8"))
        scanned = [p["page"] for p in data["pages"] if p["type"] == "image"]
        ok = data["counts"]["text"] >= 4 and 5 in scanned
        note = f"type={data['overall_type']} image_pages={scanned} lang={data['language']}"
    record("T1 PDF 类型与语言判定", ok, note)

    # T2 ---------------------------------------------------------------- extract
    draft = work / "draft.json"
    code, out = run(["extract_entries.py", str(pdf), "--out", str(draft)])
    found = 0
    if code == 0 and draft.exists():
        found = len(json.loads(draft.read_text(encoding="utf-8"))["entries"])
    record("T2 条目草稿抽取", code == 0 and found >= 4, f"entries={found}")

    # T2c: the draft must not turn a cover/document identifier into a section number.
    bad = []
    if code == 0 and draft.exists():
        valid = re.compile(r"^(?:APP[A-Z0-9]*|INTRO|\d+(?:\.\d+)*(?:-\d+)?)$")
        bad = [e.get("section_no") for e in json.loads(draft.read_text(encoding="utf-8"))["entries"]
               if not valid.match(str(e.get("section_no", "")))]
    record("T2c 条目编号格式合法", code == 0 and not bad, "invalid=" + repr(bad[:3]))

    # T2b -------------------------------------------- page-furniture stripping unit
    from extract_entries import _strip_furniture

    dirty = "STD9999\nPage\n3(10)\nThe requirement text shall apply."
    clean = _strip_furniture(dirty, "STD9999")
    record("T2b 页脚残片剔除", clean == "The requirement text shall apply.", clean)

    # T3 ------------------------------------------------------- bilingual pipeline
    xlsx = work / "sample_bilingual.xlsx"
    code, out = run(["build_xlsx.py", "--entries", str(entries), "--out", str(xlsx),
                     "--profile", "bilingual"])
    built = code == 0 and xlsx.exists()
    record("T3a 双语档位生成", built, f"sheets={out.strip().splitlines()[-1][:120] if built else out[:120]}")

    log = work / "sample_bilingual_verification.md"
    code, out = run(["validate_matrix.py", "--entries", str(entries), "--xlsx", str(xlsx),
                     "--pdf", str(pdf), "--log", str(log)])
    record("T3b 双语校验（含原文逐字比对）", code == 0, "exit=0" if code == 0 else out.strip()[:400])

    # T4 ------------------------------------------------------- mono profile
    mono = work / "sample_mono.xlsx"
    code, _ = run(["build_xlsx.py", "--entries", str(entries), "--out", str(mono),
                   "--profile", "mono"])
    code2, out2 = run(["validate_matrix.py", "--entries", str(entries), "--xlsx", str(mono),
                       "--pdf", str(pdf), "--log", str(work / "mono.md")])
    record("T4 单语档位生成与校验", code == 0 and code2 == 0,
           "ok" if code == 0 and code2 == 0 else out2.strip()[:300])

    # T4b ------------------------------------------- zh source → English profile
    from openpyxl import load_workbook

    rev = work / "sample_rev.xlsx"
    code, out = run(["build_xlsx.py", "--entries", str(entries), "--out", str(rev),
                     "--profile", "bilingual_rev"])
    ok, note = False, out.strip()[:200]
    if code == 0 and rev.exists():
        header = [c.value for c in load_workbook(rev)["Compliance Matrix"][1]]
        ok = header[3] == "English Title" and header[6] == "English Translation"
        note = f"{header[3]} / {header[6]}"
    record("T4b 中文原文→英文译文档位", ok, note)

    # T5 -------------------------------------------------------- negative case
    broken = work / "broken.json"
    data = json.loads(entries.read_text(encoding="utf-8"))
    for entry in data["entries"]:
        if entry["section_no"] == "2.1-1":
            entry["text_zh"] = ""
    broken.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    bad_xlsx = work / "sample_broken.xlsx"
    run(["build_xlsx.py", "--entries", str(broken), "--out", str(bad_xlsx), "--profile", "bilingual"])
    code, out = run(["validate_matrix.py", "--entries", str(broken), "--xlsx", str(bad_xlsx),
                     "--pdf", str(pdf), "--log", str(work / "broken.md")])
    blocked = code != 0 and "E5" in out
    record("T5 漏翻译必须被阻断（负例）", blocked, "exit!=0 且命中 E5" if blocked else out.strip()[:300])

    # T6 ------------------------------------------------------ interactive controls
    wb = load_workbook(xlsx)
    ws = wb["Compliance Matrix"]
    checks = {
        "columns": ws.max_column,
        "dropdown": bool(list(ws.data_validations.dataValidation)),
        "cf": bool(list(ws.conditional_formatting)),
        "filter": bool(ws.auto_filter.ref),
        "freeze": bool(ws.freeze_panes),
        "sheets": wb.sheetnames,
    }
    ok = (checks["columns"] == 11 and checks["dropdown"] and checks["cf"]
          and checks["filter"] and checks["freeze"]
          and {"Cover", "Table_Index", "Figures", "Change_History"} <= set(checks["sheets"]))
    record("T6 下拉/条件格式/筛选/辅助 Sheet", ok, f"columns={checks['columns']}")

    # template asset ----------------------------------------------------------
    template = SCRIPTS.parent / "assets" / "template_compliance_matrix.xlsx"
    ok = template.exists()
    if ok:
        twb = load_workbook(template)
        tws = twb["Compliance Matrix"]
        ok = tws.max_column == 11 and bool(list(tws.data_validations.dataValidation))
    record("T7 模板资产与代码同步", ok, f"{template.name}")

    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(f"workspace kept: {work}")

    failed = [name for name, ok, _ in results if not ok]
    print("\n" + ("全部通过" if not failed else f"失败 {len(failed)} 项: " + ", ".join(failed)))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
