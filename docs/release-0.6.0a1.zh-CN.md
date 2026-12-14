# 0.6.0a1 候选与发行记录

日期：2026-12-14，Asia/Shanghai。状态：**本地候选门禁已通过；GitHub/PyPI 发布结果待补**。
基线：`0.5.0a1`（源码 `c6f8dca`，已在 PyPI）。本轮新增可选 goal 原语，版本升为
`0.6.0a1`，保持 Alpha。旧版本的标签、制品与验证记录保留原归属。

## 功能与修复

- 新增 `yanxu_harness.goals`：每会话一个持久目标，状态为
  `active/paused/completed/blocked/cancelled`；控制版本 CAS、请求幂等、追加审计事件。
- 有界轮次驱动：每轮调用现有 `DefaultHarness.start`，不新增第二模型循环、后台线程或第二份
  操作账本。`begin_round` 先持久化再派发；`settle_round` 只接受终态运行；挂起/缺失运行保持
  open round 并停止驱动。
- `MemoryGoalStore` 与 `SqliteGoalStore`：独立 schema、live 唯一、只读拒绝、未知版本拒绝。
- 参考工具 `create_goal/get_goal/update_goal` 与 `GoalControlPolicy`；工具身份来自
  `RunContext`，拒绝以显式 `FAILED` 结果返回。
- 离线两轮示例 `examples/21_goal_rounds.py`，以及契约、存储、服务、工具、驱动与崩溃恢复测试。
- 既有 Run/Task/Plan 持久格式未变；不导入 `goals` 的部署行为与上一版本一致。

契约入口：[Goal 控制面契约](goals-contract.zh-CN.md)、[实施计划](goals-implementation-plan.zh-CN.md)。

## 升级和持久化边界

| 范围 | 当前格式 / 开启方式 | 升级行为 |
| --- | --- | --- |
| Goal 记录 | schema 1；导入 `yanxu_harness.goals` 并显式使用 | 未知版本拒绝；无旧格式迁移 |
| Goal 控制存储 | schema 1；`SqliteGoalStore` 独立文件或宿主实现 `GoalStore` | 只读不建表/不迁移；未知版本拒绝 |
| 原 Run / Task / Plan | 原有入口与格式不变 | 不启用 goals 时无变化 |
| Goal 工具 | `WRITE`/`READ`，走既有 `ToolGateway` | 部署需显式暴露；策略决定是否审批 |

启用 goals 前由宿主决定是否备份目标数据库；回退旧 wheel 时旧运行时不会读取该文件。
目标数据库与 Run 存储不是同一事务；需要同事务的宿主应实现 `GoalStore` 端口。

## 发行门禁

1. `pyproject.toml` 与 `yanxu_harness.__version__` 同为 `0.6.0a1`；CHANGELOG、README、公开契约与
   源码快照一致。
2. `python -m pytest -q tests` 全绿。
3. `python scripts/ci_check.py --prepare-wheelhouse build-wheelhouse`（唯一联网步骤）与
   `python scripts/ci_check.py --offline --wheelhouse build-wheelhouse` 全绿。
4. `python scripts/verify_release.py --offline --wheelhouse build-wheelhouse --out build/release-0.6.0a1`
   产出 wheel/sdist、`SHA256SUMS` 与验证报告；wheel/sdist 各自树外安装、复制套件与示例通过。
5. 提交并推送 `main`，创建 `v0.6.0a1` 预发布 Release；`publish to PyPI` 工作流成功。
6. 从正式 PyPI 在无缓存新环境安装精确版本，核对版本与导入来源，运行示例 21。

## 本地候选结果（2026-12-14）

环境：macOS arm64，CPython 3.12.13，仓库 `.venv`。本轮结果属于源码检出的本地候选，
不是已上架制品；GitHub Release 工作流会从标签源码重新构建，最终 PyPI 字节与摘要以工作流
产物为准。

| 检查 | 实际结果 |
| --- | --- |
| 源码全量 | `.venv/bin/python -m pytest -q tests` → **1852 passed, 22 skipped in 113.56s** |
| 离线 CI | `.venv/bin/python scripts/ci_check.py --offline --wheelhouse build-wheelhouse` → **6 steps, failed: none**；wheel 安装为 `yanxu-harness-0.6.0a1` |
| 发行验证 | `.venv/bin/python scripts/verify_release.py --offline --wheelhouse build-wheelhouse --out build/release-0.6.0a1` → wheel/sdist 各自树外安装；sdist 复制套件 **1925 passed, 30 skipped**；示例 01–21 全部 OK |
| Goal 组 | 契约、存储、服务、工具、驱动、崩溃恢复与示例 **56 passed** |
| 本地 wheel | `yanxu_harness-0.6.0a1-py3-none-any.whl`，sha256 `e17f3a8e3340d5c6f8852431cbc393a8e88aa1f177d519a3e4ad8e315328586b`（候选，不是 PyPI 字节） |
| 本地 sdist | `yanxu_harness-0.6.0a1.tar.gz`，sha256 `5b45d54591b78059e99e9776dddf3ce231276d969d2ded85f587281a824322fa`（候选） |

## 发布结果

待补：GitHub `v0.6.0a1` 预发布、`publish to PyPI` 工作流结果、PyPI 实际 wheel/sdist 摘要与
全新虚拟环境安装验证。
