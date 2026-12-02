#!/usr/bin/env python3
"""Lightweight deterministic linter for UI-DESIGN-SPEC.md.

Zero third-party dependencies. Validates:
  - Required core sections (Structure Blueprint, Style Kernel, Style Grammar, Canonical Components, Creative Field)
  - Embedded JSON manifest between <!-- MANIFEST_START --> and <!-- MANIFEST_END -->
  - Closed-set style unity locks (boundary_philosophy, L0-L3 containment_topology, selection_grammar)
  - Visual & entropy budgets (non-pill radii <= 4, independent optional radius_squircle, selection recipes <= 2)
  - Component reuse_policy (exact / adapt / exemplar)
  - Constraint overload (>40% hard facts, local+hard in extension mode, Generated promoted to style)
  - Typography-scoped Unknown font contradiction & vague adjective warnings
  - Optional --mode full|page|patch (verifies Inherits: target Full Spec in page/patch mode)

Usage:
  python3 -I spec-lint.py <UI-DESIGN-SPEC.md> [--mode full|page|patch]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REQUIRED_HEADINGS = [
    "Style Kernel",
    "Style Grammar",
    "Canonical Components",
    "Creative Field",
]
STRUCTURE_HEADING_RE = re.compile(r"(?mi)^##\s+\d*\.?\s*[^\n]*(?:Structure Blueprint|结构骨架)")
VALID_BOUNDARIES = {"hairline-embedded", "tonal-layered", "bordered-card"}
REQUIRED_SLOTS = ("L0_shell", "L1_section", "L2_item", "L3_overlay")
VALID_REUSE = {"exact", "adapt", "exemplar"}

NEGATION_LINE_RE = re.compile(
    r"(?:严禁|禁止|禁写|禁用|不得|不要|避免|反例|不写|禁模糊|\bavoid\b|\bforbidden\b|\bdo not\b|\bnever\b)",
    re.I,
)
VAGUE_ADJ_RE = re.compile(r"(?:适度|舒适|高级感?|现代感?|适当)")
CONCRETE_FONT_RE = re.compile(
    r"(?i)font-family\s*[:=]\s*['\"]?(?:Inter|SF Pro|Roboto|Geist|Segoe UI|PingFang SC|Helvetica|Arial|Noto Sans)\b"
)
TYPO_UNKNOWN_RE = re.compile(r"(?i)(?:font|字体|typography|排版)[^\n]*\bUnknown\b|\bUnknown\b[^\n]*(?:font|字体)")
INHERITS_RE = re.compile(r"(?mi)^\s*Inherits\s*:\s*(.+)$")


def extract_manifest(text: str):
    m = re.search(
        r"<!--\s*MANIFEST_START\s*-->\s*```json\s*(.*?)\s*```\s*<!--\s*MANIFEST_END\s*-->",
        text,
        flags=re.S | re.I,
    )
    if not m:
        return None, "missing machine-readable JSON manifest block (<!-- MANIFEST_START --> ... <!-- MANIFEST_END -->)"
    try:
        return json.loads(m.group(1)), None
    except json.JSONDecodeError as e:
        return None, f"manifest JSON invalid: {e}"


def section_body(text: str, heading: str) -> str:
    pattern = rf"(?ms)^##\s+\d*\.?\s*{re.escape(heading)}[^\n]*$\n(.*?)(?=^##\s+|\Z)"
    m = re.search(pattern, text)
    return m.group(1) if m else ""


def bullet_count(body: str) -> int:
    return len(re.findall(r"(?m)^\s*(?:[-*+]|\d+[.)])\s+\S", body))


def strip_fenced_blocks(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    in_fence = False
    for line in lines:
        if re.match(r"^\s*```", line):
            in_fence = not in_fence
            out.append("")
            continue
        out.append("" if in_fence else line)
    return "\n".join(out)


def find_vague_adjectives(text: str) -> list[tuple[int, str]]:
    prose = strip_fenced_blocks(text)
    hits: list[tuple[int, str]] = []
    for ln, line in enumerate(prose.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if NEGATION_LINE_RE.search(stripped):
            continue
        found = sorted(set(VAGUE_ADJ_RE.findall(stripped)))
        if found:
            hits.append((ln, "/".join(found)))
    return hits


def extract_typography_scope(text: str) -> str:
    prose = strip_fenced_blocks(text)
    chunks: list[str] = []
    for m in re.finditer(r"(?ms)^#{2,3}\s+\d*\.?\s*[^\n]*(?:Typography|字体|排版)[^\n]*$\n(.*?)(?=^#{2,3}\s+|\Z)", prose):
        chunks.append(m.group(0))
    recipe_body = section_body(prose, "Concrete Visual Recipe")
    if recipe_body:
        for line in recipe_body.splitlines():
            if re.search(r"(?i)(?:font|字体|typography|排版)", line):
                chunks.append(line)
    if not chunks:
        return ""
    filtered_lines = [
        ln for ln in "\n".join(chunks).splitlines()
        if not NEGATION_LINE_RE.search(ln)
    ]
    return "\n".join(filtered_lines)


def validate_radius_list(raw_values, field_name: str, max_r: int, errors: list[str]) -> None:
    if raw_values is None:
        return
    if not isinstance(raw_values, list):
        errors.append(f"{field_name} must be a list of numbers, got: {type(raw_values).__name__}")
        return
    radii: list[float] = []
    invalid = []
    for r in raw_values:
        if isinstance(r, bool) or not isinstance(r, (int, float)):
            invalid.append(r)
        else:
            radii.append(float(r))
    if invalid:
        errors.append(
            f"{field_name} contains non-numeric value(s): {invalid!r} (use plain numbers, e.g. 8 instead of '8px')"
        )
        return
    non_pill = sorted({r for r in radii if 0 < r < 900})
    if len(non_pill) > max_r:
        errors.append(f"{field_name} has {len(non_pill)} distinct non-zero/non-pill values {non_pill} > max {max_r}")


def lint_inherited_spec(p: Path, text: str, mode: str, errors: list[str], warnings: list[str]) -> None:
    m = INHERITS_RE.search(text)
    if not m:
        errors.append(f"{mode} spec missing required 'Inherits: <path-to-full-spec>' header")
        return
    raw_target = m.group(1).strip().strip("`<>\"'")
    if not raw_target:
        errors.append(f"{mode} spec 'Inherits:' header is empty")
        return
    cand = Path(raw_target)
    if not cand.is_absolute():
        rel_to_spec = p.parent / cand
        cand = rel_to_spec if rel_to_spec.is_file() else cand
    if not cand.is_file():
        errors.append(f"Inherits target Full Spec not found: {raw_target}")
        return
    parent_text = cand.read_text(encoding="utf-8", errors="ignore")
    parent_manifest, parent_err = extract_manifest(parent_text)
    if parent_err or not isinstance(parent_manifest, dict):
        errors.append(f"Inherits target Full Spec '{raw_target}' lacks a valid manifest: {parent_err}")

    if mode == "patch":
        for field in ("Target", "Preserved", "Changed"):
            if not re.search(rf"(?mi)^\s*{field}\s*:\s*\S", text):
                errors.append(f"patch spec missing required field: {field}:")
    elif mode == "page":
        if not re.search(r"(?i)Consumed Canonical Components|Canonical Components", text):
            warnings.append("page spec does not list Consumed Canonical Components")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic linter for UI-DESIGN-SPEC.md")
    ap.add_argument("spec_path", help="Path to UI-DESIGN-SPEC.md (or Page/Patch Spec)")
    ap.add_argument(
        "--mode",
        choices=("full", "page", "patch"),
        default="full",
        help="Spec mode to validate: full (default), page, or patch",
    )
    args = ap.parse_args(argv)

    p = Path(args.spec_path)
    if not p.is_file():
        print(f"ERROR: file not found: {p}", file=sys.stderr)
        return 2
    text = p.read_text(encoding="utf-8")
    errors: list[str] = []
    warnings: list[str] = []

    if args.mode in ("page", "patch"):
        lint_inherited_spec(p, text, args.mode, errors, warnings)
    else:
        if not STRUCTURE_HEADING_RE.search(text):
            errors.append(
                "missing required section: Structure Blueprint (e.g. '## 0. Evidence, Stage-Fit & Structure Blueprint')"
            )

        for h in REQUIRED_HEADINGS:
            if not re.search(rf"(?mi)^##\s+\d*\.?\s*{re.escape(h)}\b", text):
                errors.append(f"missing required section: {h}")

        has_kernel_heading = bool(re.search(r"(?mi)^##\s+\d*\.?\s*Style Kernel\b", text))
        kernel_body = section_body(text, "Style Kernel")
        kc = bullet_count(kernel_body)
        if has_kernel_heading and kc < 3:
            warnings.append(f"Style Kernel has only {kc} bullet(s); verify visual identity is sufficiently anchored")
        if kc > 12:
            warnings.append(f"Style Kernel has {kc} bullets (>12); likely over-constrained")

        manifest, manifest_err = extract_manifest(text)
        if manifest_err:
            errors.append(manifest_err)
        else:
            for key in ("meta", "kernel", "grammar", "visual", "budgets", "components", "creative_field"):
                if key not in manifest:
                    errors.append(f"manifest missing required key: {key}")

            if "kernel" in manifest:
                kval = manifest.get("kernel")
                if not isinstance(kval, list) or not [x for x in kval if str(x).strip()]:
                    errors.append("manifest.kernel must be a non-empty list")

            if "creative_field" in manifest:
                cfval = manifest.get("creative_field")
                if not isinstance(cfval, list) or not [x for x in cfval if str(x).strip()]:
                    errors.append("manifest.creative_field must be a non-empty list")

            mode = (manifest.get("meta") or {}).get("mode", "extension")
            grammar = manifest.get("grammar") or {}
            bp = grammar.get("boundary_philosophy")
            if bp not in VALID_BOUNDARIES:
                errors.append(f"grammar.boundary_philosophy must be one of {sorted(VALID_BOUNDARIES)}, got: {bp!r}")

            topo = grammar.get("containment_topology") or {}
            missing_slots = [s for s in REQUIRED_SLOTS if not topo.get(s)]
            if missing_slots:
                errors.append(f"grammar.containment_topology missing slot(s): {', '.join(missing_slots)}")

            sel = grammar.get("selection_grammar") or {}
            sel_recipes = sel.get("recipes") or {}
            sel_bindings = sel.get("bindings") or {}
            budgets = manifest.get("budgets") or {}
            max_sel = int(budgets.get("max_selection_grammars", 2))
            if max_sel > 2:
                warnings.append(f"budgets.max_selection_grammars={max_sel} > 2; risk of selection dialect drift")
            if not sel_recipes:
                errors.append("grammar.selection_grammar.recipes is empty")
            elif len(sel_recipes) > max_sel:
                errors.append(f"selection_grammar has {len(sel_recipes)} recipes > max {max_sel}")
            if not sel_bindings:
                errors.append("grammar.selection_grammar.bindings is empty (must bind semantic roles 1:1)")
            else:
                for role, target in sel_bindings.items():
                    if target not in sel_recipes:
                        errors.append(f"selection binding '{role}' -> '{target}' not defined in selection_grammar.recipes")

            if not grammar.get("primitive_paths"):
                warnings.append("grammar.primitive_paths is empty; page-layer visual-quintuple audit cannot enforce boundaries")

            visual = manifest.get("visual")
            if "visual" in manifest and (not isinstance(visual, dict) or not visual):
                errors.append("manifest.visual must be a non-empty object")
            visual = visual if isinstance(visual, dict) else {}
            max_r = int(budgets.get("max_distinct_non_pill_radius", 4))
            validate_radius_list(visual.get("radius"), "visual.radius", max_r, errors)
            validate_radius_list(visual.get("radius_squircle"), "visual.radius_squircle", max_r, errors)

            comps = manifest.get("components") or {}
            if not comps:
                warnings.append("manifest.components is empty; declare Canonical Shell & Components")
            for cid, comp in comps.items():
                if not isinstance(comp, dict):
                    continue
                rp = comp.get("reuse_policy")
                if rp not in VALID_REUSE:
                    errors.append(f"component '{cid}' must specify reuse_policy in {sorted(VALID_REUSE)}, got: {rp!r}")

            facts = manifest.get("facts") or {}
            if isinstance(facts, dict) and facts:
                constraints = []
                for fid, fobj in facts.items():
                    if not isinstance(fobj, dict):
                        continue
                    strength = fobj.get("constraint_strength")
                    scope = fobj.get("transfer_scope")
                    if strength:
                        constraints.append((fid, strength, scope))
                    if fobj.get("provenance") == "Generated" and fobj.get("stability_scope") == "style":
                        warnings.append(f"Generated fact '{fid}' promoted to global style scope; verify justification")
                    if mode == "extension" and strength == "hard" and scope == "local":
                        warnings.append(f"local fact '{fid}' marked hard in extension mode")
                hard = [c for c in constraints if c[1] == "hard"]
                if len(constraints) >= 5 and len(hard) / len(constraints) > 0.4:
                    warnings.append(f"hard facts ratio {len(hard)}/{len(constraints)} (>40%); verify spec is not over-constrained")

        typo_scope = extract_typography_scope(text)
        if typo_scope and CONCRETE_FONT_RE.search(typo_scope) and TYPO_UNKNOWN_RE.search(typo_scope):
            warnings.append("typography section marks font as Unknown while also specifying a concrete font-family")

    vague_hits = find_vague_adjectives(text)
    if vague_hits:
        sample = ", ".join(f"L{ln}({w})" for ln, w in vague_hits[:5])
        warnings.append(f"vague adjective(s) found ({len(vague_hits)} line(s): {sample}); replace with concrete numeric values")

    print(f"Spec lint ({args.mode}): {p}")
    for e in errors:
        print(f"ERROR: {e}")
    for w in warnings:
        print(f"WARN:  {w}")
    if not errors and not warnings:
        print("OK: spec structure, closed grammar locks, and manifest valid")
    elif not errors:
        print(f"OK with {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
