# -*- coding: utf-8 -*-
"""提交前核险 CLI：对任意生成文本做逐句回溯，输出报告 + 可留档披露台账。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from engine import build_disclosure, load_store, render_markdown, verify_document  # noqa: E402

ROOT = Path(__file__).parent


def main():
    ap = argparse.ArgumentParser(description="证据锚定的准引用层 · 提交前核险")
    ap.add_argument("--text-file", default=str(ROOT / "data" / "sample_draft.txt"))
    ap.add_argument("--text", default=None, help="直接传入文本（优先于 --text-file）")
    ap.add_argument("--store", default=str(ROOT / "data" / "evidence_store.json"))
    ap.add_argument("--name", default="律所文书提交前自检草稿")
    ap.add_argument("--purpose", default="律所中小团队 · 文书提交前自检")
    ap.add_argument("--as-of", default=None)
    ap.add_argument("--out-dir", default=str(ROOT / "reports"))
    a = ap.parse_args()

    text = a.text if a.text is not None else Path(a.text_file).read_text(encoding="utf-8")
    store = load_store(a.store)
    kw = {"as_of": a.as_of} if a.as_of else {}
    report = verify_document(text, store, {"name": a.name, "purpose": a.purpose}, **kw)
    disc = build_disclosure(report, {"name": a.name, "purpose": a.purpose})
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "核验报告.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "披露清单.json").write_text(json.dumps(disc, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "核验报告.md").write_text(render_markdown(report, disc), encoding="utf-8")

    c = report["counts"]
    print(f"[{report['report_id']}] 句数={report['document']['sentence_count']} "
          f"可回溯={c['可回溯']} 疑似改写={c['疑似改写']} 无依据={c['无依据']} 已失效={c['已失效']}")
    print(f"提交闸门：{'通过' if report['pass_gate'] else '未通过'}（阻断项 {report['blocking_count']}）")
    print(f"产物：{out}/核验报告.md、核验报告.json、披露清单.json")


if __name__ == "__main__":
    main()
