# Documentation / 文档索引

Current source candidate / 当前源码候选：**`0.8.0a1` · dynamic multi-agent groups & evals**（未发布 PyPI）。本树另含十二名顶层门面与无 run 效果边界，见 [CHANGELOG](../CHANGELOG.md)。Latest published PyPI release / 最新已发布：**`0.6.0a1` · public alpha**，见[发行记录](release-0.6.0a1.zh-CN.md)。已发布 `0.5.0a1` 的证据保留在[原发行记录](release-0.5.0a1.zh-CN.md)，不替代本次发行验证。

## Start here / 从这里开始

| Goal / 目标 | Read / 入口 |
| --- | --- |
| Install and run the first offline demo / 安装并运行离线演示 | [English README](../README.md#quickstart) · [中文 README](../README.zh-CN.md#快速开始) |
| Embed the harness / 接入应用 | [Public API contract](contract.md) · [Adapter guide](adapters.md) |
| Understand approvals and recovery / 理解审批与恢复 | [Recovery semantics](recovery.md) · [Approved-edit example](../examples/05_durable_approved_edit.py) · [Partial-batch recovery](../examples/07_partial_batch_recovery.py) |
| Use persistent tasks / 使用持久任务 | [任务、输入、预算与父子任务契约](tasks-contract.zh-CN.md) · [输入重投](../examples/08_durable_input_redelivery.py) · [调度](../examples/09_fair_task_scheduling.py) · [父子恢复](../examples/10_parent_child_recovery.py) |
| Connect MCP tools / 接入 MCP 工具 | [MCP Client 使用指南](mcp-client.zh-CN.md) · [stdio 示例](../examples/11_mcp_stdio.py) · [HTTP 恢复示例](../examples/12_mcp_http_recovery.py) |
| Assemble extension packs / 装配扩展包 | [扩展开发指南](extensions.zh-CN.md) · [ADR](extensions-adr.zh-CN.md) · [tools/skills 示例](../examples/13_extension_tools_skills.py) · [MCP 恢复示例](../examples/14_extension_mcp_recovery.py) |
| Inspect runs and tasks / 查看运行与任务 | [诊断事实说明](diagnostics-facts.zh-CN.md) · [关联时间线与指标](diagnostics-timeline.zh-CN.md) · [运行报告](samples/partial-recovery-report.md) · [任务报告](samples/task-diagnostics.md) · [离线评测](samples/evals/README.md) |
| Drive one session goal / 推进会话目标 | [Goal 控制面契约](goals-contract.zh-CN.md) · [离线示例](../examples/21_goal_rounds.py) |
| Multi-agent runtime foundation / 多 Agent 运行时地基 | [通用多 Agent 演进路线图](multi-agent-roadmap.zh-CN.md) · [0.8.0a1 详细开发计划](groups-0.8-implementation-plan.zh-CN.md) · [离线示例](../examples/22_peer_mailbox_compartments.py) |
| Quickstart the twelve-name facade / 十二名门面快速上手 | [Public API contract — the twelve-name facade](contract.md#the-twelve-name-facade) · [Quickstart example](../examples/24_quickstart_facade.py) |

Most integration contracts are in English. Detailed architecture, MCP and task guides are currently in Chinese.
多数接入契约使用英文；详细架构、MCP 与任务指南目前使用中文。

## Current architecture and support / 当前架构与支持

- [0.6.0a1 候选与发行记录](release-0.6.0a1.zh-CN.md)：会话目标与有界轮次、迁移边界与发行门禁。
- [0.5.0a1 候选与发行记录](release-0.5.0a1.zh-CN.md)：Plan/DAG、执行绑定、共享预算、步骤上下文、迁移与发行门禁。

- [Goal 控制面契约（0.6.0a1 候选）](goals-contract.zh-CN.md) 与[实施计划](goals-implementation-plan.zh-CN.md)：每会话一个目标、有界轮次驱动与 goal 工具；含 `0.6.0a1` 版本/制品与砚叙 vendor pin 消费步骤。
- [后续开发实施方案](harness-next-stage-implementation-plan.zh-CN.md)：P0 收口 → 执行范围绑定 → Plan 共享预算 → 步骤上下文 → 关联诊断与任务评测；含分阶段门禁、事务规则和 NX01–NX42 验收矩阵。当前状态与证据见[实施进度](harness-next-stage-progress.zh-CN.md)，O0–O2 接口与评测边界见[关联时间线指南](diagnostics-timeline.zh-CN.md)及[交付报告](harness-next-stage-o0-o2-delivery-report.zh-CN.md)，R2 独立复核见[报告](harness-next-stage-independent-review.zh-CN.md)，E0 执行绑定见[契约文档](execution-binding-contract.zh-CN.md)，B0 预算 owner 与策略快照见[预算策略合同](budget-policy-contract.zh-CN.md)，B1 多范围 typed reservation 见[预算覆盖合同](budget-reservation-contract.zh-CN.md)，B2 真实派发见[预算派发合同](budget-dispatch-contract.zh-CN.md)，B4 预算诊断与旧账本显式迁移见[预算覆盖合同](budget-reservation-contract.zh-CN.md)，C0–C3 步骤材料、装配、Provider 接线和案例见[Adapter guide](adapters.md#plan-step-materials-c0-c3)。
- [当前 Harness 架构](current-harness-architecture.zh-CN.md)与[Core 执行原理](core-execution-current.zh-CN.md)：执行路径、提交边界与恢复。
- [0.3.0a1 发行与宿主采用记录](release-0.3.0a1.zh-CN.md)：发行源码基线、产物摘要、实际验证及限制。
- [0.4.0a1 发布与验证记录](release-0.4.0a1.zh-CN.md)：扩展装配、复核结论及新版本验证。
- [Verification history](verification.md)：按版本、解释器与故障窗口记录的证据；历史通过数字不自动认证当前版本。
- [Upstream pi: fork point and divergence](upstream-pi.md)：0.86.1 fork 点、上游 1.0.0 把 durable 层拆出 `agent-core`（→ `pi-durable`）、本 fork 保留「bundled durable + 效果边界层」且不跟随上游的三点记录。
- [Supported environments and help](../SUPPORT.md)、[Contributing](../CONTRIBUTING.md)、[Security policy](../SECURITY.md)。
- [公开源码整理与敏感内容检查](public-source-audit.zh-CN.md)：2026-10-20 的检查范围、发现与日志可用性。

## Design history / 设计与实施记录

以下文档保留原始计划、失败复现和修复证据，供贡献者追溯。**它们的历史状态、旧版本号与待办不替代当前契约和发行记录。**

| Area / 领域 | Plan / 设计 | Review and delivery / 审查与交付 |
| --- | --- | --- |
| Core 与提交边界 | [状态机实施计划](core-state-machine-implementation-plan.zh-CN.md) · [持久提交修复](harness-durable-commit-fix-plan.zh-CN.md) | [迁移记录](core-state-machine-migration.zh-CN.md) · [验证记录](verification.md) |
| 上下文工程 | [实施计划](context-engineering-implementation-plan.zh-CN.md) | [验收记录](context-engineering-acceptance-review.zh-CN.md) · [准备基线](context-preparation-baseline.zh-CN.md) |
| 工具恢复 | [逐工具结算计划](per-tool-settlement-recovery-implementation-plan.zh-CN.md) | [独立验收](per-tool-settlement-recovery-acceptance-review.zh-CN.md) |
| 诊断与评测 | [实施计划](runtime-diagnostics-evaluation-implementation-plan.zh-CN.md) | [独立验收](runtime-diagnostics-evaluation-acceptance-review.zh-CN.md) · [交付报告](runtime-diagnostics-evaluation-delivery-report.zh-CN.md) |
| 持久任务 | [实施计划](durable-input-orchestration-implementation-plan.zh-CN.md) | [交付报告](durable-input-orchestration-delivery-report.zh-CN.md) · [发行修复与复验记录](durable-input-orchestration-release-fix-report.zh-CN.md) · [后续独立验收](durable-input-orchestration-rf-acceptance-review.zh-CN.md) |
| MCP | [SDK 基线](mcp-client-sdk-baseline.zh-CN.md) · [实施计划](mcp-client-implementation-plan.zh-CN.md) | [独立复核](mcp-client-independent-review.zh-CN.md) · [交付报告](mcp-client-delivery-report.zh-CN.md) |
| 扩展装配 | [E0–E3 方案](extensions-implementation-plan.zh-CN.md) · [开发指南](extensions.zh-CN.md) | [ADR](extensions-adr.zh-CN.md) · [交付报告](extensions-delivery-report.zh-CN.md) · [独立复核](extensions-independent-review.zh-CN.md) |
| Plan 与任务 DAG（P0） | [Harness 下一阶段方案与 DeepSeek 执行任务书](plan-dag-harness-implementation-plan.zh-CN.md) | [冻结契约](plans-contract.zh-CN.md) · [分阶段进度](plans-progress.zh-CN.md) · [接入与迁移](plans-integration.zh-CN.md) · [PA01–PA40 验收映射](plans-acceptance-review.zh-CN.md) · [交付报告](plans-delivery-report.zh-CN.md)；不含 TUI/P1/P2 |

[演进路线图](harness-evolution-roadmap.zh-CN.md)顶部汇总当前交付状态，正文保留阶段设计。
