# -*- coding: utf-8 -*-
"""把演示库、验证集、浏览器引擎注入模板，产出可直接双击打开的单文件原型。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
OUT = ROOT.parent / "准引用核险_MVP原型.html"

tpl = (WEB / "template.html").read_text(encoding="utf-8")
store = json.loads((ROOT / "data" / "evidence_store.json").read_text(encoding="utf-8"))
case = json.loads((ROOT / "data" / "verification_case.json").read_text(encoding="utf-8"))
draft = (ROOT / "data" / "sample_draft.txt").read_text(encoding="utf-8")
js = (WEB / "engine.js").read_text(encoding="utf-8")

html = (tpl.replace("/*__ENGINE_JS__*/", js)
           .replace("__STORE_JSON__", json.dumps(store, ensure_ascii=False))
           .replace("__CASE_JSON__", json.dumps(case, ensure_ascii=False))
           .replace("__DRAFT_TEXT__", json.dumps(draft, ensure_ascii=False)))
assert "__STORE_JSON__" not in html and "__CASE_JSON__" not in html and "__DRAFT_TEXT__" not in html
OUT.write_text(html, encoding="utf-8")
print(f"已生成 {OUT}  ({len(html):,} 字符)")
