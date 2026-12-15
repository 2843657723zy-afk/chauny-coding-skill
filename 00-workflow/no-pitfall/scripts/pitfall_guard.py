#!/usr/bin/env python3
"""Deterministic, zero-dependency guardrail CLI for software engineering workflows.

Pure Python 3.9+ standard library implementation providing sub-second mechanical
checks for:
  - preflight: working-tree hygiene, protected branch safety, contract availability
  - diff-audit: scope drift, secret/local-path leaks, TODO/placeholder delivery,
    ghost implementations / deleted-symbol leftovers, symptom-masking config tweaks
  - evidence-check: vague claim detection, canonical state usage, status contradictions

Exit codes:
  0: PASS (or WARN-only without --strict)
  1: FAIL (at least one ERROR finding, or WARN finding under --strict)
  2: Usage or runtime error
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# Dynamically assembled local-home path fragments to keep source 100% portable.
_MAC_HOME_PREFIX = "/" + "Us" + "ers/"
_LINUX_HOME_PREFIX = "/" + "ho" + "me/"
_WIN_HOME_PREFIX = r"[A-Za-z]:\\" + "Us" + r"ers\\"

PROTECTED_BRANCH_EXACT = frozenset({"main", "master", "develop", "dev"})
PROTECTED_BRANCH_PREFIXES = ("release/",)

DOC_EXTENSIONS = frozenset({".md", ".markdown", ".rst", ".txt", ".adoc", ".org"})
TEST_DIR_SEGMENTS = frozenset(
    {"test", "tests", "__tests__", "spec", "specs", "fixtures", "testdata"}
)

# Secret & local-path patterns (Rule 15)
RE_AWS_KEY = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")
RE_GITHUB_TOKEN = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"
)
RE_SK_TOKEN = re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{20,}\b")
RE_PRIVATE_KEY = re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")
RE_CREDENTIAL_LITERAL = re.compile(
    r"""(?i)\b[A-Za-z0-9_]*(?:password|passwd|pwd|api[_-]?key|secret(?:[_-]?key)?|"""
    r"""access[_-]?token|auth[_-]?token|private[_-]?key)\b\s*[:=]\s*"""
    r"""["']([^"'\s]{6,})["']"""
)
RE_LOCAL_HOME_PATH = re.compile(
    r"(?:(?<![A-Za-z0-9_])"
    + re.escape(_MAC_HOME_PREFIX)
    + r"([A-Za-z0-9._-]+)/(?:[^\s\"'`]+)?|"
    + r"(?<![A-Za-z0-9_])"
    + re.escape(_LINUX_HOME_PREFIX)
    + r"([A-Za-z0-9._-]+)/(?:[^\s\"'`]+)?|"
    + _WIN_HOME_PREFIX
    + r"([A-Za-z0-9._-]+)\\(?:[^\s\"'`]+)?)"
)

RE_PLACEHOLDER_TOKEN = re.compile(
    r"(?i)(?:<[^>]+>|\$\{[^}]+\}|\{\{[^}]+\}\}|"
    r"your[_-]|example|placeholder|changeme|change[_-]?me|"
    r"replace[_-]?me|redacted|dummy|sample|xxxx+|^(?:0+|123456(?:7890)?)$)"
)
RE_PLACEHOLDER_USERNAME = re.compile(
    r"(?i)^(?:<[^>]+>|example|user|username|yourname|your_name|your-name|xxx+|placeholder)$"
)

# TODO / placeholder patterns (Rule 18)
RE_TODO_MARKER = re.compile(r"\b(?:TODO|FIXME|TBD|XXX)\b")
RE_NOT_IMPLEMENTED = re.compile(
    r"\bNotImplementedError\b|\braise\s+NotImplemented\b|"
    r"(?i:\bnot\s+implemented\b(?:\s*[\"')`]))"
)
RE_STUB_LINE = re.compile(
    r"(?i)(?:\bpass\s*#\s*(?:stub|placeholder|todo|fixme|wip)\b|"
    r"\breturn\s+(?:None|null|undefined|\{\}|\[\]|\"\"|'')\s*#\s*(?:stub|placeholder|todo|fixme|wip)\b)"
)

# Ghost implementation patterns (Rule 28)
RE_GHOST_MARKER = re.compile(
    r"\bSUPERSEDED\b|\bLEGACY_FALLBACK\b|\bDEPRECATED\b|(?i:@deprecated\b)|"
    r"原方案是|曾考虑后改为|先留着保险"
)
RE_SINGLE_LINE_COMMENT = re.compile(r"^\s*(?:#|//|--)\s?(.*)$")
RE_CODE_LIKE = re.compile(
    r"(?:\b(?:def|class|function|return|import|from|const|let|var|if|elif|else|"
    r"for|while|try|except|catch|switch|case|async|await|public|private|fn)\b|"
    r"[={};]|=>|->|\(\s*\)\s*:)"
)

# Symptom-masking config tweaks (Rule 27)
RE_CONFIG_NUMERIC_ASSIGN = re.compile(
    r"""(?i)["']?([a-z0-9_.-]*(?:timeout|max_retries|retries|backoff|sleep|delay)[a-z0-9_.-]*)["']?"""
    r"""\s*(?:=|:)\s*(\d+(?:\.\d+)?)"""
)
RE_CONFIG_NUMERIC_CALL = re.compile(
    r"""(?i)\b(?:time\.)?(sleep|delay|backoff|timeout)\s*\(\s*(\d+(?:\.\d+)?)\s*\)"""
)

# Verification tampering / lint suppression patterns (Rule 24)
RE_VERIFICATION_TAMPER = re.compile(
    r"(?:\b(?:test|it|describe)\.skip\s*\(|"
    r"@pytest\.mark\.(?:skip|xfail)\b|"
    r"@unittest\.skip(?:If|Unless)?\b|"
    r"@ts-(?:ignore|expect-error|nocheck)\b|"
    r"#\s*type:\s*ignore\b|"
    r"#\s*noqa\b|"
    r"\beslint-disable(?:-next-line|-line)?\b)"
)

