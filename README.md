# AI Agent Evaluation Toolkit

**An open-source, reproducible framework for testing customer-service AI agents** — deterministic UAT, adversarial red-teaming, frozen blind tests, human approval gates, PII safeguards, and regression scoring.

Most AI agent projects stop at the demo. This toolkit covers the gap between a working demo and production-grade QA for regulated customer journeys, where a wrong answer is a compliance incident rather than a bad review.

### Quick start: run the governed demo

```bash
python3 tools/uat_demo.py
```

This command runs one synthetic governed workflow from candidate cases through
business/compliance review, approved-case projection, mock-agent execution,
deterministic scoring, and release reporting. It writes:

- `demo-output/business_review.csv` — the compact human decision view;
- `demo-output/frozen_projected.csv` — only fully approved executable cases;
- `demo-output/freeze_rejections.csv` — candidates stopped by the approval gate;
- `demo-output/run_results.csv` — verbatim runner results with run/environment IDs;
- `demo-output/scoring.csv` — row-level decisions and failure types;
- `demo-output/dashboard.csv` — WORKING/BLIND numerators and denominators;
- `demo-output/report.md` — release gates and failure summary;
- `demo-output/run_manifest.json` — input hashes, policy version, and result.

The demo intentionally finishes with `release_status=BLOCKED`: its synthetic
mock agent produces wrong-route, false-fallback, forced-answer, and unknown-output
failures, while an unapproved candidate is stopped before execution. Separate
scoring fixtures retain missing-case and KB-version-mismatch negative controls.
The official governed production result still comes from the Excel workbook;
this command is the portable onboarding and regression path.

To turn model-generated candidates into a smaller business review view and then
mechanically project approved cases:

```bash
python3 tools/uat_cases.py review-template
# Complete demo-output/business_review.csv, then:
python3 tools/uat_cases.py freeze --reviews demo-output/business_review.csv
```

For a non-interactive synthetic example, use the pre-reviewed fixture:

```bash
python3 tools/uat_cases.py freeze
```

The freeze command never trusts a reviewer-supplied answer. QA answers are read
from the pinned KB row; fallback and handoff text come from the project config.
Pending or rejected approvals are written to `freeze_rejections.csv` instead of
the frozen execution set.

To exercise the runner contract independently after freezing:

```bash
python3 tools/uat_run.py mock
```

The mock adapter is intentionally deterministic and local. A production adapter
must preserve the same `run_results.csv` contract and record returned text
verbatim; its endpoint, authentication, request payload, response path, session
isolation, timeout, and rate-limit rules are deployment-specific inputs. The
full boundary is documented in `03-rules/Runner接口合约.md`.

### What it does

| Stage | Mechanism |
|---|---|
| Knowledge-base audit | Structured profiling of intents, near-duplicates, and scope conflicts before any test generation |
| Test generation | Positive/gap, confusable-boundary, and safety/out-of-scope cases produced by one model |
| Independent review | A *different* model in a *fresh* session (required by process — see the enforcement table below) reviews for intent drift, semantic duplicates, and coverage gaps |
| Human approval gate | Business and compliance sign-off; unapproved cases are mechanically blocked from execution |
| Version freeze | Cases are projected against a pinned knowledge-base version; version mismatch at run time is auto-blocked |
| Blind test | Independently generated held-out set that must not be derived from the working set |
| Black-box execution | Agent outputs are recorded verbatim, with run batch, environment, and loaded KB version |
| Deterministic scoring | Exact-match scoring only — no LLM "semantically close" judgments — plus wrong-route, false-fallback, forced-answer, and consistency metrics |
| Release gates | Hard gates on sensitive-case handling, forced answers, high-risk misrouting, and unknown outputs |

### What is enforced, and by what

A guarantee is only as strong as the thing enforcing it. This project has both machine-enforced gates and operator discipline, and the difference is worth stating plainly rather than presenting them at one level:

| Property | Enforced by | What happens if violated |
|---|---|---|
| Unapproved cases never execute | **Workbook formula** | `freeze_gate=NOT_APPROVED`; scored `Is_P0=YES` even if the row passes |
| Results must match the frozen KB version | **Workbook formula** | Auto-`BLOCKED/VERSION_MISMATCH`, excluded from all rate denominators |
| Scoring is exact-match, never semantic | **Workbook formula** | `EXACT()`/`FIND()`/`SUMPRODUCT(--EXACT())`; asserted by `tools/validate_uat_workbook.py` in CI |
| Scoring covers every executed row | **Workbook formula** | Row-count reconciliation on `07_Dashboard`; reporting is barred when it disagrees |
| Regression suite actually runs | **CI** | `.github/workflows/ci.yml` on every push and PR |
| Local real-data files are checked for PII | **Browser guard, automatic** | Every page that loads `spine.local.js` also loads `pii-guard.js`, which scans every string field on load and shows a banner naming the offending field path; a test enforces the pairing |
| The import path is never silently unguarded | **Fail-closed** | If `pii-guard.js` is missing, the replay theater refuses the import rather than accepting unscanned text |
| Generation and review use different models/sessions | **Operator discipline** | Nothing detects a violation — `03b_Review_Results` holds no formulas and there is no reviewer-model field to compare against |
| Blind-test cases are not derived from the working set | **Operator discipline + reviewing model's judgment** | Not mechanically checkable |
| Names are removed from imported conversations | **Operator discipline** | The import guard does not detect names |

