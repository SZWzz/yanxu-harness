# Goal 控制面契约（0.6.0a1 候选）

状态：**开发候选，尚未发布。** 本文冻结 `yanxu_harness.goals` 的公开行为；
实施记录见[实施计划](goals-implementation-plan.zh-CN.md)。

## 1. 所有权与边界

- Goal 控制面拥有：目标文本、状态、控制版本、轮次计数、open run 引用、审计事件与请求幂等记录。
- Run 存储拥有：一次运行的模型调用、工具批次、提交、恢复、取消与 usage。Goal 只引用 `run_id`，
  不复制 Run 的可写状态。
- Task 控制面拥有调度、输入 inbox、claim/fencing 与预算 reservation；Goal 不调度 Task。
- Plan 拥有带审批的 DAG 与步骤验收；Goal 不替代 Plan，也不读写 Plan 内部状态。
- Goal 只在宿主显式调用时推进。**没有后台线程、守护进程或第二个模型循环。**

## 2. 身份与唯一性

- 身份是 `(namespace, session_id, goal_id)`；`goal_id` 匹配 `[a-z0-9][a-z0-9_.-]{0,119}`。
- 每个会话最多一个 **live** 目标：`active` 或 `paused`。`completed`、`blocked`、`cancelled`
  不占用 live 名额，但历史保留。
- 并发创建由存储的唯一约束裁决；只有一个成功，另一个得到 `goal_conflict`。
- 模型工具不能从参数建立 namespace/session/goal 身份；身份只来自 `RunContext`。

## 3. 状态机

| 当前 | 动作 | 目标 | 条件 |
| --- | --- | --- | --- |
| `active` | `pause` | `paused` | 允许在 open round 内；本轮结算后驱动停止。 |
| `paused` | `resume` | `active` | — |
| `active` / `paused` | `edit` | 同状态 | 只改 `objective`；控制版本加一。 |
| `active` / `paused` | `complete` | `completed` | 可带 `summary`；终态不可复活。 |
| `active` | `blocked` | `blocked` | 必须有非空 `blocked_reason`。 |
| `blocked` | `resume` | `active` | 仅 `origin="host"`；不能有其他 live 目标。 |
| `active` / `paused` / `blocked` | `cancel` | `cancelled` | 仅宿主；终态。 |
| `completed` / `cancelled` | 任何 | 拒绝 | `goal_terminal`。 |

`blocked` 表示“同一个目标等外部条件”，可由可信宿主恢复；`cancelled` 表示“这个目标不再要了”，
不可恢复。两者不合并。

## 4. 轮次协议

**一轮 = 一次 `Harness.start`**，使用新的 `run_id`、同一 `namespace/session`、宿主建立的
`Principal` 与共享 `Cancellation`。

1. 驱动读取目标；若已有 open round，先读 run 状态对账。
2. 目标为 `active`、无 open round、`rounds_started < max_rounds` 时，先 `begin_round` 持久化
   “本轮已开始 + open_run_id”，再调用 `launch`。
3. 运行返回后：
   - 终态 → `settle_round` 记录结果并清空 open round；
   - `suspended` → 不结算，round 保持 open，驱动返回 `run_suspended`；
   - `running` → `round_busy`，不新建轮；
   - run 不存在 → `round_unresolved`，不自动重派，宿主显式 `abandon_round` 后才继续。
4. 结算后先看目标状态，再看 `should_continue`，最后看运行状态；目标终止优先于运行失败。

`run_id` 默认是 `f"{goal_id}.r{round:03d}"`；同一轮重试得到同一身份，`Harness.start` 对已有记录
幂等。

## 5. 拒绝码

`GoalRefused.reason_code`：