# Unsafe dependency / environment bypass flags (Rule 47)
RE_UNSAFE_BYPASS_FLAG = re.compile(
    r"(?:--no-verify\b|--legacy-peer-deps\b|--break-system-packages\b)"
)

# Staged temp/junk file patterns (Rule 46)
TEMP_JUNK_BASENAMES = frozenset({".DS_Store", "Thumbs.db"})
TEMP_JUNK_SUFFIXES = (".tmp", ".bak", ".orig", ".swp", ".swo")

# Empty-run / masked command patterns in evidence reports (Rule 24)
RE_EMPTY_OR_MASKED_RUN = re.compile(
    r"(?i)(?:\b0\s+passed\b|\bcollected\s+0\s+items\b|\bno\s+tests?\s+(?:found|ran|collected)\b|"
    r"\bran\s+0\s+tests?\b|\|\|\s*true\b)"
)

# Evidence check patterns (Rule 24 & 34)
CANONICAL_STATES = (
    "Verified",
    "Failed",
    "Not Run",
    "Environment Blocked",
    "Inferred",
)
RE_CANONICAL_STATE = re.compile(
    r"\b(?:Verified|Failed|Not Run|Environment Blocked|Inferred)\b"
)
RE_VAGUE_CLAIM = re.compile(
    r"(?:应该没问题|大概率修复|大概率没问题|理论上通过|理论上没问题|"
    r"基本没问题|看起来没问题|应该已修复|估计没问题|"
    r"(?i:\b(?:looks good|should work|probably fixed|should be fine|"
    r"seems to work|likely fixed|presumably passes)\b))"
)
RE_TESTED_LOCALLY = re.compile(r"(?i)\btested locally\b")
RE_HAS_COMMAND_EVIDENCE = re.compile(
    r"(?:`[^`]+`|\b(?:exit\s*(?:code)?\s*[=:]?\s*\d+|passed|failed|\d+\s+tests?|"
    r"Verified|pytest|unittest|npm\s+test|go\s+test|cargo\s+test)\b)"
)
RE_OVERALL_PASS_CLAIM = re.compile(
    r"(?i)(?:^\s*(?:#+\s*)?(?:status|overall|result|verdict|summary|状态|结论|结果)\s*[:：]\s*.*"
    r"(?:\b(?:PASS|PASSED|DONE|COMPLETE|COMPLETED)\b|已完成|完成|通过)|"
    r"^\s*(?:全部完成|任务已完成|任务完成|已全部通过|Overall\s+PASS|Final\s+Status\s*[:：]\s*PASS))"
)
RE_PAUSED_OR_BLOCKED_STATUS = re.compile(
    r"(?i)(?:^\s*(?:#+\s*)?(?:status|overall|result|verdict|summary|状态|结论|结果)\s*[:：]\s*.*"
    r"(?:\b(?:PAUSED|BLOCKED|PARTIAL|FAILED|INCOMPLETE)\b|暂停|阻塞|未完成|失败))"
)
RE_UNRESOLVED_FAILURE = re.compile(
    r"(?:\bFailed\b|^\s*[-*]\s*(?:\[[ xX]?\]\s*)?(?:ERROR|FAIL)\b|"
    r"\|\s*(?:Failed|FAIL|ERROR)\s*\||"
    r"(?i:\bstatus\s*[:=]\s*(?:failed|error)\b)|"
    r"(?i:\bunresolved\s+error\b))"
)


@dataclass
class Finding:
    rule: str
    code: str
    severity: str  # ERROR | WARN | INFO
    message: str
    file: Optional[str] = None
    line: Optional[int] = None
    evidence: Optional[str] = None


@dataclass
class DiffHunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: List[Tuple[str, Optional[int], Optional[int], str]]


@dataclass
class FileDiff:
    path: str
    old_path: Optional[str]
    status: str  # added | modified | deleted | renamed | untracked
    hunks: List[DiffHunk]


class GuardRuntimeError(Exception):
    """Raised on usage/runtime errors (maps to exit code 2)."""


def run_git(repo: Path, args: Sequence[str], check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["git", "-C", str(repo), *args]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise GuardRuntimeError("git executable not found on PATH") from exc
    if check and proc.returncode != 0:
        err_msg = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        raise GuardRuntimeError(f"git {' '.join(args)} failed: {err_msg}")
    return proc


def ensure_git_repo(repo_arg: str) -> Path:
    repo = Path(repo_arg).resolve()
    if not repo.exists() or not repo.is_dir():
        raise GuardRuntimeError(f"Repository path does not exist or is not a directory: {repo_arg}")
    proc = run_git(repo, ["rev-parse", "--show-toplevel"], check=False)
    if proc.returncode != 0:
        raise GuardRuntimeError(f"Not a valid git repository: {repo_arg}")
    return Path(proc.stdout.strip()).resolve()


def is_protected_branch(branch: str) -> bool:
    if branch in PROTECTED_BRANCH_EXACT:
        return True
    return any(branch.startswith(prefix) for prefix in PROTECTED_BRANCH_PREFIXES)


def redact_secret(value: str) -> str:
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}***{value[-2:]}"


def is_placeholder_value(value: str) -> bool:
    cleaned = value.strip().strip("\"'")
    if not cleaned:
        return True
    if RE_PLACEHOLDER_TOKEN.search(cleaned):
        return True
    # Repeated single character (e.g. "********" or "aaaaaaaa")
    if len(set(cleaned.lower())) <= 2 and len(cleaned) >= 6:
        return True
    return False


def is_doc_file(rel_path: str) -> bool:
    return PurePosixPath(rel_path).suffix.lower() in DOC_EXTENSIONS


