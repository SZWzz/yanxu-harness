# `0.8.0a1` 详细开发计划：动态协作拓扑、异构 Actor、人工介入与多 Agent 评测

> 状态：**M0–M6 已实施（候选 `0.8.0a1`，2026-12-22；基于 `0.7.0a2` @ `1f1084d`）**。实际验证与边界见 [验证记录](verification.md)。
> 本文遵循与 [Goal 实施计划](goals-implementation-plan.zh-CN.md) 相同的契约纪律，不掺杂任何上层应用业务语义，不把计划项表述为已实现能力。

---

## 0. 结论与前置边界

`0.7.0a1`–`0.7.0a2` 已补齐**消息与视图地基**：因果事件信封 v2（含 `StoredEvent` / `SqlitePersistence` 落盘与旧 5 列只读兼容）、隔舱/黑板/私有便笺/视图投影、`SqliteBlackboardStore.attach(control)` + `put_and_post_peer_message` 单事务原子路径、`assert_no_scope_leak` 防泄露夹具、`GroupRecord` / `ActorSpec` / `WAITING_MESSAGE` / `PAUSED` / 事务级 `PeerMessagingStore`，以及挂起态 claim 释放与跨 `namespace` 防护。

`0.8.0a1` 的目标是把这些原语组织成**可组合、可恢复、可评测的通用多 Agent 运行时层**，新增可选子包 `yanxu_harness.groups`，并做三处最小化现有模块扩展：

1. **`yanxu_harness.groups`（新增子包，组合式仓储）**：4 种纯状态机拓扑（`RoundRobin` / `Router` / `FanoutGather` / `Handoff`）、异构 `ActorProfile`、有界轮次驱动（复用唯一 `LocalWorker` / `DefaultHarness` / `Runner`）、Group 级人工介入（`pause_actor` / `inject_moderator_message` / `rewind_to_turn`）与持久化移交凭证。
2. **`tasks/budgets.py` + `tasks/typed_budget_store.py`**：新增 `BudgetOwnerKind.ACTOR = "actor"`、单 Actor 局部限额与按轮次熔断（Turn Circuit Breaker），仍由根 `TASK_ROOT` 统一划拨防超发。
3. **`tasks/children.py`**：在不破坏 `max_depth=1` 默认兼容的前提下，把多级树治理补全（祖孙权限/预算只收不放、环检测、跨层级联取消、`deadline_at` 单调收紧）。
4. **`yanxu_harness.evals`（新增 `multi_agent.py`）**：离线多 Agent 评测用例与验收器——隔离泄露率（Scope Leak Probe）、Handoff 上下文丢失检测、死锁/乒乓循环检测、基于假 Provider 录制回放的确定性回归。

### 明确非目标（继续拒绝）

- 不内置产品提示词、角色人设、行业工作流、UI/SSE/DTO 或 HTTP 路由。
- 不引入后台常驻线程、隐式调度 loop 或第二套模型/工具执行循环。
- **不向 `SqliteControlStore` 叠加第 5 个 Mixin**——`SqliteGroupStore` 必须通过**组合**（`attach(control_store)` 复用连接/锁与 `_in_transaction`，或独立文件路径供纯状态机/评测使用）实现。
- 不实施写时隔离与 `StagingProposal` / `base_digest` CAS 合并（保留给 **`0.9.0-alpha`**）。
- 不强制改写 `default_harness.py` / `plans/storage.py` 等大文件；仅在需要时抽离最小纯函数接口。

---

## 1. 基线事实核对（`1f1084d`）

