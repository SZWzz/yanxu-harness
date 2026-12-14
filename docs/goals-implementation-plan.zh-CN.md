# Goal 轮次原语实施计划（方案 B，`0.6.0a1` 候选）

状态：**已实施（`0.6.0a1` 候选，待发布）。** 行为契约见[Goal 控制面契约](goals-contract.zh-CN.md)。
基线：`yanxu-harness` `0.5.0a1`（已发布源码 `c6f8dca`）。目标候选：`0.6.0a1`。
消费方：砚叙宿主（本机活动树 `/Volumes/etx/coding/yanxu-story`，当前 pin `0.5.0a1`；
`yanxu-h50-frontend` 是旧分支副本，实施前先确认唯一活动树）。

## 0. 结论

方案 B 把“每会话一个目标、目标轮次驱动、目标工具”做成 `yanxu-harness` 的可选原语，
而不是只在砚叙宿主里再写一套。新增一个独立的 `yanxu_harness.goals` 模块：

| 组成 | 作用 |
| --- | --- |
| `GoalService` | 目标创建、读取、编辑、完成/阻塞/取消、轮次记账的公共入口。 |
| `GoalStore` + `MemoryGoalStore` / `SqliteGoalStore` | 目标记录、轮次、审计事件、请求去重的持久化端口与参考实现。 |
| `GoalDriver` | 有界轮次循环：逐轮调用现有 `Harness.start`，按目标状态与运行结果决定继续或停止。 |
| `HarnessRoundLauncher` | 把一轮翻译成 `RunRequest` + `RunContext`，只走现有 `DefaultHarness`。 |
| `create_goal` / `get_goal` / `update_goal` | 参考工具定义；写效果走现有 `ToolGateway`，身份来自 `RunContext`。 |
| `GoalControlPolicy` | 只放行目标控制工具、其余委托宿主策略的包装策略，避免“控制面写”被误当成业务写。 |

关键约束（与 `RTK.md` 一致）：

- **不新增第二个模型循环、第二个副作用账本、后台线程或守护进程。** 驱动只在宿主显式调用时运行，
  每一轮都进入现有 `DefaultHarness.start` → 唯一 `Runner`。
- **不改 `Run` / `Task` / `Plan` 的持久格式。** Goal 是独立控制面，带自己的 schema 版本。
- **模型输出不建立权威。** 工具不能通过参数指定 namespace/session/goal 身份；不能把 `blocked`
  目标自行恢复为 `active`；`unknown` 不会被写成成功。
- **有界。** 轮数、目标文本、事件与结果都有上限；默认不自动追目标，自动续轮必须由宿主显式启用。

默认决策（可在实施前改，改一项只影响一个小节）：

| 编号 | 默认 | 理由 |
| --- | --- | --- |
| D1 | 版本 `0.6.0a1` | 新增公开可选模块，按 minor alpha 升版。 |
| D2 | 每会话一个 **live** goal（`active` / `paused`） | 与 DSH 的“每会话一个 goal”一致，避免同一会话两个驱动竞争。 |
| D3 | 默认 `max_rounds = 20`，硬上限 `1000` | 自动续轮有真实模型成本；20 轮足够覆盖大多数单目标任务，超出由宿主显式加轮。 |
| D4 | 一轮 = 一次 `Harness.start`（不是一次模型 turn） | 复用现有生命周期、恢复、预算和取消，不另造“半轮”状态。 |
| D5 | 工具名 `create_goal` / `get_goal` / `update_goal` | 与 DSH 的模型侧习惯一致；砚叙现有工具也是 snake_case。 |
| D6 | 目标工具默认声明 `WRITE`，参考策略 `GoalControlPolicy` 自动放行 | 定义层如实声明是控制面写；是否要人工审批由宿主策略决定。 |
| D7 | 跨轮对话由宿主提供 | 会话 transcript 属于宿主；harness 不复制一份“目标对话”。 |
| D8 | `blocked → active` 只能由宿主调用恢复 | 模型可以报告阻塞，但不能自行撤销一个人工阻塞。 |
| D9 | 参考持久化是独立 SQLite 文件，也允许宿主实现 `GoalStore` 端口 | 目标不必依赖持久任务控制存储；砚叙可在自己的 DB 上实现端口。 |

## 1. 边界与非目标

**做：**

- 单会话、单目标的持久状态机与轮次记账；
- 一个可注入的轮次驱动器，调用现有 Harness；
- 三个参考工具定义与一个参考策略包装；
- Memory 与 SQLite 两个参考存储，带只读模式、未知版本拒绝、请求幂等与 CAS；
- 崩溃窗口的可证伪处理（不猜测、不静默重派）；
- 离线示例、公开契约、验收矩阵与宿主接入清单。

**不做：**

- 不做常驻后台的“自动追目标”服务；`drive()` 是宿主调用的一次有界工作。
- 不做跨会话、跨用户共享目标；不做子 agent 继承或分叉目标。
- 不做目标候选生成、自动重试、自动加轮、自动关闭。
- 不做 HTTP/SSE/DTO、TUI/Web、产品侧审批 UI；这些仍在宿主。
- 不做 Plan 的替代品。Plan 是带审批的 DAG；Goal 是单目标的多轮推进。二者可组合，但不互相读写内部状态。
- 不修改 `DefaultHarness` 的构造参数或 Run 记录 schema；不改 `ToolGateway` 的授权语义。
- 不承诺与 DSH 行为逐字一致；只对齐“每会话一个目标、轮次有界、工具可读写目标状态”这一层。

## 2. 语义

### 2.1 身份与唯一性

- 目标身份是 `(namespace, session_id, goal_id)`。`goal_id` 是稳定的 `[a-z0-9][a-z0-9_.-]{0,119}`；
  宿主可提供，缺省由服务生成 UUID4 hex。
- `(namespace, session_id)` 上最多一个 **live** 目标（`active` 或 `paused`）。`completed`、`blocked`、
  `cancelled` 不占用 live 名额，但历史保留。
- live 目标存在时再 `create_goal` 返回 `goal_conflict`；不会覆盖或合并。
- `blocked` 目标可由宿主 `resume`，但若同会话已有另一个 live 目标则返回 `goal_conflict`。

### 2.2 状态机