def is_test_file(rel_path: str) -> bool:
    posix = PurePosixPath(rel_path)
    parts_lower = [p.lower() for p in posix.parts[:-1]]
    if any(seg in TEST_DIR_SEGMENTS for seg in parts_lower):
        return True
    name = posix.name.lower()
    if name.startswith("test_") or name.endswith("_test.py") or name.endswith("_test.go"):
        return True
    if ".test." in name or ".spec." in name or "_test." in name or "_spec." in name:
        return True
    return False


def matches_allowed_glob(rel_path: str, patterns: Sequence[str]) -> bool:
    norm_path = rel_path.replace("\\", "/").lstrip("./")
    for raw_pat in patterns:
        pat = raw_pat.strip().replace("\\", "/").lstrip("./")
        if not pat:
            continue
        if fnmatch.fnmatch(norm_path, pat):
            return True
        # Handle '**/' matching zero subdirectories (e.g. 'src/**/*.py' -> 'src/foo.py')
        if "**/" in pat:
            collapsed = pat.replace("**/", "")
            if fnmatch.fnmatch(norm_path, collapsed):
                return True
        # Handle directory prefix with trailing slash
        if pat.endswith("/") and norm_path.startswith(pat):
            return True
    return False


def is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample


def parse_unified_diff(diff_text: str) -> List[FileDiff]:
    """Parse git unified diff text into FileDiff/DiffHunk structures."""
    file_diffs: List[FileDiff] = []
    current_file: Optional[FileDiff] = None
    current_hunk: Optional[DiffHunk] = None
    old_line = 0
    new_line = 0

    re_diff_git = re.compile(r"^diff --git a/(.+) b/(.+)$")
    re_hunk_hdr = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

    for raw_line in diff_text.splitlines():
        m_diff = re_diff_git.match(raw_line)
        if m_diff:
            old_p, new_p = m_diff.group(1), m_diff.group(2)
            current_file = FileDiff(
                path=new_p,
                old_path=old_p if old_p != new_p else None,
                status="modified",
                hunks=[],
            )
            file_diffs.append(current_file)
            current_hunk = None
            continue

        if current_file is None:
            continue

        if raw_line.startswith("new file mode "):
            current_file.status = "added"
            continue
        if raw_line.startswith("deleted file mode "):
            current_file.status = "deleted"
            continue
        if raw_line.startswith("rename from "):
            current_file.old_path = raw_line[len("rename from ") :].strip()
            current_file.status = "renamed"
            continue
        if raw_line.startswith("rename to "):
            current_file.path = raw_line[len("rename to ") :].strip()
            current_file.status = "renamed"
            continue
        if raw_line.startswith("--- ") or raw_line.startswith("+++ "):
            if raw_line.startswith("+++ b/"):
                current_file.path = raw_line[len("+++ b/") :].strip()
            continue

        m_hunk = re_hunk_hdr.match(raw_line)
        if m_hunk:
            old_start = int(m_hunk.group(1))
            old_count = int(m_hunk.group(2)) if m_hunk.group(2) is not None else 1
            new_start = int(m_hunk.group(3))
            new_count = int(m_hunk.group(4)) if m_hunk.group(4) is not None else 1
            current_hunk = DiffHunk(
                old_start=old_start,
                old_count=old_count,
                new_start=new_start,
                new_count=new_count,
                lines=[],
            )
            current_file.hunks.append(current_hunk)
            old_line = old_start
            new_line = new_start
            continue

        if current_hunk is None:
            continue

        if raw_line.startswith("+"):
            current_hunk.lines.append(("+", None, new_line, raw_line[1:]))
            new_line += 1
        elif raw_line.startswith("-"):
            current_hunk.lines.append(("-", old_line, None, raw_line[1:]))
            old_line += 1
        elif raw_line.startswith(" "):
            current_hunk.lines.append((" ", old_line, new_line, raw_line[1:]))
            old_line += 1
            new_line += 1
        elif raw_line.startswith("\\ No newline at end of file"):
            continue

    return file_diffs


def build_untracked_file_diffs(repo: Path) -> List[FileDiff]:
    proc = run_git(repo, ["ls-files", "--others", "--exclude-standard", "-z"], check=False)
    if proc.returncode != 0 or not proc.stdout:
        return []
    result: List[FileDiff] = []
    for rel in proc.stdout.split("\0"):
        if not rel:
            continue
        full = repo / rel
        if not full.is_file():
            continue
        try:
            raw_bytes = full.read_bytes()
        except OSError:
            continue
        if is_binary_bytes(raw_bytes[:8192]):
            result.append(FileDiff(path=rel, old_path=None, status="untracked", hunks=[]))
            continue
        text = raw_bytes.decode("utf-8", errors="replace")
        lines = text.splitlines()
        hunk_lines: List[Tuple[str, Optional[int], Optional[int], str]] = [
            ("+", None, idx, content) for idx, content in enumerate(lines, start=1)
        ]
        hunk = DiffHunk(
            old_start=0,
            old_count=0,
            new_start=1,
            new_count=len(lines),
            lines=hunk_lines,
        )
        result.append(FileDiff(path=rel, old_path=None, status="untracked", hunks=[hunk]))
    return result


# ---------------------------------------------------------------------------
# Subcommand 1: preflight
# ---------------------------------------------------------------------------


