"""Tests for the Yquoter JSON CLI and cross-agent SKILL.md packaging."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest
import yaml

from tests.conftest import MockDataSource
from yquoter.interfaces.cli import (
    get_bundled_skill_dir,
    install_skill,
    main as cli_main,
    resolve_skill_destinations,
    uninstall_skill,
)
from yquoter.sources.registry import _SOURCE_REGISTRY

REPO_ROOT = Path(__file__).resolve().parents[2]


class _LongHistoryMock(MockDataSource):
    """MockDataSource with 30 synthetic OHLCV bars for indicator and report tests."""

    @staticmethod
    def _history_df() -> pd.DataFrame:
        dates = pd.date_range("2026-01-02", periods=30, freq="B")
        closes = [100.0 + i * 0.8 + ((-1) ** i) * 1.5 for i in range(30)]
        return pd.DataFrame({
            "date": [d.strftime("%Y-%m-%d") for d in dates],
            "open": [c - 0.5 for c in closes],
            "high": [c + 1.2 for c in closes],
            "low": [c - 1.2 for c in closes],
            "close": closes,
            "vol": [100_000 + i * 1_000 for i in range(30)],
            "amount": [(100_000 + i * 1_000) * c for i, c in enumerate(closes)],
            "change%": [0.5 if i % 2 == 0 else -0.3 for i in range(30)],
            "turnover%": [1.2 for _ in range(30)],
            "change": [0.5 if i % 2 == 0 else -0.3 for i in range(30)],
            "amplitude%": [2.4 for _ in range(30)],
        })


@pytest.fixture(autouse=True)
def _register_cli_mock():
    _SOURCE_REGISTRY["cli_mock"] = _LongHistoryMock(name="cli_mock")
    yield
    _SOURCE_REGISTRY.pop("cli_mock", None)


def _run_cli(argv, capsys):
    code = cli_main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


class TestSkillPackagingAndInstaller:
    def test_bundled_and_repo_skill_trees_are_byte_identical(self):
        repo_skill = REPO_ROOT / "skills" / "yquoter"
        pkg_skill = REPO_ROOT / "src" / "yquoter" / "interfaces" / "skills" / "yquoter"

        assert repo_skill.is_dir(), "Repo-level skills/yquoter directory missing."
        assert pkg_skill.is_dir(), "Package-bundled skills/yquoter directory missing."

        repo_files = sorted(p.relative_to(repo_skill) for p in repo_skill.rglob("*") if p.is_file())
        pkg_files = sorted(p.relative_to(pkg_skill) for p in pkg_skill.rglob("*") if p.is_file())
        assert repo_files == pkg_files, "Repo skill tree and bundled package skill tree drifted."
        assert Path("SKILL.md") in repo_files

        for rel in repo_files:
            assert (repo_skill / rel).read_bytes() == (pkg_skill / rel).read_bytes(), (
                f"Skill file mismatch between skills/yquoter/{rel} and package copy."
            )

    def test_skill_md_frontmatter_and_references_are_valid(self):
        skill_dir = get_bundled_skill_dir()
        raw_bytes = (skill_dir / "SKILL.md").read_bytes()
        assert b"\r\n" not in raw_bytes, "SKILL.md must use LF line endings for cross-platform parsers."
        raw = raw_bytes.decode("utf-8")
        assert raw.startswith("---\n")
        _, fm_text, body = raw.split("---", 2)

        # Claude Code's frontmatter parser requires a single-line description without YAML `>-`/`|` blocks.
        fm_lines = [line for line in fm_text.strip().splitlines() if line.strip()]
        desc_lines = [line for line in fm_lines if line.startswith("description:")]
        assert len(desc_lines) == 1
        desc_val = desc_lines[0].split("description:", 1)[1].strip()
        assert desc_val and not desc_val.startswith((">", "|")), (
            "SKILL.md description must be a single line (Claude Code drops YAML block scalars like `>-`)."
        )
        assert not any(line.startswith(" ") for line in fm_lines), (
            "SKILL.md frontmatter must not contain folded multiline continuation lines."
        )

        meta = yaml.safe_load(fm_text)
        assert meta["name"] == "yquoter"
        assert isinstance(meta["description"], str) and 40 < len(meta["description"]) <= 200
        assert "references/cli-and-mcp.md" in body
        assert "references/us-research-checklist.md" in body
        assert (skill_dir / "references" / "cli-and-mcp.md").is_file()
        assert (skill_dir / "references" / "us-research-checklist.md").is_file()

    def test_resolve_skill_destinations_targets_and_scopes(self, tmp_path):
        home = tmp_path / "home"
        proj = tmp_path / "proj"

        assert resolve_skill_destinations("agents", "user", home_dir=home) == [
            home / ".agents" / "skills" / "yquoter"
        ]
        assert resolve_skill_destinations("claude", "project", cwd=proj) == [
            proj / ".claude" / "skills" / "yquoter"
        ]
        assert resolve_skill_destinations("codex", "user", home_dir=home) == [
            home / ".codex" / "skills" / "yquoter"
        ]
        assert resolve_skill_destinations("codex", "project", cwd=proj) == [
            proj / ".agents" / "skills" / "yquoter"
        ]
        assert resolve_skill_destinations("all", "user", home_dir=home) == [
            home / ".agents" / "skills" / "yquoter",
            home / ".claude" / "skills" / "yquoter",
        ]
        custom = tmp_path / "custom_dest"
        assert resolve_skill_destinations(dest=str(custom)) == [custom.resolve()]

        with pytest.raises(ValueError, match="Unknown skill target"):
            resolve_skill_destinations("invalid_target", "user", home_dir=home)

    def test_install_overwrite_and_uninstall_lifecycle(self, tmp_path):
        home = tmp_path / "home"
        installed = install_skill(target="all", scope="user", home_dir=home)
        assert len(installed) == 2
        for path_str in installed:
            dst = Path(path_str)
            assert (dst / "SKILL.md").is_file()
            assert (dst / "references" / "cli-and-mcp.md").is_file()

        with pytest.raises(FileExistsError):
            install_skill(target="all", scope="user", force=False, home_dir=home)

        reinstalled = install_skill(target="all", scope="user", force=True, home_dir=home)
        assert reinstalled == installed

        removed = uninstall_skill(target="all", scope="user", home_dir=home)
        assert removed == installed
        for path_str in installed:
            assert not Path(path_str).exists()


class TestCliJsonSubcommands:
    def test_status_json_before_and_after_subcommand(self, capsys):
        for argv in (["--json", "status"], ["status", "--json"]):
            code, out, _ = _run_cli(argv, capsys)
            assert code == 0
            payload = json.loads(out)
            assert payload["status"] == "ok"
            assert "cli_mock" in payload["data"]["available_sources"]
            assert "sec_edgar" in payload["data"]["sources_detail"]

    def test_search_live_and_static_fallback(self, capsys, monkeypatch):
        code, out, _ = _run_cli(
            ["search", "NVDA", "--market", "us", "--source", "cli_mock", "--json"], capsys
        )
        assert code == 0
        payload = json.loads(out)
        assert payload["status"] == "ok"
        assert payload["data_source"] == "cli_mock"
        assert payload["data"][0]["code"] == "NVDA"

        # Without a CN search plugin registered, CLI falls back to the offline static index.
        monkeypatch.delitem(_SOURCE_REGISTRY, "cli_mock", raising=False)
        code2, out2, _ = _run_cli(["search", "茅台", "--market", "cn", "--json"], capsys)
        assert code2 == 0
        payload2 = json.loads(out2)
        assert payload2["status"] == "ok"
        assert payload2["data_source"] == "static_index"
        assert payload2["data"][0]["code"] == "600519"

    def test_history_compact_limit_and_tail(self, capsys):
        code, out, _ = _run_cli(
            [
                "history", "us", "AAPL",
                "--compact", "--limit", "5", "--tail",
                "--source", "cli_mock", "--json",
            ],
            capsys,
        )
        assert code == 0
        payload = json.loads(out)
        assert payload["status"] == "ok"
        assert payload["market"] == "us"
        assert payload["code"] == "AAPL"
        assert payload["fqt"] == 1
        assert payload["adjust"] == "forward"
        assert payload["klt"] == 101
        assert payload["total"] == 30
        assert payload["returned"] == 5
        assert payload["data_source"] == "cli_mock"
        assert set(payload["data"][0].keys()).issubset(
            {"date", "open", "high", "low", "close", "vol", "change%", "turnover%"}
        )

    def test_quote_single_and_multi_code(self, capsys):
        code, out, _ = _run_cli(
            ["quote", "us", "AAPL", "MSFT,NVDA", "--compact", "--source", "cli_mock", "--json"],
            capsys,
        )
        assert code == 0
        payload = json.loads(out)
        assert payload["status"] == "ok"
        assert payload["total"] == 3
        assert payload["data_source"] == "cli_mock"

    def test_profile_factors_financials_filings_news(self, capsys):
        cases = [
            (["profile", "us", "AAPL", "--source", "cli_mock", "--json"], "CODE", "MOCK"),
            (["factors", "us", "AAPL", "--date", "2026-05-01", "--source", "cli_mock", "--json"], "PE_TTM", 15.0),
            (["financials", "us", "AAPL", "--type", "LRB", "--limit", "4", "--source", "cli_mock", "--json"], "SECURITY_CODE", "MOCK"),
            (["filings", "us", "AAPL", "--forms", "10-K,10-Q", "--limit", "5", "--source", "cli_mock", "--json"], "form_type", "10-Q"),
            (["news", "us", "AAPL", "--limit", "5", "--source", "cli_mock", "--json"], "source", "MockWire"),
        ]
        for argv, key, expected in cases:
            code, out, _ = _run_cli(argv, capsys)
            assert code == 0, f"Command failed: {argv} -> {out}"
            payload = json.loads(out)
            assert payload["status"] == "ok"
            assert payload["data_source"] == "cli_mock"
            assert payload["data"][0][key] == expected

    def test_indicators_all_kinds(self, capsys):
        for kind in ("ma", "rsi", "boll", "rv", "vol_ratio", "drawdown"):
            code, out, _ = _run_cli(
                [
                    "indicator", kind, "us", "AAPL",
                    "--start", "2026-01-02", "--end", "2026-02-20",
                    "--n", "5", "--limit", "3",
                    "--source", "cli_mock", "--json",
                ],
                capsys,
            )
            assert code == 0, f"Indicator '{kind}' failed: {out}"
            payload = json.loads(out)
            assert payload["status"] == "ok"
            if kind == "drawdown":
                assert payload["indicator"] == "max_drawdown"
                assert "max_drawdown" in payload["data"]
            else:
                assert payload["returned"] == 3

    def test_report_html_svg(self, tmp_path, capsys):
        code, out, _ = _run_cli(
            [
                "report", "us", "AAPL",
                "--format", "html", "--chart", "svg",
                "--output-dir", str(tmp_path),
                "--source", "cli_mock", "--json",
            ],
            capsys,
        )
        assert code == 0
        payload = json.loads(out)
        assert payload["status"] == "ok"
        assert payload["format"] == "html"
        assert "<!DOCTYPE html>" in payload["data"]
        assert "<svg" in payload["data"]

    def test_skill_cli_subcommands(self, tmp_path, capsys):
        code, out, _ = _run_cli(["skill", "path", "--json"], capsys)
        assert code == 0
        assert Path(json.loads(out)["data"]["skill_md"]).is_file()

        code, out, _ = _run_cli(["skill", "check", "--json"], capsys)
        assert code == 0
        chk = json.loads(out)["data"]
        assert chk["has_skill_md"] is True
        assert "cli-and-mcp.md" in chk["references"]

        dest = tmp_path / "my_skill_dir"
        code, out, _ = _run_cli(["skill", "install", "--dest", str(dest), "--json"], capsys)
        assert code == 0
        assert (dest / "SKILL.md").is_file()

        # Second install without --force returns exit code 1 + JSON error.
        code, out, _ = _run_cli(["skill", "install", "--dest", str(dest), "--json"], capsys)
        assert code == 1
        assert json.loads(out)["status"] == "error"

        # With --force succeeds.
        code, out, _ = _run_cli(["skill", "install", "--dest", str(dest), "--force", "--json"], capsys)
        assert code == 0
        assert json.loads(out)["status"] == "ok"

        # Uninstall cleans up.
        code, out, _ = _run_cli(["skill", "uninstall", "--dest", str(dest), "--json"], capsys)
        assert code == 0
        assert not dest.exists()

    def test_error_handling_json_and_human_modes(self, capsys):
        code, out, _ = _run_cli(["history", "us", "AAPL", "--source", "nonexistent_src", "--json"], capsys)
        assert code == 1
        payload = json.loads(out)
        assert payload["status"] == "error"
        assert "nonexistent_src" in payload["error"]

        code_h, out_h, err_h = _run_cli(["history", "us", "AAPL", "--source", "nonexistent_src"], capsys)
        assert code_h == 1
        assert out_h == ""
        assert "Error (" in err_h

    def test_argparse_error_emits_json_on_stdout_when_json_flag_present(self, capsys):
        # Missing required --date flag on `factors` must still emit JSON on stdout for 2>/dev/null callers.
        code, out, err = _run_cli(["factors", "us", "AAPL", "--json"], capsys)
        assert code == 2
        assert err == ""
        payload = json.loads(out)
        assert payload["status"] == "error"
        assert payload["error"].startswith("ArgumentError:")
        assert "--date" in payload["error"]

        code_h, out_h, err_h = _run_cli(["factors", "us", "AAPL"], capsys)
        assert code_h == 2
        assert out_h == ""
        assert "--date" in err_h

    def test_human_mode_renders_readable_output(self, capsys):
        code, out, _ = _run_cli(
            ["history", "us", "AAPL", "--compact", "--limit", "3", "--source", "cli_mock"], capsys
        )
        assert code == 0
        assert "close" in out
        assert "data_source=cli_mock" in out

    def test_python_m_yquoter_entrypoint_has_clean_stdout_and_no_cwd_pollution(self, tmp_path):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT / "src")
        env["CACHE_ROOT"] = str(tmp_path / "cache")
        env["LOG_ROOT"] = str(tmp_path / "logs")
        work_dir = tmp_path / "work"
        work_dir.mkdir()

        result = subprocess.run(
            [sys.executable, "-m", "yquoter", "skill", "path", "--json"],
            cwd=work_dir,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        parsed = json.loads(result.stdout)
        assert parsed["status"] == "ok"
        assert Path(parsed["data"]["skill_md"]).is_file()
        assert list(work_dir.iterdir()) == [], f"Unexpected cwd files: {list(work_dir.iterdir())}"
