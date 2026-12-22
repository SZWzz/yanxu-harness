# 通用多 Agent 运行时演进路线图（`0.7.0a1` – `0.9.0-alpha`）

> 状态：2026-12-22 编制。本文定义 `yanxu_harness` 自身作为嵌入式通用 Python Agent 内核的多 Agent 演进计划，不包含任何上层应用业务语义。
> 当前实现阶段：**`0.7.0a1`（消息与视图地基）**。`0.8.0-alpha` 与 `0.9.0-alpha` 为后续规划，不宣称已实现。

## 设计纪律（全阶段共同约束）

1. **单执行路径与单事务持久化**：继续复用唯一 Core `Runner`、`DefaultHarness`、`ToolGateway` 与 `CoordinationStore` / `SqliteControlStore`，不新增第二套模型/工具循环或后台隐式线程。
2. **显式状态机与可唤醒语义**：一次性任务终态（`completed / failed / cancelled / usage_limited`）保持不可复活；新增等待/暂停态（`waiting_message / paused`）通过明确原因码流转。
3. **版本化 Schema 与拒绝降级猜读**：所有持久化格式携带独立 `schema_version`，未知/未来版本直接抛出 `VersionRefused`；只读路径不建库、不迁移、不写入。
4. **防泄露与公开边界**：所有事件载荷与共享公开消息/黑板条目继续强制经过 `assert_public_payload`；视图投影按 `actor_id` 与可见性规则在请求发往 Provider 前裁剪，不篡改原始 archive。
5. **标准库零强制依赖与向后兼容**：基础安装保持 pure stdlib；新能力通过显式可选端口/参数启用（`enable_peer_messaging=True` 等），不破坏既有非多 Agent 的单任务与 Plan 行为。

## 六块通用多 Agent 原语与分阶段排期

### `0.7.0a1` — 消息与视图地基（本轮实施）

对应原语 #1（常驻 Actor 生命周期与 Peer Mailbox）、#3（隔舱 / 黑板 + 视图投影）与 #6 的事件信封基础：

| 模块 | 交付范围 | 关键契约 |
| --- | --- | --- |
| `events.py` / `versioning.py` / `runtime/envelope.py` | 因果事件信封升级 `EVENT_SCHEMA_VERSION = 2`，`SUPPORTED_EVENT_VERSIONS = (1, 2)` 兼容读取 `v1` | 新增 `EventVisibility`（`public / private / host_only`）与可选 `group_id`、`actor_id`、`causation_event_id`；`Event.to_record()` / `from_record()`；`assert_public_event()` 阻断非公开事件进入公开扇出 |
| `context/compartments.py` | 隔舱作用域、共享黑板、私有便笺与强制视图投影 | `CompartmentScope`、`VisibilityScope`、`VisibilityPolicy`、`BlackboardEntry`、`BlackboardStore`（`InMemoryBlackboardStore` + `SqliteBlackboardStore`，带 revision CAS 乐观锁与独立 `BLACKBOARD_SCHEMA_VERSION = 1`）、`PrivateScratchpad`（基于 `NoteLedger` 命名空间隔离）、`ActorViewProjector`（不破坏工具调用 fragment 完整性） |
| `testing/isolation.py` | 跨隔舱防泄露断言与黑板共享契约夹具 | `assert_no_scope_leak()`、`LeakFinding`、`ScopeLeakReport`、`check_blackboard_contract()` |
| `tasks/types.py` / `tasks/ports.py` / `tasks/peer_store.py` / `tasks/inbox.py` / `tasks/scheduler.py` | Group / Actor 记录、`WAITING_MESSAGE` / `PAUSED` 状态与事务级 Peer Mailbox | `GroupRecord`、`ActorSpec`、`PeerMessage`、`PeerMessagingStore`（独立 `PEER_SCHEMA_VERSION = 1`）、`SqlitePeerMessagingMixin` / `MemoryPeerMessagingMixin`；`post_peer_message` 单事务完成幂等去重、单调 sequence、投递记录、`ControlOutboxEntry(kind="peer_message")` 与目标 `WAITING_MESSAGE -> QUEUED` 唤醒；`consume_peer_messages` 按收件人独立确认消费 |

### `0.8.0-alpha` — 动态协作拓扑、异构配置与防泄露评测（后续迭代）

完整设计、契约、持久化 Schema、M0–M6 批次与验收门禁见 [0.8.0a1 详细开发计划](groups-0.8-implementation-plan.zh-CN.md)。

对应原语 #2（动态协作拓扑引擎）、#5（异构 `AgentSpec` 与按 Actor 细粒度预算）与 #6 的 Group 级介入和评测套件：

1. **动态协作拓扑引擎（计划新增 `yanxu_harness.groups`）**
   - 纯状态机 `CoordinationTopology` 协议（不内置业务提示词），提供 4 种标准可测拓扑：
     - `RoundRobinTopology`：按注册顺序或显式轮次推进；
     - `RouterTopology`：每轮结束调用宿主/主控返回的 `RoutingDecision`（`next_actors` 或 `converge`）；
     - `FanoutGatherTopology`：并行广播多 Actor，全部到达回合态/终态后统一 Barrier 汇总，支持多轮循环；
     - `HandoffTopology`：运行时控制权移交，带持久化移交凭证。
   - 放开 `tasks/children.py` 的 `ChildPolicy.max_depth` 为策略配置项，保留 `root_task_id` 绑定、`deadline_at` 绝对期限与 `CancellationToken` 跨层级联取消。
2. **异构 `ActorProfile` / `AgentSpec` 与 Actor 级预算**
   - 支持同 Group 内为每个 Actor 绑定独立的 `provider/model` 路由描述符、工具白名单、授权模式与独立 `ResultVerifier`。
   - 扩展 `tasks/budgets.py` 增加 `BudgetOwnerKind.ACTOR`：保持从根 `BudgetLedger` 统一划拨防止超发，增加单 Actor 局部限额与按轮次熔断（Turn Circuit Breaker）。
3. **Group 级人工介入原语**
   - `pause_actor`（复用 `0.7.0a1` 已落地 `TaskStatus.PAUSED`）、`inject_moderator_message`（复用 `PeerMessage` 投递）、`rewind_to_turn(turn_seq)`（基于确定性事件流与 checkpoint 重建状态）。
4. **多 Agent 专用评测套件（扩展 `yanxu_harness.evals`）**
   - 隔离泄露率（Scope Leak Probe，复用 `0.7.0a1` 的 `assert_no_scope_leak`）；
   - Handoff 上下文丢失检测；
   - 死锁 / 乒乓循环检测；
   - 基于假 Provider 录制回放的多 Agent 确定性回归工具。

### `0.9.0-alpha` — 协同写入、写时隔离与 CAS 合并（后续迭代）

对应原语 #4（写时隔离与变更集提议协议）：

1. **`StagingProposal` / `PatchEnvelope` 契约**
   - 允许 Actor 携带受限“提案型写能力”：运行结束不直接落盘宿主真状态，而是产出带 `base_digest`（乐观锁基线哈希）的标准化 `ArtifactRef` / 变更集。
2. **扩展 `plans/acceptance.py` 的 `AcceptanceCoordinator`**
   - 增加基于 `base_digest` 的 CAS 冲突检测与多分支合并钩子 `MergePolicy`（无冲突自动合并 / 交给 Coordinator 裁决 / 挂起等待人工审批）。
   - 与现有 `ToolGateway` 审批与回执账本保持单一权威边界：提案合并永远不绕过宿主授权。