```mermaid
stateDiagram-v2
    [*] --> active
    active --> paused: pause
    paused --> active: resume
    active --> completed: complete
    active --> blocked: blocked
    active --> cancelled: host cancel
    paused --> completed: complete
    paused --> cancelled: host cancel
    blocked --> active: host resume
    blocked --> cancelled: host cancel
    completed --> [*]
    cancelled --> [*]
```

| 当前 | 动作 | 目标 | 条件 |
| --- | --- | --- | --- |
| `active` | `pause` | `paused` | 允许在 open round 内；本轮结算后驱动停止，不再开新轮。 |
| `paused` | `resume` | `active` | — |
| `active` / `paused` | `edit` | 同状态 | 只改 `objective`；`control_version` 增一。 |
| `active` / `paused` | `complete` | `completed` | 可带 `summary`；终态不可复活。 |
| `active` | `blocked` | `blocked` | 必须带非空 `blocked_reason`；模型可报告。 |
| `blocked` | `resume` | `active` | **仅 `origin="host"`**；无其他 live 目标。 |
| `active` / `paused` / `blocked` | `cancel` | `cancelled` | **仅宿主**；用于用户放弃，不与 `blocked` 混用。 |
| `completed` / `cancelled` | 任何 | 拒绝 | `goal_terminal`。 |

`blocked` 与 `cancelled` 分开：前者是“同一个目标等外部条件”，后者是“这个目标不再要了”。
把两者合并会让“恢复”语义变得不可判定。

模型在 run 内调用 `pause` / `blocked` 时，目标先变成新状态，但当前这一轮仍会跑完并结算；
驱动在结算后才停止。要立即停，宿主应取消正在执行的 Run，而不是让工具去“抢占”运行。

### 2.3 一轮是什么

**一轮 = 一次 `Harness.start` 调用**，携带新的 `run_id`、同一 `namespace/session`、宿主建立的
`Principal` 和共享的 `Cancellation`。一次 run 内部可以有很多模型 turn；轮次不切开 run。

驱动一轮的顺序是刻意分开的：

```mermaid
sequenceDiagram
    participant H as Host
    participant D as GoalDriver
    participant S as GoalService
    participant L as HarnessRoundLauncher
    participant R as DefaultHarness
    H->>D: drive(namespace, session, principal)
    D->>S: 读目标 / 对账 open round
    loop 每个可运行轮次
        D->>S: begin_round(run_id)
        Note over S: 先持久化“这一轮已开始”，再派发
        D->>L: launch(goal, round, run_id)
        L->>R: start(RunRequest, RunContext)
        R-->>L: RunOutcome
        L-->>D: GoalRoundOutcome
        D->>S: settle_round(outcome)
    end
    D-->>H: GoalDriveReport
```

顺序的理由：如果先派发再记账，进程在两者之间崩溃就不知道“这一轮是否花过钱、是否可能改过外部状态”；
先记账再派发，最坏情况是一个从未创建 Run 的 open round，宿主可以用显式 `abandon_round` 收敛。

### 2.4 与 Run / Task / Plan 的关系

| 对象 | 拥有什么 | Goal 如何使用 |
| --- | --- | --- |
| `Run` | 一次模型调用、轮次内工具批次、提交、恢复、取消、usage | 每轮创建一个新 Run；不复制 Run 状态。 |
| `Task` | 调度准入、输入 inbox、claim/fencing、预算 reservation | Goal 不调度 Task；宿主可在轮次内继续用 Task。 |
| `Plan` | 带审批的 DAG、步骤验收 | Goal 不替代 Plan；目标可作为 Plan 的输入，但本文不做自动绑定。 |
| `Goal` | 目标文本、状态、轮次计数、open run、审计事件 | 只引用 run id，不复制 Run 的可写状态。 |

### 2.5 完成与阻塞的权威

- 完成的唯一来源是目标状态变成 `completed`：模型调用 `update_goal(action="complete")`，或宿主服务调用。
- **不从文本推断完成。** 模型说“做完了”但没有调用工具，驱动会继续下一轮，直到目标完成或轮数上限。
- `blocked` 必须带具体原因；驱动停止自动续轮。模型报告阻塞不会自动创建新目标。
- 运行失败、取消、`usage_limited`、`suspended` 都不会把目标写成 `completed`；它们只停止本轮驱动。
- 宿主可以通过 `should_continue(goal, last_outcome)` 在任何一轮结束后叫停，并得到 `host_stopped`。

### 2.6 预算与停止

- 每个目标有 `max_rounds`（默认 20，范围 1–1000）。`begin_round` 在达到上限时拒绝。
- 每次 `drive()` 还可以有一个更小的 `max_rounds` 上限；实际取两者较小值。
- 每轮可配置 `max_turns` 与 `deadline_seconds`，直接传给 `RunRequest`；轮内预算仍由现有 Harness/Runner 执行。
- 驱动不自动重试失败轮。宿主需要重试时再调用 `drive()`；是否允许重试是宿主策略。
- 取消：驱动在轮边界检查 `Cancellation`；轮内取消由现有 `RunContext.cancellation` 负责。

## 3. 公开接口

### 3.1 模块布局

| 文件 | 内容 |
| --- | --- |
| `src/yanxu_harness/goals/__init__.py` | 公共导出；模块 docstring 说明“单目标、有界轮次、无后台线程”。 |
| `src/yanxu_harness/goals/types.py` | `GoalStatus`、`GoalRoundStatus`、`GoalStop`、`GoalRecord`、`GoalRound`、`GoalEvent`、`GoalSnapshot`、`GoalDriveReport`、`GoalRoundOutcome`、`GoalRefused`、纯校验与迁移函数。 |
| `src/yanxu_harness/goals/ports.py` | `GoalStore` 协议与能力检查 `require_goal_store`。 |
| `src/yanxu_harness/goals/storage.py` | `MemoryGoalStore`、`SqliteGoalStore`、`GOAL_STORE_SCHEMA_VERSION`。 |
| `src/yanxu_harness/goals/service.py` | `GoalService`：唯一的状态机入口。 |
| `src/yanxu_harness/goals/driver.py` | `GoalDriver`、`RoundLauncher`、`HarnessRoundLauncher`、默认续轮提示。 |
| `src/yanxu_harness/goals/tools.py` | `goal_definitions` 与三个 `ToolDefinition`。 |
| `src/yanxu_harness/goals/policy.py` | `GoalControlPolicy`。 |