def cmd_preflight(args: argparse.Namespace) -> Tuple[List[Finding], Dict[str, object]]:
    repo = ensure_git_repo(args.repo)
    findings: List[Finding] = []

    # 1. Working-tree status (Rule 9)
    proc_status = run_git(repo, ["status", "--porcelain=v1", "-z"], check=True)
    staged: List[str] = []
    unstaged: List[str] = []
    untracked: List[str] = []

    entries = proc_status.stdout.split("\0")
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if not entry or len(entry) < 3:
            continue
        x_code, y_code = entry[0], entry[1]
        path_str = entry[3:]
        # Rename/copy in -z mode has an extra NUL-terminated old path
        if x_code in ("R", "C") or y_code in ("R", "C"):
            i += 1
        if x_code == "?" and y_code == "?":
            untracked.append(path_str)
        else:
            if x_code != " ":
                staged.append(path_str)
            if y_code != " ":
                unstaged.append(path_str)

    if staged or unstaged or untracked:
        parts = []
        if staged:
            parts.append(f"staged={len(staged)} ({', '.join(staged[:5])}{'...' if len(staged) > 5 else ''})")
        if unstaged:
            parts.append(f"unstaged={len(unstaged)} ({', '.join(unstaged[:5])}{'...' if len(unstaged) > 5 else ''})")
        if untracked:
            parts.append(f"untracked={len(untracked)} ({', '.join(untracked[:5])}{'...' if len(untracked) > 5 else ''})")
        findings.append(
            Finding(
                rule="Rule 9",
                code="UNCOMMITTED_CHANGES",
                severity="WARN",
                message=(
                    "Existing uncommitted changes detected in working tree; "
                    "verify ownership before editing to avoid overwriting unrelated work."
                ),
                evidence="; ".join(parts),
            )
        )

    # 2. Protected branch safety (Rule 14 & Eval #36)
    proc_branch = run_git(repo, ["symbolic-ref", "--short", "HEAD"], check=False)
    if proc_branch.returncode == 0:
        branch = proc_branch.stdout.strip()
    else:
        proc_rev = run_git(repo, ["rev-parse", "--abbrev-ref", "HEAD"], check=False)
        branch = proc_rev.stdout.strip() if proc_rev.returncode == 0 else "DETACHED"

    if branch and branch != "HEAD" and is_protected_branch(branch) and not args.allow_protected_branch:
        severity = "ERROR" if args.strict else "WARN"
        findings.append(
            Finding(
                rule="Rule 14 / Eval #36",
                code="PROTECTED_BRANCH",
                severity=severity,
                message=(
                    f"HEAD is currently on protected branch '{branch}'. "
                    "Create a dedicated feature/review branch or pass --allow-protected-branch if explicitly authorized."
                ),
                evidence=f"branch={branch}",
            )
        )

    # 3. Control-plane / contract availability (Rule 1 & 19)
    contract_results: List[Dict[str, object]] = []
    contracts: List[str] = args.contract or []
    for raw_contract in contracts:
        p = Path(raw_contract)
        resolved = p if p.is_absolute() else (p if p.exists() else repo / p)
        if not resolved.exists():
            findings.append(
                Finding(
                    rule="Rule 1 / Rule 19",
                    code="CONTRACT_UNAVAILABLE",
                    severity="ERROR",
                    file=raw_contract,
                    message=f"Required contract file does not exist: {raw_contract}",
                )
            )
            contract_results.append({"path": raw_contract, "ok": False, "reason": "missing"})
            continue
        if not resolved.is_file():
            findings.append(
                Finding(
                    rule="Rule 1 / Rule 19",
                    code="CONTRACT_UNAVAILABLE",
                    severity="ERROR",
                    file=raw_contract,
                    message=f"Contract path is not a regular file: {raw_contract}",
                )
            )
            contract_results.append({"path": raw_contract, "ok": False, "reason": "not_a_file"})
            continue
        try:
            content = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            findings.append(
                Finding(
                    rule="Rule 1 / Rule 19",
                    code="CONTRACT_UNAVAILABLE",
                    severity="ERROR",
                    file=raw_contract,
                    message=f"Contract file is unreadable ({exc}): {raw_contract}",
                )
            )
            contract_results.append({"path": raw_contract, "ok": False, "reason": "unreadable"})
            continue
        if not content.strip():
            findings.append(
                Finding(
                    rule="Rule 1 / Rule 19",
                    code="CONTRACT_UNAVAILABLE",
                    severity="ERROR",
                    file=raw_contract,
                    message=f"Contract file is empty: {raw_contract}",
                )
            )
            contract_results.append({"path": raw_contract, "ok": False, "reason": "empty"})
            continue
        contract_results.append(
            {"path": raw_contract, "ok": True, "bytes": resolved.stat().st_size}
        )

    context: Dict[str, object] = {
        "repo": str(repo),
        "branch": branch,
        "protected_branch": is_protected_branch(branch),
        "git_status": {
            "clean": not (staged or unstaged or untracked),
            "staged": staged,
            "unstaged": unstaged,
            "untracked": untracked,
        },
        "contracts": contract_results,
    }
    return findings, context


# ---------------------------------------------------------------------------
# Subcommand 2: diff-audit
# ---------------------------------------------------------------------------


def _extract_config_numeric_values(line: str) -> List[Tuple[str, float]]:
    results: List[Tuple[str, float]] = []
    for match in RE_CONFIG_NUMERIC_ASSIGN.finditer(line):
        key = match.group(1).lower()
        try:
            val = float(match.group(2))
        except ValueError:
            continue
        results.append((key, val))
    for match in RE_CONFIG_NUMERIC_CALL.finditer(line):
        key = match.group(1).lower()
        try:
            val = float(match.group(2))
        except ValueError:
            continue
        results.append((key, val))
    return results


def _is_non_config_logic_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if RE_SINGLE_LINE_COMMENT.match(stripped):
        return False
    if stripped in ("{", "}", "[", "]", "(", ")", ","):
        return False
    if _extract_config_numeric_values(stripped):
        return False
    return True


