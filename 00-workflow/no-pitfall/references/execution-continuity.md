# Execution Continuity

本文件是持续执行机制的唯一详细 owner，解决“局部完成被误判成整个施工结束”与“长上下文压缩后丢失边界”。

核心模型：

`Active User Directive + Autonomy Mode + Execution Horizon + Standing Authorization + Ready Work + Autonomous Continuation Judgment + Global Blocker`

## Active User Directive

每次开始、恢复或**上下文压缩（Compaction / Truncation）后**，**MUST** 先从权威源（原始用户指令、冻结契约、真实工作树）恢复：

```text
Authorized Objective:
Autonomy Mode: NORMAL | FULL
Execution Horizon: TASK | SLICE | STAGE | CONTINUOUS
Stop / Pause Boundary:
```

- **Compaction 重锚原则（MUST）**：上下文自动压缩摘要属于有损线索，**MUST NOT** 当作事实、范围或禁止边界的 SoT；压缩恢复后须重新核对只读目录、禁止合并/推送边界与 `Authorized Objective`，再继续施工。
- 用户命令决定目标与自动化力度；`Execution Horizon` 只帮助解释目标，不能反向覆盖明确命令。

### FULL AUTO

目标未完成时默认寻找合法推进路径。可以选择下一 Ready Work、在 Local Blocker 时切换分支、做已冻结边界内的低成本机械实现选择，并调用 `product` / `product-manager` / `ui-workflow` / `chief-architect` / `construction-blueprint` / `stage-verifier` / Repair Mode 等已有能力。直接施工受阻但这些能力可在现有授权内解除时，自动路由，不重复征求同一授权。

**内部施工授权与对外发布授权分开核验（Release Gate）**：`Stage PASS` 不等同于对外发布或合并授权。对外发布、灰度曝光、客户可见推送或合并目标分支须独立核验 `候选身份 + 依赖闭包 + 验收证据 + 目标范围 + 发布授权`；缺少发布授权或等待外部反馈窗口关闭，仅构成依赖该动作的 `Local Blocker`，所有独立且已获授权的内部 Ready Work 照常继续，绝不因外部等待卡死会话，也绝不擅自外发或越权合入（#14）。

只有 Human 主观决定、Agent 无法执行的外部动作、真正 Global Blocker、无法调用所需上游能力，或用户明确停止，才合法 PAUSE / STOP。

## Execution Horizon

> 命名说明：本 Skill 统一使用全称 `Execution Horizon`（执行粒度），与 `product` / `chief-architect` 中的规划时间视野（`Current | Near | Future`）区分，不裸写 `Horizon`。

- `TASK`：只完成明确 Task。
- `SLICE`：完成 Current Slice + V1 Slice Gate。
- `STAGE`：完成 Current Stage + V2 Stage Gate。
- `CONTINUOUS`：连续推进所有已冻结、合法、可执行的工作；下一 Stage 已冻结且 Blueprint READY 时继续，需要可调用上游能力时路由继续。

`Execution Horizon` 不授权未冻结 Scope，也不得把用户更高层目标保守缩成 `TASK`。

## Standing Authorization

“继续执行 / 一直做下去 / 不要每个 Task 停 / 把 Stage 做完 / 按蓝图全部继续 / 除非真正阻塞”等表达形成 Standing Authorization，其生命周期由 `Authorized Objective` / `Execution Horizon` 决定。

Task、Slice、Stage、commit、CI、局部修复或 checkpoint 完成不会自动消费仍有效的上层授权。

## Execution Loop

```text
Resolve Directive / Execution Horizon (re-anchor after compaction)
→ Compute Ready Work
→ Execute one Task
→ Local Proof / Exit
→ Recompute Ready Work
→ Continue
```

Task blocked 时：记录 Local Blocker → 重算 Ready Work；有其他合法 Ready Work 就继续。只有当前 `Execution Horizon` 内无任何合法 Ready Work，且剩余工作都依赖 blocker 或必须外部 Authority 解除，才是 Global Blocker。

## Ready Work

Ready Work 必须同时满足：

- 属于当前 `Authorized Objective` / `Execution Horizon`。
- 已有冻结 Stage / Blueprint 授权（若该模式要求）。
- prerequisites 满足，且不存在未解决的 `Write Surface` 并行冲突（#45）。
- 没有未决 Product / Architecture choice。
- Repository Reality 允许施工。

选择时优先当前 Slice 的 Ready Task，其次 V1 Slice Gate、后续已解锁 Slice、V2 Stage Gate、`Execution Horizon` 允许的下一已冻结 Stage；没有直接 Ready Work 时再检查可授权路由或当前 authority 内 replan。

## Autonomous Continuation Judgment

每个 checkpoint（Task Exit、Slice/Stage Gate、repair/commit/CI complete、Local Blocker）按顺序判断：

```text
Authorized Objective complete?
├─ YES → STOP
└─ NO
   ↓
Valid autonomous progress exists?
├─ YES → CONTINUE
└─ NO
   ↓
Authorized Skill / planning layer can resolve?
├─ YES → ROUTE + CONTINUE
└─ NO
   ↓
Human / External Authority required?
├─ YES → PAUSE
└─ NO → REPLAN within current authority, then continue
```

- **单角色 STOP 与会话 STOP 区分**：上游单角色 Skill（如 `stage-verifier` 审查收口或 `construction-blueprint` Planning Stop）的局部 `STOP` 仅结束该角色本轮产出，不自动结束外层会话；会话是否终止仍由 `Authorized Objective` 判定。
- FULL AUTO 下存在 `CONTINUE` 或 `ROUTE + CONTINUE` 时，**MUST NOT** 选择 `PAUSE / STOP`。

## 合法 STOP / PAUSE

`STOP` 只有：`Authorized Objective` 真正完成；或用户明确 STOP / 改变命令。

`PAUSE` 只有：Global Blocker 且无其他路径；必须 Human / External Authority 做不可代理动作；必须用户做产品/商业/审美等主观裁决；或继续需要上游能力但当前 Agent / orchestrator 确实无法调用。

FULL AUTO 的 PAUSE 应说明：

```text
Authorized Objective still incomplete because:
Why no autonomous path remains:
Required external / human action:
Resume condition:
```

## Checkpoint

长任务可汇报：

```text
Active Directive:
Authorized Objective:
Autonomy Mode:
Execution Horizon:
Completed:
Current:
Blocked:
Next Ready:
```

Checkpoint 默认下一动作是继续，不以“如需继续请告诉我”消费 Standing Authorization。
