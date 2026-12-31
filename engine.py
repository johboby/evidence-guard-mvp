# -*- coding: utf-8 -*-
"""证据锚定的「准引用」层 —— MVP 核验引擎

职责边界：只回答「这句话能不能被逐字回溯到一条现行有效的一手依据」，
并在提交前把不可回溯的表述标出来；不做法律或医疗判断，不替代执业判断。

四级标记：可回溯 / 疑似改写 / 无依据 / 已失效
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

LEVELS = ("可回溯", "疑似改写", "无依据", "已失效")
DEFAULT_AS_OF = date.today().isoformat()

# 引用标识抽取：覆盖文号、案号、法条、书名号形式的法律渊源名、英文判例名
PATTERNS = [
    ("法规条款", re.compile(r"《[^》]{1,40}》第\d+条(?:第\d+款)?")),
    ("司法解释/规范性文件文号", re.compile(r"[\u4e00-\u9fa5]{1,8}〔\d{4}〕\d+号")),
    ("案号", re.compile(r"[（(]\d{4}[）)][\u4e00-\u9fa5\d]{1,12}(?:民初|民终|刑初|行初|知民初|民申)\d+号")),
    ("英文判例", re.compile(r"[A-Z][A-Za-z'.]*(?:\s+[A-Z][A-Za-z'.]*)*\s+v\.\s+[A-Z][A-Za-z'.]*(?:\s+[A-Z][A-Za-z'.]*)?(?:\s+\(\d{4}\))?")),
    ("法规/文件名称", re.compile(r"《[^》]{1,60}》")),
]

CLAIM_TRIGGERS = ("依照", "根据", "依据", "参见", "适用法律", "法院认为", "最高人民法院", "裁判要旨", "规定", "应提交", "应当提交")
LEAD_WORDS = ("依照", "根据", "依据", "参见", "按照", "按", "据", "as held in", "as the court held in")
RAW_LEADS = ("依照", "根据", "依据", "另据", "按照", "参见", "按", "据", "见", "依")


def strip_lead(raw: str) -> str:
    """剥离粘连在文号/案号前的引导词，得到规范化的引用键。"""
    s = raw
    changed = True
    while changed:
        changed = False
        for w in RAW_LEADS:
            if s.startswith(w) and len(s) > len(w):
                s = s[len(w):]
                changed = True
                break
    return s


def norm(s: str) -> str:
    """归一化：全角/半角、大小写、空白统一，用于精确比对。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or "")).lower()


def load_store(path: str | Path) -> dict:
    """LocalJsonAdapter：可替换为权威数据库 adapter，只要返回同形状条目。"""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    index: dict[str, dict] = {}
    for item in raw["items"]:
        for key in item["citation_keys"]:
            index[norm(key)] = item
    return {"raw": raw, "index": index, "items": raw["items"]}


def extract_citations(sentence: str) -> list[dict]:
    """返回句中引用标识及其跨度，复合模式优先，避免书名号模式重复抓取。"""
    found: list[dict] = []
    spans: list[tuple[int, int]] = []
    for kind, pat in PATTERNS:
        for m in pat.finditer(sentence):
            if any(m.start() < b and m.end() > a for a, b in spans):
                continue
            spans.append((m.start(), m.end()))
            raw = m.group(0)
            key = strip_lead(raw) if kind in ("司法解释/规范性文件文号", "案号") else raw
            found.append({"key": key, "raw": raw, "kind": kind, "span": [m.start(), m.end()]})
    seen, out = set(), []
    for f in found:
        nk = norm(f["key"])
        if nk not in seen:
            seen.add(nk)
            out.append(f)
    return sorted(out, key=lambda x: x["span"][0])


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。；;！？!?])|\n+", text or "")
    return [p.strip() for p in parts if p and p.strip()]


def claim_text(sentence: str, citations: list[dict]) -> str:
    """剥离引用标识与引导词，得到需要被回溯的「主张文本」。"""
    s = sentence
    for c in sorted(citations, key=lambda x: len(x.get("raw", x["key"])), reverse=True):
        s = s.replace(c.get("raw", c["key"]), " ")
    s = re.sub(r"[，,。；;：:！!？?、\s]+", "", s)
    for w in LEAD_WORDS:
        if s.lower().startswith(w) or s.startswith(w):
            s = s[len(w):]
    return s


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def _approx_name_hit(key: str, items: list[dict]) -> tuple[dict | None, float]:
    """书名号名称与库中标题做包含/近似比对，用于识别「改了名字但指向同一渊源」。"""
    name = norm(key).strip("《》")
    if not name or "第" in name and "条" in name:
        return None, 0.0
    best, score = None, 0.0
    for it in items:
        t = norm(it["title"])
        sc = similarity(name, t)
        if name and (name in t or t in name):
            sc = max(sc, 0.85)
        if sc > score:
            best, score = it, sc
    return (best, score) if score >= 0.80 else (None, score)


