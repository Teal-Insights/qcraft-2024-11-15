"""Resolve Dashboard dropdown values to exact workbook label strings."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastpyxl import load_workbook

from tests.differential.validation_context import EXPORTED_MANIFEST, exported_metadata

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_LABEL_CHOICES_PATH = _PROJECT_ROOT / "data" / "dashboard_label_choices.json"


@lru_cache(maxsize=1)
def _committed_dashboard_label_choices() -> dict[str, tuple[str, ...]]:
    if EXPORTED_MANIFEST.is_file():
        name = exported_metadata(_PROJECT_ROOT)["workbook"]
        workbook = str(EXPORTED_MANIFEST.parent / name)
        return {
            "demography": _demography_dashboard_choices_from_workbook(workbook),
            "interest_rate_mode": _interest_rate_dashboard_choices_from_workbook(
                workbook
            ),
        }
    payload = json.loads(DASHBOARD_LABEL_CHOICES_PATH.read_text(encoding="utf-8"))
    return {
        "demography": tuple(payload["demography"]),
        "interest_rate_mode": tuple(payload["interest_rate_mode"]),
    }


def _demography_dashboard_choices_from_workbook(workbook_path: str) -> tuple[str, ...]:
    workbook = load_workbook(Path(workbook_path), read_only=True, data_only=True)
    worksheet = workbook["Demography"]
    choices = tuple(
        str(worksheet[f"B{row}"].value)
        for row in (8, 9, 10)
        if worksheet[f"B{row}"].value is not None
    )
    workbook.close()
    return choices


def _interest_rate_dashboard_choices_from_workbook(
    workbook_path: str,
) -> tuple[str, ...]:
    workbook = load_workbook(Path(workbook_path), read_only=True, data_only=True)
    worksheet = workbook["Interest Rate"]
    choices = tuple(
        str(worksheet[f"A{row}"].value)
        for row in (17, 18, 19)
        if worksheet[f"A{row}"].value is not None
    )
    workbook.close()
    return choices


def _match_dashboard_choice(choices: tuple[str, ...], logical: str) -> str:
    target = logical.strip()
    for choice in choices:
        if str(choice).strip() == target:
            return str(choice)
    for choice in choices:
        choice_str = str(choice).strip()
        if choice_str.startswith(f"{target} "):
            return str(choice)
    raise ValueError(
        f"no workbook dashboard label matches {logical!r}; choices={choices!r}"
    )


def demography_dashboard_value(
    logical: str,
    *,
    workbook_path: Path | None = None,
) -> str:
    """Map a scenario demography label to the exact ``Dashboard!C17`` string."""
    if workbook_path is None:
        choices = _committed_dashboard_label_choices()["demography"]
    else:
        choices = _demography_dashboard_choices_from_workbook(
            str(workbook_path.resolve())
        )
    return _match_dashboard_choice(choices, logical)


def interest_rate_dashboard_value(
    logical: str,
    *,
    workbook_path: Path | None = None,
) -> str:
    """Map a scenario interest-rate mode to the exact ``Dashboard!C28`` string."""
    if workbook_path is None:
        choices = _committed_dashboard_label_choices()["interest_rate_mode"]
    else:
        choices = _interest_rate_dashboard_choices_from_workbook(
            str(workbook_path.resolve())
        )
    return _match_dashboard_choice(choices, logical)


def demography_block_key(logical: str) -> str:
    """Normalize a demography label for workbook block lookups."""
    return logical.strip()