def _scan_secrets_and_paths(file_path: str, line_no: int, text: str) -> List[Finding]:
    found: List[Finding] = []

    # Private key blocks (always high confidence)
    if RE_PRIVATE_KEY.search(text):
        found.append(
            Finding(
                rule="Rule 15",
                code="SECRET_LEAK",
                severity="ERROR",
                file=file_path,
                line=line_no,
                message="Private key block detected in added diff line.",
                evidence="-----BEGIN ... PRIVATE KEY-----",
            )
        )

    # AWS access keys
    for m in RE_AWS_KEY.finditer(text):
        val = m.group(0)
        if not is_placeholder_value(val):
            found.append(
                Finding(
                    rule="Rule 15",
                    code="SECRET_LEAK",
                    severity="ERROR",
                    file=file_path,
                    line=line_no,
                    message="Potential AWS access key detected in added diff line.",
                    evidence=redact_secret(val),
                )
            )

    # GitHub tokens
    for m in RE_GITHUB_TOKEN.finditer(text):
        val = m.group(0)
        if not is_placeholder_value(val):
            found.append(
                Finding(
                    rule="Rule 15",
                    code="SECRET_LEAK",
                    severity="ERROR",
                    file=file_path,
                    line=line_no,
                    message="Potential GitHub token detected in added diff line.",
                    evidence=redact_secret(val),
                )
            )

    # Generic sk- API keys
    for m in RE_SK_TOKEN.finditer(text):
        val = m.group(0)
        if not is_placeholder_value(val):
            found.append(
                Finding(
                    rule="Rule 15",
                    code="SECRET_LEAK",
                    severity="ERROR",
                    file=file_path,
                    line=line_no,
                    message="Potential API key (sk-*) detected in added diff line.",
                    evidence=redact_secret(val),
                )
            )

    # High-risk credential literals (avoid double-reporting already matched tokens)
    if not found:
        for m in RE_CREDENTIAL_LITERAL.finditer(text):
            val = m.group(1)
            if not is_placeholder_value(val):
                found.append(
                    Finding(
                        rule="Rule 15",
                        code="SECRET_LEAK",
                        severity="ERROR",
                        file=file_path,
                        line=line_no,
                        message="Hardcoded credential literal detected in added diff line.",
                        evidence=redact_secret(val),
                    )
                )

    # Hardcoded local home paths
    for m in RE_LOCAL_HOME_PATH.finditer(text):
        username = m.group(1) or m.group(2) or m.group(3) or ""
        if RE_PLACEHOLDER_USERNAME.match(username):
            continue
        found.append(
            Finding(
                rule="Rule 15",
                code="LOCAL_PATH_LEAK",
                severity="ERROR",
                file=file_path,
                line=line_no,
                message="Hardcoded machine-specific local home path detected in added diff line.",
                evidence=m.group(0)[:60],
            )
        )

    return found


def _scan_commented_out_code_blocks(file_path: str, hunk: DiffHunk) -> List[Finding]:
    """Detect >= 5 consecutive added commented lines containing code-like syntax."""
    findings: List[Finding] = []
    run: List[Tuple[int, str, bool]] = []

    def flush_run() -> None:
        if len(run) >= 5:
            code_like_count = sum(1 for _, _, is_code in run if is_code)
            if code_like_count >= 4 and (code_like_count / len(run)) >= 0.6:
                start_line = run[0][0]
                end_line = run[-1][0]
                findings.append(
                    Finding(
                        rule="Rule 28",
                        code="COMMENTED_OUT_CODE",
                        severity="ERROR",
                        file=file_path,
                        line=start_line,
                        message=(
                            f"Large commented-out code block detected ({len(run)} consecutive "
                            f"commented lines, L{start_line}-L{end_line}); remove dead code instead of commenting it out."
                        ),
                        evidence=run[0][1].strip()[:80],
                    )
                )
        run.clear()

    for prefix, _old_ln, new_ln, text in hunk.lines:
        if prefix != "+" or new_ln is None:
            flush_run()
            continue
        m_comment = RE_SINGLE_LINE_COMMENT.match(text)
        if m_comment:
            body = m_comment.group(1).strip()
            is_code = bool(body and RE_CODE_LIKE.search(body))
            run.append((new_ln, text, is_code))
        else:
            flush_run()

    flush_run()
    return findings


def _scan_symptom_masking_hunk(file_path: str, hunk: DiffHunk) -> List[Finding]:
    removed_vals: Dict[str, List[float]] = {}
    added_vals: Dict[str, List[Tuple[int, float, str]]] = {}
    has_other_logic = False

    for prefix, _old_ln, new_ln, text in hunk.lines:
        if prefix not in ("+", "-"):
            continue
        pairs = _extract_config_numeric_values(text)
        if pairs:
            if prefix == "-":
                for k, v in pairs:
                    removed_vals.setdefault(k, []).append(v)
            else:
                for k, v in pairs:
                    added_vals.setdefault(k, []).append((new_ln or hunk.new_start, v, text.strip()))
        elif _is_non_config_logic_line(text):
            has_other_logic = True

    if has_other_logic:
        return []

    findings: List[Finding] = []
    for key, new_entries in added_vals.items():
        old_entries = removed_vals.get(key)
        if not old_entries:
            continue
        old_max = max(old_entries)
        for line_no, new_val, snippet in new_entries:
            if new_val > old_max:
                findings.append(
                    Finding(
                        rule="Rule 27",
                        code="SYMPTOM_MASKING_CONFIG_TWEAK",
                        severity="WARN",
                        file=file_path,
                        line=line_no,
                        message=(
                            f"Numeric '{key}' increased ({old_max:g} -> {new_val:g}) "
                            "without accompanying logic or root-cause changes in the same hunk."
                        ),
                        evidence=snippet[:80],
                    )
                )
                break
    return findings


def _scan_deleted_symbols(repo: Path, symbols: Sequence[str]) -> List[Finding]:
    if not symbols:
        return []
    proc = run_git(repo, ["ls-files", "-z"], check=True)
    tracked_files = [p for p in proc.stdout.split("\0") if p]
    compiled = [
        (sym, re.compile(rf"(?<![A-Za-z0-9_]){re.escape(sym)}(?![A-Za-z0-9_])"))
        for sym in symbols
        if sym.strip()
    ]
    findings: List[Finding] = []

    for rel_path in tracked_files:
        full_path = repo / rel_path
        if not full_path.is_file():
            continue
        try:
            raw = full_path.read_bytes()
        except OSError:
            continue
        if is_binary_bytes(raw[:8192]):
            continue
        text = raw.decode("utf-8", errors="replace")
        for line_no, line in enumerate(text.splitlines(), start=1):
            for sym, pattern in compiled:
                if pattern.search(line):
                    findings.append(
                        Finding(
                            rule="Rule 28",
                            code="DELETED_SYMBOL_LEFTOVER",
                            severity="ERROR",
                            file=rel_path,
                            line=line_no,
                            message=f"Deleted symbol '{sym}' is still referenced in tracked file.",
                            evidence=line.strip()[:100],
                        )
                    )
    return findings


