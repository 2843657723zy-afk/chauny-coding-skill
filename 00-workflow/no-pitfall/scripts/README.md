# Guardrail & Skill Lint Scripts

Zero-dependency Python 3.9+ standard-library CLI scripts that turn mechanically checkable workflow rules into sub-second deterministic checks.

- **`pitfall_guard.py`** — Git-aware preflight, diff-audit, and completion-evidence checker.
- **`skill_lint.py`** — Self-consistency linter and context/eval telemetry tool for markdown workflow skills.

Both scripts require only Python 3.9+ (stdlib) and `git` (for git subcommands in `pitfall_guard.py`).

`<SKILL_DIR>` below is the absolute path of the `no-pitfall` skill directory (the skill's base directory), not the project being worked on. Run `pitfall_guard.py` from the project root so `--repo .` points at that project.

---

## Exit Codes

Both scripts share the same deterministic exit-code contract:

| Code | Meaning |
| --- | --- |
| `0` | `PASS`, or `WARN`-only when `--strict` is not set |
| `1` | `FAIL` — at least one `ERROR` finding (or any `WARN` finding under `--strict`) |
| `2` | Usage or runtime error (missing path, invalid git repo/ref, unreadable file) |

---

## 1. `pitfall_guard.py`

### `preflight`

Checks working-tree hygiene (Rule 9), protected branch safety (`main`, `master`, `develop`, `dev`, `release/*`; Rule 14 / Eval #36), and required contract availability (Rules 1 & 19).

```sh
python3 <SKILL_DIR>/scripts/pitfall_guard.py preflight \
  --repo . \
  --contract docs/stage-contract.md docs/execution-contract.md
```

Strict mode with JSON output (escalates protected branch and uncommitted-change warnings to exit code `1`):

```sh
python3 <SKILL_DIR>/scripts/pitfall_guard.py preflight \
  --repo . \
  --contract docs/stage-contract.md \
  --strict --json
```

If explicitly authorized to work on a protected branch:

```sh
python3 <SKILL_DIR>/scripts/pitfall_guard.py preflight --repo . --allow-protected-branch
```

### `diff-audit`

Audits working-tree changes vs `HEAD` (including untracked files), `--staged` changes, or `--base <git-ref>...HEAD`:

- **Rule 8 (Scope Drift)**: flags changed files outside `--allowed-paths` globs (`ERROR`).
- **Rule 15 (Secrets & Local Path Leaks)**: scans added lines for AWS keys, GitHub tokens, `sk-` keys, private key headers, hardcoded credentials, and machine-specific home paths while skipping obvious placeholders (`YOUR_API_KEY`, `example`, `<token>`, `xxx`) (`ERROR`).
- **Rule 18 (TODO / Placeholder Delivery)**: scans added lines in non-doc, non-test code files (pass `--include-tests` to include tests) for `TODO`, `FIXME`, `TBD`, `XXX`, `NotImplementedError`, and stub markers (`ERROR`).
- **Rule 28 (Ghost Implementation & Deleted Symbols)**: scans added lines for `SUPERSEDED`, `LEGACY_FALLBACK`, `@deprecated`, `DEPRECATED`, superseded Chinese markers, and `>= 5`-line commented-out code blocks; checks tracked repo files for leftover references to `--deleted-symbols` (`ERROR`).
- **Rule 27 (Symptom-Masking Config Tweaks)**: flags hunks that increase numeric `timeout`/`retries`/`backoff`/`sleep`/`delay` values with no accompanying logic changes (`WARN`).
- **Rule 24 (Verification Tampering)**: warns (`WARN`) when code/test diffs add `.skip(`, `@pytest.mark.skip`/`xfail`, `@unittest.skip`, `@ts-ignore`, `# type: ignore`, `# noqa`, or `eslint-disable`.
- **Rule 46 (Staged Temp/Junk Hygiene)**: flags (`ERROR`) staged temporary/junk files (`.tmp`, `.bak`, `.orig`, `.swp`, `.DS_Store`) under `--staged`.
- **Rule 47 (Unsafe Dependency/Env Bypass)**: flags (`ERROR`) added `--no-verify`, `--legacy-peer-deps`, or `--break-system-packages` flags in non-doc diffs.

```sh
# Audit working tree against HEAD with scope and deleted-symbol checks
python3 <SKILL_DIR>/scripts/pitfall_guard.py diff-audit \
  --repo . \
  --allowed-paths "src/**,tests/**" \
  --deleted-symbols "legacy_parser,OLD_FEATURE_FLAG"

# Audit staged changes only (JSON)
python3 <SKILL_DIR>/scripts/pitfall_guard.py diff-audit --repo . --staged --json

# Audit feature branch against base ref, including test files in TODO checks
python3 <SKILL_DIR>/scripts/pitfall_guard.py diff-audit \
  --repo . \
  --base main \
  --include-tests
```

### `evidence-check`

Audits a completion or checkpoint markdown report against Rules 24 & 34:

- Flags vague unverified claims (`应该没问题`, `大概率修复`, `理论上通过`, `looks good`, `should work`, `probably fixed`, or `tested locally` without command/evidence) (`ERROR`).
- Checks for explicit use of the 5 canonical verification states (`Verified`, `Failed`, `Not Run`, `Environment Blocked`, `Inferred`) (`WARN` if absent).
- Flags contradictory reports claiming overall `PASS` / `Done` / `完成` alongside `Failed` or unresolved `ERROR` entries without `Paused` / `Blocked` status (`ERROR`).
- **Rule 24 (Masked / Empty-Run Verification)**: flags reports marking `0 passed`, `collected 0 items`, `No tests found`, `Ran 0 tests`, or `|| true` commands as `Verified`/`PASS` (`ERROR`).

```sh
# From a report file
python3 <SKILL_DIR>/scripts/pitfall_guard.py evidence-check --file checkpoint-report.md

# From stdin
cat checkpoint-report.md | python3 <SKILL_DIR>/scripts/pitfall_guard.py evidence-check --file - --json
```

---

## 2. `skill_lint.py`

Audits a workflow skill directory for internal consistency and prints eval/context telemetry:

1. **Eval #1 Sequential Integrity**: verifies `references/all-pitfalls.md` `### <N>. <Title>` headings are strictly consecutive `1..N`.
2. **Trigger Navigation Sync**: checks `SKILL.md` `## 雷点应用导航` citations against `1..N` (unknown numbers → `ERROR`, uncovered rules → `WARN`).
3. **Internal File References**: verifies markdown links and backticked relative file paths resolve to existing files.
4. **Cross-Skill Dangling Reference Detection**: validates external skill references against sibling directories under `--workflow-root` (`ERROR` if missing). Skills installed outside the workflow root are declared in `SKILL.md` frontmatter, e.g. `external_skills: [chauny-align]`, and count as resolved.
5. **Eval Coverage Telemetry**: parses `evals/EVALS.md` scenarios and reports matched vs unreferenced rules and Gate 0 coverage (`INFO`).
6. **Context Bloat & Negative-Framing Telemetry**: reports per-file and total lines, bytes, CJK-aware token estimates, and counts of negative imperatives (`不得|不要|不能|禁止|严禁|不许|切忌|切勿`).

```sh
python3 <SKILL_DIR>/scripts/skill_lint.py \
  --skill-dir path/to/workflow/no-pitfall \
  --workflow-root path/to/workflow

# Machine-readable JSON output
python3 <SKILL_DIR>/scripts/skill_lint.py \
  --skill-dir path/to/workflow/no-pitfall \
  --workflow-root path/to/workflow \
  --json
```

---

## JSON Output Schemas

### `pitfall_guard.py --json`

```json
{
  "tool": "pitfall_guard",
  "command": "diff-audit",
  "status": "PASS | WARN | FAIL",
  "strict": false,
  "summary": {
    "error_count": 0,
    "warn_count": 0,
    "info_count": 0,
    "total_findings": 0
  },
  "context": {},
  "findings": [
    {
      "rule": "Rule 15",
      "code": "SECRET_LEAK",
      "severity": "ERROR",
      "message": "...",
      "file": "src/config.py",
      "line": 12,
      "evidence": "AKIA***90"
    }
  ]
}
```

### `skill_lint.py --json`

```json
{
  "tool": "skill_lint",
  "status": "PASS | WARN | FAIL",
  "strict": false,
  "summary": {
    "error_count": 0,
    "warn_count": 0,
    "info_count": 1,
    "total_findings": 1
  },
  "telemetry": {
    "skill_name": "no-pitfall",
    "rule_count": 44,
    "trigger_navigation": {},
    "internal_file_refs_checked": 12,
    "cross_skill": {},
    "eval_coverage": {},
    "context_bloat": {}
  },
  "findings": []
}
```