`goals` 只依赖标准库和包内 `errors/versioning/runtime/tools`；不导入宿主、Web 框架或 MCP。

### 3.2 类型（签名要点）

```python
GOAL_SCHEMA_VERSION = 1
GOAL_STORE_SCHEMA_VERSION = 1
GOAL_MAX_OBJECTIVE_BYTES = 4_000
GOAL_MAX_SUMMARY_BYTES = 4_000
GOAL_MAX_REASON_BYTES = 2_000
GOAL_DEFAULT_MAX_ROUNDS = 20
GOAL_MAX_ROUNDS = 1_000


class GoalStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class GoalRoundStatus(str, Enum):
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    USAGE_LIMITED = "usage_limited"
    REJECTED = "rejected"
    ABANDONED = "abandoned"


class GoalStop(str, Enum):
    GOAL_COMPLETED = "goal_completed"
    GOAL_BLOCKED = "goal_blocked"
    GOAL_CANCELLED = "goal_cancelled"
    GOAL_PAUSED = "goal_paused"
    ROUND_LIMIT = "round_limit"
    NO_GOAL = "no_goal"
    RUN_FAILED = "run_failed"
    RUN_CANCELLED = "run_cancelled"
    RUN_REJECTED = "run_rejected"
    RUN_USAGE_LIMITED = "run_usage_limited"
    RUN_SUSPENDED = "run_suspended"
    ROUND_BUSY = "round_busy"
    ROUND_UNRESOLVED = "round_unresolved"
    GOAL_CHANGED = "goal_changed"
    RUN_DRIFT = "run_drift"
    CANCELLED = "cancelled"
    HOST_STOPPED = "host_stopped"


@dataclass(frozen=True)
class GoalRecord:
    namespace: str
    session_id: str
    goal_id: str
    objective: str
    status: GoalStatus
    control_version: int
    rounds_started: int
    max_rounds: int
    origin: str                 # "host" | "model"
    created_by: str             # 可信 principal
    created_at: float
    updated_at: float
    blocked_reason: str = ""
    summary: str = ""
    open_run_id: str | None = None
    last_run_id: str | None = None
    schema_version: int = GOAL_SCHEMA_VERSION


@dataclass(frozen=True)
class GoalEventDraft:
    kind: str
    at: float
    control_version: int
    principal: str
    origin: str
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GoalRequest:
    request_id: str
    digest: str
    principal: str
    origin: str
    at: float


@dataclass(frozen=True)
class GoalSnapshot:
    goal: GoalRecord
    rounds: tuple[GoalRound, ...] = ()
    events: tuple[GoalEvent, ...] = ()
```

`GoalRound` 记录 `(round, run_id, status, started_at, settled_at, stop_code, error_code,
detail, turns_used, usage)`；`usage` 是有界 JSON，不是第二份 Run 记录。`round` 从 1 开始，
等于开始时的 `rounds_started`。

`GoalDriveReport` 返回 `goal`、`stop`、`detail`、本次实际开始的轮数、已结算的轮次和最后一次
`GoalRoundOutcome`。`GoalRoundOutcome` 只带 `run_id`、`RunStatus`、`stop_code`、`error_code`、
`detail`、`turns_used`，不复制 transcript。

`GoalRefused(ContractError)` 带稳定 `reason_code`：`goal_not_found`、`goal_conflict`、
`goal_terminal`、`invalid_goal`、`version_conflict`、`request_id_conflict`、`round_open`、
`round_limit`、`round_mismatch`、`forbidden_action`、`model_cannot_resume_blocked`。

### 3.3 `GoalService`

```python
class GoalService:
    def __init__(self, store: GoalStore, *, clock: Callable[[], float] = time.time) -> None: ...

    async def create_goal(
        self, *, namespace: str, session_id: str, objective: str,
        principal: str, request_id: str, goal_id: str | None = None,
        max_rounds: int | None = None, origin: str = "host",
    ) -> GoalRecord: ...

    async def read_goal(
        self, namespace: str, session_id: str, *, goal_id: str | None = None,
    ) -> GoalSnapshot | None: ...

    async def read_live_goal(self, namespace: str, session_id: str) -> GoalRecord | None: ...

    async def update_goal(
        self, namespace: str, session_id: str, *, goal_id: str | None = None,
        action: str, expected_version: int, principal: str, request_id: str,
        objective: str | None = None, summary: str | None = None,
        blocked_reason: str | None = None, max_rounds: int | None = None,
        origin: str = "host",
    ) -> GoalRecord: ...

    async def begin_round(
        self, namespace: str, session_id: str, *, goal_id: str,
        expected_version: int, principal: str, request_id: str, run_id: str,
    ) -> GoalRecord: ...

    async def settle_round(
        self, namespace: str, session_id: str, *, goal_id: str,
        round: int, run_id: str, principal: str, request_id: str,
        outcome: GoalRoundOutcome,
    ) -> GoalRecord: ...

    async def abandon_round(
        self, namespace: str, session_id: str, *, goal_id: str,
        round: int, run_id: str, expected_version: int,
        principal: str, request_id: str, reason: str,
    ) -> GoalRecord: ...

    async def read_rounds(
        self, namespace: str, session_id: str, *, goal_id: str, limit: int = 50,
    ) -> tuple[GoalRound, ...]: ...

    async def read_events(
        self, namespace: str, session_id: str, *, goal_id: str,
        after: int = 0, limit: int = 200,
    ) -> tuple[GoalEvent, ...]: ...
```

实现要点：

- `update_goal.action` 取值 `edit|pause|resume|complete|blocked|cancel|extend`；`cancel` 与
  `extend`（追加 `max_rounds`）只允许 `origin="host"`，模型工具不暴露。
- 服务负责校验、状态机、请求摘要与事件构造；存储负责“一个事务里的 CAS + 去重 + 事件 + 轮次行”。
- `update_goal` 的 `expected_version` 是必需的；工具侧可以在自己的参数里省略，但 handler 会先读当前值。
- `settle_round` 不要求驱动持有轮前版本：它读取当前记录，校验 `open_run_id`/round，再做 CAS；
  版本冲突时最多重读重试 3 次（结算本身按 `(round, run_id)` 幂等）。
- `settle_round` 只接受终态 `RunStatus`；`running` / `suspended` 返回 `round_mismatch`，由驱动保持
  open round，等宿主恢复 Run 后再对账。
