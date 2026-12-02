#!/usr/bin/env python3
"""UI static drift & layered style-grammar audit.

Zero third-party dependencies. Backward-compatible with basic px scale checks,
and supports full manifest-driven governance:
  - spacing / radius px (+ optional utility class) scale & distinct radius budget
    (with independent optional visual.radius_squircle support & --tailwind-version 3|4)
  - CSS/JS comment stripping so comments & non-color anchors (#add/#bad/#cafe) do not false-positive
  - raw color escape outside token/primitive files
  - border / box-shadow / font-size entropy budgets + zero-offset glow detection (incl. camelCase & multiline)
  - page-layer Visual Quintuple ban outside --primitive-paths (border, radius, shadow, background, selection;
    including multiline JSX className aggregation and /* ui-exception: */ escape)
  - nested CSS/SCSS rule-block parsing (@media, &.active) for selection fingerprinting & reflow
  - transition: all & Tailwind transition-all detection

Usage:
  python3 -I drift-audit.py <path...> [--manifest UI-DESIGN-SPEC.md] [--primitive-paths dir1,dir2]
                            [--spacing 0,4,8,12,16,24,32,48] [--radius 0,6,8,12,999]
                            [--max-distinct-radius 4] [--tailwind-version 4]
                            [--scan-utilities] [--check-entropy]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

SPACING_PROPS = r"(?:gap|row-gap|column-gap|padding(?:-[a-z]+)?|margin(?:-[a-z]+)?|rowGap|columnGap|padding[A-Z][a-z]+|margin[A-Z][a-z]+)"
RADIUS_PROPS = r"(?:border-radius|border-(?:top|bottom)-(?:left|right)-radius|borderRadius|border(?:Top|Bottom)(?:Left|Right)Radius)"
DECL_VAL = r"(?:'[^']*'|\"[^\"]*\"|[^;}\n]+)"
DECL = re.compile(r"(?P<prop>" + SPACING_PROPS + "|" + RADIUS_PROPS + r")\s*:\s*(?P<val>" + DECL_VAL + r")")
PX = re.compile(r"(?<![\w.-])(-?\d+(?:\.\d+)?)px")
RADIUS_RE = re.compile(RADIUS_PROPS)

BORDER_DECL = re.compile(
    r"\b(?:border(?:-(?:top|right|bottom|left))?|border(?:Top|Right|Bottom|Left))\s*:\s*(" + DECL_VAL + r")"
)
SHADOW_DECL = re.compile(r"\b(?:box-shadow|boxShadow)\s*:\s*(" + DECL_VAL + r")")
BG_DECL = re.compile(r"\b(?:background(?:-color)?|backgroundColor)\s*:\s*(" + DECL_VAL + r")")
FONTSIZE_DECL = re.compile(r"\b(?:font-size|fontSize)\s*:\s*(" + DECL_VAL + r")")
TRANSITION_ALL = re.compile(
    r"\btransition\s*:\s*(?:'[^']*\ball\b[^']*'|\"[^\"]*\ball\b[^\"]*\"|[^;}\n]*\ball\b)",
    re.I,
)
UTIL_TRANSITION_ALL = re.compile(r"(?<![-\w])transition-all\b")
RAW_COLOR_FN = re.compile(r"\b(?:rgba?|hsla?|oklch|oklab|hwb|color-mix)\s*\([^)]*\)")
RAW_HEX = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})\b")
EXCEPTION_MARK = re.compile(r"ui-exception\s*:", re.I)
TS_TYPE_VAL = re.compile(
    r"^(?:string|number|boolean|any|unknown|never|void|undefined|null)"
    r"(?:\s*\|\s*(?:string|number|boolean|any|unknown|never|void|undefined|null|'[^']*'|\"[^\"]*\"))*$"
)
TRIVIAL_BG_VALS = {"transparent", "none", "inherit", "initial", "unset", "currentcolor"}

# Utility-class mappers (optional --scan-utilities)
UTIL_SPACING = re.compile(
    r"(?<![-\w])(?:p|px|py|pt|pr|pb|pl|m|mx|my|mt|mr|mb|ml|gap|gap-x|gap-y)-(\d+(?:\.\d+)?|\[\d+(?:\.\d+)?px\])(?![-\w])"
)
UTIL_RADIUS_NAMED_V4 = {
    "none": 0.0,
    "xs": 2.0,
    "sm": 4.0,
    "DEFAULT": 4.0,
    "md": 6.0,
    "lg": 8.0,
    "xl": 12.0,
    "2xl": 16.0,
    "3xl": 24.0,
    "full": 999.0,
}
UTIL_RADIUS_NAMED_V3 = {
    "none": 0.0,
    "sm": 2.0,
    "DEFAULT": 4.0,
    "md": 6.0,
    "lg": 8.0,
    "xl": 12.0,
    "2xl": 16.0,
    "3xl": 24.0,
    "full": 999.0,
}
UTIL_RADIUS = re.compile(
    r"(?<![-\w])rounded(?:-(?:tl|tr|br|bl|ss|se|ee|es|t|r|b|l|s|e))?"
    r"(?:-(?P<size>none|xs|sm|md|lg|xl|2xl|3xl|full|\[\d+(?:\.\d+)?px\]))?(?![-\w])"
)
UTIL_QUINTUPLE_BG = re.compile(r"(?<![-\w])bg-(?:\[|(?:white|black)\b|[a-z]+-\d{2,3}\b)")
UTIL_QUINTUPLE_BORDER = re.compile(
    r"(?<![-\w])border(?:-(?:t|r|b|l|x|y|s|e))?(?:-(?:2|4|8|solid|dashed|dotted|\[|[a-z]+-\d{2,3}))?(?![-\w])"
)
UTIL_QUINTUPLE_SHADOW = re.compile(r"(?<![-\w])shadow(?:-(?:xs|sm|md|lg|xl|2xl|\[))?(?![-\w])")
UTIL_QUINTUPLE_SELECTION = re.compile(
    r"(?<![-\w])(?:aria-selected|aria-current|data-\[(?:state=active|active=true|selected=true)\]):"
)

SELECTION_SELECTOR = re.compile(
    r"(?:\.active\b|\.selected\b|:checked\b|aria-selected|aria-current|data-selected|data-active|data-state\s*=\s*['\"]?(?:active|on|checked))",
    re.I,
)


def parse_scale(s: str) -> set[float]:
    return {float(x) for x in s.split(",") if x.strip()}


def load_manifest(spec_path: str) -> dict:
    text = Path(spec_path).read_text(encoding="utf-8", errors="ignore")
    m = re.search(
        r"<!--\s*MANIFEST_START\s*-->\s*```json\s*(.*?)\s*```\s*<!--\s*MANIFEST_END\s*-->",
        text,
        flags=re.S | re.I,
    )
    if not m:
        raise SystemExit(f"ERROR: manifest block not found in {spec_path}")
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError as e:
        raise SystemExit(f"ERROR: invalid manifest JSON in {spec_path}: {e}")


def iter_files(paths: list[str], exts: set[str]):
    for p in paths:
        if os.path.isfile(p):
            yield p
            continue
        for root, dirs, names in os.walk(p):
            dirs[:] = [d for d in dirs if d not in ("node_modules", "dist", "out", "build", ".git", "__pycache__")]
            for n in sorted(names):
                if os.path.splitext(n)[1] in exts:
                    yield os.path.join(root, n)


def is_in_primitives(filepath: str, prim_prefixes: list[str]) -> bool:
    if not prim_prefixes:
        return False
    norm = os.path.normpath(filepath).replace("\\", "/")
    for pref in prim_prefixes:
        p = os.path.normpath(pref).replace("\\", "/").rstrip("/")
        if norm == p or norm.startswith(p + "/") or ("/" + p + "/") in ("/" + norm + "/") or norm.endswith("/" + p):
            return True
    return False


def is_token_file(filepath: str) -> bool:
    base = os.path.basename(filepath).lower()
    return any(k in base for k in ("token", "theme", "palette", "variables"))


def normalize_decl_val(val: str) -> str:
    return re.sub(r"\s+", " ", val.strip().rstrip(",").strip("'\"")).lower()


def is_ts_type_annotation(raw_val: str) -> bool:
    cleaned = raw_val.strip().rstrip(",;").strip()
    return bool(TS_TYPE_VAL.match(cleaned))


def strip_comments(text: str, ext: str) -> str:
    """Strip CSS/JS/HTML comments while preserving exact newline positions."""
    allow_line_comment = ext in (".js", ".ts", ".jsx", ".tsx", ".scss", ".less", ".vue", ".svelte")
    allow_html_comment = ext in (".vue", ".svelte", ".html")
    allow_backtick = ext in (".js", ".ts", ".jsx", ".tsx", ".vue", ".svelte")
    out: list[str] = []
    i = 0
    n = len(text)
    in_quote: str | None = None

    while i < n:
        ch = text[i]
        if in_quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue

        if ch in ('"', "'") or (allow_backtick and ch == "`"):
            in_quote = ch
            out.append(ch)
            i += 1
            continue

        # Block comment /* ... */
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue

        # Line comment // ... (skip http:// / https:// / url(//...))
        if allow_line_comment and ch == "/" and i + 1 < n and text[i + 1] == "/":
            prev = text[i - 1] if i > 0 else ""
            if prev not in (":", "("):
                while i < n and text[i] != "\n":
                    out.append(" ")
                    i += 1
                continue

        # HTML/Vue/Svelte comment <!-- ... -->
        if allow_html_comment and text.startswith("<!--", i):
            out.append("    ")
            i += 4
            while i < n:
                if text.startswith("-->", i):
                    out.append("   ")
                    i += 3
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def strip_balanced_functions(raw: str) -> str:
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        m = re.match(r"[a-zA-Z-]+\(", raw[i:])
        if m:
            depth = 1
            i += len(m.group(0))
            while i < n and depth > 0:
                if raw[i] == "(":
                    depth += 1
                elif raw[i] == ")":
                    depth -= 1
                i += 1
            out.append(" ")
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


def split_shadow_layers(raw: str) -> list[str]:
    layers: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in raw:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            part = "".join(buf).strip()
            if part:
                layers.append(part)
            buf = []
        else:
            buf.append(ch)
    part = "".join(buf).strip()
    if part:
        layers.append(part)
    return layers


def has_zero_offset_glow(shadow_val: str) -> bool:
    for layer in split_shadow_layers(shadow_val):
        if re.search(r"\binset\b", layer, re.I):
            continue
        stripped = strip_balanced_functions(layer)
        stripped = re.sub(r"#[0-9a-fA-F]{3,8}\b", " ", stripped)
        lengths: list[float] = []
        for tok in stripped.split():
            if re.match(r"^-?(?:\d+(?:\.\d+)?|\.\d+)(?:px)?$", tok, re.I):
                lengths.append(float(re.sub(r"px$", "", tok, flags=re.I)))
        if len(lengths) >= 3 and lengths[0] == 0.0 and lengths[1] == 0.0 and lengths[2] > 0.0:
            return True
    return False


def has_raw_color(clean_line: str, ext: str) -> bool:
    if re.match(r"^\s*--[\w-]+\s*:", clean_line):
        return False
    if RAW_COLOR_FN.search(clean_line):
        return True
    for m in RAW_HEX.finditer(clean_line):
        prefix = clean_line[: m.start()]
        suffix = clean_line[m.end() :]
        if re.search(r"(?:href|to|xlink:href)\s*=\s*['\"]?$", prefix, re.I):
            continue
        if re.search(r"url\(\s*['\"]?$", prefix, re.I):
            continue
        if ext in (".css", ".scss", ".less") and ":" not in prefix:
            if re.match(r"^\s*(?:[{,>+~.\[]|\s+[.#a-zA-Z])", suffix) or not suffix.strip():
                continue
        return True
    return False


def extract_class_blocks(clean_content: str) -> list[tuple[int, int, str]]:
    """Extract single- and multi-line className=... / class=... blocks with line spans."""
    blocks: list[tuple[int, int, str]] = []
    n = len(clean_content)
    for m in re.finditer(r"\b(?:className|class)\s*=\s*", clean_content):
        i = m.end()
        if i >= n:
            continue
        start_line = clean_content[: m.start()].count("\n") + 1
        ch = clean_content[i]
        if ch in ('"', "'"):
            quote = ch
            j = i + 1
            while j < n:
                if clean_content[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if clean_content[j] == quote:
                    j += 1
                    break
                j += 1
            end_line = clean_content[:j].count("\n") + 1
            blocks.append((start_line, end_line, clean_content[i:j]))
        elif ch == "{":
            depth = 1
            j = i + 1
            in_q: str | None = None
            while j < n and depth > 0:
                c = clean_content[j]
                if in_q:
                    if c == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if c == in_q:
                        in_q = None
                else:
                    if c in ('"', "'", "`"):
                        in_q = c
                    elif c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                j += 1
            end_line = clean_content[:j].count("\n") + 1
            blocks.append((start_line, end_line, clean_content[i:j]))
    return blocks


def parse_css_rule_blocks(clean_css: str, line_offset: int = 0) -> list[tuple[str, list[tuple[str, int]], int]]:
    """Parse flat and nested CSS/SCSS/LESS rule blocks (including @media and &.active) using a brace stack."""
    results: list[tuple[str, list[tuple[str, int]], int]] = []
    stack: list[tuple[str, int, list[tuple[str, int]]]] = []
    buf: list[str] = []
    buf_start_line: int | None = None
    cur_line = 1
    in_quote: str | None = None
    i = 0
    n = len(clean_css)

    def resolve_selector(header: str) -> str:
        anc_sels = [item[0] for item in stack if item[0] and not item[0].lstrip().startswith("@")]
        resolved = ""
        for part in anc_sels + [header]:
            part = re.sub(r"\s+", " ", part).strip()
            if not resolved:
                resolved = part
            elif "&" in part:
                resolved = part.replace("&", resolved)
            else:
                resolved = f"{resolved} {part}"
        return resolved

    while i < n:
        ch = clean_css[i]
        if ch == "\n":
            cur_line += 1
        if in_quote:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(clean_css[i + 1])
                if clean_css[i + 1] == "\n":
                    cur_line += 1
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue

        if ch in ('"', "'"):
            if buf_start_line is None:
                buf_start_line = cur_line
            in_quote = ch
            buf.append(ch)
            i += 1
            continue

        if ch == "{":
            header = "".join(buf).strip()
            hline = buf_start_line or cur_line
            stack.append((header, hline, []))
            buf = []
            buf_start_line = None
            i += 1
            continue

        if ch == ";":
            stmt = "".join(buf).strip()
            if stack and stmt and ":" in stmt:
                stack[-1][2].append((stmt, (buf_start_line or cur_line) + line_offset))
            buf = []
            buf_start_line = None
            i += 1
            continue

        if ch == "}":
            stmt = "".join(buf).strip()
            if stack and stmt and ":" in stmt:
                stack[-1][2].append((stmt, (buf_start_line or cur_line) + line_offset))
            buf = []
            buf_start_line = None
            if stack:
                header, hline, decls = stack.pop()
                if header and not header.lstrip().startswith("@"):
                    resolved = resolve_selector(header)
                    results.append((resolved, decls, hline + line_offset))
            i += 1
            continue

        if not ch.isspace() and buf_start_line is None:
            buf_start_line = cur_line
        buf.append(ch)
        i += 1

    return results


def iter_css_sections(clean_content: str, ext: str) -> list[tuple[str, int]]:
    if ext in (".css", ".scss", ".less"):
        return [(clean_content, 0)]
    if ext in (".vue", ".svelte"):
        sections: list[tuple[str, int]] = []
        for m in re.finditer(r"<style\b[^>]*>(.*?)</style>", clean_content, flags=re.S | re.I):
            offset = clean_content[: m.start(1)].count("\n")
            sections.append((m.group(1), offset))
        return sections
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description="UI static drift & style-grammar audit")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--manifest", help="Path to UI-DESIGN-SPEC.md containing JSON manifest")
    ap.add_argument("--primitive-paths", default="", help="Comma-separated allowed primitive dirs/files")
    ap.add_argument("--spacing", default=None)
    ap.add_argument("--radius", default=None)
    ap.add_argument("--ext", default=".css,.scss,.less,.tsx,.jsx,.ts,.vue,.svelte")
    ap.add_argument("--max-distinct-radius", type=int, default=None)
    ap.add_argument(
        "--tailwind-version",
        choices=("3", "4"),
        default="4",
        help="Tailwind CSS version for utility radius mapping (default: 4; v3 maps rounded-sm=2px)",
    )
    ap.add_argument("--scan-utilities", action="store_true", help="Scan utility classes for spacing/radius/quintuple")
    ap.add_argument("--check-entropy", action="store_true", help="Enable border/shadow/font/color/selection entropy checks")
    ap.add_argument("--show", type=int, default=3)
    a = ap.parse_args()

    manifest = load_manifest(a.manifest) if a.manifest else {}
    m_visual = manifest.get("visual") or {}
    m_grammar = manifest.get("grammar") or {}
    m_budgets = manifest.get("budgets") or {}

    spacing_allowed = (
        parse_scale(a.spacing)
        if a.spacing is not None
        else ({float(x) for x in m_visual["spacing"]} if "spacing" in m_visual else parse_scale("0,4,8,12,16,24,32,48"))
    )
    base_radius_allowed = (
        parse_scale(a.radius)
        if a.radius is not None
        else ({float(x) for x in m_visual["radius"]} if "radius" in m_visual else parse_scale("0,6,8,12,999"))
    )
    squircle_radii = {
        float(x)
        for x in (m_visual.get("radius_squircle") or [])
        if not isinstance(x, bool) and isinstance(x, (int, float))
    }
    radius_allowed = set(base_radius_allowed) | squircle_radii
    squircle_only_radii = squircle_radii - base_radius_allowed

    max_distinct_radius = (
        a.max_distinct_radius
        if a.max_distinct_radius is not None
        else int(m_budgets.get("max_distinct_non_pill_radius", 4))
    )
    util_radius_named = UTIL_RADIUS_NAMED_V3 if a.tailwind_version == "3" else UTIL_RADIUS_NAMED_V4

    prim_paths: list[str] = []
    if a.primitive_paths:
        prim_paths = [p.strip() for p in a.primitive_paths.split(",") if p.strip()]
    elif m_grammar.get("primitive_paths"):
        prim_paths = list(m_grammar["primitive_paths"])

    entropy_on = bool(a.check_entropy or a.manifest)
    max_border_styles = int(m_budgets.get("max_border_styles", 2))
    max_shadow_levels = int(m_budgets.get("max_shadow_levels", 2))
    max_font_sizes = int(m_budgets.get("max_font_sizes", 6))
    max_selection_grammars = int(m_budgets.get("max_selection_grammars", 2))
    max_ad_hoc_exceptions = int(m_budgets.get("max_ad_hoc_exceptions", 0))

    allowed = {"spacing": spacing_allowed, "radius": radius_allowed}
    exts = set(a.ext.split(","))
    total = {"spacing": 0, "radius": 0}
    distinct = {"spacing": set(), "radius": set()}
    off = {"spacing": defaultdict(list), "radius": defaultdict(list)}

    borders: dict[str, list[str]] = defaultdict(list)
    shadows: dict[str, list[str]] = defaultdict(list)
    font_sizes: dict[str, list[str]] = defaultdict(list)
    raw_colors: list[str] = []
    zero_glows: list[str] = []
    transition_alls: list[str] = []
    ad_hoc_violations: list[str] = []
    ad_hoc_exceptions: list[str] = []
    selection_fingerprints: dict[tuple[str, ...], list[str]] = defaultdict(list)
    selection_reflows: list[str] = []

    for f in iter_files(a.paths, exts):
        ext = os.path.splitext(f)[1].lower()
        in_prim = is_in_primitives(f, prim_paths)
        tok_file = is_token_file(f)
        raw_content = Path(f).read_text(encoding="utf-8", errors="ignore")
        raw_lines = raw_content.splitlines()
        clean_content = strip_comments(raw_content, ext)
        clean_lines = clean_content.splitlines()

        reported_ad_hoc_lines: set[int] = set()
        reported_zero_glow_lines: set[int] = set()

        def line_has_exc(ln_1based: int) -> bool:
            cur = raw_lines[ln_1based - 1] if 1 <= ln_1based <= len(raw_lines) else ""
            prev = raw_lines[ln_1based - 2] if ln_1based >= 2 and ln_1based - 2 < len(raw_lines) else ""
            return bool(EXCEPTION_MARK.search(cur) or EXCEPTION_MARK.search(prev))

        def span_has_exc(start_ln: int, end_ln: int) -> bool:
            lo = max(1, start_ln - 1)
            hi = min(len(raw_lines), end_ln)
            return any(EXCEPTION_MARK.search(raw_lines[k - 1]) for k in range(lo, hi + 1))

        def record_ad_hoc(ln_1based: int, has_exc: bool) -> None:
            if ln_1based in reported_ad_hoc_lines:
                return
            reported_ad_hoc_lines.add(ln_1based)
            if has_exc:
                ad_hoc_exceptions.append(f"{f}:{ln_1based}")
            else:
                ad_hoc_violations.append(f"{f}:{ln_1based}")

        for ln, line in enumerate(clean_lines, 1):
            has_exc = line_has_exc(ln)

            # 1. CSS & camelCase spacing / radius px literals
            for m in DECL.finditer(line):
                val_raw = m.group("val")
                if is_ts_type_annotation(val_raw):
                    continue
                kind = "radius" if RADIUS_RE.fullmatch(m.group("prop")) else "spacing"
                for v in PX.findall(val_raw):
                    total[kind] += 1
                    n = abs(float(v))
                    distinct[kind].add(n)
                    if n not in allowed[kind]:
                        off[kind][n].append(f"{f}:{ln}")

            # 2. Optional utility-class scanning
            if a.scan_utilities:
                for m in UTIL_SPACING.finditer(line):
                    raw = m.group(1)
                    n = float(raw[1:-3]) if raw.startswith("[") else float(raw) * 4.0
                    total["spacing"] += 1
                    distinct["spacing"].add(n)
                    if n not in allowed["spacing"]:
                        off["spacing"][n].append(f"{f}:{ln}")
                for m in UTIL_RADIUS.finditer(line):
                    size = m.group("size") or "DEFAULT"
                    if size.startswith("["):
                        n = float(size[1:-3])
                    else:
                        n = util_radius_named.get(size, None)
                    if n is not None:
                        total["radius"] += 1
                        distinct["radius"].add(n)
                        if n not in allowed["radius"]:
                            off["radius"][n].append(f"{f}:{ln}")

            # 3. transition: all (CSS, JS camelCase string, & Tailwind transition-all)
            if entropy_on and (TRANSITION_ALL.search(line) or UTIL_TRANSITION_ALL.search(line)):
                transition_alls.append(f"{f}:{ln}")

            # 4. Entropy checks (border / shadow / font-size / raw colors)
            if entropy_on:
                for m in BORDER_DECL.finditer(line):
                    if is_ts_type_annotation(m.group(1)):
                        continue
                    val = normalize_decl_val(m.group(1))
                    if val not in ("", "0", "none", "0px", "inherit", "transparent"):
                        borders[val].append(f"{f}:{ln}")
                for m in SHADOW_DECL.finditer(line):
                    if is_ts_type_annotation(m.group(1)):
                        continue
                    val = normalize_decl_val(m.group(1))
                    if val not in ("", "none", "0", "inherit"):
                        shadows[val].append(f"{f}:{ln}")
                        if has_zero_offset_glow(val) and ln not in reported_zero_glow_lines:
                            reported_zero_glow_lines.add(ln)
                            zero_glows.append(f"{f}:{ln}")
                for m in FONTSIZE_DECL.finditer(line):
                    if is_ts_type_annotation(m.group(1)):
                        continue
                    val = normalize_decl_val(m.group(1))
                    if val and not val.startswith("var("):
                        font_sizes[val].append(f"{f}:{ln}")
                if not tok_file and not in_prim and not has_exc:
                    if has_raw_color(line, ext):
                        raw_colors.append(f"{f}:{ln}")

            # 5. Page-layer Visual Quintuple Ban (only when --primitive-paths provided)
            if prim_paths and not in_prim and not tok_file:
                has_border_q = any(
                    not is_ts_type_annotation(m.group(1))
                    and normalize_decl_val(m.group(1)) not in ("", "0", "none", "0px", "inherit", "transparent")
                    for m in BORDER_DECL.finditer(line)
                )
                has_radius_q = any(
                    not is_ts_type_annotation(m.group("val"))
                    for m in DECL.finditer(line)
                    if RADIUS_RE.fullmatch(m.group("prop"))
                )
                has_shadow_q = any(
                    not is_ts_type_annotation(m.group(1))
                    and normalize_decl_val(m.group(1)) not in ("", "none", "0", "inherit")
                    for m in SHADOW_DECL.finditer(line)
                )
                has_bg_q = any(
                    not is_ts_type_annotation(m.group(1))
                    and normalize_decl_val(m.group(1)) not in ("", *TRIVIAL_BG_VALS)
                    for m in BG_DECL.finditer(line)
                )
                css_quintuple = has_border_q or has_radius_q or has_shadow_q or has_bg_q
                util_hits = 0
                if a.scan_utilities:
                    util_hits = sum(
                        1
                        for rx in (
                            UTIL_QUINTUPLE_BG,
                            UTIL_QUINTUPLE_BORDER,
                            UTIL_RADIUS,
                            UTIL_QUINTUPLE_SHADOW,
                            UTIL_QUINTUPLE_SELECTION,
                        )
                        if rx.search(line)
                    )
                if css_quintuple or util_hits >= 2:
                    record_ad_hoc(ln, has_exc)

        # 5b. Multi-line JSX/HTML className/class aggregation to prevent newline bypass
        if prim_paths and not in_prim and not tok_file and a.scan_utilities:
            for start_ln, end_ln, block_text in extract_class_blocks(clean_content):
                if any(ln_i in reported_ad_hoc_lines for ln_i in range(start_ln, end_ln + 1)):
                    continue
                util_hits = sum(
                    1
                    for rx in (
                        UTIL_QUINTUPLE_BG,
                        UTIL_QUINTUPLE_BORDER,
                        UTIL_RADIUS,
                        UTIL_QUINTUPLE_SHADOW,
                        UTIL_QUINTUPLE_SELECTION,
                    )
                    if rx.search(block_text)
                )
                if util_hits >= 2:
                    record_ad_hoc(start_ln, span_has_exc(start_ln, end_ln))

        # 6. Nested CSS/SCSS rule-block analysis (selection fingerprinting, reflow, multiline shadow, & page-layer selection ban)
        for css_chunk, line_offset in iter_css_sections(clean_content, ext):
            for sel, decls, block_ln in parse_css_rule_blocks(css_chunk, line_offset):
                # Multi-line box-shadow glow check inside parsed CSS declarations
                if entropy_on:
                    for decl_text, d_ln in decls:
                        if ":" not in decl_text:
                            continue
                        d_prop, d_val = decl_text.split(":", 1)
                        if d_prop.strip().lower() == "box-shadow":
                            norm_sh = normalize_decl_val(d_val)
                            if norm_sh not in ("", "none", "0", "inherit") and has_zero_offset_glow(norm_sh):
                                if d_ln not in reported_zero_glow_lines:
                                    reported_zero_glow_lines.add(d_ln)
                                    zero_glows.append(f"{f}:{d_ln}")

                if not SELECTION_SELECTOR.search(sel):
                    continue

                # Page-layer Visual Quintuple: 5th member (selection-state rule outside primitive_paths)
                if prim_paths and not in_prim and not tok_file and decls:
                    end_ln = max(d_ln for _, d_ln in decls)
                    if not any(ln_i in reported_ad_hoc_lines for ln_i in range(block_ln, end_ln + 1)):
                        record_ad_hoc(block_ln, span_has_exc(block_ln, end_ln))

                if not entropy_on:
                    continue

                props = set()
                has_reflow = False
                for decl_text, _ in decls:
                    if ":" not in decl_text:
                        continue
                    prop = decl_text.split(":", 1)[0].strip().lower()
                    if prop in (
                        "background",
                        "background-color",
                        "color",
                        "border",
                        "border-color",
                        "border-bottom",
                        "border-left",
                        "box-shadow",
                        "outline",
                    ):
                        props.add("background" if prop == "background-color" else prop)
                    if prop in ("font-weight", "border-width", "border-left-width", "border-bottom-width"):
                        has_reflow = True
                if props:
                    selection_fingerprints[tuple(sorted(props))].append(f"{f}:{block_ln} ({sel[:40]})")
                if has_reflow:
                    selection_reflows.append(f"{f}:{block_ln} ({sel[:40]})")

    bad = 0
    for kind in ("spacing", "radius"):
        count = sum(len(v) for v in off[kind].values())
        bad += count
        pct = (count / total[kind] * 100) if total[kind] else 0
        print(
            f"[{kind}] scale={sorted(allowed[kind])}  literals={total[kind]}  distinct={len(distinct[kind])}  off-scale={count} ({pct:.0f}%)"
        )
        for val, locs in sorted(off[kind].items(), key=lambda kv: -len(kv[1])):
            more = f" …+{len(locs) - a.show}" if len(locs) > a.show else ""
            print(f"  {val:g}px ×{len(locs)}  " + ", ".join(locs[: a.show]) + more)

    non_pill_radii = sorted(r for r in distinct["radius"] if 0 < r < 900 and r not in squircle_only_radii)
    if len(non_pill_radii) > max_distinct_radius:
        bad += 1
        print(f"[radius-budget] FAIL: {len(non_pill_radii)} distinct non-zero/non-pill radii {non_pill_radii} > max {max_distinct_radius}")
    if squircle_only_radii:
        used_squircle = sorted(r for r in distinct["radius"] if r in squircle_only_radii and 0 < r < 900)
        if len(used_squircle) > max_distinct_radius:
            bad += 1
            print(f"[radius-squircle-budget] FAIL: {len(used_squircle)} squircle radii {used_squircle} > max {max_distinct_radius}")

    if entropy_on:
        print(
            f"[entropy] borders={len(borders)}/{max_border_styles}  shadows={len(shadows)}/{max_shadow_levels}  "
            f"font-sizes={len(font_sizes)}/{max_font_sizes}  selection-recipes={len(selection_fingerprints)}/{max_selection_grammars}  "
            f"raw-colors={len(raw_colors)}  transition-all={len(transition_alls)}"
        )
        if len(borders) > max_border_styles:
            bad += 1
            print(f"[border-budget] FAIL: {len(borders)} distinct border styles > max {max_border_styles}: {list(borders)[:5]}")
        if len(shadows) > max_shadow_levels:
            bad += 1
            print(f"[shadow-budget] FAIL: {len(shadows)} distinct box-shadow levels > max {max_shadow_levels}")
        if zero_glows:
            bad += 1
            print(f"[zero-offset-glow] FAIL: {len(zero_glows)} hit(s)  " + ", ".join(zero_glows[: a.show]))
        if len(font_sizes) > max_font_sizes:
            bad += 1
            print(f"[font-size-budget] FAIL: {len(font_sizes)} distinct font-sizes > max {max_font_sizes}: {sorted(font_sizes)[:8]}")
        if raw_colors:
            bad += 1
            print(f"[raw-color] FAIL: {len(raw_colors)} raw color escape(s) outside token/primitive files  " + ", ".join(raw_colors[: a.show]))
        if transition_alls:
            bad += 1
            print(f"[transition-all] FAIL: {len(transition_alls)} hit(s)  " + ", ".join(transition_alls[: a.show]))
        if len(selection_fingerprints) > max_selection_grammars:
            bad += 1
            print(f"[selection-grammar] FAIL: {len(selection_fingerprints)} distinct selection recipes > max {max_selection_grammars}")
            for fp, locs in selection_fingerprints.items():
                print(f"  recipe={list(fp)}  " + ", ".join(locs[: a.show]))
        if selection_reflows:
            bad += 1
            print(f"[selection-reflow] FAIL: font-weight/border-width changed in selection rule  " + ", ".join(selection_reflows[: a.show]))

    if prim_paths:
        if ad_hoc_violations:
            bad += len(ad_hoc_violations)
            print(f"[ad-hoc-style] FAIL: {len(ad_hoc_violations)} visual-quintuple write(s) outside primitive_paths  " + ", ".join(ad_hoc_violations[: a.show]))
        if len(ad_hoc_exceptions) > max_ad_hoc_exceptions:
            bad += 1
            print(f"[ad-hoc-exceptions] FAIL: {len(ad_hoc_exceptions)} ui-exception(s) > max {max_ad_hoc_exceptions}")
        elif not ad_hoc_violations:
            print(f"[layer-boundary] PASS: 0 ad-hoc visual-quintuple writes outside primitive_paths (exceptions={len(ad_hoc_exceptions)}/{max_ad_hoc_exceptions})")

    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
