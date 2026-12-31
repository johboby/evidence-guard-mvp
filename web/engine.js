/* 证据锚定的「准引用」层 —— 浏览器内轻量核验引擎（与 Python 端同规则） */
const QR = (() => {
  const LEVELS = ["可回溯", "疑似改写", "无依据", "已失效"];
  const PATTERNS = [
    ["法规条款", /《[^》]{1,40}》第\d+条(?:第\d+款)?/g],
    ["司法解释/规范性文件文号", /[\u4e00-\u9fa5]{1,8}〔\d{4}〕\d+号/g],
    ["案号", /[（(]\d{4}[）)][\u4e00-\u9fa5\d]{1,12}(?:民初|民终|刑初|行初|知民初|民申)\d+号/g],
    ["英文判例", /[A-Z][A-Za-z'.]*(?:\s+[A-Z][A-Za-z'.]*)*\s+v\.\s+[A-Z][A-Za-z'.]*(?:\s+[A-Z][A-Za-z'.]*)?(?:\s+\(\d{4}\))?/g],
    ["法规/文件名称", /《[^》]{1,60}》/g],
  ];
  const CLAIM_TRIGGERS = ["依照","根据","依据","参见","适用法律","法院认为","最高人民法院","裁判要旨","规定","应提交","应当提交"];
  const LEAD_WORDS = ["依照","根据","依据","参见","按照","按","据","as held in","as the court held in"];
  const RAW_LEADS = ["依照","根据","依据","另据","按照","参见","按","据","见","依"];

  const norm = s => (s || "").normalize("NFKC").replace(/\s+/g, "").toLowerCase();
  const stripLead = raw => {
    let s = raw, changed = true;
    while (changed) {
      changed = false;
      for (const w of RAW_LEADS) if (s.startsWith(w) && s.length > w.length) { s = s.slice(w.length); changed = true; break; }
    }
    return s;
  };
  const lcsLen = (a, b) => {
    a = norm(a); b = norm(b);
    const dp = Array.from({length: a.length + 1}, () => new Uint16Array(b.length + 1));
    for (let i = 1; i <= a.length; i++) for (let j = 1; j <= b.length; j++)
      dp[i][j] = a[i-1] === b[j-1] ? dp[i-1][j-1] + 1 : Math.max(dp[i-1][j], dp[i][j-1]);
    return dp[a.length][b.length];
  };
  const similarity = (a, b) => { a = norm(a); b = norm(b); return (!a || !b) ? 0 : 2 * lcsLen(a, b) / (a.length + b.length); };
  const longestCommon = (a, b) => {
    a = norm(a); b = norm(b); let best = 0;
    const dp = Array.from({length: a.length + 1}, () => new Uint16Array(b.length + 1));
    for (let i = 1; i <= a.length; i++) for (let j = 1; j <= b.length; j++)
      if (a[i-1] === b[j-1]) { dp[i][j] = dp[i-1][j-1] + 1; if (dp[i][j] > best) best = dp[i][j]; }
    return best;
  };
  const loadStore = raw => { const idx = {}; (raw.items || []).forEach(it => (it.citation_keys || []).forEach(k => idx[norm(k)] = it)); return {raw, items: raw.items, index: idx}; };

  function extractCitations(sentence) {
    const found = [], spans = [];
    for (const [kind, pat] of PATTERNS) {
      pat.lastIndex = 0; let m;
      while ((m = pat.exec(sentence)) !== null) {
        if (spans.some(([a,b]) => m.index < b && m.index + m[0].length > a)) continue;
        spans.push([m.index, m.index + m[0].length]);
        const raw = m[0];
        found.push({key: (kind === "司法解释/规范性文件文号" || kind === "案号") ? stripLead(raw) : raw, raw, kind, start: m.index});
      }
    }
    const seen = new Set();
    return found.filter(f => !seen.has(norm(f.key)) && seen.add(norm(f.key))).sort((x,y) => x.start - y.start);
  }
  const splitSentences = text => (text || "").split(/(?<=[。；;！？!?])|\n+/).map(s => s.trim()).filter(Boolean);
  function claimText(sentence, cits) {
    let s = sentence;
    [...cits].sort((a,b) => b.raw.length - a.raw.length).forEach(c => s = s.split(c.raw).join(" "));
    s = s.replace(/[，,。；;：:！!？?、\s]+/g, "");
    for (const w of LEAD_WORDS) if (s.startsWith(w) || s.toLowerCase().startsWith(w)) { s = s.slice(w.length); break; }
    return s;
  }
  function approxNameHit(key, items) {
    const name = norm(key).replace(/^《|》$/g, "");
    if (!name || (name.includes("第") && name.includes("条"))) return null;
    let best = null, score = 0;
    for (const it of items) {
      const t = norm(it.title); let sc = similarity(name, t);
      if (name && (name.includes(t) || t.includes(name))) sc = Math.max(sc, 0.85);
      if (sc > score) { best = it; score = sc; }
    }
    return score >= 0.80 ? {item: best, score} : null;
  }
  const isExpired = (it, asOf) => it.status === "已失效" || !!(it.repealed_on && it.repealed_on <= asOf);
  const snap = it => ({evidence_id: it.id, title: it.title, doc_type: it.doc_type, status: it.status,
    effective_from: it.effective_from, repealed_on: it.repealed_on, source_ref: it.source_ref, snapshot_text: it.text});

  function classify(id, sentence, store, asOf) {
    const cits = extractCitations(sentence), claim = claimText(sentence, cits);
    const hits = [], unmatched = [], expired = [], approx = [];
    for (const c of cits) {
      const it = store.index[norm(c.key)];
      if (it) { hits.push(it); if (isExpired(it, asOf)) expired.push(it); }
      else { const near = approxNameHit(c.key, store.items); near ? approx.push({item: near.item, score: near.score, key: c.key}) : unmatched.push(c.key); }
    }
    const base = {sentence_id: id, sentence, citations: cits.map(c => c.key), citation_kinds: cits.map(c => c.kind),
      unmatched_citations: unmatched, claim_text: claim, evidence_snapshots: [], similarity: 0,
      human_signoff: {reviewer: "", signed_at: "", decision: ""}};
    if (unmatched.length) {
      return {...base, level: "无依据", reason: "引文标识未在一手依据库中命中：疑似虚构法律渊源、伪造案例或错误文号/案号"
        + (approx.length ? "；另有名称近似提示（可能指向同一渊源，仍需人工确认）" : ""),
        evidence_snapshots: [...hits, ...approx.map(a => a.item)].map(snap)};
    }
    if (expired.length) return {...base, level: "已失效", reason: "引用了已废止/失效的一手依据（引用过期条文）", evidence_snapshots: hits.map(snap)};
    if (hits.length) {
      const scores = hits.map(it => ({s: similarity(claim, it.text), it})).sort((a,b) => b.s - a.s);
      const top = scores[0].s, it = scores[0].it;
      const literal = !!claim && (norm(it.text).includes(norm(claim)) || norm(claim).includes(norm(it.text)));
      const overlap = longestCommon(claim, it.text);
      const out = {...base, evidence_snapshots: hits.map(snap), similarity: +top.toFixed(3)};
      if (literal || top >= 0.90) return {...out, level: "可回溯", reason: "主张与现行有效一手依据原文逐字/近逐字命中"};
      if (top >= 0.35 || overlap >= 6) return {...out, level: "疑似改写", reason: `依据真实有效，但表述与原文存在实质差异（最长公共片段 ${overlap} 字），无法逐字回溯，需人工确认`};
      return {...out, level: "无依据", reason: "文号真实但表述不可逐字回溯到该依据原文（看起来相关，不构成准引用）"};
    }
    if (CLAIM_TRIGGERS.some(t => sentence.includes(t))) return {...base, level: "无依据", reason: "含依据性主张但未标注任何一手依据"};
    return {...base, level: "可回溯", reason: "程序性/叙述性语句，未含需回溯的依据性主张"};
  }

  function verifyDocument(text, store, meta = {}, asOf = "2026-12-31") {
    const sents = splitSentences(text);
    const findings = sents.map((s, i) => classify("S" + String(i+1).padStart(3,"0"), s, store, asOf));
    const counts = Object.fromEntries(LEVELS.map(l => [l, findings.filter(f => f.level === l).length]));
    const blocking = counts["无依据"] + counts["已失效"] + counts["疑似改写"];
    return {report_id: meta.report_id || "QR-WEB", generated_at: new Date().toISOString(), as_of: asOf,
      engine_version: "mvp-0.1-web", store: {store_id: store.raw.store_id, snapshot_date: store.raw.snapshot_date,
        adapter: store.raw.adapter, provenance_note: store.raw.provenance_note},
      document: {name: meta.name || "未命名文书", purpose: meta.purpose || "提交前自检", char_count: (text||"").length, sentence_count: sents.length},
      levels: LEVELS, counts, findings, blocking_count: blocking, pass_gate: blocking === 0, full_text: text};
  }

  return {LEVELS, norm, loadStore, extractCitations, splitSentences, classify, verifyDocument, similarity};
})();
if (typeof module !== "undefined" && module.exports) module.exports = QR;