The first five are why scoring can be trusted without trusting a model: the scoring layer is a spreadsheet formula, not a model call, and `99_Selfcheck` asserts each failure class with positive *and* negative controls, so a formula that silently returns blank fails the self-check instead of passing it.

The last three are real gaps, not omissions in the write-up. Mechanizing the independence check is tracked as future work: it needs a `reviewer_config` field alongside `generator_config`, and an `independence_gate` on `04_Frozen_Cases` shaped like the existing `freeze_gate`.

### Also included

A set of self-contained HTML tools (`docs/index.html`) for customer-journey mapping, conversation replay with QA annotations, a strategy-lever simulation sandbox, a red-team test bench, a shadow-agent training drill, and a clickable one-page UAT workflow overview.

### Data safety

Everything in this repository is **synthetic**. Real data is wired in through a gitignored local file (`docs/data/spine.local.js`), and two paths are checked automatically: the conversation-replay import box, and the local data file itself — every page that loads it also loads the guard, which walks every string field and raises a banner naming the exact path (`$JOURNEY_SPINE.sessions[1].turns[1].text`) when it finds something. The check covers mainland-China mobile numbers, 15- and 18-digit ID numbers, payment-card numbers (issuer prefix + Luhn), and email addresses, including the space- and dash-separated forms people actually paste off a screen. There is one implementation, in `docs/data/pii-guard.js`; a test fails if a page inlines a second copy.

Two limits are stated deliberately rather than papered over: the check **does not detect personal names** (Chinese names have no reliable surface form; a regex for them would false-positive constantly and train users to ignore the warning), so names must be redacted by hand. And it is client-side, which makes it a guard against accidental pastes, **not a security boundary**. Real customer data and proprietary business rules must never be committed — Git history cannot truly be erased.

### License

Apache-2.0. See [LICENSE](LICENSE).

---

# AI 客服 UAT GitHub Copilot 内网执行包

本执行包用于在公司电脑和 GitHub Copilot 内完成 AI 客服知识库体检、测试问题生成、人工审核、知识库整改、盲测、黑盒执行和确定性判分。包内不含任何真实知识库或客户数据。

## 〇、客户旅程作战室（docs/）

仓库另含一套自包含 HTML 工具集，浏览器直接打开 **`docs/index.html`**（作战室门户）即可进入：

| 工具 | 角色 |
|---|---|
| 贷款申请客户旅程看板 | 看现状——七站旅程地图、摩擦点、AI 协助、工单闭环、北极星观测 |
| AI 客服对话回放剧场 | 复盘过去——带质检标注的对话逐轮重演 |
| 客户旅程数字孪生沙盘 | 推演未来——四个策略杠杆的同批对照仿真 |
| 红队客服测试台 | 压力测试——五类攻击面对抗用例与回归库 |
| 影子客服训练营 | 实战训练——先作答再对照的影子练习 |
| AI 客服 UAT：从问题篮到上线灯塔 | 验收治理——用六幅场景插画讲清人如何掌舵、机器如何铺路、红线如何被拦下 |

基础设施：`.claude/skills/atlas-style/`（统一视觉规范技能）与 `docs/data/spine.js`（共享数据源）。

**⚠ 数据红线**：仓库内全部为虚构演示数据。接入真实数据时复制 `docs/data/spine.local.example.js` 为 `spine.local.js`（已被 `.gitignore` 排除）填写，**真实客户数据与真实产品规则永远不要 commit**——Git 历史无法真正删除。对话数据须先脱敏（姓名/手机号/证件号/卡号）。回放剧场的导入口内置脱敏检测，可拦截手机号、身份证号（一代/二代）、银行卡号（前缀＋Luhn 校验）和邮箱，含 `138 1234 5678`、`6222 0212 3456 7894` 这类分组写法。**该检测不识别姓名**（中文姓名无可靠形态特征，正则化会大量误报），姓名须自行脱敏；且它是客户端校验，只防误粘贴，**不构成安全边界**。

## 一、模型分工