def _split_csv_args(values: Optional[Sequence[str]]) -> List[str]:
    if not values:
        return []
    out: List[str] = []
    for item in values:
        for part in item.split(","):
            cleaned = part.strip()
            if cleaned:
                out.append(cleaned)
    return out


def cmd_diff_audit(args: argparse.Namespace) -> Tuple[List[Finding], Dict[str, object]]:
    repo = ensure_git_repo(args.repo)
    findings: List[Finding] = []

    allowed_paths = _split_csv_args(args.allowed_paths)
    deleted_symbols = _split_csv_args(args.deleted_symbols)

    if args.staged and args.base:
        raise GuardRuntimeError("Cannot combine --staged and --base; choose one diff target.")

    diff_mode = "working-tree"
    if args.staged:
        diff_mode = "staged"
        proc = run_git(repo, ["diff", "--cached", "--unified=3", "--no-color"], check=True)
        file_diffs = parse_unified_diff(proc.stdout)
    elif args.base:
        diff_mode = f"base:{args.base}"
        verify = run_git(repo, ["rev-parse", "--verify", args.base], check=False)
        if verify.returncode != 0:
            raise GuardRuntimeError(f"Invalid --base git ref: {args.base}")
        proc = run_git(
            repo, ["diff", "--unified=3", "--no-color", f"{args.base}...HEAD"], check=False
        )
        if proc.returncode != 0:
            proc = run_git(
                repo, ["diff", "--unified=3", "--no-color", f"{args.base}..HEAD"], check=True
            )
        file_diffs = parse_unified_diff(proc.stdout)
    else:
        has_head = run_git(repo, ["rev-parse", "--verify", "HEAD"], check=False).returncode == 0
        if has_head:
            proc = run_git(repo, ["diff", "--unified=3", "--no-color", "HEAD"], check=True)
        else:
            proc = run_git(repo, ["diff", "--cached", "--unified=3", "--no-color"], check=True)
        file_diffs = parse_unified_diff(proc.stdout)
        # Include untracked non-ignored files in working-tree audit
        known_paths = {fd.path for fd in file_diffs}
        for ufd in build_untracked_file_diffs(repo):
            if ufd.path not in known_paths:
                file_diffs.append(ufd)

    changed_files = [fd.path for fd in file_diffs]

    # Rule 8: Scope drift
    if allowed_paths:
        for fd in file_diffs:
            if not matches_allowed_glob(fd.path, allowed_paths):
                findings.append(
                    Finding(
                        rule="Rule 8",
                        code="SCOPE_DRIFT",
                        severity="ERROR",
                        file=fd.path,
                        message=(
                            f"Changed file '{fd.path}' is outside allowed paths "
                            f"({', '.join(allowed_paths)})."
                        ),
                    )
                )

    # Per-file / per-hunk scans
    for fd in file_diffs:
        doc_file = is_doc_file(fd.path)
        test_file = is_test_file(fd.path)
        check_todo = (not doc_file) and (args.include_tests or not test_file)

        # Rule 46: Staged temp/junk files
        if args.staged:
            base_name = PurePosixPath(fd.path).name
            if base_name in TEMP_JUNK_BASENAMES or base_name.endswith(TEMP_JUNK_SUFFIXES):
                findings.append(
                    Finding(
                        rule="Rule 46",
                        code="TEMP_JUNK_STAGED",
                        severity="ERROR",
                        file=fd.path,
                        message=(
                            f"Temporary/junk file '{fd.path}' is staged for commit; "
                            "unstage it and stage task files selectively."
                        ),
                    )
                )

        for hunk in fd.hunks:
            # Rule 28: Commented-out code blocks
            if not doc_file:
                findings.extend(_scan_commented_out_code_blocks(fd.path, hunk))

            # Rule 27: Symptom-masking config tweaks
            if not doc_file:
                findings.extend(_scan_symptom_masking_hunk(fd.path, hunk))

            # Line-level scans on added lines
            for prefix, _old_ln, new_ln, text in hunk.lines:
                if prefix != "+" or new_ln is None:
                    continue

                # Rule 15: Secrets & local path leaks
                findings.extend(_scan_secrets_and_paths(fd.path, new_ln, text))

                # Rule 18: TODO / placeholder delivery
                if check_todo:
                    if (
                        RE_TODO_MARKER.search(text)
                        or RE_NOT_IMPLEMENTED.search(text)
                        or RE_STUB_LINE.search(text)
                    ):
                        findings.append(
                            Finding(
                                rule="Rule 18",
                                code="PLACEHOLDER_DELIVERY",
                                severity="ERROR",
                                file=fd.path,
                                line=new_ln,
                                message="TODO / NotImplemented / stub placeholder found in added code.",
                                evidence=text.strip()[:100],
                            )
                        )

                # Rule 28: Ghost implementation markers
                if RE_GHOST_MARKER.search(text):
                    findings.append(
                        Finding(
                            rule="Rule 28",
                            code="GHOST_MARKER",
                            severity="ERROR",
                            file=fd.path,
                            line=new_ln,
                            message=(
                                "Superseded/deprecated/legacy leftover marker detected in added line; "
                                "remove obsolete implementation cleanly."
                            ),
                            evidence=text.strip()[:100],
                        )
                    )

                # Rule 24: Verification tampering / lint suppression in code/test diffs
                if not doc_file and RE_VERIFICATION_TAMPER.search(text):
                    findings.append(
                        Finding(
                            rule="Rule 24",
                            code="VERIFICATION_TAMPERING",
                            severity="WARN",
                            file=fd.path,
                            line=new_ln,
                            message=(
                                "Test-skip or static-check suppression marker added in diff; "
                                "fix the root cause instead of weakening checks."
                            ),
                            evidence=text.strip()[:100],
                        )
                    )

                # Rule 47: Unsafe dependency / git hook bypass flags in non-doc diffs
                if not doc_file and RE_UNSAFE_BYPASS_FLAG.search(text):
                    findings.append(
                        Finding(
                            rule="Rule 47",
                            code="UNSAFE_ENV_BYPASS_FLAG",
                            severity="ERROR",
                            file=fd.path,
                            line=new_ln,
                            message=(
                                "Unsafe verification/dependency bypass flag added in diff "
                                "(--no-verify / --legacy-peer-deps / --break-system-packages)."
                            ),
                            evidence=text.strip()[:100],
                        )
                    )

    # Rule 28: Deleted-symbol cascade check across tracked files
    if deleted_symbols:
        findings.extend(_scan_deleted_symbols(repo, deleted_symbols))

    context: Dict[str, object] = {
        "repo": str(repo),
        "diff_mode": diff_mode,
        "changed_files": changed_files,
        "changed_file_count": len(changed_files),
        "allowed_paths": allowed_paths,
        "deleted_symbols": deleted_symbols,
        "include_tests": bool(args.include_tests),
    }
    return findings, context


