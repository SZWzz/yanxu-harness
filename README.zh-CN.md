<h1 align="center">Yanxu Harness</h1>
<p align="center"><strong>可嵌入 Python 应用的 Agent 运行时：持久化执行、工具审批，以及基于操作证据的故障恢复</strong></p>
<p align="center">把 Agent 循环放进你自己的应用，同时继续掌握权限、数据和业务操作。Yanxu 跟踪执行进度，逐个结算工具调用，并将完整会话与发送给模型的上下文分开管理。</p>
<p align="center"><sub>An embeddable Python agent runtime with durable execution and evidence-backed recovery</sub></p>

<p align="center"><a href="README.md">English</a> | 简体中文</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-17556b?style=flat-square" alt="MIT" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Source-0.8.0a1%20%28alpha%29-7C3AED?style=flat-square" alt="源码 0.8.0a1 alpha" />
  <img src="https://img.shields.io/badge/Runtime-zero%20third--party%20dependencies-0EA5E9?style=flat-square" alt="零第三方运行时依赖" />
  <a href="https://pypi.org/project/yanxu-harness/"><img src="https://img.shields.io/badge/PyPI-0.6.0a1-003B57?style=flat-square&logo=pypi&logoColor=white" alt="PyPI 0.6.0a1" /></a>
  <img src="https://img.shields.io/badge/Storage-SQLite%20reference-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite 参考存储" />
  <img src="https://img.shields.io/badge/Telemetry-none-17556b?style=flat-square" alt="无遥测" />
</p>

<p align="center">
  <a href="#快速开始"><strong>快速开始</strong></a> ·
  <a href="#当前状态">当前状态</a> ·
  <a href="#能做什么">能做什么</a> ·
  <a href="#宿主始终掌控">宿主始终掌控</a> ·
  <a href="#工作方式">工作方式</a> ·
  <a href="#功能预览">功能预览</a> ·
  <a href="#文档导航">文档导航</a> ·
  <a href="#参与贡献">参与贡献</a> ·
  <a href="https://github.com/SZWzz/yanxu-harness">GitHub</a>
</p>

---

Yanxu Harness 面向需要 Agent 真正干活的应用。模型可以规划、调用工具、请求审批，而进程可能在这些步骤之间崩溃、挂起或被取消。Harness 把这些执行边界明确下来：新进程能判断究竟发生了什么，复用已被证明的结果，并对无法证明的事情拒绝猜测。

**基础安装零第三方运行时依赖，Python 3.10+，MIT 许可。** 可选适配器（MCP、YAML、Pydantic）都在显式 extras 中，基础导入不会加载它们。当前源码候选版本为 `0.8.0a1`；PyPI 最新已发布版本为 `0.6.0a1`。

