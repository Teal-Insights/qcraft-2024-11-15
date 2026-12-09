"""Workbook coordinates for the generator and standalone parity harnesses."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

EXPORTED_MANIFEST = Path(__file__).resolve().parents[1] / "fixtures" / "validation.json"


def exported_metadata(project_root: Path) -> dict[str, Any]:
    return json.loads(
        (project_root / "tests" / "fixtures" / "validation.json").read_text(
            encoding="utf-8"
        )
    )


@lru_cache(maxsize=1)
def scenario_series() -> tuple[
    Sequence[Mapping[str, Any]], Sequence[Mapping[str, Any]]
]:
    """Resolve public input and output cells from the same workbook and binding shards."""
    if not EXPORTED_MANIFEST.is_file():
        from src.qcraft_session import build_workbook_session

        session = build_workbook_session()
        return session.input_series, session.output_series

    from excel_grapher.grapher import DynamicRefConfig, create_dependency_graph
    from excel_grapher.series_bindings import (
        derive_input_series,
        derive_output_series,
        load_series_bindings,
    )

    project_root = EXPORTED_MANIFEST.parents[2]
    metadata = exported_metadata(project_root)
    workbook = EXPORTED_MANIFEST.parent / metadata["workbook"]
    bindings_path = project_root / "bindings"
    bindings = load_series_bindings(bindings_path)
    graph = create_dependency_graph(
        workbook,
        metadata["targets"],
        load_values=True,
        dynamic_refs=DynamicRefConfig.from_bindings(
            bindings, workbook, bindings_path=bindings_path
        ),
        blank_ranges=metadata["blank_ranges"],
        capture_dependency_provenance=True,
    )
    return (
        derive_input_series(graph, bindings, workbook=workbook),
        derive_output_series(graph, bindings, workbook=workbook),
    )
