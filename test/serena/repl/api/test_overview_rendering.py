"""
Tests for the symbol overview renderer and the children an overview includes (no language server needed).
"""

from typing import Any
from unittest.mock import MagicMock

import pytest

from serena.repl.api.lsp_api import LspApi, LspSymbolCollection, LspSymbolsOverviewRenderer, SymbolOutputParams, _is_overview_child
from serena.symbol import LanguageServerSymbol
from serena.util.text_utils import TextOutputUtils
from solidlsp.lsp_protocol_handler.lsp_types import SymbolKind


def _symbol_dict(name: str, kind: SymbolKind, children: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"name": name, "kind": kind, "children": children or []}


def _symbol(name: str, kind: SymbolKind, children: list[dict[str, Any]] | None = None) -> LanguageServerSymbol:
    return LanguageServerSymbol(_symbol_dict(name, kind, children))


@pytest.fixture
def agent() -> MagicMock:
    agent = MagicMock()
    agent.serena_config.default_max_tool_answer_chars = 10000
    return agent


def _render(agent: MagicMock, symbols: list[LanguageServerSymbol], depth: int = 1, max_answer_chars: int = -1) -> str:
    output_params = SymbolOutputParams(
        name_path=False,
        name=True,
        depth=depth,
        kind=True,
        relative_path=False,
        location=False,
        child_inclusion_predicate=_is_overview_child,
    )
    renderer = LspSymbolsOverviewRenderer(agent, max_answer_chars, output_params, grouper=LspApi.overview_grouper_)
    return LspSymbolCollection(symbols, renderer).represent()


class TestOverviewChildren:
    def test_data_members_of_a_type_are_shown(self) -> None:
        """A struct's fields and an enum's members form the type's shape, so `depth` expands them."""
        symbols = [
            _symbol(
                "menu_state_t",
                SymbolKind.Struct,
                [_symbol_dict("area_mode", SymbolKind.Field), _symbol_dict("cursor", SymbolKind.Field)],
            ),
            _symbol("Mode", SymbolKind.Enum, [_symbol_dict("MODE_A", SymbolKind.EnumMember)]),
        ]
        rendered = _render(MagicMock(serena_config=MagicMock(default_max_tool_answer_chars=10000)), symbols)

        assert "area_mode" in rendered
        assert "cursor" in rendered
        assert "MODE_A" in rendered

    def test_variables_are_not_shown(self) -> None:
        """Low-level symbols other than a type's data members stay out of the overview."""
        symbols = [
            _symbol(
                "menu_state_t",
                SymbolKind.Struct,
                [_symbol_dict("area_mode", SymbolKind.Field), _symbol_dict("scratch", SymbolKind.Variable)],
            )
        ]
        rendered = _render(MagicMock(serena_config=MagicMock(default_max_tool_answer_chars=10000)), symbols)

        assert "area_mode" in rendered
        assert "scratch" not in rendered

    def test_depth_zero_shows_no_children(self) -> None:
        symbols = [_symbol("menu_state_t", SymbolKind.Struct, [_symbol_dict("area_mode", SymbolKind.Field)])]
        rendered = _render(MagicMock(serena_config=MagicMock(default_max_tool_answer_chars=10000)), symbols, depth=0)

        assert "menu_state_t" in rendered
        assert "area_mode" not in rendered


class TestOverviewShortening:
    @staticmethod
    def _functions(count: int, name_prefix: str = "function_") -> list[LanguageServerSymbol]:
        return [_symbol(f"{name_prefix}{i:03d}", SymbolKind.Function) for i in range(count)]

    def test_over_long_listing_is_truncated_rather_than_counted(self, agent: MagicMock) -> None:
        """An over-budget overview keeps a truncated listing; per-kind counts are not the first fallback."""
        symbols = self._functions(40)
        full = _render(agent, symbols, depth=0)
        assert "function_000" in full and "function_039" in full

        rendered = _render(agent, symbols, depth=0, max_answer_chars=len(full) // 3)
        assert "Symbol counts by kind" not in rendered
        assert "Truncated overview: showing " in rendered
        assert " of 40 top-level symbols" in rendered
        assert "function_000" in rendered  # the listing starts at the beginning of the file
        assert "function_039" not in rendered

    def test_depth_0_is_preferred_over_truncation(self, agent: MagicMock) -> None:
        """Dropping children keeps every top-level symbol, which is more useful than listing fewer of them."""
        children = [_symbol_dict(f"member_{i}", SymbolKind.Field) for i in range(8)]
        symbols = [_symbol(f"struct_{i}", SymbolKind.Struct, children) for i in range(10)]
        full = _render(agent, symbols, depth=1)
        depth_0 = _render(agent, symbols, depth=0)
        assert len(depth_0) < len(full)

        rendered = _render(agent, symbols, depth=1, max_answer_chars=len(depth_0) + len(TextOutputUtils.too_long_message(len(full))) + 50)
        assert "Depth 0 overview" in rendered
        assert "Truncated overview" not in rendered