def longest_common(a: str, b: str) -> int:
    """最长连续公共字符数，用于识别「有实质重叠但非逐字」的疑似改写。"""
    m = difflib.SequenceMatcher(None, norm(a), norm(b)).find_longest_match()
    return m.size


def _is_expired(item: dict, as_of: str) -> bool:
    if item.get("status") == "已失效":
        return True
    rep = item.get("repealed_on")
    return bool(rep and rep <= as_of)


def classify(sentence_id: str, sentence: str, store: dict, as_of: str = DEFAULT_AS_OF) -> dict:
    cits = extract_citations(sentence)
    claim = claim_text(sentence, cits)
    hits, unmatched, expired, approx = [], [], [], []
    for c in cits:
        item = store["index"].get(norm(c["key"]))
        if item:
            hits.append(item)
            if _is_expired(item, as_of):
                expired.append(item)
        else:
            near, sc = _approx_name_hit(c["key"], store["items"])
            if near:
                approx.append({"item": near, "score": round(sc, 3), "key": c["key"]})
            else:
                unmatched.append(c["key"])

    base = {
        "sentence_id": sentence_id,
        "sentence": sentence,
        "citations": [c["key"] for c in cits],
        "citation_kinds": [c["kind"] for c in cits],
        "unmatched_citations": unmatched,
        "claim_text": claim,
        "evidence_snapshots": [],
        "similarity": 0.0,
        "human_signoff": {"reviewer": "", "signed_at": "", "decision": ""},
    }

    def snap(it):
        return {
            "evidence_id": it["id"], "title": it["title"], "doc_type": it["doc_type"],
            "status": it["status"], "effective_from": it["effective_from"],
            "repealed_on": it["repealed_on"], "source_ref": it["source_ref"],
            "snapshot_text": it["text"],
        }

    if unmatched:
        note = "；另有名称近似提示（可能指向同一渊源，仍需人工确认）" if approx else ""
        base.update(level="无依据", reason="引文标识未在一手依据库中命中：疑似虚构法律渊源、伪造案例或错误文号/案号" + note,
                    evidence_snapshots=[snap(i) for i in hits] + [snap(a["item"]) for a in approx])
        return base
    if expired:
        base.update(level="已失效", reason="引用了已废止/失效的一手依据（引用过期条文）",
                    evidence_snapshots=[snap(i) for i in hits])
        return base
    if hits:
        scores = [(similarity(claim, it["text"]), it) for it in hits]
        scores.sort(key=lambda x: x[0], reverse=True)
        top, it = scores[0]
        literal = bool(claim) and (norm(it["text"]) in norm(claim) or norm(claim) in norm(it["text"]))
        overlap = longest_common(claim, it["text"])
        base["evidence_snapshots"] = [snap(i) for i in hits]
        base["similarity"] = round(top, 3)
        if literal or top >= 0.90:
            base.update(level="可回溯", reason="主张与现行有效一手依据原文逐字/近逐字命中")
        elif top >= 0.35 or overlap >= 6:
            base.update(level="疑似改写", reason=f"依据真实有效，但表述与原文存在实质差异（最长公共片段 {overlap} 字），无法逐字回溯，需人工确认")
        else:
            base.update(level="无依据", reason="文号真实但表述不可逐字回溯到该依据原文（看起来相关，不构成准引用）")
        return base
    if any(t in sentence for t in CLAIM_TRIGGERS):
        base.update(level="无依据", reason="含依据性主张但未标注任何一手依据")
        return base
    base.update(level="可回溯", reason="程序性/叙述性语句，未含需回溯的依据性主张")
    return base


def verify_document(text: str, store: dict, meta: dict | None = None, as_of: str = DEFAULT_AS_OF) -> dict:
    meta = meta or {}
    sents = split_sentences(text)
    findings = [classify(f"S{i:03d}", s, store, as_of) for i, s in enumerate(sents, 1)]
    counts = {lv: sum(1 for f in findings if f["level"] == lv) for lv in LEVELS}
    digest = hashlib.sha256((text or "").encode("utf-8")).hexdigest()
    return {
        "report_id": "QR-" + digest[:12],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "as_of": as_of,
        "engine_version": "mvp-0.1",
        "store": {"store_id": store["raw"]["store_id"], "snapshot_date": store["raw"]["snapshot_date"],
                  "adapter": store["raw"]["adapter"], "provenance_note": store["raw"]["provenance_note"]},
        "document": {"name": meta.get("name", "未命名文书"), "purpose": meta.get("purpose", "提交前自检"),
                     "sha256": digest, "char_count": len(text or ""), "sentence_count": len(sents)},
        "levels": list(LEVELS), "counts": counts, "findings": findings,
        "blocking_count": counts["无依据"] + counts["已失效"] + counts["疑似改写"],
        "pass_gate": counts["无依据"] == 0 and counts["已失效"] == 0 and counts["疑似改写"] == 0,
    }