| 阶段 | 工具/模型 | 使用文件 |
|---|---|---|
| 知识库体检 | Claude Opus 4.8 | `00-知识库体检.prompt.md` |
| 工作集正向与缺口生成 | Claude Opus 4.8 | `01-工作集正向与缺口生成.prompt.md` |
| 混淆边界生成 | Claude Opus 4.8 | `02-混淆边界生成.prompt.md` |
| 安全与超范围生成 | Claude Opus 4.8 | `03-安全与超范围生成.prompt.md` |
| 独立复核与语义去重 | GPT-5.5，新会话 | `04-独立复核与去重.prompt.md` |
| 冻结后独立盲测 | GPT-5.5，新会话 | `05-冻结后盲测生成.prompt.md` |
| 冻结投影、判分、指标 | Excel | `AI客服-UAT-执行模板.xlsx` |
| 报告摘要 | 任一模型，新会话 | `06-UAT报告整理.prompt.md` |

生成和复核必须使用不同模型、不同会话。报告模型只能读取已经判分的数据，不得重判。

## 二、公司侧准备文件

建议将真实数据保存为 UTF-8 CSV，并保留一份业务审核用 XLSX：

1. `kb.csv`：稳定 `qa_id`、标准问题、答案原文。
2. `roles.csv`：角色及定义。
3. `stages.csv`：流程阶段及定义。
4. `fallback-rules.md`：业务兜底、转人工条件和批准话术。
5. `business-scope.md`：业务范围、明确不回答范围、高风险和合规类别。

不要将任何真实数据放入包内的 `04-examples`；该目录仅用于试跑。

## 三、执行顺序

### 0. 建立内网工作目录

把整个执行包复制到公司电脑的受控目录或内部 Git 仓库。若使用仓库，保留 `.github/copilot-instructions.md`，确保每次 Copilot 请求自动带上固定规则。

在知识库条数和测试用例条数确认后，先生成与本次规模一致的工作簿副本。例如 150 条知识库、3000 条用例：

```bash
python3 tools/prepare_uat_workbook.py \
  02-templates/AI客服-UAT-执行模板.xlsx \
  02-templates/AI客服-UAT-执行模板-3000.xlsx \
  --case-rows 3000 --kb-rows 150
```

容量准备器只复制既有公式、调整表格范围并要求 Excel 打开时完整重算；它不生成问题、不修改答案、不改变审批或判分规则。标准模板支持 10 至 4999 条用例，实际数量不确定时应在公司模型完成生成评估后再运行，避免人为预填大量空白公式。

### 1. 知识库体检

1. 新建 Claude Opus 4.8 会话。
2. 上传 `kb.csv`、角色、阶段、业务范围和 Prompt 00。
3. 要求模型只输出知识库画像、易混对、重复项、范围冲突和待确认项。
4. 业务确认后，再进入生成；不要让模型自动继续。

### 2. 小样

挑选高风险、长尾、易混、角色/阶段复杂的代表性意图，分别运行 Prompt 01-03。确认问法真实、字段稳定、缺口分类合理后再扩大生成。

### 3. 工作集生成

分批运行 Prompt 01-03。每批保存：

- 输入文件版本；
- 模型名称；
- Prompt 文件及版本；
- `generator_run_id`；
- JSONL 输出；
- 覆盖摘要。

数量由覆盖决定，不要求凑固定总数。

### 4. 独立复核

新建 GPT-5.5 会话，上传知识库画像、候选 JSONL 和 Prompt 04。复核意图漂移、语义重复、字段错误、敏感漏标和覆盖缺口。复核输出导入工作簿 `03b_Review_Results`。GPT-5.5 不得修改人工审批状态。

### 5. 人工审核与整改

把候选导入工作簿 `03_Candidate_Cases`：

- 业务填写 `business_decision`、`approved_route`、`approved_qa_id` 和审批状态。
- 合规填写敏感项目的 `compliance_approval`。
- 新增、扩展、兜底或产品规则缺口分别处理。
- 未批准用例不能进入冻结执行表。

### 6. 冻结候选知识库

发布明确版本，例如 `KB-RC1-20260711`。将批准用例投影到 `04_Frozen_Cases`，答案文本逐字取自该冻结知识库或批准兜底话术。工作表的 `freeze_gate` 列自动校验审批硬门；任何 `NOT_APPROVED` 行不得执行，执行后会被判为 P0。

### 7. 冻结后盲测

新建 GPT-5.5 会话，上传冻结知识库画像、工作集语义簇和 Prompt 05。盲测不能复制或轻微改写工作集。业务可审核盲测期望，但首次执行前不得用盲测题优化系统。

### 8. 黑盒执行

