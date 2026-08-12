# Runner 接口合约

Runner 只负责一件事：把已经通过审批门的冻结问题发给 AI 客服，并把系统实际返回原样保存成标准执行结果。Runner 不生成用例、不修改期望答案、不审批、不判分。

## 业务位置

```text
候选用例 -> 人工审核 -> 审批后冻结 -> Runner -> 确定性判分 -> 报告
```

Runner 的上游是 `frozen_projected.csv`，下游是 `run_results.csv`。两者之间不允许插入模型语义判断。

## 输入硬门

每条冻结用例必须满足：

- `case_id` 唯一，且不含 `* ? ~`；
- `Q` 非空；
- `business_approval=APPROVED`；
- `compliance_approval=APPROVED/NOT_REQUIRED`；
- 冻结用例已绑定 `kb_version`。

任一条不满足时，Runner 必须整批拒绝执行，不得“跳过后继续”。

## 标准输出

`run_results.csv` 字段固定为：

```text
run_id,case_id,environment_id,kb_version,returned_text,repeat_index,execution_note,remediation_owner,remediation_status,demo_flag
```

关键语义：

- `run_id`：一次可对账的执行批次；
- `environment_id`：实际接受请求的环境，不是计划环境；
- `kb_version`：系统执行时实际加载的版本，不能盲目复制冻结版本；
- `returned_text`：客服最终返回原文，不得润色、摘要或修正；
- `repeat_index`：同一 `run_id + case_id` 下从 1 开始的重复序号；
- `execution_note`：记录超时、HTTP 状态、追踪 ID 或适配器版本；
- `remediation_owner/remediation_status`：执行时留空，归因后再填。

网络错误、超时或无最终答复时，仍要输出该用例的结果行：`returned_text` 留空，并在 `execution_note` 保存可诊断原因。下游会确定性判为 `EMPTY_OR_ERROR`。

## 会话与重试

- 默认每条用例使用全新会话，避免上一条问题污染下一条；
- 如果测试目标是多轮上下文，必须在用例合约中显式建模，不能暗中复用会话；
- 网络级重试必须有上限，且不得把多次业务回答合并成一条；
- 做一致性测试时，每次重复都输出独立结果行。

## 现有适配器

本地 Mock Runner 用于验证完整工作流和下游合约：

```bash
python3 tools/uat_run.py mock
```

它只读取本地响应映射，不访问外部系统，因此不能代表真实客服质量。

## 实现真实适配器前必须确认

1. UAT 接口 URL 和 HTTP 方法；
2. 鉴权方式，以及密钥应从哪个环境变量读取；
3. 用户问题、会话 ID 和其他必填参数的请求 JSON 示例；
4. 最终客服文本、追踪 ID 和实际知识库版本的返回 JSON 路径；
5. 是同步返回、流式返回，还是需要轮询任务结果；
6. 超时、重试、并发和限流约束；
7. 每条用例是否必须使用新会话。

这些信息不完整时，不应根据猜测实现生产 Runner。