| 现有组件 | 当前真实状态 | 对 `0.8.0a1` 的约束 |
| --- | --- | --- |
| `tasks/children.py` `ChildPolicy` | `max_depth: int = 1` 已是整型配置项（L144），判断为 `depth > policy.max_depth`（L462）；`TaskTreeLimits.max_depth` 同理（`tasks/types.py:819`） | 不是“硬编码写死 1”，而是缺**多级委托权限不扩大校验、跨层截止时间收紧、跨层取消传播与环检测** |
| `tasks/budgets.py` `BudgetOwnerKind` | 现有 `TASK_ROOT / PLAN / TASK_GRANT`（L151–156）；`typed_budget_store.py` 仅 L513 显式枚举 `TASK_GRANT`，SQLite `owner_kind` 为 `TEXT` 列 | 新增 `ACTOR = "actor"` 无需破坏旧表结构，只需补齐枚举校验、覆盖计算与 `TYPED_BUDGET` 契约测试 |
| `tasks/inbox.py` `SqliteControlStore` | 已有 3 个 Mixin + `SqlitePersistence`（2,781 行），`WAITING`/`WAITING_MESSAGE`/`PAUSED` 落库已原子释放 `task_claims` | `SqliteGroupStore` 必须采用**组合式 `attach(control)`**（同 `SqliteBlackboardStore.attach`），并在 `post_peer_message` + 拓扑步进时共享单事务 |
| `context/compartments.py` | `CompartmentVisibilityPolicy`、`BlackboardStore`、`PrivateScratchpad`、`ActorViewProjector`（含指令保护）均已就绪 | `groups` 的 Handoff、Fanout 汇总与 Actor 视图直接复用，不复制第二套隔离逻辑 |
| `tests/test_public_api.py` | 当前 `PUBLIC_SURFACE = 247`，门限 `< 280` | `0.8.0a1` 必须严格策展导出（目标新增 ≤ 30 个顶层名），必要时显式说明并调整门限 |
| 已知包间 2-cycles | `context↔storage`、`plans↔tasks`、`runtime↔tasks`、`runtime↔tools` | 新增 `yanxu_harness.groups` 只允许单向依赖 `tasks`、`context`、`events`、`errors`、`versioning`（可选 `runtime.context`），**禁止**产生新双向环 |

---

## 2. 模块布局与组合架构

```text
src/yanxu_harness/groups/
├── __init__.py          # 策展公开导出（控制 ≤ 30 个符号）
├── types.py             # TopologyKind, RoutingDecision, TurnState, HandoffReceipt,
│                        # GroupSnapshot, ActorProfile, ModeratorInstruction, TurnCircuitBreaker
├── topologies.py        # CoordinationTopology Protocol + 4 种纯状态机实现：
│                        # RoundRobinTopology / RouterTopology / FanoutGatherTopology / HandoffTopology
├── ports.py             # GroupStore Protocol + require_group_store()
├── storage.py           # MemoryGroupStore + SqliteGroupStore（支持 standalone 与 .attach(control)）
├── intervention.py      # GroupController: pause_actor / resume_actor /
│                        # inject_moderator_message / rewind_to_turn
└── driver.py            # GroupDriver: 单步推进 + 拓扑状态提交 + 熔断 + 复用 LocalWorker/PeerMailbox
```

**单事务边界（attached 模式）**：

```text
GroupDriver.step(group_id)
  └─ BEGIN IMMEDIATE (shared control._connection)
       ├─ 读取 GroupSnapshot (control_version CAS) + 已消费 PeerMessage / 子任务结果
       ├─ 调用 CoordinationTopology.next_step(...)（纯函数，无 IO、无时钟）
       ├─ 校验 TurnCircuitBreaker + BudgetOwnerKind.ACTOR 限额
       ├─ 写入 group_turns / group_handoffs / group_events（含因果 causation_event_id）
       ├─ 写入 peer_messages + outbox + WAITING_MESSAGE -> QUEUED 唤醒目标 Actor
       └─ 推进 GroupSnapshot.control_version + 1
     COMMIT
```

与 `0.7.0a2` 一致：未 `attach` 的独立 `SqliteGroupStore` 不得伪装与 `SqliteControlStore` 跨库原子提交；跨库联动必须显式拒绝。

---

## 3. 核心契约设计

### 3.1 `CoordinationTopology` 与四种纯状态机（`groups/topologies.py`）

- 全部拓扑为**无 IO、无时钟、无随机性、确定性纯状态机**：
  - `validate_config(actors: Sequence[ActorSpec]) -> None`
  - `initial_state(actors: Sequence[ActorSpec]) -> Mapping[str, Any]`（可 JSON 序列化、带版本）
  - `advance(state, *, actors, outcomes, routing=None) -> TopologyStep`
- 返回值 `TopologyStep`：
  - `status`: `"active" | "waiting_barrier" | "converged" | "halted"`
  - `next_actor_ids: tuple[str, ...]`
  - `barrier_actors: tuple[str, ...]`（`FanoutGather` 专用）
  - `handoff: HandoffDirective | None`（`Handoff` 专用）
  - `next_state: Mapping[str, Any]`
  - `reason: str`
