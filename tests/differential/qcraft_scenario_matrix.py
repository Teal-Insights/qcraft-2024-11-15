"""Q-CRAFT differential scenario matrix shared by both harnesses.

Coverage follows ``technical_standard.md`` §5 (see
``artifacts/differential_scenario_spec.md`` for the design rationale):

- **canonical** — the workbook's default dashboard configuration.
- **single-axis isolation** — every public input perturbed alone: a stratified
  country sample spanning lookup-table boundaries and profile-gap shapes, all
  dropdown levels, and each continuous input swept across interior points and
  its binding-domain endpoints.
- **factorial** — the full Cartesian product of the categorical dashboard axes
  (demography × fiscal rule × rigidity).
- **interactions** — discrete-risk shocks across climate rows, first/last
  modeled years, both shock kinds, and a rigidity-endpoint combination.
- **error/boundary** — scenarios that intentionally drive matched Excel
  errors, declared via ``Scenario.expects_error_values``. Unknown-country
  cases stay graph-only (``library_constructable=False``): the generated
  ``from_defaults`` rejects them before MATCH can produce ``#N/A``.

Scenario ids are deterministic and groupable (``single_axis:<param>=<value>``);
axes group the same scenarios for per-axis parity reporting. Excel writes and
inverted-tree ``compute_*`` kwargs are derived from bound input series.
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from functools import lru_cache
from itertools import product
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd

from tests.differential.binding_adapter import (
    excel_writes_for_inputs,
    model_input_overrides,
)
from tests.differential.binding_adapter import (
    expressible_input_cells as cells_from_series,
)
from tests.differential.differential_types import Axis, AxisPoint, Scenario
from tests.differential.output_specs import (
    OutputCellSpec,
    outputs_from_sequences,
    specs_from_output_series,
)
from tests.differential.qcraft_workbook_labels import (
    demography_block_key,
    demography_dashboard_value,
    interest_rate_dashboard_value,
)
from tests.differential.validation_context import scenario_series

CLIMATE_SCENARIOS: tuple[str, ...] = (
    "Paris",
    "Moderate",
    "High",
    "Hot",
    "Hot adapted",
    "Hot unadapted",
)

CANONICAL_INPUTS: dict[str, Any] = {
    "country": "France",
    "demography_scenario": "Medium",
    "productivity_start": 5.0,
    "productivity_end": 1.2,
    "inflation_start": 3.5,
    "inflation_end": 3.5,
    "interest_rate_mode": "Nominal interest rate",
    "real_interest_rate": 1.0,
    "fiscal_rule_enabled": "Yes",
    "debt_target": 60.0,
    "expenditure_rigidity": 1.0,
    "discrete_revenue_shocks": (),
    "discrete_primary_expenditure_shocks": (),
}

# Countries whose committed workbook data contains profile gaps ('n/a' cells).
# The exported library embeds those gaps verbatim and has no setter to patch
# them, so at the exported layer both oracles compute from the identical
# unpatched state: matched errors are the expected, symmetric outcome.
GAP_DATA_COUNTRIES: frozenset[str] = frozenset({"Afghanistan", "Cambodia", "Djibouti"})

# Stratified country sample (Afghanistan is the *first* row of every country
# lookup table and a declared gap-data country; canonical France is gap-free.
# Zimbabwe is the *last* row). Cambodia and Djibouti exercise the productivity
# gap-patch pathway from workbook data alone; the rest are gap-free, so no new
# country adds a network dependency to the sweep.
SWEEP_COUNTRIES: tuple[str, ...] = (
    "Afghanistan",
    "United States",
    "Japan",
    "Germany",
    "Brazil",
    "India",
    "China",
    "Nigeria",
    "Vietnam",
    "Zimbabwe",
    "Cambodia",
    "Djibouti",
)

# Alternate values per continuous dashboard input (the canonical value is
# covered by every other scenario). Each sweep probes zero, a sign flip where
# meaningful, and the binding-domain endpoints where the workbook's
# growth/deflator arithmetic degenerates.
CONTINUOUS_INPUT_SWEEPS: dict[str, tuple[float, ...]] = {
    "productivity_start": (3.0, 0.0, -5.0, 100.0, -100.0),
    "productivity_end": (2.0, 0.0, -2.0, 100.0),
    "inflation_start": (5.0, 0.0, -5.0, 100.0),
    "inflation_end": (2.5, 0.0, -2.5, 100.0),
    "debt_target": (90.0, 0.0, 150.0, 300.0),
    "expenditure_rigidity": (0.0, 0.25, 0.5, 0.75),
    "real_interest_rate": (2.5, 0.0, -5.0, 20.0, -20.0),
}

# Full Cartesian product of the categorical dashboard axes (§5); Medium
# demography is the canonical level and every rigidity level also appears in
# its single-axis sweep.
# Workbook-exact Dashboard!C17 / Demography!B8:B10 literals.
FACTORIAL_DEMOGRAPHY: tuple[str, ...] = ("High", "Low")
FACTORIAL_FISCAL_RULE: tuple[str, ...] = ("Yes", "No")
FACTORIAL_RIGIDITY: tuple[float, ...] = (0.0, 0.5, 1.0)

# Scenario ids whose compared outputs legitimately include matched Excel
# errors (beyond the error:-prefixed group). Populated from the offline
# FormulaEvaluator probe and confirmed by the Excel sweep: -100 % productivity
# growth zeroes the growth factor, so the debt arithmetic divides by zero from
# the first projection year onward — the sweep's only non-#N/A error class.
# (The original probe measured #DIV/0! on 33 of 51 compared cells against the
# former 51-cell output subset; that subset no longer exists post-full-API
# expansion, so the 33-of-51 figure is historical, not current.)
EXPECTED_ERROR_SCENARIO_IDS: frozenset[str] = frozenset(
    {"single_axis:productivity_start=-100.0"}
)


def _scenario(scenario_id: str, **kwargs: Any) -> Scenario:
    expects_error_values = bool(kwargs.pop("expects_error_values", False))
    library_constructable = bool(kwargs.pop("library_constructable", True))
    inputs = {**CANONICAL_INPUTS, **kwargs}
    if inputs["fiscal_rule_enabled"] == "No":
        inputs["debt_target"] = 0.0
    return Scenario(
        id=scenario_id,
        inputs=inputs,
        expects_error_values=(
            expects_error_values
            or scenario_id.startswith("error:")
            or scenario_id in EXPECTED_ERROR_SCENARIO_IDS
        ),
        library_constructable=library_constructable,
    )


def _shock(scenario: str, year: int, value: float) -> dict[str, Any]:
    return {"SCENARIO": scenario, "TIME_PERIOD": year, "OBS_VALUE": value}


def _single_axis_scenarios(param: str) -> tuple[Scenario, ...]:
    # The real-rate input only feeds the engine under the real-rate mode, so
    # its perturbations switch both inputs together.
    extra: dict[str, Any] = (
        {"interest_rate_mode": "Real interest rate"}
        if param == "real_interest_rate"
        else {}
    )
    return tuple(
        _scenario(
            f"single_axis:{param}={value}",
            **{param: value, **extra},
        )
        for value in CONTINUOUS_INPUT_SWEEPS[param]
    )


def _discrete_risk_scenarios() -> tuple[Scenario, ...]:
    """Shock coverage: both kinds, several climate rows, boundary years, signs."""
    return (
        _scenario(
            "single_axis:discrete_revenue_shock=Paris:2035",
            discrete_revenue_shocks=(_shock("Paris", 2035, 1.0),),
        ),
        _scenario(
            "single_axis:discrete_expenditure_shock=Paris:2035",
            discrete_primary_expenditure_shocks=(_shock("Paris", 2035, 1.0),),
        ),
        _scenario(
            "boundary:discrete_revenue_shock=Paris:2030",
            discrete_revenue_shocks=(_shock("Paris", 2030, 1.0),),
        ),
        _scenario(
            "boundary:discrete_revenue_shock=Paris:2099",
            discrete_revenue_shocks=(_shock("Paris", 2099, 1.0),),
        ),
        _scenario(
            "single_axis:discrete_revenue_shock=Hot unadapted:2050",
            discrete_revenue_shocks=(_shock("Hot unadapted", 2050, -25.0),),
        ),
        _scenario(
            "single_axis:discrete_expenditure_shock=Moderate:2030",
            discrete_primary_expenditure_shocks=(_shock("Moderate", 2030, 100.0),),
        ),
        _scenario(
            "interaction:discrete_shocks=multi",
            discrete_revenue_shocks=(
                _shock("Paris", 2030, 10.0),
                _shock("Hot", 2050, -10.0),
            ),
            discrete_primary_expenditure_shocks=(
                _shock("High", 2035, 25.0),
                _shock("Hot adapted", 2099, -25.0),
            ),
        ),
        _scenario(
            "interaction:rigidity=0.0|revenue_shock=Paris:2035",
            expenditure_rigidity=0.0,
            discrete_revenue_shocks=(_shock("Paris", 2035, 1.0),),
        ),
    )


def _factorial_id(demography: str, fiscal_rule: str, rigidity: float) -> str:
    # Scenario ids stay human-readable; demography inputs keep the trailing space.
    return (
        f"factorial:demography={demography.rstrip()}"
        f"|fiscal_rule={fiscal_rule}|rigidity={rigidity}"
    )


def _factorial_scenarios() -> tuple[Scenario, ...]:
    return tuple(
        _scenario(
            _factorial_id(demography, fiscal_rule, rigidity),
            demography_scenario=demography,
            fiscal_rule_enabled=fiscal_rule,
            expenditure_rigidity=rigidity,
        )
        for demography, fiscal_rule, rigidity in product(
            FACTORIAL_DEMOGRAPHY, FACTORIAL_FISCAL_RULE, FACTORIAL_RIGIDITY
        )
    )


def _axis_groups() -> tuple[tuple[str, tuple[Scenario, ...]], ...]:
    """Axis name -> scenarios, the single source for both hook functions."""
    return (
        ("canonical", (_scenario("canonical"),)),
        (
            "country",
            tuple(
                _scenario(
                    f"single_axis:country={country}",
                    country=country,
                    expects_error_values=country in GAP_DATA_COUNTRIES,
                )
                for country in SWEEP_COUNTRIES
            ),
        ),
        (
            "demography",
            tuple(
                _scenario(
                    f"single_axis:demography={level.rstrip()}",
                    demography_scenario=level,
                )
                for level in ("High", "Low")
            ),
        ),
        (
            "productivity",
            _single_axis_scenarios("productivity_start")
            + _single_axis_scenarios("productivity_end"),
        ),
        (
            "inflation",
            _single_axis_scenarios("inflation_start")
            + _single_axis_scenarios("inflation_end"),
        ),
        (
            "interest_rate_mode",
            tuple(
                _scenario(
                    f"single_axis:interest_rate_mode={mode}", interest_rate_mode=mode
                )
                for mode in ("Interest-growth differential", "Real interest rate")
            ),
        ),
        ("real_interest_rate", _single_axis_scenarios("real_interest_rate")),
        (
            "fiscal_rule",
            (_scenario("single_axis:fiscal_rule=No", fiscal_rule_enabled="No"),)
            + _single_axis_scenarios("debt_target"),
        ),
        ("expenditure_rigidity", _single_axis_scenarios("expenditure_rigidity")),
        ("discrete_risks", _discrete_risk_scenarios()),
        ("factorial", _factorial_scenarios()),
        (
            "error_boundary",
            (
                _scenario(
                    "error:country=Atlantis",
                    country="Atlantis",
                    library_constructable=False,
                ),
            ),
        ),
    )


def build_axes() -> tuple[Axis, ...]:
    """Return axis-organized scenario points for per-axis parity reporting."""
    return tuple(
        Axis(
            name,
            tuple(
                AxisPoint(label=scenario.id, scenario=scenario) for scenario in group
            ),
        )
        for name, group in _axis_groups()
    )


def build_scenarios() -> tuple[Scenario, ...]:
    return tuple(scenario for _, group in _axis_groups() for scenario in group)


def build_library_scenarios() -> tuple[Scenario, ...]:
    """Scenarios ``{Output}Inputs.from_defaults`` can construct.

    Graph-only error-boundary cases (unknown country) stay on the graph
    harness so Excel MATCH ``#N/A`` remains covered.
    """
    return tuple(
        scenario for scenario in build_scenarios() if scenario.library_constructable
    )


@lru_cache(maxsize=1)
def _series_id_by_compute() -> dict[str, str]:
    """Map each generated ``compute_*`` name to its Model attribute."""

    mapping: dict[str, str] = {}
    for series in scenario_series()[1]:
        compute = str(series["compute_name"])
        series_id = str(series["id"])
        previous = mapping.get(compute)
        if previous is not None and previous != series_id:
            raise ValueError(
                f"{compute} is bound to both {previous!r} and {series_id!r}"
            )
        mapping[compute] = series_id
    return mapping


@lru_cache(maxsize=1)
def _input_series() -> tuple[Mapping[str, Any], ...]:

    return tuple(scenario_series()[0])


@lru_cache(maxsize=1)
def mvp_output_specs() -> tuple[OutputCellSpec, ...]:
    """One spec per bound output cell, generated from the derived output series.

    Loads from the committed series-resolution cache (seconds when warm).
    ``compute`` is the full generated function name. Named-axis series are
    read by spec keys; leftover tuple returns still zip in catalog order.
    """

    return specs_from_output_series(scenario_series()[1])


def output_cell_labels() -> tuple[tuple[str, str], ...]:
    return tuple((spec.label, spec.address) for spec in mvp_output_specs())


@lru_cache(maxsize=1)
def expressible_input_cells() -> frozenset[str]:
    """Normalized addresses of every bound input cell."""
    return cells_from_series(_input_series())


def _public_input_values(scenario: Scenario) -> dict[str, Any]:
    inputs = dict(scenario.inputs)
    inputs["demography_scenario"] = demography_dashboard_value(
        inputs["demography_scenario"]
    )
    inputs["interest_rate_mode"] = interest_rate_dashboard_value(
        inputs["interest_rate_mode"]
    )
    return inputs


def inputs_for_excel(scenario: Scenario) -> dict[str, Any]:
    """Binding-expressible Excel writes only — identical to the MVP's inputs."""
    return excel_writes_for_inputs(_input_series(), _public_input_values(scenario))