- `abandon_round` 只允许宿主；模型不能把 open round 抹掉。

### 3.4 `GoalStore` 端口

```python
@runtime_checkable
class GoalStore(Protocol):
    async def create_goal(
        self, record: GoalRecord, *, event: GoalEventDraft, request: GoalRequest,
    ) -> GoalRecord: ...

    async def read_goal(self, namespace: str, session_id: str, goal_id: str) -> GoalRecord | None: ...

    async def read_live_goal(self, namespace: str, session_id: str) -> GoalRecord | None: ...

    async def replace_goal(
        self, expected_version: int, record: GoalRecord, *,
        events: Sequence[GoalEventDraft], round: GoalRound | None,
        request: GoalRequest,
    ) -> GoalRecord: ...

    async def read_rounds(
        self, namespace: str, session_id: str, goal_id: str, *, limit: int = 50,
    ) -> tuple[GoalRound, ...]: ...

    async def read_events(
        self, namespace: str, session_id: str, goal_id: str,
        *, after: int = 0, limit: int = 200,
    ) -> tuple[GoalEvent, ...]: ...
```

合同（写进 docstring 与测试）：

1. `create_goal` / `replace_goal` 各自是一个事务；事件、请求去重记录、轮次行与目标行一起提交或一起不提交。
2. 同一个 `request_id` + 同一摘要重投返回原结果；不同摘要返回 `request_id_conflict`。
3. `replace_goal` 的 CAS 失败返回 `version_conflict`，不得覆盖并发事实。
4. `round` 非空时：不存在则插入（`begin`）；存在且 `status=started` 且 `run_id` 相同则更新（`settle`/
   `abandon`）；否则 `round_mismatch`。
5. 读方法不得创建表、不得迁移、不得消费请求。
6. 只读后端拒绝所有写方法；未知 schema 版本拒绝读取。

### 3.5 `GoalDriver` 与 `RoundLauncher`

```python
@dataclass(frozen=True)
class GoalRoundOutcome:
    run_id: str
    status: RunStatus
    stop_code: str = ""
    error_code: str = ""
    detail: str = ""
    turns_used: int = 0


@runtime_checkable
class RoundLauncher(Protocol):
    async def launch(
        self, goal: GoalRecord, round: int, run_id: str, *,
        cancellation: Cancellation,
    ) -> GoalRoundOutcome: ...

    async def read_outcome(self, run_id: str) -> GoalRoundOutcome | None: ...


class GoalDriver:
    def __init__(
        self, service: GoalService, launcher: RoundLauncher, *,
        run_id_for_round: Callable[[GoalRecord, int], str] | None = None,
        max_rounds: int | None = None,
        should_continue: Callable[[GoalRecord, GoalRoundOutcome], bool] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None: ...

    async def drive(
        self, *, namespace: str, session_id: str, principal: str,
        goal_id: str | None = None,
        cancellation: Cancellation | None = None,
        max_rounds: int | None = None,
    ) -> GoalDriveReport: ...
```

`principal` 是服务层要求的可信审计主体字符串；真正的 `Principal` 对象由
`HarnessRoundLauncher` 持有并注入每一轮的 `RunContext`，驱动本身不凭参数建立权限。

驱动循环（可测试的确定性顺序）：

1. 读取 live/指定目标；没有则返回 `no_goal`。
2. 若有 `open_run_id`：`read_outcome`。
   - 终态 → `settle_round` 后继续；
   - `suspended` → 返回 `run_suspended`（不结算，round 保持 open）；
   - `running` → 返回 `round_busy`；
   - `None`（`RunNotFound`）→ 返回 `round_unresolved`，不自动派发下一轮。
3. 循环：检查取消、目标状态、轮数上限；`begin_round`；`launch`；异常映射；`settle_round`；
   检查目标状态、`should_continue`、运行状态。
4. 返回 `GoalDriveReport`；不抛“运行失败”异常，失败是报告中的一个 `stop`。

`run_id_for_round` 缺省是 `f"{goal.goal_id}.r{round:03d}"`：同一目标的同一轮重试会得到同一个
`run_id`，`Harness.start` 对已有记录是幂等的，不会重复派发。`launch` 抛出的未分类异常不结算、
不猜状态，open round 保留给宿主诊断；只有 `RunBusy` / `RunRequestDrift` 映射为稳定 `stop`。

`begin_round` 的 `version_conflict` 映射为 `goal_changed`：另一个驱动或宿主动过目标，本驱动
不覆盖，交给宿主重读后再决定是否继续。

`should_continue` 只在一轮成功结算后询问；目标已终止、运行失败/取消/限额/暂停时不再询问。

### 3.6 `HarnessRoundLauncher`

```python
class HarnessRoundLauncher:
    def __init__(
        self, harness: Harness, *,
        principal: Principal,
        messages_for_round: Callable[[GoalRecord, int], Sequence[Any]] | None = None,
        prompt_for_round: Callable[[GoalRecord, int], str] | None = None,
        max_turns: int | None = None,
        deadline_seconds: float | None = None,
        services: Any = None,
        labels: Mapping[str, Any] | None = None,
        attempt_id_factory: Callable[[str, int], str] | None = None,
    ) -> None: ...
```

- `launch` 构造 `RunIdentity(namespace, session_id, run_id, attempt_id)` 与
  `RunContext(identity, principal, cancellation, services=...)`，再调用 `harness.start`。
- `labels` 进入 `RunRequest.labels`（不是 `RunContext.labels`），至少包含
  `{"goal_id": ..., "goal_round": n}`，便于诊断。
- `attempt_id` 默认 `f"{run_id}.a{uuid4().hex[:8]}"`；如果同 `run_id` 已有记录，`start` 会直接返回
  存储的结果，不会重派。
- `read_outcome` 用 `harness.state(run_id)`；`RunNotFound` → `None`。
- `RunRequestDrift` / `RunBusy` 不伪装成运行结果：`launch` 抛出，驱动映射为 `run_drift` / `round_busy`。
- **默认不携带历史消息**（D7）：`messages_for_round` 由宿主提供；可以直接用宿主的会话消息，或从
  `Persistence.load_run()` 的 `state["messages"]` 读出上一轮。本文不新增 `Harness.transcript` API。

默认续轮提示是英文、有界、只描述目标与轮次；砚叙应覆盖成产品语言：

