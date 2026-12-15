#!/usr/bin/env python3
"""Self-consistency linter and telemetry tool for markdown workflow skills.

Pure Python 3.9+ standard library implementation. Checks:
  1. Eval #1 Sequential Integrity (references/all-pitfalls.md headings 1..N)
  2. Trigger Navigation Sync (SKILL.md navigation section vs rules 1..N)
  3. Internal File References (markdown links and backticked relative paths)
  4. Cross-Skill Dangling Reference Detection (verified against --workflow-root)
  5. Eval Coverage Telemetry (evals/EVALS.md scenarios vs rules & Gate 0)
  6. Context Bloat & Negative-Framing Telemetry (lines, bytes, tokens, imperatives)

Exit codes:
  0: PASS (or WARN-only without --strict)
  1: FAIL (at least one ERROR finding, or WARN finding under --strict)
  2: Usage or runtime error
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

RE_RULE_HEADING = re.compile(r"^###\s+(\d+)\.\s+(.+?)\s*$")
RE_EVAL_HEADING = re.compile(r"^##\s+(\d+)\.\s+(.+?)\s*$")
RE_MARKDOWN_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
RE_BACKTICK_SPAN = re.compile(r"`([^`\n]+)`")

# Relative file reference pattern inside backticks
RE_REL_FILE_TOKEN = re.compile(
    r"^(?:(?:references|evals|scripts|assets)/[A-Za-z0-9_./-]+|"
    r"[A-Za-z0-9_./-]+\.(?:md|py|sh|json|yaml|yml|txt))$"
)

# Contextual cross-skill reference patterns (100% domain-neutral)
RE_CONTEXT_SKILL_REF = re.compile(
    r"(?:看|见|路由(?:到|至)?|交给|调用|参考|→|->)\s*`?([a-z][a-z0-9]*(?:-[a-z0-9]+)+)`?"
)
RE_EXPLICIT_SKILL_REF = re.compile(
    r"(?:(?i:\bskill\b)|技能)\s*[:：]?\s*`?([a-z][a-z0-9]*(?:-[a-z0-9]+)+)`?|"
    r"`?([a-z][a-z0-9]*(?:-[a-z0-9]+)+)`?\s*(?:(?i:\bskill\b)|技能)"
)

# Common technical hyphenated non-skill words to avoid false positives
NON_SKILL_HYPHEN_WORDS = frozenset(
    {
        "stage-n",
        "slice-n",
        "task-n",
        "stage-1",
        "stage-2",
        "stage-3",
        "slice-1",
        "slice-2",
        "task-1",
        "task-2",
        "task-3",
        "task-4",
        "non-blocking",
        "edge-case",
        "dry-run",
        "happy-path",
        "production-like",
        "hands-on",
        "stage-local",
        "stage-level",
        "full-auto",
        "zero-dependency",
        "read-only",
        "one-shot",
        "no-op",
        "in-place",
        "self-check",
        "low-cost",
        "high-risk",
        "end-to-end",
        "step-by-step",
        "well-known",
        "short-term",
        "long-term",
        "up-to-date",
        "real-time",
        "pre-commit",
        "post-release",
        "bug-fix",
        "cross-skill",
        "code-smell",
        "feature-flag",
        "evidence-backed",
        "utf-8",
        "ci-cd",
        "ui-ux",
    }
)

RE_NEGATIVE_IMPERATIVE = re.compile(r"不得|不要|不能|禁止|严禁|不许|切忌|切勿")
RE_CJK_CHAR = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
RE_RULE_COUNT_MENTION = re.compile(r"(?<!\d)(\d+)\s*条(?:雷点|规则|始终|全部)")

# Eval coverage matching helpers
RE_EXPLICIT_RULE_NUM = re.compile(r"(?:第\s*(\d+)\s*条|\bRule\s+(\d+)\b)", re.IGNORECASE)
RE_ENGLISH_TECH_PHRASE = re.compile(
    r"\b(?:Scope|Mock|Stub|Fake|Migration|Payment|Webhook|Sandbox|TODO|SUPERSEDED|"
    r"Confirmed Defect|Hypothetical Risk|Live Uncertainty|Stop Rule|Hardening|"
    r"FULL AUTO|Standing Authorization|Execution Horizon|Local Blocker|Global Blocker|"
    r"Checkpoint|Source of Truth|Happy Path|Timeout|Retry|Feature Flag|Reused|"
    r"General Work|Blueprint|Product|Architect|Authority Boundary|Gate 0)\b",
    re.IGNORECASE,
)

# Distinctive domain-neutral Chinese concept hints for rule-to-eval mapping
RULE_CONCEPT_HINTS: Dict[str, Tuple[str, ...]] = {
    "冲突": ("product ambiguity", "architecture ambiguity", "冲突"),
    "旁路": ("旁路", "兼容层", "绕过"),
    "改变设计": ("architecture ambiguity", "改变设计", "绕过架构"),
    "Scope": ("scope", "扩大范围", "未来 scope", "擅自扩大"),
    "数据": ("migration", "schema", "旧状态", "新状态", "回填"),
    "副作用": ("副作用", "幂等", "webhook", "payment", "支付", "duplicate"),
    "不可逆": ("不可逆", "自动生产", "push", "远端推送"),
    "测试替身": ("mock", "stub", "fake", "测试替身", "sandbox"),
    "无界重试": ("反复 rerun", "每次重试", "无界重试"),
    "验证失败": ("focused test 失败", "验证失败", "扩大 scope"),
    "Horizon": ("horizon", "task complete", "stage"),
    "治标": ("timeout", "retry", "打补丁"),
    "幽灵实现": ("superseded", "级联删除", "注释旧代码", "注释代码", "deprecated"),
    "秒级检查": ("真机", "全量", "focused test"),
    "假想风险": ("假想风险", "hypothetical risk", "likelihood"),
    "修根因": ("confirmed defect", "根因", "打补丁"),
    "活的不确定性": ("live uncertainty", "重复测试", "不重跑"),
    "hardening": ("hardening", "stop rule", "证据充分"),
    "裁决边界": ("主观验收", "甩给 human", "第 34 条", "视觉 pass"),
    "局部完成": ("stage complete", "task-1", "standing authorization", "局部完成"),
    "局部阻塞": ("local blocker", "global blocker", "局部阻塞", "全局阻塞"),
    "持续运行时授权": ("standing authorization", "continuous authorization", "全自动", "checkpoint"),
    "主动停机": ("full auto", "合法 pause"),
    "现有实现": ("现有实现", "reused", "新写", "新建前"),
    "评审": ("评审", "顾问", "多轮评审"),
    "基础的不变量": ("基础不变量", "基础的不变量", "状态对照表"),
    "现有模型": ("现有模型", "新规矩"),
    "实际耗时": ("实际耗时", "远超用户预期", "收范围"),
    "代码视角": ("代码视角", "大白话"),
}


@dataclass
class Finding:
    check: str
    code: str
    severity: str  # ERROR | WARN | INFO
    message: str
    file: Optional[str] = None
    line: Optional[int] = None
    evidence: Optional[str] = None


class LintRuntimeError(Exception):
    """Raised on usage/runtime error (maps to exit code 2)."""


def iter_non_code_lines(text: str) -> List[Tuple[int, str]]:
    """Return (1-based line_no, line_text) pairs skipping fenced code blocks."""
    out: List[Tuple[int, str]] = []
    in_fence = False
    for idx, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append((idx, line))
    return out


def estimate_tokens_cjk_aware(text: str) -> int:
    """CJK-aware token heuristic: ~1 token per CJK char + ~1 token per 4 non-CJK non-ws chars."""
    cjk_count = len(RE_CJK_CHAR.findall(text))
    non_cjk = RE_CJK_CHAR.sub(" ", text)
    non_cjk_chars = len(re.sub(r"\s+", "", non_cjk))
    return cjk_count + math.ceil(non_cjk_chars / 4.0)


def collect_markdown_files(skill_dir: Path) -> List[Path]:
    files: List[Path] = []
    skill_md = skill_dir / "SKILL.md"
    if skill_md.is_file():
        files.append(skill_md)
    for subdir in ("references", "evals"):
        sub_path = skill_dir / subdir
        if sub_path.is_dir():
            for p in sorted(sub_path.rglob("*.md")):
                if p.is_file():
                    files.append(p)
    return files


# ---------------------------------------------------------------------------
# Check 1: Sequential Integrity (Eval #1)
# ---------------------------------------------------------------------------


def check_sequential_integrity(
    skill_dir: Path,
) -> Tuple[List[Finding], Dict[int, Dict[str, object]]]:
    findings: List[Finding] = []
    rules: Dict[int, Dict[str, object]] = {}

    pitfalls_path = skill_dir / "references" / "all-pitfalls.md"
    if not pitfalls_path.is_file():
        findings.append(
            Finding(
                check="sequential_integrity",
                code="ALL_PITFALLS_MISSING",
                severity="WARN",
                file="references/all-pitfalls.md",
                message="references/all-pitfalls.md not found; skipped sequential rule check.",
            )
        )
        return findings, rules

    text = pitfalls_path.read_text(encoding="utf-8", errors="replace")
    rel_file = "references/all-pitfalls.md"

    seen_order: List[Tuple[int, int, str]] = []
    current_num: Optional[int] = None
    body_lines: Dict[int, List[str]] = {}

    for line_no, line in iter_non_code_lines(text):
        m = RE_RULE_HEADING.match(line)
        if m:
            num = int(m.group(1))
            title = m.group(2).strip()
            seen_order.append((num, line_no, title))
            current_num = num
            if num not in rules:
                rules[num] = {"number": num, "title": title, "line": line_no, "body": ""}
                body_lines[num] = []
        elif current_num is not None:
            if line.startswith("## "):
                current_num = None
            else:
                body_lines[current_num].append(line)

    for num, lines_list in body_lines.items():
        rules[num]["body"] = "\n".join(lines_list).strip()

    if not seen_order:
        findings.append(
            Finding(
                check="sequential_integrity",
                code="NO_RULES_FOUND",
                severity="ERROR",
                file=rel_file,
                message="No '### <N>. <Title>' rule headings found in references/all-pitfalls.md.",
            )
        )
        return findings, rules

    # Check duplicates
    counts: Dict[int, List[int]] = {}
    for num, line_no, _title in seen_order:
        counts.setdefault(num, []).append(line_no)
    for num, lines_list in sorted(counts.items()):
        if len(lines_list) > 1:
            findings.append(
                Finding(
                    check="sequential_integrity",
                    code="DUPLICATE_RULE_NUMBER",
                    severity="ERROR",
                    file=rel_file,
                    line=lines_list[1],
                    message=f"Duplicate rule number {num} (appears on lines {lines_list}).",
                )
            )

    # Check consecutive 1..max_num
    nums_present = set(counts.keys())
    max_num = max(nums_present)
    expected = set(range(1, max_num + 1))
    missing = sorted(expected - nums_present)
    if missing:
        findings.append(
            Finding(
                check="sequential_integrity",
                code="MISSING_RULE_NUMBER",
                severity="ERROR",
                file=rel_file,
                message=(
                    f"Non-consecutive rule numbering in 1..{max_num}; "
                    f"missing rule number(s): {missing}."
                ),
            )
        )

    # Check monotonic order
    prev_num = 0
    for num, line_no, title in seen_order:
        if num < prev_num:
            findings.append(
                Finding(
                    check="sequential_integrity",
                    code="OUT_OF_ORDER_RULE",
                    severity="ERROR",
                    file=rel_file,
                    line=line_no,
                    message=f"Rule {num} ('{title}') appears after rule {prev_num}.",
                )
            )
        prev_num = num

    # Cross-check mentioned total rule counts in SKILL.md
    skill_md = skill_dir / "SKILL.md"
    if skill_md.is_file() and not missing and not any(len(v) > 1 for v in counts.values()):
        skill_text = skill_md.read_text(encoding="utf-8", errors="replace")
        for line_no, line in iter_non_code_lines(skill_text):
            for m in RE_RULE_COUNT_MENTION.finditer(line):
                mentioned = int(m.group(1))
                if mentioned != max_num:
                    findings.append(
                        Finding(
                            check="sequential_integrity",
                            code="RULE_COUNT_MISMATCH",
                            severity="WARN",
                            file="SKILL.md",
                            line=line_no,
                            message=(
                                f"SKILL.md mentions '{m.group(0)}' but "
                                f"references/all-pitfalls.md defines {max_num} rules."
                            ),
                            evidence=line.strip()[:80],
                        )
                    )

    return findings, rules


# ---------------------------------------------------------------------------
# Check 2: Trigger Navigation Sync
# ---------------------------------------------------------------------------


def check_trigger_navigation_sync(
    skill_dir: Path,
    rules: Dict[int, Dict[str, object]],
) -> Tuple[List[Finding], Dict[str, object]]:
    findings: List[Finding] = []
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file() or not rules:
        return findings, {"found_section": False, "cited_rules": [], "missing_from_nav": []}

    text = skill_md.read_text(encoding="utf-8", errors="replace")
    in_nav = False
    nav_start_line: Optional[int] = None
    cited_map: Dict[int, List[int]] = {}

    for line_no, line in iter_non_code_lines(text):
        stripped = line.strip()
        if re.match(r"^##\s+(?:雷点应用导航|语义触发导航表)", stripped):
            in_nav = True
            nav_start_line = line_no
            continue
        if in_nav and re.match(r"^##\s+", line):
            break
        if not in_nav:
            continue

        # Parse bullet entries like: - 开工 / 恢复：`1, 2, 3, ...`
        if line.lstrip().startswith(("-", "*")):
            # Prefer backticked number lists if present; fallback to text after colon
            spans = RE_BACKTICK_SPAN.findall(line)
            if spans:
                for span in spans:
                    for num_str in re.findall(r"\b\d+\b", span):
                        cited_map.setdefault(int(num_str), []).append(line_no)
            else:
                parts = re.split(r"[:：]", line, maxsplit=1)
                if len(parts) == 2:
                    for num_str in re.findall(r"\b\d+\b", parts[1]):
                        cited_map.setdefault(int(num_str), []).append(line_no)
        # Parse Markdown table rows like: | **开工** | `#1` 建基线 · `#25/#37` 恢复授权 |
        elif stripped.startswith("|") and not re.match(r"^\|[\s:|-]+\|?$", stripped):
            for num_str in re.findall(r"#(\d+)\b", line):
                cited_map.setdefault(int(num_str), []).append(line_no)

    if nav_start_line is None:
        return findings, {"found_section": False, "cited_rules": [], "missing_from_nav": []}

    valid_nums = set(rules.keys())
    cited_nums = set(cited_map.keys())

    # Unknown / orphan rule numbers cited in Trigger Navigation -> ERROR
    orphan_nums = sorted(cited_nums - valid_nums)
    for num in orphan_nums:
        findings.append(
            Finding(
                check="trigger_navigation_sync",
                code="NAV_UNKNOWN_RULE",
                severity="ERROR",
                file="SKILL.md",
                line=cited_map[num][0],
                message=(
                    f"Trigger Navigation cites rule #{num}, which does not exist in "
                    f"references/all-pitfalls.md (1..{max(valid_nums)})."
                ),
            )
        )

    # Rules in 1..N missing from Trigger Navigation -> WARN
    missing_from_nav = sorted(valid_nums - cited_nums)
    if missing_from_nav:
        findings.append(
            Finding(
                check="trigger_navigation_sync",
                code="NAV_MISSING_RULES",
                severity="WARN",
                file="SKILL.md",
                line=nav_start_line,
                message=(
                    f"Rule(s) {missing_from_nav} exist in references/all-pitfalls.md "
                    "but are missing from '## 雷点应用导航'."
                ),
            )
        )

    meta: Dict[str, object] = {
        "found_section": True,
        "cited_rule_count": len(cited_nums),
        "orphan_rules": orphan_nums,
        "missing_from_nav": missing_from_nav,
    }
    return findings, meta


# ---------------------------------------------------------------------------
# Check 3: Internal File References
# ---------------------------------------------------------------------------


def _resolve_internal_ref(skill_dir: Path, source_file: Path, raw_target: str) -> Optional[Path]:
    target = raw_target.split("#", 1)[0].strip()
    if not target:
        return None
    # Skip URLs, anchors, globs, template placeholders
    if re.match(r"^(?:https?|mailto|file)://", target, re.IGNORECASE):
        return None
    if any(ch in target for ch in ("*", "<", ">", "{", "}", " ")):
        return None

    cand_local = (source_file.parent / target).resolve()
    if cand_local.exists():
        return cand_local
    cand_root = (skill_dir / target).resolve()
    if cand_root.exists():
        return cand_root
    return None


def check_internal_file_references(
    skill_dir: Path,
    md_files: Sequence[Path],
) -> Tuple[List[Finding], int]:
    findings: List[Finding] = []
    checked_count = 0

    for md_path in md_files:
        rel_src = md_path.relative_to(skill_dir).as_posix()
        is_eval_doc = rel_src.startswith("evals/")
        text = md_path.read_text(encoding="utf-8", errors="replace")
        seen_on_line: Set[Tuple[int, str]] = set()

        for line_no, line in iter_non_code_lines(text):
            candidates: List[str] = []

            # Markdown links: [text](path)
            for m in RE_MARKDOWN_LINK.finditer(line):
                raw_target = m.group(1).strip()
                if not raw_target.startswith("#") and not re.match(
                    r"^(?:https?|mailto|file):", raw_target, re.IGNORECASE
                ):
                    candidates.append(raw_target)

            # Backticked relative file paths (skip synthetic example paths inside evals/ scenarios)
            if not is_eval_doc:
                for m in RE_BACKTICK_SPAN.finditer(line):
                    token = m.group(1).strip()
                    if RE_REL_FILE_TOKEN.match(token):
                        candidates.append(token)

            for raw_target in candidates:
                target_clean = raw_target.split("#", 1)[0].strip()
                if not target_clean or any(ch in target_clean for ch in ("*", "<", ">", "{", "}")):
                    continue
                key = (line_no, target_clean)
                if key in seen_on_line:
                    continue
                seen_on_line.add(key)
                checked_count += 1

                if _resolve_internal_ref(skill_dir, md_path, target_clean) is None:
                    findings.append(
                        Finding(
                            check="internal_file_refs",
                            code="BROKEN_FILE_REF",
                            severity="ERROR",
                            file=rel_src,
                            line=line_no,
                            message=f"Referenced internal file does not exist: '{target_clean}'.",
                            evidence=line.strip()[:100],
                        )
                    )

    return findings, checked_count


# ---------------------------------------------------------------------------
# Check 4: Cross-Skill Dangling Reference Detection
# ---------------------------------------------------------------------------


def _discover_sibling_skills(workflow_root: Path) -> Set[str]:
    skills: Set[str] = set()
    if not workflow_root.is_dir():
        return skills
    for child in workflow_root.iterdir():
        if child.is_dir() and not child.name.startswith("."):
            skills.add(child.name)
    return skills


RE_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
RE_EXTERNAL_SKILLS = re.compile(r"^external_skills\s*:\s*\[?([^\]\n]*)\]?\s*$", re.MULTILINE)


def _declared_external_skills(skill_dir: Path) -> Set[str]:
    """Skills declared in SKILL.md frontmatter as installed outside the workflow root.

    Example frontmatter line: ``external_skills: [chauny-align, other-skill]``.
    """
    text = (skill_dir / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    fm = RE_FRONTMATTER.match(text)
    if not fm:
        return set()
    m = RE_EXTERNAL_SKILLS.search(fm.group(1))
    if not m:
        return set()
    return {
        tok.strip().strip("'\"").lower()
        for tok in m.group(1).split(",")
        if tok.strip().strip("'\"")
    }


def check_cross_skill_references(
    skill_dir: Path,
    md_files: Sequence[Path],
    workflow_root: Optional[Path],
) -> Tuple[List[Finding], Dict[str, object]]:
    findings: List[Finding] = []
    self_name = skill_dir.name
    sibling_skills = _discover_sibling_skills(workflow_root) if workflow_root else set()
    external_skills = _declared_external_skills(skill_dir)

    # Build title-case lookup for existing sibling skills (e.g. 'construction-blueprint' -> 'Construction Blueprint')
    title_to_slug: Dict[str, str] = {}
    for slug in sibling_skills:
        if slug == self_name:
            continue
        title_variant = " ".join(part.capitalize() for part in slug.split("-"))
        title_to_slug[title_variant] = slug

    resolved_refs: Set[str] = set()
    dangling_refs: List[Dict[str, object]] = []

    for md_path in md_files:
        rel_src = md_path.relative_to(skill_dir).as_posix()
        text = md_path.read_text(encoding="utf-8", errors="replace")

        for line_no, line in iter_non_code_lines(text):
            # Record valid Title Case sibling references in telemetry
            for title_name, slug in title_to_slug.items():
                if re.search(rf"\b{re.escape(title_name)}\b", line):
                    resolved_refs.add(slug)

            # Extract hyphenated skill-name candidates from contextual / explicit patterns
            candidates: List[str] = []
            for m in RE_CONTEXT_SKILL_REF.finditer(line):
                candidates.append(m.group(1))
            for m in RE_EXPLICIT_SKILL_REF.finditer(line):
                tok = m.group(1) or m.group(2)
                if tok:
                    candidates.append(tok)

            seen_here: Set[str] = set()
            for token in candidates:
                tok_low = token.lower()
                if tok_low in seen_here:
                    continue
                seen_here.add(tok_low)

                if tok_low == self_name or tok_low in NON_SKILL_HYPHEN_WORDS:
                    continue
                # Skip tokens that look like file paths (have extensions)
                if "." in tok_low or "/" in tok_low:
                    continue
                # Skip if it actually exists as a relative file in the skill
                if (skill_dir / f"{tok_low}.md").exists() or (
                    skill_dir / "references" / f"{tok_low}.md"
                ).exists():
                    continue

                if workflow_root is not None:
                    if tok_low in sibling_skills or tok_low in external_skills:
                        resolved_refs.add(tok_low)
                    else:
                        dangling_refs.append({"skill": tok_low, "file": rel_src, "line": line_no})
                        findings.append(
                            Finding(
                                check="cross_skill_refs",
                                code="DANGLING_SKILL_REF",
                                severity="ERROR",
                                file=rel_src,
                                line=line_no,
                                message=(
                                    f"Dangling external skill reference '{tok_low}': "
                                    f"no sibling skill directory found under workflow root "
                                    f"and not declared in SKILL.md frontmatter external_skills."
                                ),
                                evidence=line.strip()[:100],
                            )
                        )
                else:
                    resolved_refs.add(tok_low)

    meta: Dict[str, object] = {
        "workflow_root_checked": workflow_root is not None,
        "sibling_skills": sorted(sibling_skills),
        "declared_external_skills": sorted(external_skills),
        "resolved_skill_refs": sorted(resolved_refs),
        "dangling_skill_refs": dangling_refs,
    }
    return findings, meta


# ---------------------------------------------------------------------------
# Check 5: Eval Coverage Telemetry
# ---------------------------------------------------------------------------


def _extract_rule_match_terms(rule_title: str) -> Set[str]:
    terms: Set[str] = set()
    # Add distinctive English terms from rule title only (avoid cross-ref bleed from body)
    for m in RE_ENGLISH_TECH_PHRASE.finditer(rule_title):
        terms.add(m.group(0).lower())
    # Add mapped concept hints triggered by the rule title
    for trigger, hints in RULE_CONCEPT_HINTS.items():
        if trigger.lower() in rule_title.lower():
            for h in hints:
                terms.add(h.lower())
    return terms


def check_eval_coverage(
    skill_dir: Path,
    rules: Dict[int, Dict[str, object]],
) -> Tuple[List[Finding], Dict[str, object]]:
    findings: List[Finding] = []
    evals_path = skill_dir / "evals" / "EVALS.md"
    if not evals_path.is_file():
        return findings, {
            "evals_present": False,
            "scenario_count": 0,
            "covered_rules": {},
            "uncovered_rules": sorted(rules.keys()),
            "gate_0_present": False,
            "gate_0_covered": False,
        }

    text = evals_path.read_text(encoding="utf-8", errors="replace")
    scenarios: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    buf: List[str] = []

    for line_no, line in iter_non_code_lines(text):
        m = RE_EVAL_HEADING.match(line)
        if m:
            if current is not None:
                current["body"] = "\n".join(buf).strip()
                scenarios.append(current)
            current = {
                "number": int(m.group(1)),
                "title": m.group(2).strip(),
                "line": line_no,
                "body": "",
            }
            buf = []
        elif current is not None:
            buf.append(line)
    if current is not None:
        current["body"] = "\n".join(buf).strip()
        scenarios.append(current)

    # Check if Gate 0 exists in SKILL.md
    skill_md = skill_dir / "SKILL.md"
    skill_text = skill_md.read_text(encoding="utf-8", errors="replace") if skill_md.is_file() else ""
    gate_0_present = bool(re.search(r"0\.\s*视角|Gate\s*0|反模型本能门禁", skill_text))

    # Map scenarios to rules
    covered_rules: Dict[int, List[int]] = {}
    gate_0_scenarios: List[int] = []

    for sc in scenarios:
        sc_num = int(sc["number"])
        sc_blob = f"{sc['title']}\n{sc['body']}"
        sc_low = sc_blob.lower()

        # Skip global "all rules exist" / "all 44 rules apply" meta-scenarios for per-rule coverage
        is_global_meta = bool(re.search(r"1\s*[–-]\s*\d+\s*条|全部\s*\d+\s*条", sc_blob))

        if re.search(r"现有系统哪儿不完善|反模型本能门禁|gate\s*0|另造平行功能子系统", sc_low):
            gate_0_scenarios.append(sc_num)

        # Explicit single-rule references (e.g., "第 34 条")
        for m in RE_EXPLICIT_RULE_NUM.finditer(sc_blob):
            rnum = int(m.group(1) or m.group(2))
            if rnum in rules:
                covered_rules.setdefault(rnum, [])
                if sc_num not in covered_rules[rnum]:
                    covered_rules[rnum].append(sc_num)

        if is_global_meta:
            continue

        # Keyword / concept matching per rule
        for rnum, rdata in rules.items():
            title = str(rdata["title"])
            terms = _extract_rule_match_terms(title)
            if not terms:
                continue
            matched = False
            for term in terms:
                if len(term) <= 2 and term.isascii():
                    continue
                if term.isascii():
                    if re.search(rf"\b{re.escape(term)}\b", sc_low):
                        matched = True
                        break
                else:
                    if term in sc_low:
                        matched = True
                        break
            if matched:
                covered_rules.setdefault(rnum, [])
                if sc_num not in covered_rules[rnum]:
                    covered_rules[rnum].append(sc_num)

    uncovered_rules = sorted(set(rules.keys()) - set(covered_rules.keys()))
    gate_0_covered = len(gate_0_scenarios) > 0

    if uncovered_rules or (gate_0_present and not gate_0_covered):
        parts = []
        if uncovered_rules:
            parts.append(f"unreferenced rules={uncovered_rules}")
        if gate_0_present and not gate_0_covered:
            parts.append("Gate 0 unreferenced")
        findings.append(
            Finding(
                check="eval_coverage",
                code="EVAL_COVERAGE_GAPS",
                severity="INFO",
                file="evals/EVALS.md",
                message=(
                    f"Eval coverage telemetry ({len(scenarios)} scenarios, "
                    f"{len(covered_rules)}/{len(rules)} rules matched): " + "; ".join(parts)
                ),
            )
        )

    telemetry: Dict[str, object] = {
        "evals_present": True,
        "scenario_count": len(scenarios),
        "covered_rule_count": len(covered_rules),
        "total_rule_count": len(rules),
        "covered_rules": {str(k): v for k, v in sorted(covered_rules.items())},
        "uncovered_rules": uncovered_rules,
        "gate_0_present": gate_0_present,
        "gate_0_covered": gate_0_covered,
        "gate_0_scenarios": gate_0_scenarios,
    }
    return findings, telemetry


# ---------------------------------------------------------------------------
# Check 6: Context Bloat & Negative-Framing Telemetry
# ---------------------------------------------------------------------------


def collect_context_telemetry(
    skill_dir: Path,
    md_files: Sequence[Path],
) -> Dict[str, object]:
    per_file: List[Dict[str, object]] = []
    total_lines = 0
    total_bytes = 0
    total_tokens = 0
    total_neg = 0
    neg_breakdown: Dict[str, int] = {}

    for md_path in md_files:
        raw = md_path.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        line_count = len(text.splitlines())
        byte_count = len(raw)
        est_tokens = estimate_tokens_cjk_aware(text)

        neg_matches = RE_NEGATIVE_IMPERATIVE.findall(text)
        neg_count = len(neg_matches)
        for tok in neg_matches:
            neg_breakdown[tok] = neg_breakdown.get(tok, 0) + 1

        total_lines += line_count
        total_bytes += byte_count
        total_tokens += est_tokens
        total_neg += neg_count

        per_file.append(
            {
                "file": md_path.relative_to(skill_dir).as_posix(),
                "lines": line_count,
                "bytes": byte_count,
                "estimated_tokens": est_tokens,
                "negative_imperatives": neg_count,
            }
        )

    return {
        "file_count": len(per_file),
        "totals": {
            "lines": total_lines,
            "bytes": total_bytes,
            "estimated_tokens": total_tokens,
            "negative_imperatives": total_neg,
            "negative_imperative_breakdown": dict(
                sorted(neg_breakdown.items(), key=lambda kv: (-kv[1], kv[0]))
            ),
        },
        "files": per_file,
    }


# ---------------------------------------------------------------------------
# Orchestration & CLI
# ---------------------------------------------------------------------------


def lint_skill(
    skill_dir: Path,
    workflow_root: Optional[Path],
) -> Tuple[List[Finding], Dict[str, object]]:
    if not skill_dir.exists() or not skill_dir.is_dir():
        raise LintRuntimeError(f"Skill directory does not exist: {skill_dir}")
    if not (skill_dir / "SKILL.md").is_file():
        raise LintRuntimeError(f"SKILL.md not found in skill directory: {skill_dir}")
    if workflow_root is not None and (not workflow_root.exists() or not workflow_root.is_dir()):
        raise LintRuntimeError(f"Workflow root directory does not exist: {workflow_root}")

    md_files = collect_markdown_files(skill_dir)
    findings: List[Finding] = []

    f_seq, rules = check_sequential_integrity(skill_dir)
    findings.extend(f_seq)

    f_nav, nav_meta = check_trigger_navigation_sync(skill_dir, rules)
    findings.extend(f_nav)

    f_refs, checked_ref_count = check_internal_file_references(skill_dir, md_files)
    findings.extend(f_refs)

    f_cross, cross_meta = check_cross_skill_references(skill_dir, md_files, workflow_root)
    findings.extend(f_cross)

    f_eval, eval_meta = check_eval_coverage(skill_dir, rules)
    findings.extend(f_eval)

    context_telemetry = collect_context_telemetry(skill_dir, md_files)

    telemetry: Dict[str, object] = {
        "skill_name": skill_dir.name,
        "rule_count": len(rules),
        "trigger_navigation": nav_meta,
        "internal_file_refs_checked": checked_ref_count,
        "cross_skill": cross_meta,
        "eval_coverage": eval_meta,
        "context_bloat": context_telemetry,
    }
    return findings, telemetry


def compute_status(findings: Sequence[Finding], strict: bool) -> Tuple[str, int]:
    error_count = sum(1 for f in findings if f.severity == "ERROR")
    warn_count = sum(1 for f in findings if f.severity == "WARN")
    if error_count > 0 or (strict and warn_count > 0):
        return "FAIL", 1
    if warn_count > 0:
        return "WARN", 0
    return "PASS", 0


def render_output(
    findings: Sequence[Finding],
    telemetry: Dict[str, object],
    strict: bool,
    as_json: bool,
) -> Tuple[str, int]:
    status, exit_code = compute_status(findings, strict)
    error_count = sum(1 for f in findings if f.severity == "ERROR")
    warn_count = sum(1 for f in findings if f.severity == "WARN")
    info_count = sum(1 for f in findings if f.severity == "INFO")

    payload = {
        "tool": "skill_lint",
        "status": status,
        "strict": strict,
        "summary": {
            "error_count": error_count,
            "warn_count": warn_count,
            "info_count": info_count,
            "total_findings": len(findings),
        },
        "telemetry": telemetry,
        "findings": [asdict(f) for f in findings],
    }

    if as_json:
        return json.dumps(payload, ensure_ascii=False, indent=2), exit_code

    lines = [
        f"[skill_lint] skill={telemetry['skill_name']} status={status} "
        f"(errors={error_count}, warnings={warn_count}, info={info_count})"
    ]

    if findings:
        lines.append("\nFindings:")
        for f in findings:
            loc = ""
            if f.file:
                loc = f" {f.file}:{f.line}" if f.line is not None else f" {f.file}"
            lines.append(f"  [{f.severity}] ({f.check} / {f.code}){loc}: {f.message}")
            if f.evidence:
                lines.append(f"      evidence: {f.evidence}")
    else:
        lines.append("\nFindings: none")

    # Eval coverage summary
    ev = telemetry["eval_coverage"]
    if isinstance(ev, dict) and ev.get("evals_present"):
        lines.append(
            f"\nEval Coverage: {ev['scenario_count']} scenarios, "
            f"{ev['covered_rule_count']}/{ev['total_rule_count']} rules matched, "
            f"gate_0_covered={ev['gate_0_covered']}"
        )
        if ev["uncovered_rules"]:
            lines.append(f"  Unreferenced rules: {ev['uncovered_rules']}")

    # Context bloat & negative framing summary
    cb = telemetry["context_bloat"]
    if isinstance(cb, dict):
        totals = cb["totals"]
        lines.append(
            f"\nContext Telemetry ({cb['file_count']} files): "
            f"{totals['lines']} lines, {totals['bytes']} bytes, "
            f"~{totals['estimated_tokens']} tokens, "
            f"{totals['negative_imperatives']} negative imperatives"
        )
        for item in cb["files"]:
            lines.append(
                f"  - {item['file']}: {item['lines']}L / {item['bytes']}B / "
                f"~{item['estimated_tokens']} tok / {item['negative_imperatives']} neg"
            )

    return "\n".join(lines), exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skill_lint.py",
        description="Self-consistency linter & telemetry CLI for workflow skills (pure Python stdlib).",
    )
    parser.add_argument(
        "--skill-dir",
        required=True,
        help="Path to the skill directory containing SKILL.md.",
    )
    parser.add_argument(
        "--workflow-root",
        default=None,
        help="Optional parent workflow directory containing sibling skill directories.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as errors (exit code 1).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    skill_dir = Path(args.skill_dir).resolve()
    workflow_root = Path(args.workflow_root).resolve() if args.workflow_root else None

    try:
        findings, telemetry = lint_skill(skill_dir, workflow_root)
    except LintRuntimeError as exc:
        if args.json_output:
            print(
                json.dumps(
                    {"tool": "skill_lint", "status": "ERROR", "error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                ),
                file=sys.stderr,
            )
        else:
            print(f"[skill_lint ERROR] {exc}", file=sys.stderr)
        return 2

    output, exit_code = render_output(findings, telemetry, bool(args.strict), bool(args.json_output))
    print(output)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