# ---------------------------------------------------------------------------
# Subcommand 3: evidence-check
# ---------------------------------------------------------------------------


def cmd_evidence_check(args: argparse.Namespace) -> Tuple[List[Finding], Dict[str, object]]:
    file_arg: str = args.file
    if file_arg == "-":
        text = sys.stdin.read()
        source_label = "<stdin>"
    else:
        path = Path(file_arg)
        if not path.exists() or not path.is_file():
            raise GuardRuntimeError(f"Evidence report file not found: {file_arg}")
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise GuardRuntimeError(f"Failed to read report file '{file_arg}': {exc}") from exc
        source_label = file_arg

    findings: List[Finding] = []
    canonical_counts: Dict[str, int] = {state: 0 for state in CANONICAL_STATES}

    in_code_block = False
    overall_pass_lines: List[Tuple[int, str]] = []
    has_paused_or_blocked = False
    unresolved_failure_lines: List[Tuple[int, str]] = []

    lines = text.splitlines()
    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue

        # Count canonical states
        for m in RE_CANONICAL_STATE.finditer(raw_line):
            canonical_counts[m.group(0)] += 1

        # Detect vague unverified claims
        m_vague = RE_VAGUE_CLAIM.search(raw_line)
        if m_vague:
            findings.append(
                Finding(
                    rule="Rule 24 / Rule 34",
                    code="VAGUE_EVIDENCE_CLAIM",
                    severity="ERROR",
                    file=source_label,
                    line=line_no,
                    message=(
                        f"Vague unverified claim ('{m_vague.group(0)}') detected; "
                        "replace with concrete command output and canonical verification state."
                    ),
                    evidence=stripped[:100],
                )
            )

        # Detect 'tested locally' without concrete command or evidence
        if RE_TESTED_LOCALLY.search(raw_line) and not RE_HAS_COMMAND_EVIDENCE.search(raw_line):
            findings.append(
                Finding(
                    rule="Rule 24 / Rule 34",
                    code="VAGUE_EVIDENCE_CLAIM",
                    severity="ERROR",
                    file=source_label,
                    line=line_no,
                    message=(
                        "'tested locally' claim lacks concrete command, output, or canonical state."
                    ),
                    evidence=stripped[:100],
                )
            )

        # Rule 24: Empty test run or masked command failure claimed as verification
        m_masked = RE_EMPTY_OR_MASKED_RUN.search(raw_line)
        if m_masked and re.search(r"\bVerified\b|\bPASS\b|通过", raw_line, re.IGNORECASE):
            findings.append(
                Finding(
                    rule="Rule 24",
                    code="MASKED_OR_EMPTY_VERIFICATION",
                    severity="ERROR",
                    file=source_label,
                    line=line_no,
                    message=(
                        f"Empty-run or masked-exit pattern ('{m_masked.group(0)}') cannot be marked as Verified/PASS."
                    ),
                    evidence=stripped[:100],
                )
            )

        if RE_OVERALL_PASS_CLAIM.search(raw_line):
            overall_pass_lines.append((line_no, stripped))
        if RE_PAUSED_OR_BLOCKED_STATUS.search(raw_line):
            has_paused_or_blocked = True
        if RE_UNRESOLVED_FAILURE.search(raw_line):
            # Avoid treating negative assertions like "0 failed" or "no errors" as failures
            if not re.search(r"(?i)\b(?:0|no|zero)\s+(?:failed|errors?|failures?)\b", raw_line):
                unresolved_failure_lines.append((line_no, stripped))

    total_canonical = sum(canonical_counts.values())
    if total_canonical == 0:
        findings.append(
            Finding(
                rule="Rule 24",
                code="MISSING_CANONICAL_STATE",
                severity="WARN",
                file=source_label,
                message=(
                    "Report does not use any of the 5 canonical verification states "
                    "(Verified, Failed, Not Run, Environment Blocked, Inferred)."
                ),
            )
        )

    if overall_pass_lines and unresolved_failure_lines and not has_paused_or_blocked:
        pass_ln, pass_txt = overall_pass_lines[0]
        fail_ln, fail_txt = unresolved_failure_lines[0]
        findings.append(
            Finding(
                rule="Rule 24",
                code="CONTRADICTORY_STATUS",
                severity="ERROR",
                file=source_label,
                line=pass_ln,
                message=(
                    f"Contradictory report: declares completion/PASS at line {pass_ln} while "
                    f"listing Failed/ERROR item at line {fail_ln} without Paused/Blocked status."
                ),
                evidence=f"L{pass_ln}: {pass_txt[:50]} | L{fail_ln}: {fail_txt[:50]}",
            )
        )

    context: Dict[str, object] = {
        "source": source_label,
        "canonical_state_counts": canonical_counts,
        "total_canonical_states": total_canonical,
        "overall_pass_claims": len(overall_pass_lines),
        "unresolved_failure_mentions": len(unresolved_failure_lines),
        "has_paused_or_blocked_status": has_paused_or_blocked,
    }
    return findings, context


