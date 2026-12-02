# Verification Budget

本文件是验证分层（对齐 [SKILL_AUTHORING_STANDARD.md](../../../SKILL_AUTHORING_STANDARD.md) 表四唯一权威 `V0 / V1 / V2`）、Live Uncertainty 与验收 Authority 的唯一详细 owner，目标是同时防止验证不足和验证过度。

## V0（Task · 局部快速证明）

目标：快速发现当前改动的局部错误。候选手段包括 focused compile、lint/typecheck、focused unit test、schema/structure validation、narrow deterministic command，以及本地确定性护栏 `python3 <SKILL_DIR>/scripts/pitfall_guard.py diff-audit`。

它们不是固定 checklist；只在仍存在会改变下一步行动的 Live Uncertainty 时执行。已有等价证据且实现未变化时不重复。

优先使用当前环境最便宜、足以证明该不确定性的证据。是否由 Agent 直接执行编译/测试，按「工具可访问性、执行成本、副作用与当前授权」判定：获授权且可运行的机械检查由 Agent 直接完成；若构建/单测成本明显超出局部预算，优先静态/结构检查并复用增量构建状态，在最早有意义的 V1 / V2 聚合；只有 Agent 确实无法访问的物理真机、外部受控环境或主观感知才交对应 Human / External Authority，并在收口给出“测什么 / 看到什么算过”的最短清单。

## V1（Slice · 真实能力路径）

目标：证明一个真实能力路径成立。按需要覆盖 real DB/persistence、sandbox service、UI→backend→state、migration exercise、remote sink、permission path 或 relevant integration test。

同一真实边界首次建立或发生重大变化时证明即可，不要求每个 Task 重复。

## V2（Stage · 阶段结果与直接回归）

目标：证明 `Stage Outcome + Direct Regression + Hands-on path + Stage-level operational evidence` 成立；若上游条件模块触发了产物回读（Artifact Readback）或独立接手演练（Handover Drill），在此层按合同取证。

同一事实只在最便宜且足够的层级证明一次；验收清单第一行 **MUST** 先核对系统最基础不变量（#41）。

## 强制即时风险

钱/数量正确性、数据库迁移、权限/可见性在相关改动附近验证，不全部拖到 V2 尾部。

## 证据边界与候选身份

- **候选身份绑定（MUST）**：每条有效证据须绑定对应候选身份（commit SHA / 构建标识 / 规则版本），不可拿旧版本的绿灯冒充新改动已验证。
- **真实边界与标尺诚实（MUST）**：Mock / fake / stub 只证明对应局部逻辑（#17）；执行验证不得改弱断言或放宽检查（#45），不得吞掉非零退出码或把 `0 passed` 空跑绿灯记为 `Verified`（#46）；子代理汇报须独立抽检真实 diff 与输出后再入账（#47）。
- **机械自检（SHOULD）**：交付或 checkpoint 前可运行 `python3 <SKILL_DIR>/scripts/pitfall_guard.py evidence-check --file <report.md>`，自动排查口头模糊宣称与 `PASS` + `Failed` 自相矛盾。

## Live Uncertainty Gate

新增验证前回答：

1. 当前具体未知是什么？
2. 失败会改变什么行动？
3. 是否已有等价证据？

没有活的不确定性就不新增验证。

## Stop Rule

当前授权层级的 Outcome 已实现、证据充分、无 blocker、diff 可解释时，停止该层级验证。继续测试或扩大检查需要新的 Trigger；随后是否继续施工由 [./execution-continuity.md](./execution-continuity.md) 决定。

## Authority Boundary

机器可证明的由 Agent 证明；审美、主观体验、真机感知或 Agent 无法访问的外部事项交对应 Human / External Authority。Agent 不模拟证据、不越权宣布 PASS，也不把可机械验证事项无理由推给 Human。