- 四种标准拓扑语义：
  1. **`RoundRobinTopology`**：按注册顺序（或显式 `order: tuple[str, ...]`）推进，支持 `max_rounds` 显式收敛，跳过已 `PAUSED` Actor 并记录原因（全员暂停则 `halted`）。
  2. **`RouterTopology`**：每轮结束消费宿主/主控提供的 `RoutingDecision`（`next_actors` 或 `converge=True` + `reason`）；禁止路由到未注册 Actor 或 `PAUSED`/`CLOSED` 目标；提供 `max_consecutive_same_actor` 防死循环上限。
  3. **`FanoutGatherTopology`**：广播给 `participants` 并进入 `waiting_barrier`；仅当所有未取消参与者都到达本轮回合态/终态后，触发 Barrier 汇总到 `gather_actor_id`，支持多轮循环（每轮带独立 `round_index`，拒绝迟到的上一轮旧结果）。
  4. **`HandoffTopology`**：控制权从 `from_actor_id` 显式移交给 `to_actor_id`，生成带 `handoff_id`、`round_seq`、`context_digest`（可选 `BlackboardEntry` 摘要引用或投影指纹）的持久化 `HandoffReceipt`；移交前校验 `to_actor_id` 已注册且未暂停；默认拒绝连续无进展回弹（ping-pong 上限）。

### 3.2 异构 `ActorProfile` 与权限不扩大（`groups/types.py`）

```python
@dataclass(frozen=True)
class ActorProfile:
    profile_id: str
    provider_route: str = ""          # 宿主解析的模型/Provider 路由描述符（非凭据）
    model: str = ""                   # 逻辑模型标识（非 endpoint/secret）
    allowed_tools: frozenset[str] = frozenset()
    approval_mode: str = "inherit"    # "inherit" | "require_approval" | "read_only"
    verifier_id: str = ""             # 宿主注册的 ResultVerifier 标识
    max_output_tokens_per_turn: int | None = None
    max_requests_per_actor: int | None = None
    max_consecutive_turns: int = 3
    schema_version: int = GROUP_SCHEMA_VERSION
```

关键约束：
- `ActorProfile` 是**配置上限描述符**，永远不得存放 API Key、header 或凭据；构造时校验拒绝凭据形字段。
- **权限只收不放**：实际部署给 Actor 的工具集合 = `宿主部署允许集合 ∩ ActorProfile.allowed_tools`；`approval_mode="require_approval"` 时任何写工具都必须经 `ToolGateway` 挂起审批，绝不可因 Group 级放行而跳过。
- `ActorProfile` 变更产生新的 `profile_digest`；恢复运行或移交时核对摘要防止静默漂移。

### 3.3 `BudgetOwnerKind.ACTOR` 与轮次熔断（`tasks/budgets.py` + `groups/types.py`）

- `BudgetOwnerKind` 新增 `ACTOR = "actor"`，`owner_id` 规范格式为 `f"{group_id}:{actor_id}"`（同一 `namespace` 内唯一）。
- **双层原子覆盖**：任何 Actor 发起的 `TypedBudgetDispatch` 预留必须同时覆盖其根 `TASK_ROOT`（以及所属 `PLAN` 若存在）与自身的 `ACTOR` 账户；**任一账户超限即整体拒绝预留**，杜绝某 Actor 烧光整组预算或绕过根额度。
- **Turn Circuit Breaker（`TurnCircuitBreaker`）**：纯计数状态机，持久化在 `GroupSnapshot` 中，按轮次跟踪：
  - `max_total_turns`（整组硬上限）
  - `max_turns_per_actor`（单 Actor 总轮次上限）
  - `max_consecutive_same_actor`（防话痨/单点死循环）
  - `max_ping_pong_cycles`（`A -> B -> A -> B` 乒乓循环检测）
  - 触发时将 Group 显式置为 `PAUSED`（`stop_code="circuit_breaker:<reason>"`）并写入因果事件，**不伪造成功也不静默继续**。

### 3.4 可配置多级子任务树治理（`tasks/children.py`）