```text
You are continuing work toward a persistent goal (round {round} of {max_rounds}).
Goal: {objective}
Rounds already started: {rounds_started}.
Continue the work. When the objective is achieved, call update_goal with
action="complete" and a short summary. If the same concrete blocker persists and
you cannot make progress, call update_goal with action="blocked" and a specific
blocked_reason. Do not claim completion without evidence.
```

### 3.7 参考工具

| 工具名 | 效果 | 参数 | 身份来源 |
| --- | --- | --- | --- |
| `create_goal` | `WRITE` | `objective: str`，`max_rounds?: int` | `RunContext.identity` + `principal.subject` |
| `get_goal` | `READ` | `{}` | 同上；只读当前会话的 live 目标 |
| `update_goal` | `WRITE` | `action: "edit"\|"pause"\|"resume"\|"complete"\|"blocked"`，`objective?`，`summary?`，`blocked_reason?`，`expected_version?` | 同上 |

- 参数里**没有** `namespace` / `session_id` / `goal_id`；即使模型伪造也不会被读取。`goal_id`
  由服务按会话解析；工具返回里带 `goal_id` 供后续轮次使用。
- `update_goal` 的 `expected_version` 可选：handler 先读当前目标，若参数给了版本则必须匹配；
  同一批工具按 `ExecutionMode.SEQUENTIAL` 执行，避免同批两个更新互相覆盖。
- 工具结果统一 `{"content": [{"type": "text", "text": ...}], "details": {...}}`；`details` 带
  `goal_id/status/control_version/rounds_started/max_rounds/open_run_id`。
- 工具对目标文本做与 `GoalService` 相同的字节上限校验。**拒绝不能让 `GoalRefused` 以普通异常
  逃逸**：`classify_failure` 会把未知异常记成 `UNKNOWN`，那会让整个 run 停在“外部效果未知”。
  参数问题抛 `ToolArgsInvalid`（`INVALID_ARGS`）；状态/版本/终态拒绝返回
  `ToolExecutionResult(state=EffectState.FAILED, detail=..., details={"reason_code": ...})`。
  这样模型看到一次可处理的失败，而一次 CAS 冲突不会被升级成需要人工对账的 `unknown`。
- `goal_definitions(service)` 返回三个定义；`GOAL_TOOL_NAMES` 是稳定常量。

写效果必须声明 `preview`（`ToolDefinition` 的硬合同）：

- `create_goal`：`{"action": "create", "objective": ..., "session_id": ...}`；
- `update_goal`：`{"action": ..., "expected_version": ..., "objective": ..., "blocked_reason": ...}`。

预览只由同步参数与 `RunContext` 组成，不 await；真正的服务端版本检查在 handler 里。

### 3.8 `GoalControlPolicy`

```python
class GoalControlPolicy:
    def __init__(self, inner: AuthorizationPolicy, *, allow_writes: bool = True) -> None: ...

    def decide(self, *, definition: ToolDefinition, context: Any, exposed: bool) -> PolicyDecision:
        ...
```

- `exposed=False` 仍然 `DENY`；包装策略不扩大部署暴露。
- 目标工具 → `ALLOW`（`allow_writes=False` 时委托 inner，也就是仍可要求审批）。
- 其他工具逐字委托 `inner.decide(...)`；不改变其策略版本语义（组合后的 `policy_version` 带
  `+goal-control-1`，便于审批绑定）。
- 理由：目标控制不等于业务 canon；模型改自己的目标不应让业务写审批泛滥。要严格审批的部署
  可以不用这个包装，直接把目标工具交给 `ConservativePolicy`。

## 4. 持久化

### 4.1 SQLite 参考 schema（`GOAL_STORE_SCHEMA_VERSION = 1`）

```sql
CREATE TABLE goal_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE goal_records (
    namespace TEXT NOT NULL,
    session_id TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    status TEXT NOT NULL,
    control_version INTEGER NOT NULL,
    objective TEXT NOT NULL,
    max_rounds INTEGER NOT NULL,
    rounds_started INTEGER NOT NULL,
    origin TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    blocked_reason TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    open_run_id TEXT,
    last_run_id TEXT,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, session_id, goal_id)
);

CREATE UNIQUE INDEX goal_one_live_per_session
ON goal_records(namespace, session_id)
WHERE status IN ('active', 'paused');

CREATE TABLE goal_rounds (
    namespace TEXT NOT NULL,
    session_id TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    round INTEGER NOT NULL,
    run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at REAL NOT NULL,
    settled_at REAL,
    stop_code TEXT NOT NULL DEFAULT '',
    error_code TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    turns_used INTEGER NOT NULL DEFAULT 0,
    usage_json TEXT NOT NULL DEFAULT '{}',
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, session_id, goal_id, round)
);

CREATE TABLE goal_events (
    namespace TEXT NOT NULL,
    session_id TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    kind TEXT NOT NULL,
    at REAL NOT NULL,
    control_version INTEGER NOT NULL,
    principal TEXT NOT NULL,
    origin TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (namespace, session_id, goal_id, sequence)
);

CREATE TABLE goal_requests (
    namespace TEXT NOT NULL,
    session_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (namespace, session_id, request_id)
);
```

- 写事务用 `BEGIN IMMEDIATE`；WAL 与 `synchronous=FULL` 沿用 `SqlitePersistence` 的取舍。
- `read_only=True` 用 `mode=ro` 打开，不建目录、不建表、不迁移；写方法直接拒绝。
- `goal_meta.schema_version` 缺失或未知 → `ContractError` / `VersionRefused`，不猜测。
- 独立文件（例如 `<vault>/.storyide/goals.sqlite3`）避免了与既有控制 schema 的耦合；宿主若要把
  目标与自己的数据同事务，实现 `GoalStore` 端口即可，配合同一套原子性合同。

### 4.2 请求幂等与 CAS

- 请求摘要是规范化 JSON 的 `fingerprint`（`versioning.fingerprint`），不是 `repr` 或 `hash()`。
- 创建：先查 `goal_requests(namespace, session_id, request_id)`；同摘要返回已存在目标，异摘要
  `request_id_conflict`；再插入目标、事件、请求行。live 唯一索引负责并发创建只成功一个。