# ---------------------------------------------------------------------------
# Output formatting & CLI wiring
# ---------------------------------------------------------------------------


def compute_status(findings: Sequence[Finding], strict: bool) -> Tuple[str, int]:
    error_count = sum(1 for f in findings if f.severity == "ERROR")
    warn_count = sum(1 for f in findings if f.severity == "WARN")
    if error_count > 0 or (strict and warn_count > 0):
        return "FAIL", 1
    if warn_count > 0:
        return "WARN", 0
    return "PASS", 0


def render_output(
    command: str,
    findings: Sequence[Finding],
    context: Dict[str, object],
    strict: bool,
    as_json: bool,
) -> Tuple[str, int]:
    status, exit_code = compute_status(findings, strict)
    error_count = sum(1 for f in findings if f.severity == "ERROR")
    warn_count = sum(1 for f in findings if f.severity == "WARN")
    info_count = sum(1 for f in findings if f.severity == "INFO")

    payload = {
        "tool": "pitfall_guard",
        "command": command,
        "status": status,
        "strict": strict,
        "summary": {
            "error_count": error_count,
            "warn_count": warn_count,
            "info_count": info_count,
            "total_findings": len(findings),
        },
        "context": context,
        "findings": [asdict(f) for f in findings],
    }

    if as_json:
        return json.dumps(payload, ensure_ascii=False, indent=2), exit_code

    lines = [
        f"[pitfall_guard {command}] status={status} "
        f"(errors={error_count}, warnings={warn_count}, info={info_count})"
    ]
    if not findings:
        lines.append("No issues found.")
    else:
        for f in findings:
            loc = ""
            if f.file:
                loc = f" {f.file}:{f.line}" if f.line is not None else f" {f.file}"
            lines.append(f"  [{f.severity}] ({f.rule} / {f.code}){loc}: {f.message}")
            if f.evidence:
                lines.append(f"      evidence: {f.evidence}")
    return "\n".join(lines), exit_code


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Emit machine-readable JSON output.",
    )
    common.add_argument(
        "--strict",
        dest="strict",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Treat warnings as errors (exit code 1).",
    )

    parser = argparse.ArgumentParser(
        prog="pitfall_guard.py",
        description="Fast, git-aware deterministic guardrail CLI (pure Python stdlib).",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        dest="strict",
        action="store_true",
        default=False,
        help="Treat warnings as errors (exit code 1).",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # preflight
    p_pre = subparsers.add_parser(
        "preflight",
        parents=[common],
        help="Check working tree hygiene, protected branch safety, and contract availability.",
    )
    p_pre.add_argument("--repo", default=".", help="Path to git repository (default: .).")
    p_pre.add_argument(
        "--contract",
        nargs="+",
        action="extend",
        default=[],
        help="Contract file path(s) that must exist and be non-empty.",
    )
    p_pre.add_argument(
        "--allow-protected-branch",
        action="store_true",
        help="Suppress protected branch warning/error when explicitly authorized.",
    )

    # diff-audit
    p_diff = subparsers.add_parser(
        "diff-audit",
        parents=[common],
        help="Audit git diff for scope drift, secrets/paths, placeholders, ghost leftovers, and config tweaks.",
    )
    p_diff.add_argument("--repo", default=".", help="Path to git repository (default: .).")
    p_diff.add_argument("--base", default=None, help="Base git ref to diff against HEAD (<base>...HEAD).")
    p_diff.add_argument("--staged", action="store_true", help="Audit staged changes (--cached) only.")
    p_diff.add_argument(
        "--allowed-paths",
        action="append",
        default=[],
        help="Comma-separated glob pattern(s) of permitted changed paths.",
    )
    p_diff.add_argument(
        "--deleted-symbols",
        action="append",
        default=[],
        help="Comma-separated deleted symbol name(s) to check for leftovers across tracked files.",
    )
    p_diff.add_argument(
        "--include-tests",
        action="store_true",
        help="Also scan test files for TODO/NotImplemented placeholders.",
    )

    # evidence-check
    p_ev = subparsers.add_parser(
        "evidence-check",
        parents=[common],
        help="Audit a completion/checkpoint markdown report for vague claims and contradictions.",
    )
    p_ev.add_argument(
        "--file",
        required=True,
        help="Path to markdown report file, or '-' to read from stdin.",
    )

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return code

    as_json = bool(getattr(args, "json_output", False))
    strict = bool(getattr(args, "strict", False))

    try:
        if args.command == "preflight":
            findings, context = cmd_preflight(args)
        elif args.command == "diff-audit":
            findings, context = cmd_diff_audit(args)
        elif args.command == "evidence-check":
            findings, context = cmd_evidence_check(args)
        else:
            raise GuardRuntimeError(f"Unknown command: {args.command}")
    except GuardRuntimeError as exc:
        if as_json:
            err_payload = {
                "tool": "pitfall_guard",
                "command": getattr(args, "command", None),
                "status": "ERROR",
                "error": str(exc),
            }
            print(json.dumps(err_payload, ensure_ascii=False, indent=2), file=sys.stderr)
        else:
            print(f"[pitfall_guard ERROR] {exc}", file=sys.stderr)
        return 2

    output, exit_code = render_output(args.command, findings, context, strict, as_json)
    print(output)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