保留默认 `ChildPolicy.max_depth = 1` 向后兼容，同时把 `max_depth >= 2` 的治理语义补全：
1. **委托权限单调递减**：子任务（depth `d`）派发孙任务（depth `d+1`）时，其 `tools` / `profiles` / `budget_units` / `max_depth` 必须是父级 `ChildAuthorization` 的子集，违反即抛 `ChildRefused(SpawnRefusal.NOT_PERMITTED)`。
2. **`deadline_at` 单调收紧**：孙任务 `deadline_at` 不得晚于父任务（`min(requested, parent.deadline_at)`），且仍绑同一 `root_task_id`。
3. **环检测与整树上限**：校验 `parent_task_id` 不得出现在祖先链中，且整树节点数受 `TaskTreeLimits.max_tasks_per_tree` 约束。
4. **跨层级联取消**：父任务取消时沿子关系递归记录取消意图并结算可结算的 `QUEUED`/`WAITING`/`WAITING_MESSAGE`/`PAUSED` 后代，保留已发生的 Gateway 回执与 `unknown` 证据。

### 3.5 Group 级人工介入与回放（`groups/intervention.py`）

1. **`pause_actor(group_id, actor_id, *, reason, actor, idempotency_key)`**：将目标 Actor 对应任务原子推进到 `PAUSED`（复用 `0.7.0a2` 的 claim 释放语义），并记录介入审计事件。
2. **`resume_actor(group_id, actor_id, *, reason, actor, idempotency_key)`**：`PAUSED -> QUEUED`，若整个 Group 处于熔断暂停需显式解除。
3. **`inject_moderator_message(group_id, to_actor_ids, payload, *, visibility, causation_event_id, idempotency_key)`**：复用 `PeerMessagingStore.post_peer_message`（发送方为已注册的受信任主持人/coordinator），单事务写入信箱并唤醒目标；禁止借此注入工具授权或审批通过标志。
4. **`rewind_to_turn(group_id, target_turn_seq, *, reason, actor, idempotency_key)`**：
   - **诚实边界**：回放只重建 **Group 协调视图状态**（`GroupSnapshot`、拓扑指针、熔断计数、黑板视图指针），生成新的 `control_version` 分支并标记被撤销的逻辑轮次（**追加审计事件，不删历史记录**）；
   - **绝不回滚已发生的外部工具副作用或已结算预算**——`rewind` 结果必须显式返回 `external_effects_not_reverted: true` 与该时间点之后已发生的 run/operation 引用列表供宿主核对。

### 3.6 持久化 Schema（`GROUP_STORE_SCHEMA_VERSION = 1`）

独立版本号，未知/未来版本抛出 `VersionRefused`；`read_only=True` 不建库、不迁移、不写入：

- `group_meta(key, value)` — 记录 `group_schema_version = 1`
- `group_profiles(namespace, group_id, profile_id, profile_digest, record_json, schema_version)`
- `group_snapshots(namespace, group_id, control_version, topology_kind, status, turn_seq, stop_code, state_json, breaker_json, updated_at, schema_version)`
- `group_turns(namespace, group_id, turn_seq, round_index, actor_ids_json, topology_status, input_digest, output_digest, causation_event_id, branch_epoch, created_at, schema_version)`
- `group_handoffs(namespace, group_id, handoff_id, turn_seq, from_actor_id, to_actor_id, context_digest, status, created_at, schema_version)`
- `group_interventions(namespace, group_id, intervention_id, idempotency_key, kind, actor, reason, target_json, created_at, schema_version)`（唯一索引 `(namespace, group_id, idempotency_key)`）

### 3.7 多 Agent 离线评测套件（`yanxu_harness.evals.multi_agent`）

复用现有 `evals` 的案例摘要、独立验收器、比较器（`compare.py`）与只读原则：

| 评测指标 / 探针 | 判定方式 |
| --- | --- |
| **Scope Leak Probe（隔离泄露率）** | 注入唯一哨兵到私有便笺、私有黑板、私信与 `coordinator_only` 事件；用 `assert_no_scope_leak` 扫描每个 Actor 的 Provider 请求体、收件箱与公开事件，输出 `leaks / total_probes`（目标 `0`） |
| **Handoff Context Integrity（移交丢上下文检测）** | 校验 `HandoffReceipt.context_digest` 与接收方实际可见的 `ActorViewProjection` / 黑板修订一致，检测必传上下文被错误裁剪或错位 |
| **Deadlock / Ping-Pong Detector（死锁与乒乓检测）** | 识别 `FanoutGather` 永久等待（无进展 barrier）、全员 `PAUSED` 且无外部唤醒源、以及 `A -> B -> A` 循环超过阈值是否按期触发熔断 |
| **Replay Determinism（确定性回放回归）** | 使用 `ScriptedProvider` + 固定时钟录制多 Agent 回合轨迹，重跑对比拓扑步进序列、`PeerMessage.sequence`、`HandoffReceipt` 与 `control_version` 逐字段一致 |

