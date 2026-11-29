"""
Tests for the ranges and positions `CodeEditor` writes to when editing a symbol, exercised through a stub
editor: the body range `replace_body` replaces and the position `insert_before_symbol` inserts at.

Both are driven by the symbol range a language server reports, which excludes a trailing terminator (the `;`
of a typedef, for instance) and does not include the comment block documenting the symbol.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from serena.code_editor import CodeEditor
from serena.config.serena_config import SerenaConfig
from serena.project import Project
from serena.symbol import PositionInFile
from solidlsp.ls_utils import TextUtils

HEADER = """typedef struct probe_state
{
    int area_mode;
} probe_state_t;
"""

BODY_START = PositionInFile(line=0, col=0)
BODY_END = PositionInFile(line=3, col=15)  # the language server's range ends before the ';'


class _StubSymbol:
    def __init__(self, start: PositionInFile, end: PositionInFile, separated_by_empty_line: bool = True) -> None:
        self._start = start
        self._end = end
        self._separated_by_empty_line = separated_by_empty_line

    def get_body_start_position_or_raise(self) -> PositionInFile:
        return self._start

    def get_body_end_position_or_raise(self) -> PositionInFile:
        return self._end

    def is_neighbouring_definition_separated_by_empty_line(self) -> bool:
        return self._separated_by_empty_line


class _StubEditedFile(CodeEditor.EditedFile):
    def __init__(self, relative_path: str, contents: str) -> None:
        super().__init__(relative_path)
        self._contents = contents

    def get_contents(self) -> str:
        return self._contents

    def set_contents(self, contents: str) -> None:
        self._contents = contents

    def delete_text_between_positions(self, start_pos: PositionInFile, end_pos: PositionInFile) -> None:
        self._contents, _ = TextUtils.delete_text_between_positions(
            self._contents, start_pos.line, start_pos.col, end_pos.line, end_pos.col
        )

    def insert_text_at_position(self, pos: PositionInFile, text: str) -> None:
        self._contents, _, _ = TextUtils.insert_text_at_position(self._contents, pos.line, pos.col, text)


class _StubEditor(CodeEditor[Any]):
    def __init__(self, project: Project, symbol: _StubSymbol) -> None:
        super().__init__(project)
        self.contents = HEADER
        self._symbol = symbol

    @contextmanager
    def _open_file_context(self, relative_path: str) -> Iterator[CodeEditor.EditedFile]:
        edited_file = _StubEditedFile(relative_path, self.contents)
        yield edited_file
        self.contents = edited_file.get_contents()

    def _find_unique_symbol(self, name_path: str, relative_file_path: str) -> Any:
        return self._symbol

    def rename_symbol(self, name_path: str, relative_path: str, new_name: str) -> str:
        raise NotImplementedError

    def with_contents(self, contents: str) -> "_StubEditor":
        self.contents = contents
        return self


@pytest.fixture
def editor(tmp_path: Any) -> _StubEditor:
    project = Project.load(str(tmp_path), serena_config=SerenaConfig(gui_log_window=False, web_dashboard=False))
    return _StubEditor(project, _StubSymbol(BODY_START, BODY_END))


class TestReplaceBody:
    def test_body_without_terminator_keeps_the_existing_one(self, editor: _StubEditor) -> None:
        editor.replace_body(
            "probe_state_t", "probe.h", "typedef struct probe_state\n{\n    int area_mode;\n    int cursor;\n} probe_state_t"
        )
        assert editor.contents == "typedef struct probe_state\n{\n    int area_mode;\n    int cursor;\n} probe_state_t;\n"

    def test_body_with_terminator_does_not_duplicate_it(self, editor: _StubEditor) -> None:
        """A faithful copy of the body, terminator included, must be a no-op."""
        editor.replace_body("probe_state_t", "probe.h", HEADER)
        assert editor.contents == HEADER

    def test_body_with_terminator_replaces_the_original_one(self, editor: _StubEditor) -> None:
        editor.replace_body("probe_state_t", "probe.h", "typedef struct probe_state\n{\n    int cursor;\n} probe_state_t ;")
        assert editor.contents == "typedef struct probe_state\n{\n    int cursor;\n} probe_state_t ;\n"


class TestInsertBeforeSymbol:
    DOCUMENTED = "/** Does a thing. */\nint probe_helper(int x);\n"

    def test_content_goes_above_an_adjacent_comment_block(self, editor: _StubEditor) -> None:
        """A comment directly above the symbol documents it, so inserted content must not split the two."""
        editor.with_contents(self.DOCUMENTED)
        editor._symbol = _StubSymbol(PositionInFile(line=1, col=0), PositionInFile(line=1, col=22))

        editor.insert_before_symbol("probe_helper", "probe.h", "/* inserted */")

        assert editor.contents == "/* inserted */\n\n/** Does a thing. */\nint probe_helper(int x);\n"

    def test_content_goes_above_a_multi_line_block_comment(self, editor: _StubEditor) -> None:
        editor.with_contents("/**\n * Does a thing.\n */\nint probe_helper(int x);\n")
        editor._symbol = _StubSymbol(PositionInFile(line=3, col=0), PositionInFile(line=3, col=22))

        editor.insert_before_symbol("probe_helper", "probe.h", "/* inserted */")

        assert editor.contents.startswith("/* inserted */\n\n/**\n * Does a thing.\n */\nint probe_helper")

    def test_content_goes_directly_above_a_symbol_without_a_comment(self, editor: _StubEditor) -> None:
        editor.with_contents("int probe_helper(int x);\n")
        editor._symbol = _StubSymbol(PositionInFile(line=0, col=0), PositionInFile(line=0, col=22))

        editor.insert_before_symbol("probe_helper", "probe.h", "/* inserted */")

        assert editor.contents == "/* inserted */\n\nint probe_helper(int x);\n"

    def test_a_blank_line_separates_a_comment_from_the_symbol(self, editor: _StubEditor) -> None:
        """Only an adjacent block documents the symbol; with a blank line in between it documents something else."""
        editor.with_contents("/** Header guard note. */\n\nint probe_helper(int x);\n")
        editor._symbol = _StubSymbol(PositionInFile(line=2, col=0), PositionInFile(line=2, col=22))

        editor.insert_before_symbol("probe_helper", "probe.h", "/* inserted */")

        assert editor.contents == "/** Header guard note. */\n\n/* inserted */\n\nint probe_helper(int x);\n"