[当前状态](#当前状态) · [能做什么](#能做什么) · [宿主始终掌控](#宿主始终掌控) · [工作方式](#工作方式) · [快速开始](#快速开始) · [功能预览](#功能预览) · [文档导航](#文档导航) · [参与贡献](#参与贡献)

## 当前状态

当前源码版本为 **`0.8.0a1`**（动态多 Agent 分组与评测，开发中，尚未发布到 PyPI）。PyPI 最新已发布版本为 **`0.6.0a1`**，见 [PyPI](https://pypi.org/project/yanxu-harness/0.6.0a1/)；其[发行记录](docs/release-0.6.0a1.zh-CN.md)保留了制品、摘要和验证结果。API 与持久化格式在 Alpha 版本间仍可能调整；未知版本以及缺少安全恢复所需证据的旧状态会被拒绝，而不是被猜测。详见[公开契约](docs/contract.md)与[验证记录](docs/verification.md)。

近期进展：

- **动态多 Agent 分组**（`0.8.0a1`，2026-12-22）：纯函数、确定性的协作拓扑（轮询、路由、扇出/汇总、带持久移交凭证的 Handoff）；`ActorProfile` 支持按 Actor 限定工具与预算上限且绝不扩大宿主部署的范围；`TurnCircuitBreaker`；组合式的 `GroupStore`（`MemoryGroupStore` / `SqliteGroupStore.attach(control)`）；`GroupDriver`；以及 `GroupController` 介入原语（`pause_actor`、`resume_actor`、`inject_moderator_message`、`rewind_to_turn`）。多深度子任务树新增祖先环检测、单调的工具/预算/期限约束与递归取消。离线多 Agent 评测探针覆盖范围泄露、Handoff 上下文完整性、死锁/乒乓与确定性回放。
- **多 Agent 消息与视图地基**（`0.7.0a2`，2026-12-22）：因果事件 Schema v2 在 SQLite 中持久化与重放；Actor 注册与对等唤醒的跨 namespace 隔离；挂起任务会立即释放 claim，无需等待旧 TTL；黑板写入与对等唤醒在同一 SQLite 事务中提交；`CompartmentVisibilityPolicy`；递归的范围泄露扫描。
- **会话目标（Goals）**（`0.6.0a1`，2026-12-14，已发布）：每个会话一个持久目标，按有界轮次推进，每轮调用既有的 `Harness.start`——没有第二个模型循环、没有后台守护进程、没有第二份操作账本。
- **更早版本**：`0.5.0a1` 增加受治理的 Plan/DAG、执行绑定、typed 共享预算与步骤上下文；`0.4.0a1` 增加扩展包；`0.3.0a1` 增加可选 MCP 客户端。完整历史见 [CHANGELOG.md](CHANGELOG.md)。

## 能做什么

| 你想做什么 | Harness 怎样帮助 | 了解更多 |
| --- | --- | --- |
| 运行 Agent 循环 | 中立 Core：唯一的模型循环、消息类型、流式事件、取消与队列语义 | [公开契约](docs/contract.md) |
| 安全调用工具 | 工具定义 → 注册表 → 部署可见性 → 策略/审批 → `ToolGateway` → 唯一操作账本；未知结果保持阻塞 | [恢复语义](docs/recovery.md) · [审批数据编辑](examples/02_approved_data_edit.py) |
| 暂停等待人工审批并恢复 | 预览与审批绑定参数、目标版本、策略和有效期；暂停在进程退出后仍有效，恢复时只执行未完成的调用 | [持久审批编辑](examples/05_durable_approved_edit.py) · [恢复语义](docs/recovery.md) |
| 崩溃后恢复 | 纯状态归约器与唯一 Runner；版本化快照在派发模型/工具前提交；逐调用结算、回执复用与核对屏障 | [部分批次恢复](examples/07_partial_batch_recovery.py) · [跨进程恢复](examples/03_cross_process_recovery.py) |
| 控制模型上下文 | 完整会话与请求视图分离；按依赖选择历史、请求预算、输出引用、可选受限摘要与隔舱 | [适配器指南](docs/adapters.md) · [受管上下文编辑](examples/06_managed_context_edit.py) |
| 接入自己的模型 | 中立流式协议、OpenAI 兼容传输、取消、宿主提供的凭据；其他模型通过 Provider 端口接入 | [适配器指南](docs/adapters.md) · [真实模型编辑示例](examples/optional/real_model_edit.py) |
| 路由到 Skills 与决策 | 按需读取 Skill 元数据、正文和资源；可选用规则或模型路由在已声明的工具/Skill 间选择 | [工具、Skills 与决策示例](examples/04_nonfiction_tools_skills_decisions.py) · [适配器指南](docs/adapters.md) |
| 运行持久任务与子任务 | 持久 inbox 与输入、有界本地调度、期限、共享 typed 预算、可恢复父子任务与多深度任务树 | [任务契约](docs/tasks-contract.zh-CN.md) · [父子任务恢复](examples/10_parent_child_recovery.py) |
| 批准 Plan 与 DAG | revision 绑定审批、Step/Task 原子准入、基于证据的验收、执行绑定、取消与重规划恢复 | [Plan 契约](docs/plans-contract.zh-CN.md) · [接入指南](docs/plans-integration.zh-CN.md) · [Plan/DAG 示例](examples/15_plan_dag.py) |
| 计量预算与步骤上下文 | 跨 Plan、Task、子任务 grant 与 Actor 范围的 typed 预留；真实派发计量；有界、版本化的步骤材料及来源复核 | [预算预留契约](docs/budget-reservation-contract.zh-CN.md) · [派发预算契约](docs/budget-dispatch-contract.zh-CN.md) |
| 推进会话目标 | 每会话一个持久目标，有界轮次驱动复用 `Harness.start`，参考控制工具与策略；无守护进程、无第二循环 | [Goal 契约](docs/goals-contract.zh-CN.md) · [目标轮次示例](examples/21_goal_rounds.py) |
| 协调多个 Agent | 事务级唤醒的对等邮箱、隔舱、共享黑板、私有便笺与视图投影；动态分组、移交凭证、轮次熔断器与主持人介入 | [对等邮箱与隔舱](examples/22_peer_mailbox_compartments.py) · [分组拓扑](examples/23_group_topologies.py) · [多 Agent 路线图](docs/multi-agent-roadmap.zh-CN.md) |
| 装配扩展 | 显式绑定的 tools、skills 与可选 MCP 工具原子装配为一个冻结部署，支持撤权与恢复漂移拒绝 | [扩展开发指南](docs/extensions.zh-CN.md) · [扩展示例](examples/13_extension_tools_skills.py) |
| 调用 MCP 工具 | 可选 stdio 与 Streamable HTTP MCP Tools 客户端，沿用同一 Gateway 与操作账本 | [MCP Client 使用说明](docs/mcp-client.zh-CN.md) · [MCP stdio 示例](examples/11_mcp_stdio.py) |
| 查看诊断与评测 | 只读 JSON/Markdown 运行、任务、Plan、预算与时间线诊断；离线任务评测含冻结案例、独立验收器、故障注入与回放对比 | [诊断样例](docs/samples/partial-recovery-report.md) · [评测样例与对比](docs/samples/evals/README.md) |

## 宿主始终掌控

> Harness 拥有机制；你的应用拥有权限、业务数据和副作用。

- **权限来自宿主。** `RunContext.principal` 必须由宿主可信入口建立。模型回复、Skill 正文、工具参数或 Plan 文档都不能授予权限或生成审批。
- **写入需要审批。** 审批绑定 namespace、调用、参数哈希、目标版本、工具契约、策略版本及有效期。其中任何一项漂移（例如目标笔记被改动），审批就不再适用，写入会被拒绝，而不是覆盖更新的数据。
- **未知不是成功。** 操作账本在 handler 运行前记录意图。如果崩溃或连接中断使结果无法证明，该调用就是 `unknown`：不会自动重试、不会报告成功，而是等待宿主核对器提供的业务证据。
- **不静默改模型输出。** 工具、Skills、上下文准备、预算、持久化与策略都由宿主通过明确接口注入。基础包不发起隐式网络调用；真实请求只会通过你配置并提供凭据的 Provider 或 MCP 客户端发出。
- **漂移拒绝恢复。** 恢复时比对已保存的配置基线（指令、工具、策略、扩展部署绑定）。指纹发生变化会拒绝该次运行继续派发模型或工具请求。
- **只读就是只读。** 诊断以只读方式打开存储，不会创建缺失的数据库，也不会恢复、取消或运行工具。

## 工作方式

一个循环、一个 Runner、一份操作账本；其余由你的应用提供：

```mermaid
flowchart LR
    subgraph Host[你的 Python 应用]
        H[宿主策略与工具]
        R[DefaultHarness]
    end

    subgraph Engine[yanxu_harness]
        RED[纯归约器]
        RUN[唯一 Runner]
        GW[ToolGateway]
        CTX[上下文准备]
        DIAG[只读诊断]
        TASK[Tasks / Plans / Goals / Groups]
    end

    subgraph Stores[版本化存储]
        RUNS[(运行状态与完整会话)]
        OPS[(操作账本)]
        APPROVALS[(审批存储)]
        CTRL[(Task / Plan / Goal / Group 控制)]
    end

    P[模型 Provider] --> R
    H --> R
    R --> RED
    RED --> RUN
    RUN -->|先提交进度| RUNS
    RUN --> CTX
    RUN --> P
    RUN --> GW
    GW -->|先记意图再记回执| OPS
    GW --> APPROVALS
    GW -->|经策略检查的 handler| H
    TASK --> CTRL
    DIAG -->|只读| RUNS
    DIAG --> OPS
```

- **Core**：纯状态归约器（`状态 + 事件 → 迁移`）与唯一执行下一步动作的 `Runner`。`DefaultHarness` 在派发外部工作之前先提交进度。
- **工具**：定义、部署可见性、声明/发现、授权/审批/执行四层。只有 `ToolGateway` 调用 handler；操作账本在副作用发生前记录意图，之后记录回执。
- **上下文**：归档/完整会话、模型请求视图与操作回执各有用途。保存的对话或模型自称完成不能替代操作证据。
- **编排**：Task、Plan、Goal 与 Group 是基于同一 Run、Gateway 与存储的可选层，不增加第二个模型循环、调度器或副作用账本。
- **存储**：端口公开；参考实现提供内存与 SQLite（标准库 `sqlite3`）。持久化格式各自独立版本化；只读路径不会迁移或创建存储。
- **证据**：脚本 Provider 测试与离线示例证明 Harness 行为（结算、恢复屏障、审批、漂移拒绝），不证明真实模型的任务质量；声明与实际执行证据见 [SUPPORT.md](SUPPORT.md)。

## 快速开始

### 环境要求

| 项 | 要求 |
| --- | --- |
| Python | 3.10+（声明下限；CI 覆盖 3.10–3.12；开发使用 3.12） |
| 运行时依赖 | 基础包无第三方运行时依赖（仅标准库） |
| 持久化 | 可选：通过内置 `sqlite3` 使用 SQLite 参考存储，或注入自己的 `Persistence` / `ToolExecutionBackend` / `ApprovalStore` 端口 |
| 模型 | 离线示例不需要；真实运行需要你配置的 Provider（内置 OpenAI 兼容传输） |

### 从 PyPI 安装

```bash
python -m pip install 'yanxu-harness==0.6.0a1'
```

`0.6.0a1` 是 PyPI 最新已发布的 Alpha 预发布版本，安装时请明确指定版本，或使用 `--pre`。可选适配器按需安装：

```bash
python -m pip install 'yanxu-harness[yaml,pydantic,mcp]==0.6.0a1'
```

### 从源码安装

```bash
git clone https://github.com/SZWzz/yanxu-harness.git
cd yanxu-harness
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

Windows PowerShell 使用 `.venv\Scripts\Activate.ps1` 激活环境。需要解析本地 `SKILL.md` 前言或使用 Pydantic 工具参数模型时加上 `yaml,pydantic`；需要可选 MCP 客户端适配器时加上 `mcp`。要试用 `0.8.0a1` 源码候选（动态多 Agent 分组、预算与评测），直接安装当前检出；它尚未发布到 PyPI。

### 先看恢复演示，无需 API Key

```bash
python examples/01_basic_dialogue.py
python examples/07_partial_batch_recovery.py
```

恢复示例启动真实子进程：工具 A 完成并提交，进程在工具 B 内退出，工具 C 从未启动。新的 Harness 从持久化状态与操作账本中读取进度，因 B 无法证明而暂停；宿主核对器提供 B 的业务证据后，才继续完成 C。

输出节选：

```text
step: crash
  A settled and was committed; B is open; C never ran
step: recover-barrier
  resumed, then stopped: B is unproven, so A was not re-run and C was not started
step: evidence
step: finish
  A replayed, B proven by evidence, C run exactly once; the model saw all three
OK: a partially settled batch was recovered call by call
```

示例中的模型回答和核对器的示例证据由脚本提供；Harness、工具、SQLite 存储、子进程退出和恢复都是真实实现。这展示的是执行行为，不代表模型能力。实际接入时，核对器需要从业务系统取得证据。示例结束后自动清理临时状态。

### 可选能力

- **MCP Client 适配器**：MCP Tools（stdio 与 Streamable HTTP）位于 `mcp` extra，基础安装不会导入它。首版 pin 协议 `2025-11-25` 与 `2026-07-28`、SDK `mcp==2.3.0`；MCP 工具经过既有 `ToolDefinition` → `core_tool` → `ToolGateway` → 唯一操作账本，一次准入最多一次远端 `tools/call`。用法与边界见 [MCP Client 使用说明](docs/mcp-client.zh-CN.md)、[SDK 基线 ADR](docs/mcp-client-sdk-baseline.zh-CN.md) 与[交付报告](docs/mcp-client-delivery-report.zh-CN.md)。
- **扩展包**：宿主可以把一组显式绑定的 tools、skills 与可选 MCP 工具装配进同一个 Harness，不增加第二个循环、Gateway 或操作账本。清单是有界数据而非授权：不能命名 Python 路径、授予工具或包含凭据；工厂与绑定是宿主选择的受信任代码。装配层校验每一项实际贡献后一次发布冻结的 registry/skill 视图，失败则整批回滚；撤权或版本/绑定漂移会拒绝后续工作。详见[扩展开发指南](docs/extensions.zh-CN.md)与 [E0–E3 交付报告](docs/extensions-delivery-report.zh-CN.md)。
- **会话目标（Goals）**：宿主可以把一个持久目标绑定到会话，通过 `GoalService` 与 `GoalDriver` 按有界轮次推进，每轮都是一次既有的 `Harness.start`。见 [Goal 控制面契约](docs/goals-contract.zh-CN.md)与离线[两轮示例](examples/21_goal_rounds.py)。
- **多 Agent 分组**（`0.8.0a1`，源码候选）：`yanxu_harness.groups` 在既有任务控制存储之上增加确定性拓扑、按 Actor 配置与预算、轮次熔断器、组合式分组存储、驱动器与主持人介入。见[通用多 Agent 路线图](docs/multi-agent-roadmap.zh-CN.md)与[离线分组示例](examples/23_group_topologies.py)。

### 安装本地发行包

取得已验证的本地发行包后，安装其中的 wheel 并确认版本：

```bash
python -m pip install /path/to/yanxu_harness-0.6.0a1-py3-none-any.whl
python -c "import yanxu_harness; print(yanxu_harness.__version__)"
```

发行目录包含 `SHA256SUMS` 和验证报告。基础 wheel 不需要第三方运行时依赖；可选适配器需要安装对应 extras。

### 接入自己的模型

在应用环境中设置：`YANXU_BASE_URL` 为 OpenAI 兼容端点的基础 URL，`YANXU_MODEL` 为模型名，`YANXU_API_KEY` 为凭据。下面代码会发起真实网络请求：

```python
import asyncio
import os
import uuid

from yanxu_harness.providers import (
    CoreStreamBridge,
    OpenAICompatibleProvider,
    ProviderConfig,
    SecretReference,
)
from yanxu_harness.runtime import (
    DefaultHarness,
    Principal,
    RunContext,
    RunIdentity,
    RunRequest,
)
from yanxu_harness.storage import SqlitePersistence


async def main():
    provider = OpenAICompatibleProvider(
        ProviderConfig(
            model=os.environ["YANXU_MODEL"],
            base_url=os.environ["YANXU_BASE_URL"],
            api_key=SecretReference("model-key"),
        ),
        secrets={"model-key": os.environ["YANXU_API_KEY"]},
    )
    store = SqlitePersistence("runs.db")
    try:
        harness = DefaultHarness(
            stream_fn=CoreStreamBridge(provider),
            persistence=store,
            system_prompt="回答简洁，说明结论的依据。",
            max_runtime_seconds=60,
        )
        context = RunContext(
            identity=RunIdentity(
                namespace="demo", session_id="s1",
                run_id=uuid.uuid4().hex, attempt_id="a1",
            ),
            principal=Principal(subject="local-user"),
        )
        outcome = await harness.start(
            RunRequest(prompt="Agent 怎样才能在故障后恢复？", max_turns=3),
            context,
        )
        print(outcome.status.value, outcome.stop_code)
        print(outcome.final_text)
    finally:
        store.close()


asyncio.run(main())
```

这个最小示例没有注册工具。接入工具使用 `ToolDefinition` → `ToolRegistry` → `core_tool` → `ToolGateway`，[持久审批编辑示例](examples/05_durable_approved_edit.py)包含完整接线。[真实模型编辑示例](examples/optional/real_model_edit.py)复用同一部署，改用配置的模型端点，并从你指定的环境变量读取 API Key。

## 功能预览

Yanxu Harness 是 Python 库，不是图形界面：它的“界面”是可直接从检出运行的确定性离线示例。下面输出节选自在记录环境（macOS arm64、Python 3.12）上的实际运行，id 或耗时可能略有差异。

**无需 API Key 的恢复演示** — `python examples/07_partial_batch_recovery.py`

```text
step: crash
  A settled and was committed; B is open; C never ran
step: recover-barrier
  resumed, then stopped: B is unproven, so A was not re-run and C was not started
step: evidence
step: finish
  A replayed, B proven by evidence, C run exactly once; the model saw all three
OK: a partially settled batch was recovered call by call
```

**审批经进程退出后仍有效** — `python examples/05_durable_approved_edit.py`

```text
1. start   → suspended (run edit-1, attempt a1)
   preview  → version 1: '你好，世界。' → '你好，持久的世界。'
2. status  → suspended (attempt a1) — read by another process
3. approve → approved by local-operator
4. resume  → completed (attempt a2)
...
7. resume  → suspended (the approval no longer applies)
   reason   → target version changed after approval
8. resume  → completed (the write was refused, the newer text stands)
9. cas     → refused: notes/welcome.md: version 1 is no longer current (it is 2); the edit was not applied
10. receipts → {'succeeded': 1, 'rejected': 1}, unsettled: 0
```

**两轮有界推进一个目标** — `python examples/21_goal_rounds.py`

```text
{"stage": "created", "goal_id": "example-goal", "status": "active"}
{"stage": "driven", "stop": "goal_completed", "status": "completed", "rounds_started": 2, "model_calls": 3, "rounds": ["completed", "completed"]}
OK: two bounded rounds completed one goal through the real gateway
```

**多 Agent 移交、熔断与探针** — `python examples/23_group_topologies.py`

```json
{
  "actor_budget_owner": "demo-group:reviewer",
  "handoff_to": "reviewer",
  "woken_task_ids": [
    "t-reviewer"
  ],
  "worker_outcome": "settled:completed",
  "rewind_external_effects_not_reverted": true,
  "handoff_integrity_intact": true,
  "leak_rate": 0.0,
  "deadlocks": 0,
  "replay_matched": true
}
```

这些示例中的模型是确定性的脚本 Provider；Harness、Runner、Gateway、SQLite 存储以及（标注处的）真实子进程都是真实实现。完整的离线演示列表——包括 MCP、扩展包、Plan、预算与步骤上下文——见[示例与文档](#示例与文档)。

## 数据与隐私

- **无遥测。** 仓库不包含遥测、分析、Sentry、PostHog 或 Mixpanel 上报。只有在你配置并调用外部模型 Provider（例如 OpenAI 兼容传输）或你提供并授权的 MCP 服务时，数据才会离开本机。
- **基础包仅依赖标准库。** 可选适配器（`yaml`、`pydantic`、`mcp`）是独立 extras，延迟导入；基础安装既不导入也不依赖它们。
- **凭据不进入状态。** Provider 凭据由宿主以 `SecretReference` 注入。公共载荷守卫在边界拒绝密钥与原始私有 Provider 帧，使其不进入事件、SQLite 运行/操作/审批存储、备份或工具环境。
- **存储归宿主所有。** 参考 SQLite 存储是位置由你选择的本地文件；宿主可以实现公开端口替换其中任何一个。诊断以只读方式打开，不会迁移或创建存储。
- **namespace 隔离记录。** 运行、任务、审批与操作按宿主指定的 `namespace` 隔离；跨 namespace 的 Actor 注册与对等唤醒会被拒绝。
- **不静默外连。** Harness 自身不打开套接字；只有你显式配置的传输（OpenAI 兼容 HTTP、MCP stdio/HTTP 或你的 Provider）发出请求。离线示例不发起外部网络请求：MCP 示例使用回环或 stdio 测试服务并需要 `mcp` extra；真实模型示例只在你给出端点和密钥并显式调用时运行。

## 文档导航

完整文档索引见 [docs/README.md](docs/README.md)。多数接入契约（公开 API、适配器、恢复、验证）为英文；详细架构与可选能力指南目前主要为中文。

### 使用指南

| 你想了解 | 从这里开始 |
| --- | --- |
| 公开 API、生命周期与保证 | [公开契约](docs/contract.md) |
| 端口接线与编写自己的适配器 | [适配器指南](docs/adapters.md) |
| 崩溃、审批、取消与未知结果的语义 | [恢复语义](docs/recovery.md) |
| 崩溃/核对证据样例 | [运行报告样例](docs/samples/partial-recovery-report.md) · [任务报告样例](docs/samples/task-diagnostics.md) |
| 离线评测与结果对比 | [评测样例](docs/samples/evals/README.md) |
| 会话目标（中文） | [Goal 控制面契约](docs/goals-contract.zh-CN.md) |
| MCP 客户端（中文） | [MCP Client 使用说明](docs/mcp-client.zh-CN.md) |
| 扩展包（中文） | [扩展开发指南](docs/extensions.zh-CN.md) · [ADR](docs/extensions-adr.zh-CN.md) |
| 多 Agent 运行时（中文） | [演进路线图](docs/multi-agent-roadmap.zh-CN.md) · [`0.8.0a1` 开发计划](docs/groups-0.8-implementation-plan.zh-CN.md) |
| 安装、版本与支持 | [SUPPORT.md](SUPPORT.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) |

### 开发与实现

| 你想了解 | 从这里开始 |
| --- | --- |
| 当前架构与执行路径 | [当前架构](docs/current-harness-architecture.zh-CN.md) · [Agent Core 执行骨架](docs/core-execution-current.zh-CN.md) |
| 各版本发行证据 | [验证记录](docs/verification.md) · [0.6.0a1 发行记录](docs/release-0.6.0a1.zh-CN.md) · [PyPI 发布说明](docs/pypi-publishing.zh-CN.md) |
| 任务编排契约 | [任务、输入、执行权与取消契约](docs/tasks-contract.zh-CN.md) |
| Plan、DAG、预算与绑定 | [Plan 与任务 DAG 契约](docs/plans-contract.zh-CN.md) · [接入与迁移](docs/plans-integration.zh-CN.md) · [执行绑定](docs/execution-binding-contract.zh-CN.md) · [预算策略](docs/budget-policy-contract.zh-CN.md) · [预算预留](docs/budget-reservation-contract.zh-CN.md) · [派发预算](docs/budget-dispatch-contract.zh-CN.md) |
| 诊断 | [诊断事实清单](docs/diagnostics-facts.zh-CN.md) · [关联诊断时间线](docs/diagnostics-timeline.zh-CN.md) |
| 设计历史与审查记录 | [文档索引：设计与实施记录](docs/README.md) |
| 贡献者仓库约定 | [AGENTS.md](AGENTS.md) · [RTK.md](RTK.md) |

## 示例与文档

除特别标注外，所有示例均可在仓库根目录离线运行，使用脚本模型，展示的是 Harness 行为而非某个 Provider。

| 从这里开始 | 内容 |
| --- | --- |
| [基础对话](examples/01_basic_dialogue.py) | 单轮模型调用、流式事件与会话记录 |
| [审批数据编辑](examples/02_approved_data_edit.py) | 工具定义、策略与审批 |
| [跨进程恢复](examples/03_cross_process_recovery.py) | 在新进程中读取持久化执行状态 |
| [工具、Skills 与决策](examples/04_nonfiction_tools_skills_decisions.py) | 组合使用可选能力 |
| [持久审批编辑](examples/05_durable_approved_edit.py) | 预览 → 暂停 → 审批 → 恢复 |
| [受管上下文编辑](examples/06_managed_context_edit.py) | 在请求预算内运行代码编辑任务 |
| [部分批次恢复](examples/07_partial_batch_recovery.py) | 崩溃 → 核对 → 完成剩余工作 |
| [持久输入重投](examples/08_durable_input_redelivery.py) | 保存输入，恢复后只消费一次 |
| [公平任务调度](examples/09_fair_task_scheduling.py) | 有界本地调度，等待时释放执行槽位 |
| [父子任务恢复](examples/10_parent_child_recovery.py) | 跨进程恢复子结果并继续父任务 |
| [MCP stdio](examples/11_mcp_stdio.py) | 发现并调用真实本地 MCP 服务；需安装 `mcp` extra |
| [MCP HTTP 恢复](examples/12_mcp_http_recovery.py) | 核对结果不确定的远端写入；需安装 `mcp` extra |
| [扩展 tools/skills](examples/13_extension_tools_skills.py) | 装配标准库参考包并运行一次真实工具调用 |
| [扩展 MCP 恢复](examples/14_extension_mcp_recovery.py) | 在 MCP 写入前暂停，重启后恢复；需安装 `mcp` extra |
| [Plan 与 DAG](examples/15_plan_dag.py) | 候选、审批、执行与验收 |
| [Plan 恢复](examples/16_plan_recovery.py) | 进程退出后恢复原 Task/Run |
| [执行绑定](examples/17_execution_binding.py) | 冻结批准范围并拒绝部署漂移 |
| [预算范围](examples/18_typed_budget_scopes.py) | Plan 与 Task 范围原子预留 |
| [派发预算](examples/19_typed_budget_dispatch.py) | 真实模型/工具请求计量与恢复 |
| [步骤上下文](examples/20_step_context.py) | 三步骤材料选择与跨进程恢复 |
| [目标轮次](examples/21_goal_rounds.py) | 用两轮有界驱动推进一个持久目标 |
| [对等邮箱与隔舱](examples/22_peer_mailbox_compartments.py) | 由对等消息唤醒 Actor、保持视图隔离、只投影可见片段 |
| [分组拓扑](examples/23_group_topologies.py) | Handoff 凭证、轮次熔断器、主持人回退与多 Agent 评测探针 |
| [真实模型编辑](examples/optional/real_model_edit.py) | 持久审批编辑的可选真实 Provider 变体（不在离线门禁内） |

通过[文档索引](docs/README.md)查看接入指南、当前架构、发行证据与历史实施/审查记录。接入开发先读[公开 API 契约](docs/contract.md)、[适配器指南](docs/adapters.md)和[恢复语义](docs/recovery.md)。

## 开发与测试

```bash
# 安装开发依赖
python -m pip install -e '.[dev,yaml,pydantic]'

# 聚焦或全量 Python 测试
python -m pytest -q tests
python -m pytest -q tests/mcp          # MCP 适配器；需安装 mcp extra

# 与 CI 相同的门禁：第一步联网，第二步离线验证
python scripts/ci_check.py --prepare-wheelhouse build-wheelhouse
python scripts/ci_check.py --offline --wheelhouse build-wheelhouse

# 发行形态验证（wheel 与 sdist 安装到源码树之外并运行示例）
python scripts/verify_release.py --offline --wheelhouse build-wheelhouse --out build/release

# 修改白名单内文件后刷新公共快照清单
python scripts/export_public_snapshot.py --refresh-manifest
```

门禁会离线安装并验证制品、检查冷导入围栏、从安装后的制品运行测试与全部示例、解析相对 Markdown 链接并检查来源声明文件。测试使用脚本 Provider，不会调用真实付费模型；真实 Provider 行为仅通过你显式提供端点与凭据的示例来验证。完整流程与约定见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 相关项目

- [Yanxu Story](https://github.com/SZWzz/yanxu-story)：嵌入本 Harness 的本地优先长篇小说创作工作台（当前源码候选依赖 `yanxu-harness==0.8.0a1`）。它是宿主应用；Harness 不包含任何故事业务逻辑。
- **pi-agent-core**（`@earendil-works/pi-agent-core` 0.86.1）：Core 的消息类型、流式事件词汇和部分循环行为源自该项目并在 Python 中重新实现；来源声明与上游 MIT 许可保留在 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 参与贡献

请在 [Issues](https://github.com/SZWzz/yanxu-harness/issues) 提交可复现的问题与功能请求，在 [Discussions](https://github.com/SZWzz/yanxu-harness/discussions) 讨论接入问题。反馈时说明包版本、Python/操作系统、启用的 extras、预期与实际行为，并提供不含凭据和私有数据的最小复现。安全问题请遵循 [SECURITY.md](SECURITY.md) 私下报告。

```bash
python -m pip install -e '.[dev,yaml,pydantic]'
python -m pytest -q tests
python scripts/ci_check.py --prepare-wheelhouse build-wheelhouse
python scripts/ci_check.py --offline --wheelhouse build-wheelhouse
```

范围约定（本包只承载机制，不承载应用策略）、测试规范与完整门禁见 [CONTRIBUTING.md](CONTRIBUTING.md)。这是一个按维护者时间推进的 Alpha 项目，不承诺响应时限。

## 许可证

Yanxu Harness 以 **MIT License** 发布，完整文本见 [LICENSE](LICENSE)。

第三方组件保留各自许可。Core 的消息类型、事件词汇和部分循环行为源自 **pi-agent-core**；来源声明与上游 MIT 许可保留在 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [LICENSES/](LICENSES/)。

## 已知限制

- 当前是 Alpha（源码树 `0.8.0a1`；PyPI `0.6.0a1`）。版本间 API 与持久化格式可能变化；备份与迁移由你负责，未知的持久化版本会被拒绝。
- 不对任意工具和钩子承诺恰好执行一次。可靠恢复需要持久回执、幂等能力或宿主业务证据；不确定结果继续阻塞（`unknown` 绝不自动重试）。
- 身份认证、权限授予、业务事务与沙箱由宿主管理。自定义操作账本需实现 Harness 所需的恢复能力。
- 持久 inbox、本地调度、父子任务、Plan、Goal 与 Group 均为宿主显式驱动的库。不提供跨主机 worker 池、远程 subagent 协议、生产沙箱或插件市场；扩展包是库级、宿主显式机制。
- 范围泄露探针、Handoff 完整性检查、死锁检测与回放对比是离线评测工具，不证明真实模型任务质量或生产安全性。
- 未声明或测试 Python 3.13+；声明的下限是 Python 3.10，CI 覆盖 Linux 3.10–3.12 与 macOS/Windows 3.12。各记录版本对应的执行证据见 [SUPPORT.md](SUPPORT.md) 与[验证记录](docs/verification.md)。