- 变更：同一事务里先查请求、再 `UPDATE ... WHERE control_version=?`；`rowcount=0` → `version_conflict`。
- 事件序号在事务内取 `MAX(sequence)+1`；事件内容只放状态、动作、原因和轮次号，不复制 objective 全文。
- 所有 `now` 可由调用方传入（测试用假时钟）；生产默认 `time.time`。

### 4.3 Memory 与 SQLite 的一致性

`MemoryGoalStore` 用 `asyncio.Lock` 保护同一个临界区，复制进出值，禁止调用方改内部对象。
测试用同一组合同跑两个后端：创建冲突、CAS、请求重投、轮次行状态、事件序号、只读、未知版本。

## 5. 恢复与故障窗口

| 窗口 | 事实 | 驱动行为 | 测试 |
| --- | --- | --- | --- |
| `begin_round` 已提交，Run 未创建 | open round + run 不存在 | `round_unresolved`；不派发下一轮；宿主显式 `abandon_round` 后才继续 | 子进程在 begin 后退出 |
| Run 已创建，进程在等待模型时退出 | Run `running` 或租约过期 | `read_outcome` 返回 `running` → `round_busy`；交给宿主/租约恢复，不新建轮 | 两进程竞争 |
| Run 已终态提交，进程在 settle 前退出 | open round + 终态 Run | 下次 `drive` 读终态 → `settle_round` → 继续 | 子进程在终态后退出 |
| Run `suspended`（审批/子任务） | open round + suspended | 返回 `run_suspended`，round 保持 open；宿主恢复 Run 后再 drive | 审批挂起 + 恢复 |
| 模型在 run 内完成/阻塞目标 | 目标终态 + open round | 先 settle 再按目标状态停止；不丢轮次事实 | 工具内 complete |
| 同 `request_id` 重投 | 请求行已存在 | 返回原结果；不重复事件/轮次 | 服务层 |
| 两个驱动同时开始同一轮 | CAS + open round 检查 | 一个成功，另一个 `version_conflict`/`round_open` → `round_busy` | 并发测试 |
| 目标已 `completed` 后收到旧 settle | 终态不可复活 | 只更新轮次行与 open 字段，不改状态 | 服务层 |

原则：**没有证据就不把“未证明”变成“没发生”**。`RunNotFound` 是“存储里没有这条 run”，
不是“这一轮没花过钱”，所以驱动拒绝自动重派，要求宿主显式放弃。

## 6. 工具与网关

- 三个工具都通过 `ToolGateway` 执行：校验 → 策略 → 审批（如需要）→ intent/receipt → handler。
  没有“直接调 handler”的旁路。
- 工具身份只来自 `RunContext`：`namespace/session/run/attempt/principal` 都不从参数读取；
  `context.for_tool_call(call_id)` 只增加 call id，不扩大权限。
- 模型不能恢复 `blocked` 目标；`GoalService` 在 `action="resume"` 且目标为 `blocked` 时检查
  `origin`，模型来源返回 `model_cannot_resume_blocked`。
- `update_goal` 声明 `ExecutionMode.SEQUENTIAL`；`create/get` 可并行。三个工具都是小结果。
- `GoalControlPolicy` 只是参考；砚叙的宿主 `DelegatingPolicy` 仍可自己决定目标工具是否需要作者审批。
- 审批场景：如果用严格策略，模型 `update_goal(complete)` 会先挂起 run（`suspended`）；驱动返回
  `run_suspended`，宿主批准后恢复 run，再 drive。这条路径必须在宿主验收里真实走一次。

## 7. 实施批次

每个批次先写失败测试（RED），再写最小实现（GREEN）。批次之间不合并提交。

### G0 — 契约冻结

- 交付：本文 + `docs/goals-contract.zh-CN.md` 骨架（状态机、端口、工具、拒绝码、恢复表）。
- 验收：文档中的路径/名字与后续代码一致；不写“已实现”。
- 命令：无代码测试。

### G1 — 类型与纯状态机

- 文件：`goals/types.py`。
- 测试：`tests/test_goals_contract.py`。
- 必须覆盖：非法 objective/上限/ID、状态迁移表、终态不可复活、`blocked→active` 的 host 限制、
  `GoalRefused.reason_code`、记录序列化/反序列化的未知版本拒绝。
- 命令：`.venv/bin/python -m pytest -q tests/test_goals_contract.py`

### G2 — 存储端口与两个参考实现

- 文件：`goals/ports.py`、`goals/storage.py`。
- 测试：`tests/test_goals_store.py`。
- 必须覆盖：Memory/SQLite 同一合同、live 唯一、CAS 冲突、请求重投/异摘要、事件序号、
  轮次插入/更新/错配、只读拒绝、未知 schema、坏 JSON 拒绝、并发创建。
- SQLite 测试用真实文件与 `:memory:` 两种路径；只读用一个真实文件以 `read_only=True` 打开。
- 命令：`.venv/bin/python -m pytest -q tests/test_goals_store.py`

### G3 — 服务与轮次记账

- 文件：`goals/service.py`。
- 测试：`tests/test_goals_service.py`。
- 必须覆盖：create/read/update 的每条动作、`expected_version` 必需、`begin_round` 先记账、
  超轮拒绝、open round 拒绝第二次 begin、`settle_round` 幂等与重试、`abandon_round` host-only、
  `resume` blocked 的 host 限制与其他 live 目标冲突、事件与请求摘要。
- 命令：`.venv/bin/python -m pytest -q tests/test_goals_service.py`

### G4 — 工具与策略

- 文件：`goals/tools.py`、`goals/policy.py`。
- 测试：`tests/test_goals_tools.py`。
- 必须覆盖：三个定义的可执行性/effect/preview、参数校验、参数里伪造 session 无效、
  `get_goal` 返回 live 目标、`update_goal` 的 complete/blocked、模型 resume blocked 被拒、
  真实 `ToolGateway` 路径（`RecordingExecutionBackend` + `InMemoryApprovalStore`）、
  `GoalControlPolicy` 只放行目标工具且不扩大暴露。
- 命令：`.venv/bin/python -m pytest -q tests/test_goals_tools.py`

### G5 — 驱动、启动器与恢复

- 文件：`goals/driver.py`。
- 测试：`tests/test_goals_driver.py`、`tests/test_goals_recovery.py`。
- 必须覆盖：正常两轮完成、轮数上限、目标 paused/blocked/cancelled、run failed/usage_limited/
  rejected、suspended 保持 open、取消、`should_continue`、run_drift/run_busy、
  open round 的终态对账、missing run 拒绝自动重派、同 `request_id` 重投。