def build_disclosure(report: dict, meta: dict | None = None) -> dict:
    """AI 使用披露清单 + 留档台账（含人工逐条签署栏）。"""
    meta = meta or {}
    return {
        "ledger_id": "AIUSE-" + report["document"]["sha256"][:12],
        "generated_at": report["generated_at"],
        "title": "AI 使用披露清单与引用级核险台账（可留档）",
        "document": report["document"],
        "ai_usage_declaration": {
            "used_ai": meta.get("used_ai"),
            "model_or_tool": meta.get("model_or_tool", ""),
            "ai_stages": meta.get("ai_stages", []),
            "submitter": meta.get("submitter", ""),
            "human_reviewer": meta.get("human_reviewer", ""),
            "note": "由提交方如实填写；工具不代为声明",
        },
        "verification": {
            "report_id": report["report_id"], "engine_version": report["engine_version"],
            "store_id": report["store"]["store_id"], "snapshot_date": report["store"]["snapshot_date"],
            "as_of": report["as_of"], "counts": report["counts"],
            "blocking_count": report["blocking_count"], "pass_gate": report["pass_gate"],
        },
        "findings": report["findings"],
        "signoff_note": "每条结果保留人工逐条签署位；若监管最终要求人工逐条签署，本台账可直接作为签署底稿。",
        "disclaimer": "辅助核验，不替代执业判断。结论仅基于所接入的一手依据库快照，库外依据不判真伪；不提供法律或医疗判断，不构成提交许可。",
        "confidentiality_note": "文本仅在本机/私有部署内处理，不出域；披露清单由提交方按保密义务自行留存与提交。",
    }


def render_markdown(report: dict, disclosure: dict) -> str:
    d, c = report["document"], report["counts"]
    lines = [
        f"# 引用级核险报告 · {d['name']}", "",
        f"- 报告编号：{report['report_id']}　生成时间：{report['generated_at']}",
        f"- 依据库：{report['store']['store_id']}（快照 {report['store']['snapshot_date']}）　核验基准日：{report['as_of']}",
        f"- 文本指纹 sha256：`{d['sha256']}`　句数：{d['sentence_count']}　字符数：{d['char_count']}",
        f"- 提交闸门：**{'通过' if report['pass_gate'] else '未通过'}**（阻断项 {report['blocking_count']} 条）", "",
        "## 四级标记汇总", "",
        "| 标记 | 条数 | 含义 |", "|---|---:|---|",
        f"| 可回溯 | {c['可回溯']} | 逐字回溯到现行有效一手依据 |",
        f"| 疑似改写 | {c['疑似改写']} | 依据真实但表述不可逐字回溯，需人工确认 |",
        f"| 无依据 | {c['无依据']} | 引文标识不存在 / 表述无依据 / 未标注依据 |",
        f"| 已失效 | {c['已失效']} | 引用已废止或过期条文 |", "",
        "## 逐句核验明细", "",
    ]
    for f in report["findings"]:
        lines += [f"### {f['sentence_id']} · `{f['level']}`", "", f"> {f['sentence']}", "",
                  f"- 理由：{f['reason']}", f"- 引文标识：{', '.join(f['citations']) or '（无）'}",
                  f"- 未命中标识：{', '.join(f['unmatched_citations']) or '（无）'}",
                  f"- 与一手原文相似度：{f['similarity']}", f"- 人工签署：待填写"]
        for s in f["evidence_snapshots"]:
            lines += [f"- 一手原文快照 `{s['evidence_id']}`（{s['title']}｜{s['status']}｜生效 {s['effective_from']}"
                      + (f"｜失效 {s['repealed_on']}" if s["repealed_on"] else "") + "）：",
                      f"  > {s['snapshot_text']}"]
        lines.append("")
    lines += ["## AI 使用披露清单（留档）", "",
              f"- 台账编号：{disclosure['ledger_id']}",
              f"- AI 使用声明：由提交方填写（模型/工具、使用环节、提交人、人工复核人）",
              f"- 人工逐条签署：{disclosure['signoff_note']}",
              f"- 免责声明：{disclosure['disclaimer']}",
              f"- 保密说明：{disclosure['confidentiality_note']}", ""]
    return "\n".join(lines)
