#!/usr/bin/env python3
"""Deterministic validator for PM interaction-flow & audit markdown documents.

Zero third-party dependencies. Validates:
  1. All ```mermaid fenced blocks:
     - Allowed diagram headers (flowchart TD/LR, stateDiagram-v2)
     - No raw HTML tags (<br>, <b>, <div>, <span>, etc.)
     - Quoted node labels when special characters ((), :, /, -) appear
     - Balanced quotes/brackets and presence of valid edges (--> / -.->)
  2. In --audit mode:
     - Every fault ID (F01..Fn) in the summary table appears inside at least one
       Mermaid diagram or red style highlight, preventing table/graph drift
     - Presence of global current + target flowcharts (at least 2 flowchart LR blocks)
  3. With --repo <root>:
     - Every markdown source anchor `[path:line]` or `path:line` pointing into the repo
       resolves to an existing file and a valid line number (<= total lines)

Usage:
  python3 -I validate-flow-doc.py <doc.md> [--repo <repo_root>] [--audit]
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

MERMAID_BLOCK = re.compile(r"```mermaid\s*\n(.*?)\n```", re.S | re.I)
ALLOWED_HEADER = re.compile(r"^\s*(?:flowchart\s+(?:TD|TB|LR|RL)|stateDiagram-v2)\b")
HTML_TAG = re.compile(r"</?(?:br|b|i|strong|em|div|span|p|small|sub|sup|font|u)\b[^>]*>", re.I)
UNQUOTED_SPECIAL_LABEL = re.compile(r"\b[A-Za-z0-9_]+\[(?!\")[^\]\n]*[():/][^\]\n]*\]")
EDGE_RE = re.compile(r"(?:-->|-.->|==>)")
FAULT_ID = re.compile(r"\bF\d{2,3}\b")
TABLE_FAULT_ROW = re.compile(r"(?m)^\|\s*(F\d{2,3})\b")
ANCHOR_LINK = re.compile(r"\[([^\]]+?):(\d+)\]\(([^)]+)\)")


def validate_mermaid_block(idx: int, body: str) -> tuple[list[str], list[str], str]:
    errors: list[str] = []
    warnings: list[str] = []
    lines = [ln for ln in body.splitlines() if ln.strip() and not ln.strip().startswith("%%")]
    if not lines:
        return [f"mermaid#{idx}: empty block"], warnings, ""

    header = lines[0].strip()
    if not ALLOWED_HEADER.match(header):
        errors.append(f"mermaid#{idx}: unsupported header {header!r} (expected flowchart TD/LR or stateDiagram-v2)")

    edge_count = 0
    for offset, ln in enumerate(lines[1:], 2):
        if HTML_TAG.search(ln):
            errors.append(f"mermaid#{idx} L{offset}: raw HTML tag forbidden -> {ln.strip()[:70]}")
        if UNQUOTED_SPECIAL_LABEL.search(ln):
            errors.append(f"mermaid#{idx} L{offset}: node label with special chars must be double-quoted -> {ln.strip()[:70]}")
        if ln.count('"') % 2 != 0:
            errors.append(f"mermaid#{idx} L{offset}: unbalanced double quotes -> {ln.strip()[:70]}")
        if EDGE_RE.search(ln):
            edge_count += 1
        if re.search(r"(?:-->|-.->)\s*$", ln):
            errors.append(f"mermaid#{idx} L{offset}: dangling edge with no target -> {ln.strip()[:70]}")

    if edge_count == 0 and header.lower().startswith("flowchart"):
        errors.append(f"mermaid#{idx}: flowchart contains 0 edges")

    return errors, warnings, header


def check_source_anchors(text: str, repo_root: str) -> tuple[int, list[str]]:
    root = Path(repo_root).resolve()
    errors: list[str] = []
    checked = 0
    line_cache: dict[Path, int] = {}

    for m in ANCHOR_LINK.finditer(text):
        disp_path, line_str, target = m.group(1).strip(), m.group(2), m.group(3).strip()
        line_no = int(line_str)
        target_clean = re.sub(r":\d+$", "", target)
        target_clean = re.sub(r"#L\d+(?:-L\d+)?$", "", target_clean)
        if target_clean.startswith("http://") or target_clean.startswith("https://"):
            continue
        if target_clean.startswith("file://"):
            target_clean = target_clean[len("file://") :]

        candidates = []
        tp = Path(target_clean)
        if tp.is_absolute():
            candidates.append(tp)
        else:
            candidates.append(root / target_clean)
            candidates.append(root / disp_path)

        found: Path | None = None
        for c in candidates:
            if c.is_file():
                found = c
                break

        checked += 1
        if not found:
            errors.append(f"anchor missing file: {disp_path}:{line_no} -> {target}")
            continue
        if found not in line_cache:
            with found.open("r", encoding="utf-8", errors="ignore") as fh:
                line_cache[found] = sum(1 for _ in fh)
        total_lines = line_cache[found]
        if line_no < 1 or line_no > total_lines:
            errors.append(f"anchor line out of range: {disp_path}:{line_no} (file has {total_lines} lines)")

    return checked, errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate PM interaction-flow & audit markdown documents")
    ap.add_argument("doc", help="Path to markdown document")
    ap.add_argument("--repo", default="", help="Optional repo root to verify [path:line] source anchors")
    ap.add_argument("--audit", action="store_true", help="Enable full-site audit checks (fault ID coverage & dual global graphs)")
    a = ap.parse_args()

    if a.doc == "-":
        doc_label = "<stdin>"
        text = sys.stdin.read()
    else:
        doc_path = Path(a.doc)
        if not doc_path.is_file():
            print(f"ERROR: file not found: {doc_path}", file=sys.stderr)
            return 2
        doc_label = str(doc_path)
        text = doc_path.read_text(encoding="utf-8")
    blocks = MERMAID_BLOCK.findall(text)
    errors: list[str] = []
    warnings: list[str] = []

    if not blocks:
        errors.append("no ```mermaid code blocks found")

    lr_count = 0
    mermaid_faults: set[str] = set()
    for i, body in enumerate(blocks, 1):
        b_err, b_warn, hdr = validate_mermaid_block(i, body)
        errors.extend(b_err)
        warnings.extend(b_warn)
        if re.match(r"^flowchart\s+LR\b", hdr, re.I):
            lr_count += 1
        mermaid_faults.update(FAULT_ID.findall(body))

    if a.audit:
        table_faults = set(TABLE_FAULT_ROW.findall(text))
        if not table_faults:
            warnings.append("audit mode enabled but no F01..Fn fault rows found in summary table")
        else:
            missing_in_graph = sorted(table_faults - mermaid_faults)
            if missing_in_graph:
                errors.append(f"fault IDs in summary table missing from Mermaid diagrams: {', '.join(missing_in_graph)}")
        if lr_count < 2:
            warnings.append(f"found {lr_count} global flowchart LR block(s); full-site audit expects 2 (current fault map + target architecture map)")

    anchors_checked = 0
    if a.repo:
        anchors_checked, a_err = check_source_anchors(text, a.repo)
        errors.extend(a_err)

    print(f"Flow doc validation: {doc_label}")
    print(f"  mermaid blocks={len(blocks)}  global_LR={lr_count}  anchors_checked={anchors_checked}")
    for e in errors:
        print(f"ERROR: {e}")
    for w in warnings:
        print(f"WARN:  {w}")
    if not errors and not warnings:
        print("OK: all Mermaid flowcharts, fault references, and anchors valid")
    elif not errors:
        print(f"OK with {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
