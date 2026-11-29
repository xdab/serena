"""
Tests for the project-wide diagnostics call, with the per-file diagnostics stubbed out.

The language server is replaced by a stub retriever, so what is exercised here is the scope (path and
glob), the skipping of files no language server can analyze, and the merging of per-file results.
"""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from serena.config.serena_config import SerenaConfig
from serena.lsp.lsp_diagnostics import GroupedDiagnostics
from serena.project import Project
from serena.repl.api.lsp_api import LspApi


class _StubSymbolRetriever:
    """Reports one error in every file whose name contains 'broken'."""

    def __init__(self) -> None:
        self.reported_files: list[str] = []

    def can_analyze_file(self, relative_path: str) -> bool:
        return relative_path.endswith((".c", ".h"))

    def get_file_diagnostics(self, relative_file_path: str, start_line: int, end_line: int, min_severity: int) -> list[dict[str, Any]]:
        self.reported_files.append(relative_file_path)
        if "broken" not in relative_file_path:
            return []
        return [
            {
                "range": {"start": {"line": 1, "character": 2}, "end": {"line": 1, "character": 3}},
                "severity": 1,
                "message": "boom",
            }
        ]

    def find_diagnostic_owner_symbol(self, relative_file_path: str, line: int, column: int) -> None:
        return None


@pytest.fixture
def project(tmp_path: Path) -> Project:
    (tmp_path / "src").mkdir()
    (tmp_path / "include").mkdir()
    (tmp_path / "src" / "broken.c").write_text("int f(void) { return 1; }\n", encoding="utf-8")
    (tmp_path / "src" / "fine.c").write_text("int g(void) { return 2; }\n", encoding="utf-8")
    (tmp_path / "include" / "broken.h").write_text("int f(void);\n", encoding="utf-8")
    (tmp_path / "src" / "notes.txt").write_text("not source\n", encoding="utf-8")
    return Project.load(str(tmp_path), serena_config=SerenaConfig(gui_log_window=False, web_dashboard=False))


@pytest.fixture
def api_with_stub(project: Project) -> tuple[LspApi, _StubSymbolRetriever]:
    agent = MagicMock()
    agent.get_active_project_or_raise.return_value = project
    agent.serena_config.default_max_tool_answer_chars = 10000
    api = LspApi(agent)
    stub = _StubSymbolRetriever()
    api._create_symbol_retriever = lambda: stub  # type: ignore[method-assign]
    return api, stub


def test_reports_diagnostics_of_every_analyzable_file(api_with_stub: tuple[LspApi, _StubSymbolRetriever]) -> None:
    api, stub = api_with_stub
    diagnostics = api.get_diagnostics_for_path(relative_path=".")

    assert sorted(stub.reported_files) == ["include/broken.h", "src/broken.c", "src/fine.c"]
    assert set(diagnostics.grouped.get_dict()) == {"include/broken.h", "src/broken.c"}


def test_scope_restricts_the_files(api_with_stub: tuple[LspApi, _StubSymbolRetriever]) -> None:
    api, stub = api_with_stub
    api.get_diagnostics_for_path(relative_path="src", paths_include_glob="src/*.c")

    assert sorted(stub.reported_files) == ["src/broken.c", "src/fine.c"]


def test_clean_scope_yields_no_diagnostics(api_with_stub: tuple[LspApi, _StubSymbolRetriever]) -> None:
    api, _ = api_with_stub
    diagnostics = api.get_diagnostics_for_path(relative_path="src/fine.c")

    assert isinstance(diagnostics.grouped, GroupedDiagnostics)
    assert diagnostics.grouped.get_dict() == {}