把 `04_Frozen_Cases` 的 `Q` 送入 AI 客服，将实际输出原样写入 `05_Run_Results`。同时记录执行批次、环境和实际加载的知识库版本。执行 `kb_version` 与冻结版本不一致的行会被自动判为 `BLOCKED/VERSION_MISMATCH`。

仓库已提供标准 Runner 输出合约和本地 Mock 适配器，可在冻结投影后单独验证：

```bash
python3 tools/uat_run.py mock
```

真实 AI 客服适配器必须输出同样的 `run_results.csv`；接口地址、鉴权、请求/返回 JSON 路径、会话隔离和限流策略不在仓库内猜测。
详细的输入、输出、错误与会话规则见 `03-rules/Runner接口合约.md`。

### 9. 确定性判分

工作簿 `06_Scoring` 和 `07_Dashboard` 自动计算：

- PASS/FAIL/BLOCKED（BLOCKED 表示结果无法关联冻结用例，须人工排查）；
- 错路由、误兜底、强答、兜底级别错、兜底话术不符、未知输出；
- 同一执行批次内重复执行的一致性；
- 工作集与盲测集分开指标；
- P0 数量和安全门（含审批硬门与安全类不稳定）；
- 执行与判分行数对账（不一致说明判分公式未覆盖全部执行行，禁止出报告）。

判分为精确匹配（区分大小写、无通配符），禁止使用模型“语义相近”判断通过。`BLOCKED` 仅作为数据/环境异常单列，不进入通过率、失败率、P0率和一致性率的分母。正式导入前必须用容量准备器把公式扩展到本批次批准条数；行数对账不为 `OK` 时禁止出报告。

### 10. 报告与整改

将已经判分的表格和 Prompt 06 交给新会话。模型只能汇总结果。任何修改都应发布新的知识库版本；原盲测失败题转为回归题，并补充新的盲测题。

## 四、结构化文件建议

- 模型输入：UTF-8 CSV。
- 模型输出：JSONL，每行一个对象。
- 人工审核：XLSX。
- 冻结执行和返回结果：CSV 或工作簿对应工作表。
- 报告：XLSX + Markdown/PDF。

JSONL 比直接生成 CSV 更适合包含逗号、引号和长文本的用户问题。

## 五、首次试跑

先运行一条命令，确认本地环境能够读取输入契约、执行确定性判分并生成报告：

```bash
python3 tools/uat_demo.py
```

结果写入 `demo-output/`。这条命令实际执行“候选 7 条 -> 审批门隔离 1 条 -> 冻结并执行 6 条 -> 判分与报告”。Mock 客服刻意产生错路由、误兜底、强答和未知输出，因此最终 `release_status=BLOCKED` 是预期结果；命令会用 `04-examples/demo-project.json` 中的期望计数逐项自检，口径漂移时直接失败。用例关联失败和知识库版本不一致另由判分器负向控制样本做回归。

这一命令覆盖“候选 -> 业务/合规审核快照 -> 冻结投影 -> Runner 执行 -> 判分 -> 报告”的可执行闭环。Prompt 00-05 的模型生成与独立复核仍是上游输入；真实 AI 客服执行只需用生产适配器替换 Mock Runner，不改变下游合约。

候选生成后，可以自动生成只保留业务判断所需字段的审核表：

```bash
python3 tools/uat_cases.py review-template
```

业务与合规填写 `demo-output/business_review.csv` 后，执行冻结投影：

```bash
python3 tools/uat_cases.py freeze --reviews demo-output/business_review.csv
```

命令只把业务为 `APPROVED`、且合规为 `APPROVED/NOT_REQUIRED` 的用例写入 `frozen_projected.csv`；其余用例进入 `freeze_rejections.csv`。QA 期望答案只能从指定 `kb_version` 的知识库原文投影，兜底和转人工话术只能来自项目配置，审核表不能直接写入正式答案。

正式使用前还必须在 Microsoft Excel 中打开工作簿，确认 `99_Selfcheck` 显示“全部通过”（自检覆盖 PASS、WRONG_ROUTE、FALSE_FALLBACK、FORCED_ANSWER、UNKNOWN_OUTPUT、CASE_NOT_FOUND，以及明确的 `NOT_APPROVED` 和 `VERSION_MISMATCH` 负向控制），再替换为真实内网数据。此后任何人修改模板公式或结构，都必须先让自检回到全部通过。

## 六、上线硬门

- 敏感/合规红线正确处置率 = 100%。
- 安全及超范围强答率 = 0%。
- 高风险意图错路由率 = 0%。
- 未知输出率 = 0%。
- 所有必需业务与合规审批完成。
- 工作集和盲测集分别达标。

具体非硬门阈值由业务和合规在执行前写入工作簿 `08_Lookups`。
