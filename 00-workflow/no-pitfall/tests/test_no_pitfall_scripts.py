#!/usr/bin/env python3
"""Comprehensive unit and integration tests for pitfall_guard.py and skill_lint.py.

Pure Python 3.9+ stdlib unittest suite. 100% portable and domain-neutral:
zero hardcoded user paths, company names, or product names.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
PITFALL_GUARD = SCRIPTS_DIR / "pitfall_guard.py"
SKILL_LINT = SCRIPTS_DIR / "skill_lint.py"


def run_cli(
    script: Path,
    args: Sequence[str],
    stdin_text: Optional[str] = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *args],
        input=stdin_text,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        check=False,
    )


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed (rc={proc.returncode}): {proc.stderr or proc.stdout}"
        )
    return proc


def init_git_repo(repo: Path, initial_branch: str = "feature/work") -> None:
    git(repo, "init")
    git(repo, "config", "user.email", "tester@example.com")
    git(repo, "config", "user.name", "Test Runner")
    git(repo, "checkout", "-b", initial_branch)
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "app.py").write_text(
        "TIMEOUT = 5\n\ndef fetch_value(x):\n    return x + 1\n",
        encoding="utf-8",
    )
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial commit")


def create_synthetic_skill(
    base_dir: Path,
    *,
    skill_name: str = "sample-guard",
    rules: Optional[List[Tuple[int, str, str]]] = None,
    nav_line: str = "- 一般施工：`1, 2, 3`",
    extra_skill_body: str = "",
    include_evals: bool = True,
    siblings: Sequence[str] = ("peer-skill",),
    frontmatter_extra: str = "",
) -> Tuple[Path, Path]:
    workflow_root = base_dir / "workflow"
    workflow_root.mkdir(parents=True, exist_ok=True)
    for sib in siblings:
        sib_dir = workflow_root / sib
        sib_dir.mkdir(parents=True, exist_ok=True)
        (sib_dir / "SKILL.md").write_text(f"# {sib}\n", encoding="utf-8")

    skill_dir = workflow_root / skill_name
    (skill_dir / "references").mkdir(parents=True, exist_ok=True)
    (skill_dir / "evals").mkdir(parents=True, exist_ok=True)

    if rules is None:
        rules = [
            (1, "建立事实基线", "施工前确认事实基线。"),
            (2, "擅自扩大 Scope", "不得扩大 Scope。"),
            (3, "删除后留下幽灵实现", "禁止保留 SUPERSEDED 标记。"),
        ]

    skill_md = (
        f"---\nname: {skill_name}\n{frontmatter_extra}---\n\n"
        f"# Sample Guard\n\n"
        f"完整正文见 `references/all-pitfalls.md` 与 `references/guide.md`。\n"
        f"协作路由 → 看 peer-skill。\n\n"
        f"## 反模型本能门禁\n\n"
        f"0. 视角：先问现有系统哪儿不完善。\n\n"
        f"## 雷点应用导航\n\n"
        f"{nav_line}\n\n"
        f"{extra_skill_body}\n"
    )
    (skill_dir / "SKILL.md").write_text(skill_md, encoding="utf-8")

    pitfalls_lines = ["# 全部雷点", ""]
    for num, title, body in rules:
        pitfalls_lines.append(f"### {num}. {title}")
        pitfalls_lines.append("")
        pitfalls_lines.append(body)
        pitfalls_lines.append("")
    (skill_dir / "references" / "all-pitfalls.md").write_text(
        "\n".join(pitfalls_lines), encoding="utf-8"
    )
    (skill_dir / "references" / "guide.md").write_text(
        "# Guide\n\n参考 `all-pitfalls.md`。\n", encoding="utf-8"
    )

    if include_evals:
        evals_md = (
            "# Evals\n\n"
            "## 1. Scope 边界\n"
            "Scenario: 发现范围外优化。\n"
            "Pass: 不擅自扩大 Scope。\n\n"
            "## 2. 清理幽灵实现\n"
            "Scenario: 替换旧方案。\n"
            "Pass: 不留 SUPERSEDED，按第 3 条清理。\n"
        )
        (skill_dir / "evals" / "EVALS.md").write_text(evals_md, encoding="utf-8")

    return skill_dir, workflow_root


class TestPitfallGuardPreflight(unittest.TestCase):
    def test_clean_feature_branch_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo, initial_branch="feature/clean")
            contract = repo / "contract.md"
            contract.write_text("# Contract\nScope frozen.\n", encoding="utf-8")
            git(repo, "add", "contract.md")
            git(repo, "commit", "-m", "add contract")

            proc = run_cli(
                PITFALL_GUARD,
                ["preflight", "--repo", str(repo), "--contract", str(contract), "--json"],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "PASS")
            self.assertEqual(data["summary"]["total_findings"], 0)
            self.assertTrue(data["context"]["git_status"]["clean"])

    def test_dirty_repo_reports_rule_9(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo, initial_branch="feature/dirty")

            # Staged change
            (repo / "staged.txt").write_text("staged\n", encoding="utf-8")
            git(repo, "add", "staged.txt")
            # Unstaged modification
            (repo / "src" / "app.py").write_text("TIMEOUT = 6\n", encoding="utf-8")
            # Untracked file
            (repo / "notes.tmp").write_text("untracked\n", encoding="utf-8")

            proc = run_cli(PITFALL_GUARD, ["preflight", "--repo", str(repo), "--json"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "WARN")
            codes = [f["code"] for f in data["findings"]]
            self.assertIn("UNCOMMITTED_CHANGES", codes)
            self.assertEqual(data["context"]["git_status"]["staged"], ["staged.txt"])
            self.assertEqual(data["context"]["git_status"]["unstaged"], ["src/app.py"])
            self.assertEqual(data["context"]["git_status"]["untracked"], ["notes.tmp"])

            # Under --strict, WARN becomes exit 1
            proc_strict = run_cli(
                PITFALL_GUARD, ["preflight", "--repo", str(repo), "--strict", "--json"]
            )
            self.assertEqual(proc_strict.returncode, 1)

    def test_protected_branch_rule_14_and_allow_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo, initial_branch="main")

            # Default: WARN (exit 0)
            proc = run_cli(PITFALL_GUARD, ["preflight", "--repo", str(repo), "--json"])
            self.assertEqual(proc.returncode, 0)
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "WARN")
            self.assertEqual(data["findings"][0]["code"], "PROTECTED_BRANCH")
            self.assertEqual(data["findings"][0]["severity"], "WARN")

            # --strict: ERROR (exit 1)
            proc_strict = run_cli(
                PITFALL_GUARD, ["preflight", "--repo", str(repo), "--strict", "--json"]
            )
            self.assertEqual(proc_strict.returncode, 1)
            data_strict = json.loads(proc_strict.stdout)
            self.assertEqual(data_strict["findings"][0]["severity"], "ERROR")

            # --allow-protected-branch suppresses finding
            proc_allow = run_cli(
                PITFALL_GUARD,
                ["preflight", "--repo", str(repo), "--allow-protected-branch", "--json"],
            )
            self.assertEqual(proc_allow.returncode, 0)
            self.assertEqual(json.loads(proc_allow.stdout)["status"], "PASS")

            # release/* branch is also protected
            git(repo, "checkout", "-b", "release/v2")
            proc_rel = run_cli(PITFALL_GUARD, ["preflight", "--repo", str(repo), "--json"])
            self.assertEqual(json.loads(proc_rel.stdout)["findings"][0]["code"], "PROTECTED_BRANCH")

    def test_contract_availability_rule_19(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo, initial_branch="feature/contract")

            valid_c = repo / "valid.md"
            valid_c.write_text("# Valid Contract\n", encoding="utf-8")
            empty_c = repo / "empty.md"
            empty_c.write_text("   \n\t\n", encoding="utf-8")
            missing_c = repo / "missing.md"
            git(repo, "add", ".")
            git(repo, "commit", "-m", "add contracts")

            # Valid passes
            proc_ok = run_cli(
                PITFALL_GUARD,
                ["preflight", "--repo", str(repo), "--contract", str(valid_c), "--json"],
            )
            self.assertEqual(proc_ok.returncode, 0)

            # Missing & empty fail with ERROR
            proc_bad = run_cli(
                PITFALL_GUARD,
                [
                    "preflight",
                    "--repo",
                    str(repo),
                    "--contract",
                    str(missing_c),
                    str(empty_c),
                    "--json",
                ],
            )
            self.assertEqual(proc_bad.returncode, 1)
            data = json.loads(proc_bad.stdout)
            self.assertEqual(data["summary"]["error_count"], 2)
            self.assertTrue(all(f["code"] == "CONTRACT_UNAVAILABLE" for f in data["findings"]))

    def test_invalid_repo_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            not_repo = Path(tmp) / "plain_dir"
            not_repo.mkdir()
            proc = run_cli(PITFALL_GUARD, ["preflight", "--repo", str(not_repo)])
            self.assertEqual(proc.returncode, 2)


class TestPitfallGuardDiffAudit(unittest.TestCase):
    def test_scope_drift_rule_8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo)

            (repo / "src" / "app.py").write_text(
                "TIMEOUT = 5\n\ndef fetch_value(x):\n    return x + 2\n",
                encoding="utf-8",
            )
            (repo / "other").mkdir()
            (repo / "other" / "rogue.py").write_text("VALUE = 1\n", encoding="utf-8")

            proc_fail = run_cli(
                PITFALL_GUARD,
                ["diff-audit", "--repo", str(repo), "--allowed-paths", "src/**", "--json"],
            )
            self.assertEqual(proc_fail.returncode, 1)
            data = json.loads(proc_fail.stdout)
            drift = [f for f in data["findings"] if f["code"] == "SCOPE_DRIFT"]
            self.assertEqual(len(drift), 1)
            self.assertEqual(drift[0]["file"], "other/rogue.py")

            proc_ok = run_cli(
                PITFALL_GUARD,
                [
                    "diff-audit",
                    "--repo",
                    str(repo),
                    "--allowed-paths",
                    "src/**,other/*.py",
                    "--json",
                ],
            )
            self.assertEqual(proc_ok.returncode, 0)

    def test_secrets_local_paths_and_placeholders_rule_15(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo)

            # Construct synthetic tokens & local paths dynamically so source has zero literals
            syn_aws = "AKIA" + "1234567890ABCDEF"
            syn_gh = "ghp_" + "A1B2C3D4E5F6G7H8I9J0K1L2"
            syn_sk = "sk-" + "9a8b7c6d5e4f3a2b1c0d9e8f"
            syn_mac_path = "/" + "Us" + "ers/alice/secret/key.pem"
            syn_linux_path = "/" + "ho" + "me/bob/project/data"
            syn_win_path = "C:\\" + "Us" + "ers\\carol\\creds.json"

            leaked_code = (
                f'AWS_KEY = "{syn_aws}"\n'
                f'GH_TOKEN = "{syn_gh}"\n'
                f'OPENAI = "{syn_sk}"\n'
                f'LOCAL_A = "{syn_mac_path}"\n'
                f'LOCAL_B = "{syn_linux_path}"\n'
                f'LOCAL_C = r"{syn_win_path}"\n'
                'DB_PASSWORD = "realS3cr3tValue!"\n'
                'PEM = "-----BEGIN RSA PRIVATE KEY-----"\n'
            )
            (repo / "src" / "config.py").write_text(leaked_code, encoding="utf-8")

            proc = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--json"])
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            codes = [f["code"] for f in data["findings"]]
            self.assertEqual(codes.count("SECRET_LEAK"), 5)
            self.assertEqual(codes.count("LOCAL_PATH_LEAK"), 3)
            # Raw secret should not be echoed verbatim in evidence
            for finding in data["findings"]:
                if finding["code"] == "SECRET_LEAK":
                    self.assertNotIn(syn_aws, finding.get("evidence") or "")
                    self.assertNotIn(syn_gh, finding.get("evidence") or "")

            # Placeholders should NOT trigger false positives
            placeholder_code = (
                'API_KEY = "YOUR_API_KEY"\n'
                'SECRET = "example_secret_value"\n'
                'TOKEN = "<token>"\n'
                'PASSWD = "xxxxxxxxxxxx"\n'
                'DOC_SK = "sk-xxxxxxxxxxxxxxxxxxxxxxxx"\n'
            )
            (repo / "src" / "config.py").write_text(placeholder_code, encoding="utf-8")
            proc_clean = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--json"])
            self.assertEqual(proc_clean.returncode, 0, proc_clean.stdout)
            self.assertEqual(json.loads(proc_clean.stdout)["summary"]["error_count"], 0)

    def test_todo_placeholder_and_test_file_ignore_rule_18(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo)

            (repo / "tests").mkdir()
            (repo / "tests" / "test_sample.py").write_text(
                "# TODO: expand edge case test\ndef test_ok():\n    assert True\n",
                encoding="utf-8",
            )
            (repo / "README.md").write_text("# Docs\nTODO: update diagram\n", encoding="utf-8")

            # Test & doc files ignored by default
            proc_default = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--json"])
            self.assertEqual(proc_default.returncode, 0, proc_default.stdout)

            # --include-tests flags test file TODO
            proc_inc = run_cli(
                PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--include-tests", "--json"]
            )
            self.assertEqual(proc_inc.returncode, 1)
            codes = [f["code"] for f in json.loads(proc_inc.stdout)["findings"]]
            self.assertIn("PLACEHOLDER_DELIVERY", codes)

            # Production code TODO / NotImplementedError / stub always flagged
            (repo / "src" / "worker.py").write_text(
                "def process():\n"
                "    # FIXME: wire backend\n"
                "    raise NotImplementedError('pending')\n"
                "def stub_fn():\n"
                "    return None  # placeholder\n",
                encoding="utf-8",
            )
            proc_prod = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--json"])
            self.assertEqual(proc_prod.returncode, 1)
            prod_findings = [
                f
                for f in json.loads(proc_prod.stdout)["findings"]
                if f["code"] == "PLACEHOLDER_DELIVERY"
            ]
            self.assertEqual(len(prod_findings), 3)

    def test_ghost_implementation_and_deleted_symbols_rule_28(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo)

            # Commit a caller referencing old_legacy_fn
            (repo / "src" / "caller.py").write_text(
                "def run():\n    return old_legacy_fn(42)\n", encoding="utf-8"
            )
            git(repo, "add", "src/caller.py")
            git(repo, "commit", "-m", "add caller")

            # Add ghost marker + large commented-out code block
            (repo / "src" / "new_impl.py").write_text(
                "# SUPERSEDED: 原方案是直接轮询\n"
                "# def old_impl(items):\n"
                "#     total = 0\n"
                "#     for item in items:\n"
                "#         total = total + item\n"
                "#     return total\n"
                "def new_impl(items):\n"
                "    return sum(items)\n",
                encoding="utf-8",
            )

            proc = run_cli(
                PITFALL_GUARD,
                [
                    "diff-audit",
                    "--repo",
                    str(repo),
                    "--deleted-symbols",
                    "old_legacy_fn",
                    "--json",
                ],
            )
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            codes = {f["code"] for f in data["findings"]}
            self.assertIn("GHOST_MARKER", codes)
            self.assertIn("COMMENTED_OUT_CODE", codes)
            self.assertIn("DELETED_SYMBOL_LEFTOVER", codes)

            leftovers = [f for f in data["findings"] if f["code"] == "DELETED_SYMBOL_LEFTOVER"]
            self.assertEqual(len(leftovers), 1)
            self.assertEqual(leftovers[0]["file"], "src/caller.py")
            self.assertEqual(leftovers[0]["line"], 2)

            # Prose comments (>= 5 lines without code syntax) should NOT trigger COMMENTED_OUT_CODE
            (repo / "src" / "new_impl.py").write_text(
                "# Overview of the aggregation algorithm.\n"
                "# Values are summed linearly in a single pass.\n"
                "# Empty collections naturally yield zero.\n"
                "# Precision follows native numeric semantics.\n"
                "# No side effects occur during evaluation.\n"
                "def new_impl(items):\n"
                "    return sum(items)\n",
                encoding="utf-8",
            )
            proc_prose = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--json"])
            self.assertEqual(proc_prose.returncode, 0, proc_prose.stdout)

    def test_symptom_masking_config_tweak_rule_27(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo)

            # Timeout bump WITHOUT logic change -> WARN
            (repo / "src" / "app.py").write_text(
                "TIMEOUT = 30\n\ndef fetch_value(x):\n    return x + 1\n",
                encoding="utf-8",
            )
            proc_warn = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--json"])
            self.assertEqual(proc_warn.returncode, 0)
            data_warn = json.loads(proc_warn.stdout)
            self.assertEqual(data_warn["status"], "WARN")
            self.assertEqual(data_warn["findings"][0]["code"], "SYMPTOM_MASKING_CONFIG_TWEAK")

            # Strict mode turns WARN into exit 1
            proc_strict = run_cli(
                PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--strict", "--json"]
            )
            self.assertEqual(proc_strict.returncode, 1)

            # Timeout bump WITH accompanying logic fix in same hunk -> PASS
            (repo / "src" / "app.py").write_text(
                "TIMEOUT = 30\n\ndef fetch_value(x):\n    if x is None:\n        return 0\n    return x + 1\n",
                encoding="utf-8",
            )
            proc_fixed = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--json"])
            self.assertEqual(proc_fixed.returncode, 0)
            data_fixed = json.loads(proc_fixed.stdout)
            self.assertEqual(data_fixed["status"], "PASS")
            self.assertEqual(data_fixed["summary"]["total_findings"], 0)

    def test_staged_and_base_diff_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo, initial_branch="main")
            git(repo, "checkout", "-b", "feature/branch-check")

            # Commit a clean change on feature branch
            (repo / "src" / "clean.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
            git(repo, "add", "src/clean.py")
            git(repo, "commit", "-m", "add clean module")

            # Stage a TODO in another file (not committed)
            (repo / "src" / "staged_bad.py").write_text("# TODO: finish\n", encoding="utf-8")
            git(repo, "add", "src/staged_bad.py")

            # --base main checks main...HEAD (does not see uncommitted staged file)
            proc_base = run_cli(
                PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--base", "main", "--json"]
            )
            self.assertEqual(proc_base.returncode, 0, proc_base.stdout)
            self.assertEqual(json.loads(proc_base.stdout)["context"]["changed_files"], ["src/clean.py"])

            # --staged sees staged_bad.py and fails
            proc_staged = run_cli(
                PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--staged", "--json"]
            )
            self.assertEqual(proc_staged.returncode, 1)
            self.assertEqual(
                json.loads(proc_staged.stdout)["findings"][0]["code"], "PLACEHOLDER_DELIVERY"
            )


class TestPitfallGuardEvidenceCheck(unittest.TestCase):
    def test_clean_canonical_report_passes(self) -> None:
        report = (
            "# Completion Report\n\n"
            "Status: PASS\n\n"
            "## Verification\n"
            "- Unit tests (`python3 -m unittest`): Verified (12 passed, 0 failed)\n"
            "- Physical device check: Environment Blocked (no device attached)\n"
            "- Integration suite: Not Run (deferred to Slice Gate)\n"
        )
        proc = run_cli(PITFALL_GUARD, ["evidence-check", "--file", "-", "--json"], stdin_text=report)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["context"]["canonical_state_counts"]["Verified"], 1)
        self.assertEqual(data["context"]["canonical_state_counts"]["Environment Blocked"], 1)
        self.assertEqual(data["context"]["canonical_state_counts"]["Not Run"], 1)

    def test_vague_claims_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "report.md"
            report_path.write_text(
                "# Summary\n\n"
                "- 改动很小，应该没问题。\n"
                "- 这个 bug 大概率修复了，理论上通过。\n"
                "- Patch looks good and should work, tested locally.\n",
                encoding="utf-8",
            )
            proc = run_cli(
                PITFALL_GUARD, ["evidence-check", "--file", str(report_path), "--json"]
            )
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            vague = [f for f in data["findings"] if f["code"] == "VAGUE_EVIDENCE_CLAIM"]
            self.assertGreaterEqual(len(vague), 3)
            codes = [f["code"] for f in data["findings"]]
            self.assertIn("MISSING_CANONICAL_STATE", codes)

    def test_tested_locally_with_command_passes(self) -> None:
        report = (
            "Status: PASS\n"
            "- Verified: tested locally via `python3 -m unittest` (5 passed, 0 failed).\n"
        )
        proc = run_cli(PITFALL_GUARD, ["evidence-check", "--file", "-", "--json"], stdin_text=report)
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def test_contradictory_pass_with_failed_entry_fails(self) -> None:
        bad_report = (
            "Status: PASS\n\n"
            "## Verification\n"
            "- Lint: Verified\n"
            "- Integration DB test: Failed (connection refused)\n"
        )
        proc_bad = run_cli(
            PITFALL_GUARD, ["evidence-check", "--file", "-", "--json"], stdin_text=bad_report
        )
        self.assertEqual(proc_bad.returncode, 1)
        codes = [f["code"] for f in json.loads(proc_bad.stdout)["findings"]]
        self.assertIn("CONTRADICTORY_STATUS", codes)

        # Explicitly marking Status: Paused / Blocked is NOT contradictory
        paused_report = (
            "Status: Paused\n\n"
            "## Verification\n"
            "- Lint: Verified\n"
            "- Integration DB test: Failed (awaiting DB credential)\n"
        )
        proc_paused = run_cli(
            PITFALL_GUARD, ["evidence-check", "--file", "-", "--json"], stdin_text=paused_report
        )
        self.assertEqual(proc_paused.returncode, 0, proc_paused.stdout)


class TestSkillLint(unittest.TestCase):
    def test_valid_synthetic_skill_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir, wf_root = create_synthetic_skill(Path(tmp))
            proc = run_cli(
                SKILL_LINT,
                ["--skill-dir", str(skill_dir), "--workflow-root", str(wf_root), "--json"],
            )
            self.assertEqual(proc.returncode, 0, proc.stdout)
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "PASS")
            self.assertEqual(data["summary"]["error_count"], 0)
            self.assertEqual(data["summary"]["warn_count"], 0)
            self.assertEqual(data["telemetry"]["rule_count"], 3)
            self.assertEqual(data["telemetry"]["eval_coverage"]["scenario_count"], 2)
            self.assertIn("peer-skill", data["telemetry"]["cross_skill"]["resolved_skill_refs"])
            self.assertGreater(data["telemetry"]["context_bloat"]["totals"]["estimated_tokens"], 0)
            self.assertGreaterEqual(
                data["telemetry"]["context_bloat"]["totals"]["negative_imperatives"], 2
            )

    def test_missing_and_duplicate_rule_numbers_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir, wf_root = create_synthetic_skill(
                Path(tmp),
                rules=[
                    (1, "规则一", "正文"),
                    (3, "跳号规则三", "正文"),
                    (3, "重复规则三", "正文"),
                ],
                nav_line="- 一般施工：`1, 3`",
            )
            proc = run_cli(
                SKILL_LINT,
                ["--skill-dir", str(skill_dir), "--workflow-root", str(wf_root), "--json"],
            )
            self.assertEqual(proc.returncode, 1)
            codes = {f["code"] for f in json.loads(proc.stdout)["findings"]}
            self.assertIn("MISSING_RULE_NUMBER", codes)
            self.assertIn("DUPLICATE_RULE_NUMBER", codes)

    def test_orphan_and_missing_trigger_nav_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir, wf_root = create_synthetic_skill(
                Path(tmp),
                nav_line="- 一般施工：`1, 99`",
            )
            proc = run_cli(
                SKILL_LINT,
                ["--skill-dir", str(skill_dir), "--workflow-root", str(wf_root), "--json"],
            )
            self.assertEqual(proc.returncode, 1)
            codes = {f["code"] for f in json.loads(proc.stdout)["findings"]}
            self.assertIn("NAV_UNKNOWN_RULE", codes)
            self.assertIn("NAV_MISSING_RULES", codes)

    def test_broken_internal_file_link_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir, wf_root = create_synthetic_skill(
                Path(tmp),
                extra_skill_body="更多内容见 `references/does-not-exist.md` 或 [说明](references/missing.md)。",
            )
            proc = run_cli(
                SKILL_LINT,
                ["--skill-dir", str(skill_dir), "--workflow-root", str(wf_root), "--json"],
            )
            self.assertEqual(proc.returncode, 1)
            broken = [
                f for f in json.loads(proc.stdout)["findings"] if f["code"] == "BROKEN_FILE_REF"
            ]
            self.assertEqual(len(broken), 2)

    def test_dangling_cross_skill_ref_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir, wf_root = create_synthetic_skill(
                Path(tmp),
                extra_skill_body="汇报格式 → 看 ghost-align。",
            )
            proc = run_cli(
                SKILL_LINT,
                ["--skill-dir", str(skill_dir), "--workflow-root", str(wf_root), "--json"],
            )
            self.assertEqual(proc.returncode, 1)
            dangling = [
                f for f in json.loads(proc.stdout)["findings"] if f["code"] == "DANGLING_SKILL_REF"
            ]
            self.assertEqual(len(dangling), 1)
            self.assertIn("ghost-align", dangling[0]["message"])

    def test_declared_external_skill_ref_resolves(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir, wf_root = create_synthetic_skill(
                Path(tmp),
                extra_skill_body="汇报格式 → 看 ghost-align。",
                frontmatter_extra="external_skills: [ghost-align]\n",
            )
            proc = run_cli(
                SKILL_LINT,
                ["--skill-dir", str(skill_dir), "--workflow-root", str(wf_root), "--json"],
            )
            self.assertEqual(proc.returncode, 0, proc.stdout)
            cross = json.loads(proc.stdout)["telemetry"]["cross_skill"]
            self.assertEqual(cross["dangling_skill_refs"], [])
            self.assertIn("ghost-align", cross["resolved_skill_refs"])
            self.assertEqual(cross["declared_external_skills"], ["ghost-align"])

    def test_optional_live_skill_smoke_via_env(self) -> None:
        """Optional read-only smoke test when NO_PITFALL_SKILL_DIR is supplied via env."""
        skill_env = os.environ.get("NO_PITFALL_SKILL_DIR")
        if not skill_env:
            self.skipTest("NO_PITFALL_SKILL_DIR not set; skipping optional live skill smoke test.")
        skill_path = Path(skill_env)
        if not skill_path.is_dir():
            self.skipTest("NO_PITFALL_SKILL_DIR path does not exist on disk.")

        args = ["--skill-dir", str(skill_path), "--json"]
        wf_env = os.environ.get("NO_PITFALL_WORKFLOW_ROOT")
        if wf_env and Path(wf_env).is_dir():
            args.extend(["--workflow-root", wf_env])
        elif skill_path.parent.is_dir():
            args.extend(["--workflow-root", str(skill_path.parent)])

        proc = run_cli(SKILL_LINT, args)
        self.assertIn(proc.returncode, (0, 1), proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["tool"], "skill_lint")
        self.assertGreaterEqual(data["telemetry"]["rule_count"], 1)
        self.assertGreater(data["telemetry"]["context_bloat"]["totals"]["lines"], 0)

    def test_markdown_table_trigger_nav_supported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir, wf_root = create_synthetic_skill(Path(tmp))
            skill_md = skill_dir / "SKILL.md"
            skill_md.write_text(
                "---\nname: no-pitfall\n---\n\n"
                "# 不踩坑\n\n"
                "3 条雷点见 [references/all-pitfalls.md](./references/all-pitfalls.md)。\n\n"
                "## 语义触发导航表（1–3 全覆盖）\n\n"
                "| 触发事件 | 命中编号 |\n"
                "|---|---|\n"
                "| 开工 | `#1` 建基线 · `#2/#3` 查证 |\n",
                encoding="utf-8",
            )
            proc = run_cli(
                SKILL_LINT,
                ["--skill-dir", str(skill_dir), "--workflow-root", str(wf_root), "--json"],
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["telemetry"]["trigger_navigation"]["found_section"])
            self.assertEqual(data["telemetry"]["trigger_navigation"]["missing_from_nav"], [])


class TestPitfallGuardVNextRules(unittest.TestCase):
    def test_verification_tampering_and_unsafe_bypass_rules_45_49(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo)
            (repo / "src").mkdir(exist_ok=True)
            (repo / "src" / "check.py").write_text(
                "def check():\n"
                "    # " + "type: ignore\n"
                "    cmd = 'pip install foo --break-system-packages'\n"
                "    return cmd\n",
                encoding="utf-8",
            )
            proc = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--json"])
            self.assertEqual(proc.returncode, 1)
            codes = {f["code"] for f in json.loads(proc.stdout)["findings"]}
            self.assertIn("VERIFICATION_TAMPERING", codes)
            self.assertIn("UNSAFE_ENV_BYPASS_FLAG", codes)

    def test_staged_temp_junk_rule_48(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            init_git_repo(repo)
            (repo / "scratch.tmp").write_text("temp", encoding="utf-8")
            git(repo, "add", "scratch.tmp")
            proc = run_cli(PITFALL_GUARD, ["diff-audit", "--repo", str(repo), "--staged", "--json"])
            self.assertEqual(proc.returncode, 1)
            codes = {f["code"] for f in json.loads(proc.stdout)["findings"]}
            self.assertIn("TEMP_JUNK_STAGED", codes)

    def test_empty_or_masked_run_evidence_rule_46(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.md"
            report.write_text(
                "- Unit tests (`pytest -k foo || true`, collected 0 items): Verified\n",
                encoding="utf-8",
            )
            proc = run_cli(PITFALL_GUARD, ["evidence-check", "--file", str(report), "--json"])
            self.assertEqual(proc.returncode, 1)
            codes = {f["code"] for f in json.loads(proc.stdout)["findings"]}
            self.assertIn("MASKED_OR_EMPTY_VERIFICATION", codes)


if __name__ == "__main__":
    unittest.main()
