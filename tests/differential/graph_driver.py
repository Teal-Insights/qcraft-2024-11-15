"""In-memory workbook graph used by the two differential harnesses."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from excel_grapher.core.address_keys import normalize_key
from excel_grapher.evaluator import FormulaEvaluator
from excel_grapher.grapher import (
    DependencyGraph,
    DynamicRefConfig,
    create_dependency_graph,
)


class MvpGraphDriver:
    """In-memory graph driver built from series-binding domains."""

    def __init__(
        self,
        workbook_path: Path,
        *,
        targets: tuple[str, ...],
        bindings_path: Path,
        dynamic_refs: DynamicRefConfig | None = None,
    ) -> None:
        from excel_grapher.series_bindings import load_series_bindings

        config = dynamic_refs or DynamicRefConfig.from_bindings(
            load_series_bindings(bindings_path),
            workbook_path,
            bindings_path=bindings_path,
        )
        self._graph: DependencyGraph = create_dependency_graph(
            workbook_path,
            list(targets),
            load_values=True,
            dynamic_refs=config,
        )
        self._evaluator = FormulaEvaluator(self._graph)
        self._known_keys = frozenset(self._graph.leaf_keys()) | frozenset(
            self._graph.formula_keys()
        )
        self.missing_cells: set[str] = set()
        self._input_baselines: dict[str, Any] = {}

    @property
    def known_keys(self) -> frozenset[str]:
        """Canonical addresses of every leaf and formula node in the graph."""
        return self._known_keys

    def missing_keys(self, cells: frozenset[str]) -> list[str]:
        """Return the cells (raw spelling) absent from the extracted graph."""
        return sorted(
            cell for cell in cells if normalize_key(cell) not in self._known_keys
        )

    def non_leaf_keys(self, cells: frozenset[str]) -> list[str]:
        """Return known cells (raw spelling) that are formula nodes, not leaves."""
        non_leaf: list[str] = []
        for cell in cells:
            graph_key = normalize_key(cell)
            if graph_key not in self._known_keys:
                continue
            node = self._graph.get_node(graph_key)
            if node is not None and not node.is_leaf:
                non_leaf.append(cell)
        return sorted(non_leaf)

    def record_input_baselines(self, keys: frozenset[str]) -> None:
        """Snapshot graph leaf values for scenario input cells before any overrides."""
        for key in keys:
            graph_key = normalize_key(key)
            if graph_key in self._input_baselines or graph_key not in self._known_keys:
                continue
            node = self._graph.get_node(graph_key)
            if node is not None and node.is_leaf:
                self._input_baselines[graph_key] = node.value

    def set_inputs(self, inputs: dict[str, Any]) -> None:
        for key, value in inputs.items():
            graph_key = normalize_key(key)
            if graph_key in self._known_keys:
                self._graph.set_node_value(graph_key, value)
            else:
                self.missing_cells.add(key)

    def reset_inputs(self, keys: frozenset[str]) -> None:
        """Restore overridden scenario input leaves to their workbook baseline."""
        for key in keys:
            graph_key = normalize_key(key)
            if graph_key not in self._input_baselines:
                continue
            self._graph.set_node_value(graph_key, self._input_baselines[graph_key])

    def read(self, cell: str) -> Any:
        return self._evaluator.evaluate(normalize_key(cell))

    def read_many(self, cells: list[str]) -> dict[str, Any]:
        """Evaluate all cells in one pass; shared subtrees compute once."""
        keys = [normalize_key(cell) for cell in cells]
        values = self._evaluator.evaluate(keys)
        return {cell: values[key] for cell, key in zip(cells, keys, strict=True)}
