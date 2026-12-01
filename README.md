# Coding Skill Library

AI Coding Agent 从产品定义到上线运营的开发技能库。

## 目的

这是一个为 AI Coding Agent 设计的全项目通用技能库：`00-workflow` 是与平台、行业、形态无关的开发主链，适用于**自研脚本/工具、开源库/CLI、客户端 APP、Web/SaaS 应用、B2B 企业定制源码交付**等任何项目；其余目录按问题域记录长期稳定、可验证的工程规则。

核心设计：**5 步固定主干 + 7 个按真实事实正交触发的条件模块**——项目类别只用来检验覆盖，实际加载哪条规则完全由该项目此刻存在的客观事实决定，未触发的模块零流程税；日常单点小改直接走 `no-pitfall` 的 `General Work`，不强造全套文档。

## 全项目通用工作流流程图

```mermaid
flowchart TD
    START(["新需求 / 变更 / 外部反馈到达"]) --> ROUTE{"是否单点、可逆、已有权威？"}

    ROUTE -->|"是（小修/常规维护）"| GW["No-Pitfall · General Work\n五步判断合在单任务完成\n最小局部证明后结案"]
    GW --> END_GW(["完成 / STOP"])

    ROUTE -->|"否（新项目 / 正式 Stage / 跨边界）"| S1["① Product · 定义结果\n产出：Product-Definition + Product-Atoms\n明确使用方、核心规则、可判定样例与当前成果"]

    subgraph MODS["7 个正交事实触发模块（按真实事实独立开关，未触发零开销）"]
        direction LR
        M1["参与方与交换义务\n(多角色/付费/合同)"]
        M2["发布与曝光隔离\n(Stage ≠ Release)"]
        M3["反馈窗口\n(有约定起止/依赖)"]
        M4["术语与机器契约\n(语义/机器键/表现三层)"]
        M5["独立接手\n(源码/运维移交演练)"]
        M6["交互面\n(UI 与无界面分流)"]
        M7["副作用与受控边界\n(按能力/成本/授权验证)"]
    end

    S1 -.->|"按需触发"| MODS
    S1 --> S2["② Chief Architect · 冻结边界\n产出：Architecture / Engineering Standards / Roadmap / Stage-n Contract\n冻结单一语义权威、领域归属、机器契约与发布依赖"]
    S2 -.->|"若含交互面按需协同"| PMUI["Product Manager / UI Workflow\n(交互流程图 + 视觉文法规格)"]
    S2 --> S3["③ Construction Blueprint · 编译行动\n产出：docs/blueprint/stages/Stage-n.md\n编译真实入口、最薄纵向 Slice、确定性 Task 与 V0/V1/V2 证明"]
    S3 --> S4["④ No-Pitfall · 实现与取证\n按 Ready Work 持续推进；区分内部施工授权与对外发布授权\n局部阻塞不卡独立分支；绑定候选身份产出真实证据"]
    S4 --> S5["⑤ Stage Verifier · 阶段验收\n六维审查 + 冻结 Findings\n判断当前 Stage 约定与直接回归是否成立"]

    S5 -->|"FIX / REPLAN_BLUEPRINT"| REP["临时 Repair Workspace (.workbench/repairs/)\n原 Stage 合同保持只读 → Blueprint Repair Mode 编译\n→ 施工修复 → REPAIR VERIFIED → 一次性 Reconcile"]
    REP --> S5
    S5 -->|"REPLAN_ARCHITECTURE"| S2
    S5 -->|"PRODUCT CHANGE"| S1
    S5 -->|"VERIFICATION BLOCKED"| EV["补充缺失证据 / 交有权方取证"]
    EV --> S5

    S5 -->|"PASS — Stage Review Closed"| NEXT{"是否触发对外发布 / 曝光？"}
    NEXT -->|"否（仅内部阶段）"| CONT{"仍有已授权后续 Stage？"}
    CONT -->|"是"| S3
    CONT -->|"否"| DONE(["Objective 完成 / STOP"])

    NEXT -->|"是（触发发布模块）"| REL["Release Gate（独立于 Stage PASS）\n核验：候选身份 + 依赖闭包 + 验收证据 + 目标范围 + 发布授权\n(未获发布授权仅 PAUSE 本发布，不阻断独立内部 Ready Work)"]
    REL -->|"签发 / 开放 / 部署"| FB{"收到外部 / 客户反馈？"}
    FB -->|"无 / 窗口正常关闭"| CONT
    FB -->|"有反馈（先锁定实际反馈基线）"| FB_ROUTE{"按基线归因分流\n(历史已关闭 Stage 永久只读不回写)"}
    FB_ROUTE -->|"违背原契约的缺陷"| MAINT["新建顺序维护 Stage\n(保护原基线兼容)"]
    FB_ROUTE -->|"词义/口径/规则/接受标准变化"| S1
    FB_ROUTE -->|"公开契约/边界/兼容变化"| S2
    MAINT --> S2
```

> 图例：实线箭头为主控与状态流转；虚线箭头为按真实事实按需触发的模块或协同路径。`Stage PASS`（工程阶段完成）、`Release Gate`（对指定范围发布/开放授权）与外部签收/正式投产资格彼此独立判定。

## 结构

```
├── 00-workflow/            开发主链：product → chief-architect → construction-blueprint → no-pitfall → stage-verifier，及 UI 与 skill 编写
├── 10-governance/          项目纪律与治理
├── 20-ios/                 iOS 平台包
├── 30-data/                数据建模与演进
├── 40-backend/             后端 API 与服务
├── 50-security/            安全与权限
├── 60-testing/             测试策略
├── 70-debugging/           问题定位
├── 80-tooling/             工具链
├── 90-release/             发布流程
├── 100-observability/      可观测性
├── 110-commercial/         商业化
└── 120-ai/                 AI 能力
```

平台包（如 `20-ios`）与其他目录中带平台名的 skill（如 `storekit-*`、`app-store-*`）只在对应平台项目加载；`00-workflow` 与通用域规则对所有项目生效。

每个 skill 遵循统一结构：
```
skill-name/
├── SKILL.md         核心规则
├── references/      参考资料
└── evals/          验证场景
```

## 使用方式

1. **按需加载**：根据当前任务触发相关 skill
2. **增量完善**：遇到新问题时补充对应 skill
3. **持续验证**：用 evals/ 确保规则有效

## Skill 编写原则

参见 `SKILL_AUTHORING_STANDARD.md`

## 当前状态

结构已搭建完成，等待填充具体规则。优先级：

**S 级（优先填充）**
- swift-concurrency
- swiftui-state-management
- database-migrations
- api-backward-compatibility
- debugging-evidence-first
- verification-before-completion

**按实际踩坑逐步完善其他 skill**
