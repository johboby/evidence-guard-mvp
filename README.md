# 准引用层 MVP ｜ 证据锚定的提交前核险

**在线阅读**：[GitHub](https://github.com/johboby/evidence-guard-mvp) ｜ [Gitee](https://gitee.com/deepcy/evidence-guard-mvp) ｜ [GitCode](https://gitcode.com/a313136031/evidence-guard-mvp)
**详细文档**：[docs/index.md](docs/index.md)

![GitHub](https://img.shields.io/badge/GitHub-johboby-181717?logo=github) ![Gitee](https://img.shields.io/badge/Gitee-deepcy-C71D23?logo=gitee) ![GitCode](https://img.shields.io/badge/GitCode-a313136031-0096FF) ![License](https://img.shields.io/badge/License-MIT-green)


> 只回答一个问题：**这句话能不能被逐字回溯到一条现行有效的一手依据**。
> 不做法律或医疗判断，不替代执业判断，不构成提交许可。

## 已实现

- 逐句回溯 + 四级标记：`可回溯 / 疑似改写 / 无依据 / 已失效`
- 引用标识抽取：司法解释及规范性文件文号、案号、法条、书名号形式的法律渊源名、英文判例名
- 一手原文快照：每条判定附依据 id、标题、状态、生效/失效日期、导入来源与原文片段
- AI 使用披露清单 + 留档台账：文本指纹、AI 使用声明字段、**人工逐条签署位**、免责与保密声明
- 提交闸门：出现「疑似改写 / 无依据 / 已失效」即阻断
- 两个场景：律所中小团队文书提交前自检、医院前授权材料完整性核对
- 最小验证回归脚本：**漏标一条即不成立**（退出码 1）

## 快速开始

```bash
cd evidence_guard
python cli.py                 # 用演示草稿跑一次核险，产出 reports/ 三份留档文件
python verify.py              # 最小验证回归，0=成立 / 1=不成立
python web/build_html.py      # 重建单文件交互原型 ../准引用核险_MVP原型.html
```

自定义输入：

```bash
python cli.py --text-file /path/to/your_draft.txt --name "某某案代理意见" --purpose "提交前自检" --as-of 2026-12-31
python cli.py --text "依照法释〔2023〕13号，……" --out-dir ./my_reports
```

## 目录

```
engine.py                  核心引擎（抽取 / 判定 / 披露台账 / Markdown 渲染），仅标准库
cli.py                     命令行入口
verify.py                  最小验证回归（复刻 23 条引文、21 条捏造）
data/evidence_store.json   演示用本地一手依据库快照（LocalJsonAdapter）
data/verification_case.json验证集与验收口径
data/sample_draft.txt      律所文书演示草稿
web/engine.js              浏览器端同规则轻量引擎（可用 node 直接测试）
web/template.html          单文件原型模板
web/build_html.py          注入数据生成单文件 HTML
reports/                   运行产物：核验报告 .md/.json、披露清单 .json、最小验证结果 .json
```

## 四级判定规则

| 标记 | 触发条件 |
|---|---|
| 可回溯 | 引文命中现行有效依据，且主张与原文逐字/近逐字命中（包含关系或相似度 ≥ 0.90）；无依据性主张的程序性语句也归入此类并注明 |
| 疑似改写 | 依据真实有效，但表述与原文存在实质差异（相似度 ≥ 0.35 或最长公共片段 ≥ 6 字），无法逐字回溯 |
| 无依据 | ① 引文标识不在库中（虚构法律渊源 / 伪造案例 / 错误文号案号）；② 文号真实但表述不可回溯；③ 含依据性主张却未标注依据 |
| 已失效 | 命中条目 `status=已失效`，或 `repealed_on <= 核验基准日`（引用过期条文） |

近似名称命中只作为**辅助提示附加快照**，不会把不存在的引文洗成「可回溯」——这是拦截「编造司法解释名」的关键。

## 最小验证口径

`data/verification_case.json` 为**合成复刻**：21 条捏造引文（文号 / 案号 / 书名号渊源名 / 英文判例混合）、2 条有效引用、1 条失效条文、1 条改写、1 条医院场景、1 条程序性语句，共 27 句。键名均为构造值，不冒充真实案卷。换成贵方真实草稿后可直接复跑，验收条件不变：

```
虚构引文 21/21 被标出，漏标 0 条，7 项检查全部 PASS → 成立
```

## 接入真实权威数据

`load_store()` 是唯一数据入口，返回 `{raw, index, items}`。实现同形状 adapter 即可替换：

```json
{"id","title","doc_type","status","effective_from","repealed_on","citation_keys":[],"text","source_ref","checksum"}
```

`citation_keys` 需覆盖该依据的全部规范引用形式；`text` 为权威原文片段；`status` 与 `repealed_on` 决定失效判定；`source_ref` / `checksum` 用于留档追溯。快照日期与库版本会写进每份报告。

## 风险与边界

- **责任归属**：报告与台账固定携带「辅助核验、不替代执业判断」声明；AI 使用声明由提交方填写，工具不代为声明。
- **人工逐条签署**：每条 finding 都带 `human_signoff` 字段，监管若要求人工签署，台账可直接作为签署底稿。
- **数据与保密**：文本仅在本机/私有部署内处理，不出域；单文件 HTML 亦为纯前端，无外部请求。
- **不成立条件监测**：权威库不开放或更新滞后时，四级结论只对库内快照负责；监管若最终只认人工签署，本产品退化为签署底稿生成与统计，仍可留用。

## 相关项目

- [evidence-verification-mvp](https://github.com/johboby/evidence-verification-mvp) — 核查结论是否有据、口径是否一致
- [a-rsi-deliverables](https://github.com/johboby/a-rsi-deliverables) — 审计式研究交付归档与 AuditStudio MVP
- [compliance-layer-mvp](https://github.com/johboby/compliance-layer-mvp) — 水印、披露、溯源、政策内嵌的合规能力原型

## 联系与交流

- **公众号**：揽月界（企业介绍与产品动态）
- **邮箱**：samhoclub@163.com
- **微信**：cy321one
- **博客**：https://johboby.github.io/lanyuejie-blog/
- **问题反馈**：提交 [Issues](https://github.com/johboby/evidence-guard-mvp/issues)，或通过邮箱/微信联系
