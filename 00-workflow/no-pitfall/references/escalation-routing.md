# Escalation Routing

施工遇到问题按“谁拥有决定权”路由，不按谁最方便回答路由。

## 角色权责路由

### Construction Blueprint（`construction-blueprint`）
施工拆分、`Task-n` / `Slice-n` 顺序、文件/symbol 落点、`Reasoning` 档位不足导致 `BLOCKED`、`Write Surface` 冲突，以及 Execution Contract 与 Repository Reality 的施工级冲突。

### Product（`product`）
产品语义或 Product Definition（`Atom-n` / `Requirement-n`）：actor、ownership、permission/visibility、state/lifecycle、irreversible behavior、business rule、visible failure/recovery、acceptance outcome、external product promise 等。若 Product Definition 本身改变，由 `product` 更新后再交 `chief-architect` 重新裁决。

### Product Manager（`product-manager`）
交互跳转拓扑、页面/屏幕归属、信息架构与多页面流转约束冲突。

### UI Workflow（`ui-workflow`）
视觉文法、设计 token、组件原语契约、样式漂移与单屏运行态视觉门禁冲突。

### Chief Architect（`chief-architect`）
Stage Scope / Exit / Acceptance、`Decision-n`、module/interface semantics、data ownership/consistency、transaction、security boundary、provider/stack、migration/compatibility 等架构决定。

**两次修复升级铁律（MUST）**：同一根因的问题已修复两次仍未解决或换处再现 → 立即停止第三轮修复并路由 `chief-architect`；反复出现说明 owner / authority / 概念映射有误，继续局部打补丁只会扩散。

### 当前施工层
普通代码组织、现有 convention、测试放置，以及不改变产品/交互/视觉/架构语义的低成本可逆实现选择。

## Verification / Acceptance Authority

机械可验证 → Agent；审美/主观体验/不可访问硬件感知 → Human（若项目如此定义）；Agent 无法访问的外部系统、对外发布/曝光审批或外部签收 → 对应 External Authority / Human。

不为了获取自己没有的确定性而模拟、反复截图、重复测试或推断式验收。

## Post-Release / External Feedback

收到来自已发布版本或接收方衍生环境的反馈时，先核对实际反馈基线（版本号/候选身份与现场改动；历史已关闭 Stage 永久只读不回写）：违背原版契约 → 走合法修复或新建维护 Stage；改变产品语义/口径/接受标准 → `product`；改变公开契约/兼容边界 → `chief-architect`；仅缺发包或曝光批准 → 对应发布授权方。

## 向用户提问与汇报口径

- **何时问用户**：仅当遇到需要用户主观产品/商业/审美裁决、不可逆/发布/合入授权、或无合法自主路径的 `Global Blocker` 时才暂停提问；FULL AUTO 下凡可由已授权上游 Skill 解除的决策 **MUST** 自动路由，不重复征求同一授权。
- **怎么让用户确认（#44）**：用大白话说明「在现有哪一处改什么、不新建什么」及核心取舍，禁止把内部代码结构选项甩给用户兜底。
- **怎么汇报（#24, #34）**：只给最短事实清单，明确区分 `Verified | Failed | Not Run | Environment Blocked | Inferred`，列清已验证结果、未验证/阻塞项与下一步；需要人工验收时只给最短检查步骤和通过标准。
