# Product Documents

## Canonical Sources

产品域只有两份长期权威事实：

```text
docs/product/Product-Definition.md
docs/product/Product-Atoms.md
```

不得创建 Product Detail、Feature Spec、Capability Card、Interview Notes、Product Thoughts、Decision Log、Stage Product Detail 或其他平行产品事实源。

## Product Definition Structure

```text
# Product Definition

## 1. Product Core
## 2. Users & Outcomes
## 3. Core Product Loop
## 4. Product Rules
## 5. Business Model
## 6. Market & Competitive Reality
## 7. Capability Map
## 8. Ideal Product State
## 9. Current Minimum Complete Outcome
## 10. Candidate Requirements
## 11. Product Evolution & Architecture-Shaping Considerations
## 12. Product Acceptance Intent
## 13. Open Product Questions
## 14. Handoff to Architecture
```

### 1. Product Core

写明 `Audience: Self-use | External`，并用一句话说明实际使用方与交换义务（如本人自用、内部团队使用、非商业开源、开放市场付费产品、或具名客户定制交付）。

- `Self-use`：只供本人/单主体内部使用，不对外发布或收费。
- `External`：面向外部使用者、开源社区、付费市场或具名客户。

是否展开 §5–6 由真实交换义务与市场决策触发，不按 `External` 字面机械展开。

### 2. Users & Outcomes（多参与方按事实展开）

单人项目写清本人结果即可。当使用人、口径/术语确认人、发布/签收方、源码或运维接手方分属不同主体时，在 §2 明确各自目标与裁决权，避免把不同责任混成“用户”。

### 5–6. Business Model / Market & Competitive Reality

- `Self-use`、内部无交易工具或非商业开源：不适用项标 `Not Applicable — <原因>`，不做无效商业/获客推演；若仍有约定的反馈窗口、维护承诺或分阶段发布预期，记入 §9 / §12。
- 具名委托/合同项目：§5 记录真实采购与交付承诺（分批成果预期、反馈窗口起算与时限口径、支持/成本边界），§6 仅记录客户既有流程/替代方案与影响判断的外部限制，不强造开放市场 TAM。
- 开放市场付费产品：完整覆盖商业闭环与市场现实。
- 当受众或交换义务发生变化时，补齐新触发的章节后再 Handoff。

### 9. Current Minimum Complete Outcome

包括：Outcome、Primary Actors、Core Journey、Must-Have Capabilities、Current Requirements、Required Product Rules / Failure Semantics、Visible Result、Completion Boundary（含当前成果适用用途，如样板核验 vs 正式生产，以及若存在接手承诺时的可维护意图）、Explicitly Not Current，以及需要时的 Product Priority / Relationships。

### 12. Product Acceptance Intent

写清可观察的接受条件；若存在独立接手（如源码移交、跨团队维护或贡献者自助修改）或外部环境/签收要求，在此声明可判定的接受意图（不在此定义机器 schema 或运维操作步骤）。

### 10. Candidate Requirements

```text
Requirement-n

Requirement:
Product Rationale:
Related Outcome / Rule:
Horizon: Current | Near | Future
Product Priority:
Architecture-Shaping: Yes | No
```

### 14. Handoff to Architecture

只做 consumer-aware index，不复制 Atom Statement：

```text
Audience: Self-use | External

Current Minimum Complete Outcome:
...

Current Requirements:
- Requirement-n

Product Priority / Relationships:
- ...

Relevant Product Atoms:
- Requirement-n → Atom-n, Atom-n

Explicitly Not Current:
- ...

Architecture-Shaping Future:
- ...

Open Product Questions:
- ...
```

## Product Atoms Structure

推荐：

```text
# Product Atoms

## Product-wide Rules

### Atom-1
...

## Requirement-7 — <name>

### Atom-42
...

Representative Example:
...
```

按稳定产品语义归类，不按聊天时间顺序。

## Ownership & Write Routing

同一事实只有一个权威表达：Definition-level conclusion 由 Definition 拥有；Atoms 只保存更具体、不可丢失且不能从 Definition 稳定重建的子事实。不要在两处复制同一句话。

- **Definition**：Product Core、Users & Outcomes、Product Loop、Product Rule、Business Model、Capability Map、Ideal State、Current MCO、Requirement、Product Evolution、Acceptance Intent、Architecture Handoff。
- **Atoms**：过于具体而不适合 Definition，但丢失会让后续语义、实施或验收出现歧义的信息。
- **Discard**：思考过程、被否定路线、研究流水账、临时脑暴、普通实现 / UI 参数、可由现有规则稳定重建的信息。

## Deletion

事实被推翻时，直接删除 / 改写旧 Statement、Example 和关系引用；不追加 superseded、old version 或 revision history。历史由版本库承担，不由当前事实文档承担。
