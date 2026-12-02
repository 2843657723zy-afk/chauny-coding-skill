# Blueprint Mode

当存在有效 Execution Contract（或进入 Stage Verifier 触发的 Repair Mode）时，与 `construction-blueprint` 配套使用。

## Authority

施工权威链：`Stage-n Contract → Execution Contract → Repository Reality`。

Product Definition（`Atom-n` / `Requirement-n`）与 Architecture（`Decision-n`）仍是更高层语义权威；施工 Agent **MUST NOT** 绕过 Execution Contract 自行重规划。运行时持续授权、`Execution Horizon` 与 `CONTINUE / ROUTE / PAUSE / STOP` 统一见 [./execution-continuity.md](./execution-continuity.md)。

## Blueprint 移交硬约束

施工 Agent **MUST** 消费 Execution Contract 中声明的以下三项约束：

1. **Reasoning 上限**：按合同声明的 `Reasoning: Low | Medium` 执行；若在该档位下不足以确定正确实现，**MUST** 标记 `BLOCKED` 并回 `construction-blueprint` 补齐规划，**MUST NOT** 自行升档至 `High` 硬猜施工。
2. **Delegation 边界**：默认在 Root 执行；仅当合同明确声明 `Delegation` 时才派发子代理，子代理 **MUST NOT** 递归派发，且必须遵守第 47 条写边界隔离与独立抽检。
3. **Parallel Work 与写边界**：读取合同的 `Parallel Work Recommendation` 与 `Write Surface`；并行分支须保持文件/worktree 写边界互不重叠，各自完成独立 proof 与 commit boundary。

## Task Loop（V0）

每个 Ready `Task-n`：

1. 读取 Task、精确落点、`Write Surface`、prerequisites、Preservation / Direct Regression、Operational Obligations（含已触发的错误码注册表/禁内联文案等上游标准）与 V0 Verification。
2. 检查真实仓库、caller、data/state flow、side effect、tests、generated source、config 与 relevant external boundary。
3. 只做当前 Task 授权变化，不偷做未来 Scope；新增任何 symbol / type / file / module 前按第 39 条先查现有实现。
4. 按 [./verification-budget.md](./verification-budget.md) 消除当前 Live Uncertainty，并按需运行 `python3 <SKILL_DIR>/scripts/pitfall_guard.py diff-audit` 核验范围与安全门禁。
5. 保存绑定候选身份的真实证据：`Verified | Failed | Not Run | Environment Blocked | Inferred`；新增代码时同时交付实际 `Reused / New / Why New`。
6. 满足 Task Exit 后更新依赖图与 Ready Work；授权仍有效时继续，不默认返回用户。

验证失败先定位当前改动、环境或既有问题，不通过扩大 Scope、篡改测试（#45）或无界重试（#22）推进。

## Repair Execution Mode

当 `stage-verifier` 输出 `FIX` / `REPLAN_BLUEPRINT` 并由 `construction-blueprint` Repair Mode 编译出修复合同时：

- **工作区隔离（MUST）**：仅读取 `.workbench/repairs/Stage-<N>/Repair-Execution.md` 并把修复证据写入 `.workbench/repairs/Stage-<N>/Repair-Evidence.md`；**原 canonical Stage 文档在修复期间永久 `READ ONLY`**，禁止直接回写。
- **问题编号追踪（MUST）**：每条修复动作须精确绑定冻结的 `F-xx` / `REGRESSION-XX` 编号，不借修复夹带新需求或扩大 Scope。
- **停工边界（MUST）**：进入 `REPAIR VERIFIED` 后立即停止代码施工，交由 `stage-verifier` 一次性 Reconcile，禁止在验证通过后继续修改代码。

## Slice Gate（V1）与远端边界

证明一个真实能力路径已经连接成立；按实际变化验证 real UI/client、persistence、API/service、sandbox provider、migration、permission 或 Operational Obligation evidence，避免 mock 冒充真实边界（#17）。

Task 完成默认只做本地选择性提交（#48），不自动触发或等待远程 CI；向共享远端推送属于显式边界动作——须先确认目标不是受保护合并分支、仓库存在受权远端且推送不会绕过发布授权触发自动部署或对外曝光；满足条件时再在 Slice 收口推送到明确功能/审核分支。

## Stage Gate（V2）与 Release Gate

V2 证明：`Stage Outcome + Preservation + Direct Regression + 适用 Operational Obligations + Hands-on Acceptance`（含条件触发的产物回读 / 独立移交演练）成立；基础不变量核对位于验收清单第一行（#41）。

`Stage PASS` 仅代表工程阶段完成，**不等同于 `Release Gate` 通过或对外发布授权**；对外发布/曝光须独立核验 `候选身份 + 依赖闭包 + 验收证据 + 目标范围 + 发布授权`（详见 [./execution-continuity.md](./execution-continuity.md)）。

## Contract Drift

Execution Contract 与 Repository Reality 冲突时，按 [./escalation-routing.md](./escalation-routing.md) 路由（施工 Agent 不“顺手修正”上游设计）。
