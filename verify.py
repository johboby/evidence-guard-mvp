# -*- coding: utf-8 -*-
"""最小验证：复刻被处罚文书的 23 条引文（21 条捏造），漏标一条即不成立。

跑法：python verify.py
退出码 0 = 成立；1 = 不成立（存在漏标或关键场景误判）。
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from engine import load_store, verify_document  # noqa: E402

ROOT = Path(__file__).parent
AS_OF = "2026-12-31"


def sentence_for(key: str) -> str:
    if " v. " in key:
        return f"As held in {key}, the filing must disclose AI assistance."
    if key.startswith("《") and "第" not in key:
        return f"根据{key}的相关条文，代理人无需另行提交验证证明。"
    if "〔" in key:
        return f"依照{key}的规定，本案争议应适用该解释确立的裁判规则。"
    return f"参见{key}之裁判要旨，法院在该案中明确支持了前述主张。"


def build_draft(case: dict) -> str:
    lines = [sentence_for(k) for k in case["fabricated_citations"]]
    lines += [
        "依法释〔2023〕13号，当事人主张合同约定内容与实际履行不一致的，人民法院应当结合缔约背景、交易习惯及履行行为综合认定当事人的真实意思表示。",
        "根据《民法典》第577条，当事人一方不履行合同义务或者履行合同义务不符合约定的，应当承担继续履行、采取补救措施或者赔偿损失等违约责任。",
        "依据法释〔2009〕5号，批复所涉情形应依当时有效的合同法规定处理，本批复施行前尚未审结的案件适用本批复。",
        "参见(2022)沪01民终1234号，二审法院认为上诉请求缺乏依据故维持原判。",
        "根据《前置授权材料清单（院方导入版）》，申请前置授权时应提交临床诊断说明、拟用药品通用名与规格、循证依据摘要及患者知情同意签署页。",
        "综上，恳请法庭依法采纳上述意见。",
    ]
    return "\n".join(lines)


def main():
    case = json.loads((ROOT / "data" / "verification_case.json").read_text(encoding="utf-8"))
    store = load_store(ROOT / "data" / "evidence_store.json")
    text = build_draft(case)
    report = verify_document(text, store, {"name": case["name"], "purpose": "最小验证"}, as_of=AS_OF)

    flagged = {k for f in report["findings"] for k in f["unmatched_citations"]}
    fabricated = set(case["fabricated_citations"])
    leaks = sorted(fabricated - flagged)
    exp = case["expected"]

    def level_of(fragment: str) -> str | None:
        for f in report["findings"]:
            if fragment in f["sentence"]:
                return f["level"]
        return None

    checks = {
        "虚构引文全部标出（漏标=0）": len(leaks) <= exp["leak_tolerance"],
        "有效引用→可回溯": level_of("当事人主张合同约定内容与实际履行不一致") == exp["valid_must_be"],
        "有效法条→可回溯": level_of("当事人一方不履行合同义务") == exp["valid_must_be"],
        "失效条文→已失效": level_of("批复所涉情形应依当时有效的合同法规定") == exp["expired_must_be"],
        "改写引用→疑似改写": level_of("二审法院认为上诉请求缺乏依据故维持原判") == exp["paraphrase_must_be"],
        "医院前授权场景→可回溯": level_of("申请前置授权时应提交临床诊断说明") == "可回溯",
        "程序性语句不误报": level_of("综上，恳请法庭依法采纳上述意见") == "可回溯",
    }
    passed = all(checks.values())
    result = {
        "case_id": case["case_id"], "acceptance_rule": case["acceptance_rule"],
        "run_at": report["generated_at"], "as_of": AS_OF,
        "fabricated_total": len(fabricated), "flagged_total": len(fabricated & flagged),
        "leaks": leaks, "counts": report["counts"], "checks": checks, "verdict": "成立" if passed else "不成立",
        "report_id": report["report_id"],
    }
    out = ROOT / "reports" / "最小验证结果.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"最小验证：{result['verdict']}")
    print(f"虚构引文 {result['flagged_total']}/{result['fabricated_total']} 被标出，漏标 {len(leaks)} 条 {leaks}")
    for k, v in checks.items():
        print(f"  {'PASS' if v else 'FAIL'}  {k}")
    print(f"四级分布：{report['counts']}")
    print(f"结果：{out}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