def golden_data_patches(
    scenario: Scenario, *, weo_df: pd.DataFrame | None = None
) -> dict[str, Any]:
    """Workbook data-gap patches for the golden master.

    Graph-harness only: the graph oracle can receive these via
    ``set_node_value``, so both sides stay identical. The exported library
    has no setter for these cells — the exported harness must never write
    them to Excel (see ``expressible_input_cells`` pre-flight).
    """
    from tests.differential.qcraft_productivity_profiles import (
        productivity_profile_writes_for_country,
    )
    from tests.differential.qcraft_weo_profiles import (
        macrofiscal_weo_writes_for_country,
    )

    inputs = scenario.inputs
    patches: dict[str, Any] = {}
    patches.update(macrofiscal_weo_writes_for_country(inputs["country"], weo_df=weo_df))
    patches.update(
        productivity_profile_writes_for_country(
            inputs["country"],
            demography_scenario=demography_block_key(inputs["demography_scenario"]),
            weo_df=weo_df,
        )
    )
    return patches


def mvp_outputs_for_scenario(api: object, scenario: Scenario) -> dict[str, Any]:
    """Read every output series from one ``Model.from_defaults`` instance.

    ``compute_*`` remains the caller API. Each helper constructs its own
    ``Model`` and type-checks a per-output Inputs bundle; this oracle binds
    the scenario once via ``from_defaults`` and reads the same formula
    attributes those helpers return, so shared intermediates run once.
    """
    package_name = getattr(api, "__package__", None)
    if not isinstance(package_name, str) or not package_name:
        raise TypeError("api must have a non-empty __package__")
    model_module = importlib.import_module(f"{package_name}.model")
    model_cls = getattr(model_module, "Model", None)
    from_defaults = getattr(model_cls, "from_defaults", None)
    if not callable(from_defaults):
        raise TypeError("model.Model must provide from_defaults()")
    data = importlib.import_module(f"{package_name}.data")
    instance = from_defaults(
        **model_input_overrides(
            data,
            inputs=_public_input_values(scenario),
            input_series=_input_series(),
        )
    )
    series_ids = _series_id_by_compute()
    specs = mvp_output_specs()
    values_by_compute: dict[str, object] = {}
    for spec in specs:
        if spec.compute in values_by_compute:
            continue
        try:
            series_id = series_ids[spec.compute]
        except KeyError as exc:
            raise LookupError(f"no output series id for {spec.compute}") from exc
        try:
            values_by_compute[spec.compute] = getattr(instance, series_id)
        except AttributeError as exc:
            raise AttributeError(
                f"Model has no series {series_id!r} for {spec.compute}"
            ) from exc
    return outputs_from_sequences(specs, values_by_compute)