- 恢复测试用 `tests/child_process.py` 起真实子进程 + SQLite：begin 后崩溃、终态后崩溃两种情况。
- 命令：`.venv/bin/python -m pytest -q tests/test_goals_driver.py tests/test_goals_recovery.py`

### G6 — 离线示例

- 文件：`examples/21_goal_rounds.py`；可选 `examples/22_goal_recovery.py`。
- 测试：`tests/test_examples_goals.py`（子进程、无 API key、退出码 0、输出包含关键事实）。
- 示例必须：脚本化 provider、真实 `DefaultHarness`、真实 `ToolGateway`、真实 SQLite goal store、
  至少两个轮次、第二轮调用 `update_goal(complete)`、打印 `GoalDriveReport.stop`。
- 命令：`.venv/bin/python -m pytest -q tests/test_examples_goals.py`

### G7 — 公开面、文档与快照

- 更新：
  - `tests/test_public_api.py` 的 `PUBLIC_SURFACE`（新增 `yanxu_harness.goals`）；
  - `docs/contract.md`（模块表 + Goals 小节 + 版本号）；
  - `docs/README.md`（索引条目）；
  - `docs/verification.md`（G 组窗口映射）；
  - `src/yanxu_harness/__init__.py` 的模块说明；
  - `README.md` / `README.zh-CN.md` 的可选能力段落（简短，不夸大）。
- 快照：`python scripts/export_public_snapshot.py --refresh-manifest`。
- 命令：
  `.venv/bin/python -m pytest -q tests/test_public_api.py tests/test_public_snapshot_whitelist.py tests/test_build_scripts.py`

### G8 — 升版、构建与候选门禁

- 版本：`pyproject.toml`、`src/yanxu_harness/__init__.py` 的 `__version__`、`docs/contract.md` 标题、
  `CHANGELOG.md`、`tests/extensions/test_e3_compat.py` 的版本断言、README/SUPPORT/CONTRIBUTING
  中的当前版本文字。
- 门禁：
  ```bash
  .venv/bin/python -m pytest -q tests
  .venv/bin/python scripts/ci_check.py --prepare-wheelhouse build-wheelhouse
  .venv/bin/python scripts/ci_check.py --offline --wheelhouse build-wheelhouse
  .venv/bin/python scripts/verify_release.py --offline --wheelhouse build-wheelhouse \
      --out build/release-0.6.0a1
  ```
- 产物：`build/release-0.6.0a1/yanxu_harness-0.6.0a1-py3-none-any.whl`、`.tar.gz`、`SHA256SUMS`、
  `verification-report.md`。把实际 sha256 记入发行记录，不手填。

## 8. 验收矩阵

| ID | 合同 | 验证 |
| --- | --- | --- |
| G01 | 每会话最多一个 live 目标；并发创建只成功一个 | `tests/test_goals_store.py` 并发用例 |
| G02 | objective / summary / blocked_reason / max_rounds 的上下界与 UTF-8 拒绝 | `tests/test_goals_contract.py` |
| G03 | 同 `request_id` 同摘要幂等，异摘要 `request_id_conflict` | store + service |
| G04 | CAS 失败返回 `version_conflict`，不覆盖 | store + service |
| G05 | `completed`/`cancelled` 不可复活；`blocked` 仅 host 可恢复 | service |
| G06 | 模型不能恢复 blocked；只能报告 blocked | tools |
| G07 | `begin_round` 在派发前提交；轮数只增 | service + driver |
| G08 | `settle_round` 按 `(round, run_id)` 幂等 | service |
| G09 | 达到 `max_rounds` 停止且不开启下一轮 | driver |
| G10 | `suspended` 不结算，round 保持 open，驱动停止 | driver |
| G11 | 终态 Run 在 settle 前崩溃，下次驱动先对账再继续 | recovery |
| G12 | open round + Run 缺失 → 拒绝自动重派，需宿主 abandon | recovery |
| G13 | run failed/usage_limited/rejected 不写 completed，只停止 | driver |
| G14 | 取消在轮边界与轮内都收敛，不产生新轮 | driver |
| G15 | 工具身份只来自 RunContext；伪造 session 参数无效 | tools |
| G16 | 工具写走 Gateway，有 receipt；拒绝不伪装成功 | tools |
| G17 | 只读 GoalStore 拒绝写、不建表 | store |
| G18 | 未知 schema / 坏 JSON 拒绝，不猜测 | store |
| G19 | Memory 与 SQLite 合同一致 | store |
| G20 | 事件有 principal/origin/control_version，不含秘密 | store + service |
| G21 | 公开 API 可导入且在 `__all__`；文档路径存在 | public API |
| G22 | 离线示例真实经过 Harness/Gateway，无 API key | examples |
| G23 | 基础安装零第三方依赖；`goals` 不导入宿主/网络 | import fence |
| G24 | 版本、wheel、sdist、docstring 一致 | G8 门禁 |

## 9. 版本与发行

- 目标版本 `0.6.0a1`。新增可选模块，不改变既有入口行为；不启用 goals 的部署与 `0.5.0a1` 等价。
- 版本文件清单：`pyproject.toml`、`src/yanxu_harness/__init__.py`、`CHANGELOG.md`、
  `docs/contract.md`、`docs/README.md`、`README.md`、`README.zh-CN.md`、`SUPPORT.md`、
  `CONTRIBUTING.md`、`tests/extensions/test_e3_compat.py`。
- 构建后刷新 `SNAPSHOT.json`，再跑一次 `test_build_scripts.py` 确认清单与树一致。
- 发行决策：
  - **B1（推荐）**：按既有发布流程发布 `0.6.0a1` 到 PyPI + GitHub prerelease。砚叙的
    `tests/test_harness_050_artifact.py` 与 `vendor/harness/source.json` 要求官方字节/来源提交，
    发布后可直接换 vendor。
  - **B2**：只本地构建并更换 vendor。砚叙必须新增“本地候选”来源规则（pin、PROVENANCE、
    source.json 与硬编码事实测试都要改），这是对既有 provenance 纪律的偏离；不建议。
- 发布不是本计划的默认动作；实施完成、门禁通过后由作者决定 B1/B2。

## 10. 砚叙消费（单独仓库、单独提交）

