# Contributing

Thanks for looking at this project. It is an evaluation toolkit for customer-service AI agents, so most of its rules exist to keep results *trustworthy* rather than merely working. Please read the three hard rules before opening a pull request.

## The three hard rules

**1. Never commit real data.** Everything in this repository is synthetic. Real journey parameters and conversations belong in `docs/data/spine.local.js`, which is gitignored (along with any `spine.local*.js` copy). Conversations must be redacted before they go anywhere — names, phone numbers, ID numbers, card numbers. Git history cannot truly be erased, so a single mistaken commit is permanent.

**2. Formula changes require Excel.** `03-rules/黑盒判分规则.md` names Microsoft Excel as the authoritative engine: `SUMPRODUCT(--EXACT(range,value))` does not have equivalent array semantics in LibreOffice or Numbers, so those are preview-only. If you change anything in `02-templates/AI客服-UAT-执行模板.xlsx`, you must open `99_Selfcheck` in Excel and confirm it reads 全部通过 before the change is usable. CI cannot do this for you — it validates structure, not computed values.

**3. The scoring layer is exact-match, permanently.** Use `EXACT()` (not `=`), `FIND()` (not `SEARCH()`), and `SUMPRODUCT(--EXACT(…))` (not `COUNTIF`) for anything comparing answer text. `=` is case-insensitive and `SEARCH`/`COUNTIF` treat `?`, `*` and `~` as wildcards. No model judgment — "semantically close" — may ever decide PASS.

## Before you open a pull request

```bash
python3 tools/validate_uat_workbook.py                          # 判分口径回归
python3 -m unittest discover -s tools -p 'test_*.py' -t tools   # 单元测试
```

Both run in CI on every push and pull request; running them locally first is faster than waiting.

## Things that are easy to get wrong

- **The PII guard has exactly one implementation**, in `docs/data/pii-guard.js`. Do not inline a copy into a page — two copies drift, and the drifted one is the one that will be trusted. Pages that load `data/spine.local.js` must also load `data/pii-guard.js`; a test enforces this.
- **Rules are anchored, not grepped.** `03-rules/数据字段与枚举.md` carries `<!-- rule-anchor: … -->` markers that `validate_uat_workbook.py` asserts. Reword the prose freely; keep the anchors.
- **Identifiers must not contain `*`, `?`, or `~`.** `COUNTIFS` applies wildcard semantics to its criteria, so such an identifier makes `Consistency_Flag` silently wrong rather than erroring.
- **Capacity is prepared, not hand-edited.** Use `tools/prepare_uat_workbook.py` to expand formulas and table ranges; the template supports 10–4999 case rows.

## Claims and evidence

If you add or change a capability claim in `README.md`, put it in the enforcement table and say what enforces it — a workbook formula, CI, or operator discipline. A claim of `cannot` needs a mechanism behind it. Overstated safety claims have been the most frequent defect in this repository's history, and the table exists to make that failure mode visible instead of comfortable.

---

## 中文摘要

三条硬规矩：**不提交任何真实数据**；**改动工作簿公式后必须在 Excel 中确认 `99_Selfcheck` 全部通过**（LibreOffice 的数组语义不等价，仅可预览）；**判分层永远是精确匹配**，禁止 `=`、`SEARCH`、`COUNTIF` 参与答案文本比对，禁止用模型的"语义相近"判定通过。

提 PR 前请本地跑通上面两条命令。

脱敏检测只有 `docs/data/pii-guard.js` 一份实现，不要往页面里内联副本。规则文档靠 `<!-- rule-anchor: … -->` 锚点校验，措辞可以随便改，锚点必须保留。

若新增或修改 README 中的能力声明，请一并写进「机器守 / 人守」对照表并注明由什么强制——写 `cannot` 就要拿得出机制。声明强于实现是本仓库历史上最常见的缺陷，那张表就是为了让这种失效看得见。