| 码 | 含义 |
| --- | --- |
| `invalid_goal` | 文本、状态、动作或参数不合法。 |
| `goal_not_found` | 指定目标或会话 live 目标不存在。 |
| `goal_conflict` | 同会话已有 live 目标。 |
| `goal_terminal` | 目标已 `completed` / `cancelled`，或动作不允许。 |
| `version_conflict` | CAS 失败；不覆盖并发事实。 |
| `request_id_conflict` | 同 `request_id` 不同摘要。 |
| `round_open` | 已有未结算轮次。 |
| `round_limit` | 达到 `max_rounds`。 |
| `round_mismatch` | 轮次/run 不匹配，或试图结算非终态运行。 |
| `forbidden_action` | 模型来源执行了仅宿主可用的动作（cancel/extend）。 |
| `model_cannot_resume_blocked` | 模型试图恢复 blocked 目标。 |

## 6. 存储契约

`GoalStore` 的每个写方法是一个事务；读方法不建表、不迁移、不消费请求。

- `create_goal(record, event=…, request=…)`：目标 + 首条事件 + 幂等记录一起提交。
- `replace_goal(expected_version, record, events=…, round=…, request=…)`：CAS 目标行，事件、轮次行、
  幂等记录同事务；`rowcount=0` → `version_conflict`。
- 轮次行：不存在时只允许插入 `started`；已存在时只允许在 `started` 且 `run_id` 相同的情况下更新，
  否则 `round_mismatch`。
- 事件按目标内 `sequence` 递增；每条事件带 `control_version`、principal、origin。
- 同一 `request_id` + 同摘要返回原结果；不同摘要 `request_id_conflict`。
- SQLite 参考实现：`GOAL_STORE_SCHEMA_VERSION = 1`，独立 `goal_meta/goal_records/goal_rounds/
  goal_events/goal_requests`；`read_only=True` 不创建文件/表，未知版本 `VersionRefused`。
- 目标记录 schema 与存储 schema 都独立于 Run/Task/Plan 的版本。

## 7. 工具与策略

| 工具 | 效果 | 参数 | 身份 |
| --- | --- | --- | --- |
| `create_goal` | `WRITE` | `objective`, `max_rounds?` | `RunContext` |
| `get_goal` | `READ` | — | `RunContext` |
| `update_goal` | `WRITE` | `action`, `objective?`, `summary?`, `blocked_reason?`, `expected_version?` | `RunContext` |

- 写工具声明同步 `preview`；调用仍走 `ToolGateway` 的校验、策略、审批、intent/receipt。
- `update_goal` 顺序执行；同批两个更新不并发覆盖。
- 工具拒绝返回 `ToolExecutionResult(FAILED, details={"reason_code": …})`，不以普通异常逃逸
  （未知异常会被网关记为 `UNKNOWN` 并停 run）。
- `GoalControlPolicy(inner, allow_writes=True)` 只放行目标控制工具；其他工具委托 inner；
  `allow_writes=False` 时目标写也委托 inner（可要求审批）。

## 8. 恢复窗口

| 窗口 | 行为 |
| --- | --- |
| `begin_round` 已提交，run 未创建 | 下次驱动 `round_unresolved`；宿主 `abandon_round` 后才继续。 |
| run 已创建，进程退出 | 读 run 状态；`running` → `round_busy`，`suspended` → `run_suspended`。 |
| run 已终态，settle 前退出 | 下次驱动先 `settle_round`，再继续。 |
| 模型在 run 内 complete/block | 先结算轮次，再按目标状态停止。 |
| 两驱动同时开始同一轮 | CAS/唯一约束只放行一个；另一个 `round_busy` 或 `goal_changed`。 |
| 终态目标收到旧 settle | 只更新轮次行/清 open，不复活状态。 |

原则：没有证据就不把“未证明”变成“没发生”。`RunNotFound` 只证明存储里没有这条 run，不证明这一轮
没有花过钱，因此不自动重派。

## 9. 不承诺

- HTTP/SSE/DTO、TUI/Web、产品侧审批与目标面板；
- 常驻自动追目标、自动重试、自动加轮；
- 跨会话/共享目标、子 agent 目标继承；
- 替代 Plan 的审批或 DAG 语义；
- 对真实模型任务质量的认证；示例与测试使用脚本化模型。