前置：拿到 `0.6.0a1` wheel 的绝对路径、sha256、源码提交。

### H0 — 预检

- 确认唯一活动树是 `/Volumes/etx/coding/yanxu-story`（`main`，当前 pin `0.5.0a1`）；
  `yanxu-h50-frontend` 是旧分支副本，不并行改。
- 记录当前 `git status`、wheel sha256、`vendor/harness/` 清单；旧 wheel 移到
  `build/harness-0.6.0a1/previous-vendor/`，不留在原地。

### H1 — 换制品

- `vendor/harness/` 放新 wheel、`LICENSE`、`LICENSES`、`THIRD_PARTY_NOTICES.md`、
  `PROVENANCE.md`、`SHA256SUMS`、`source.json`、`verification-report.md`、`pypi-install-smoke.md`。
- `scripts/build_harness_wheel.py --verify` 必须通过（只校验、不现场打包）。

### H2 — pin 与守卫

- `scripts/harness_artifact_pins.py`：`HARNESS_VERSION`、`HARNESS_WHEEL_FILENAME`、
  `HARNESS_WHEEL_SHA256`、`HARNESS_SOURCE_COMMIT`。
- `backend/agent_runtime/harness_runtime.py`：`HARNESS_REQUIRED_VERSION`；`HARNESS_IMPORT_MODULES`
  增加 `yanxu_harness.goals`（以及实际导入的子模块）；`HARNESS_REQUIRED_SYMBOLS` 增加
  `GoalService`、`GoalDriver`、`sqlite`/`types` 中宿主真正依赖的符号。
- `pyproject.toml`、`requirements.txt`、`requirements-mcp.txt`、`requirements-mcp.lock` 同步版本与 hash。
- `tests/test_harness_050_artifact.py` 改成 `test_harness_060_artifact.py`（硬编码 0.6 事实），
  或新增同形文件；`tests/test_harness_artifact_lock.py` 跟着 pin 走。
- `scripts/ha01_harness_install_proof.py`、`docs/architecture/agent-core-contract.md`、
  `docs/implementation/rebuild-progress.md` 记录新版本与证据。

### H3 — 运行时接线

- 存储：优先在宿主已有的 SQLite 控制库上实现 `GoalStore`，让目标与 session 事实同事务；
  若时间不够，先用参考 `SqliteGoalStore`（`<vault>/.storyide/goals.sqlite3`），并把该文件
  纳入备份/恢复。两条路都要在验收里明确选哪条。
- `GoalService` 单例 + `HarnessRoundLauncher`（principal 来自宿主认证，不是模型）。
- 驱动入口：用户发起目标后调用 `drive()`；每轮继续使用宿主现有 `CoreHarness`/`DefaultHarness`。
- 工具：砚叙有自己的 `agent_tool_registry` 和 exposure manifest。推荐在宿主目录里新增
  `create_goal/get_goal/update_goal` 三个宿主 `ToolDefinition`，handler 调 `GoalService`，
  复用 harness 的校验/拒绝码；不要把 harness 的 `goal_definitions` 绕过宿主目录直接塞进模型。
- 策略：在 `DelegatingPolicy` 外包 `GoalControlPolicy`（或显式允许目标控制写），业务写仍走
  宿主审批；若选择严格审批，必须验收“update_goal → suspended → 批准 → resume → drive”全链路。
- 上下文：把目标 objective/状态注入系统提示或 `TaskNotes.with_goal`，并覆盖英文默认续轮提示。
- 轮内预算：`max_turns`、`deadline_seconds`、`max_rounds` 由宿主配置；usage 进入现有计量/展示。
- API/UI：新增目标创建/读取/暂停/恢复/取消/驱动端点（宿主认证 + 项目/会话范围）；前端显示
  `rounds_started/max_rounds/status/blocked_reason`，提供“停止”和“继续”。

### H4 — 宿主验收

- 目标跨进程：创建 → 第 1 轮 → 进程退出 → 重启 → 对账 → 第 2 轮 → completed。
- 审批挂起：`update_goal` 或业务工具触发 suspended → 批准 → resume → drive → 完成。
- 轮数上限：到达上限后停止，宿主可显式加轮。
- 取消：驱动与 run 都取消，不产生新轮，不伪造成 completed。
- 工具身份：模型参数里塞 `session_id`/`namespace` 不改变目标；不能恢复 blocked。
- 备份/恢复包含 goal 存储；旧 wheel 回退时 goal 文件被忽略，不破坏旧运行时。
- 守卫：artifact lock、import allowlist、boundary、install proof、现有全量测试。

### H5 — 回退

- 代码回退到 `0.5.0a1` pin；goal 数据库文件保留但不读取。
- 不删除 `vendor/harness` 旧材料；按宿主现有 previous-vendor 约定归档。

## 11. 风险与待确认

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 自动续轮成本失控 | 模型调用费用/时间 | 默认 20 轮、每轮 `max_turns`/deadline、usage 可见、宿主可随时停。 |
| 模型不调用 complete | 跑到上限才停 | 续轮提示明确要求；宿主 `should_continue` 兜底；面板显示轮次。 |
| 目标文本/原因过长 | 存储与提示膨胀 | 4 KB/4 KB/2 KB 上限，超限拒绝而不是截断。 |
| 崩溃窗口 | 重复派发或卡住 | 先记账后派发、`round_unresolved` 显式拒绝、宿主 `abandon_round`。 |
| 目标工具被当成业务写 | 审批泛滥或越权 | 工具只碰本会话目标；`GoalControlPolicy` 只放行目标工具；严格部署可要求审批。 |
| 多驱动竞争 | 同轮重复执行 | live 唯一 + open round + CAS；竞争方得到 `round_busy`。 |
| 砚叙已有自己的工具层 | 参考工具用不上 | 宿主用 `GoalService` 实现自己的三个工具；harness 工具是参考与直连部署用。 |
| 独立 goal DB 与宿主备份不一致 | 恢复丢目标 | H3 明确选宿主端口或把 goals DB 纳入备份；验收覆盖。 |
| PyPI provenance 门槛 | 无法更新 vendor pin | 先按 B1 发布；否则显式修改 provenance 规则（B2，不推荐）。 |

仍待作者确认的默认项：D1 版本、D3 默认轮数、D6 目标写是否默认自动放行、D9 宿主存储选型、
B1/B2 发行路径。未确认前按本文默认执行。