---

## 4. 分阶段实施批次（M0–M6）与退出门禁

| 批次 | 目标 | 关键交付 | 退出门禁（红→绿） |
| --- | --- | --- | --- |
| **M0 契约冻结** | 冻结类型、Schema 与错误码 | `groups/types.py`、`groups/ports.py`、更新 `docs/contract.md` 草案与 API 预算 | 类型校验、版本拒绝（`None/bool/str/future`）、`ActorProfile` 禁凭据单测全绿 |
| **M1 四种拓扑纯状态机** | 无 IO 可穷举测试的拓扑内核 | `groups/topologies.py`（`RoundRobin` / `Router` / `FanoutGather` / `Handoff`）+ `TurnCircuitBreaker` | 轮询顺序、跳过暂停、非法路由拒绝、Barrier 拒迟到旧轮、Handoff 回弹熔断测试全绿 |
| **M2 组合式 Group 存储** | 双后端同契约持久化 | `groups/storage.py`（`MemoryGroupStore` + `SqliteGroupStore` standalone & `.attach(control)`） | 共享契约套件跑通双后端；CAS 冲突、read-only 拒绝、未知版本拒绝、unattached 拒绝跨库原子操作 |
| **M3 异构预算与多级树** | 防超发与安全多级委托 | `BudgetOwnerKind.ACTOR`（`tasks/budgets.py` + `typed_budget_store.py`）+ `tasks/children.py` 多级治理 | Actor + `TASK_ROOT` 双覆盖超发拒绝；`max_depth=3` 委托权限不扩大、deadline 收紧、跨层级联取消、环检测全绿 |
| **M4 `GroupDriver` 与人工介入** | 端到端单事务推进与干预 | `groups/driver.py` + `groups/intervention.py` | 驱动 4 种拓扑通过真实 `LocalWorker` + `DefaultHarness` + `ScriptedProvider`；`pause/resume/inject/rewind`（验证 `external_effects_not_reverted=True`）及进程重启恢复无重复派发 |
| **M5 多 Agent 评测套件** | 可量化回归与泄露基线 | `evals/multi_agent.py` + 4 个冻结离线案例 | 泄露探针故意泄密必红、正常隔舱必绿；Handoff 缺上下文、死锁与乒乓用例命中准确；回放逐字段一致 |
| **M6 公开表面、示例与发布门禁** | 文档、示例与全量验证 | `examples/23_group_topologies.py` + `tests/test_examples_groups.py`、`CHANGELOG.md`、`docs/verification.md`、`SNAPSHOT.json` | `test_public_api`、`test_import_fence`、`test_build_scripts`、跨平台 `harness.yml`（含 Python 3.10–3.12 与全部 loopback 测试）全绿 |

---

## 5. 风险与应对

1. **Mixin 与大文件膨胀**：`SqliteGroupStore` 坚持组合式 `.attach(control)`；`GroupDriver` 不修改 `DefaultHarness` 主循环，仅通过 `LocalWorker` + `PeerMessagingStore` 驱动。
2. **`rewind_to_turn` 误导宿主**：返回值强制携带 `external_effects_not_reverted=True` 与被跳过区间内的已结算/未知 operation 引用，并在文档中明确其只重置协调视图而非世界状态。
3. **跨库分写假原子**：`GroupDriver` 在 `attached` 模式下单事务写入；`standalone` 模式下禁止同时驱动 `SqliteControlStore` 唤醒，强制在构造时拒绝。
4. **公开 API 面积失控**：`groups/__init__.py` 只导出 22–28 个核心符号（内部 helper 保持下划线或留在子模块）；预计 `PUBLIC_SURFACE` 从 `247` 升至 `~275`，若超出 `280` 须在 M0 评审中明确上调上限并说明必要性。
5. **与 `0.9.0-alpha` 边界衔接**：`HandoffReceipt.context_digest` 与 `group_turns.output_digest` 预留为不可变摘要锚点，后续 `0.9.0-alpha` 的 `StagingProposal.base_digest` 可直接引用，无需迁移 `0.8.0a1` 表结构。
