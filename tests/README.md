# Q-CRAFT (2024-11-15) graph-oracle parity validation

This folder ships the exported-library differential test, the workbook fixture,
and reference parity reports produced against excel-grapher's FormulaEvaluator.

## Reference results

`results/reference/` contains the last committed parity report from the
extraction pipeline. These reports document that the exported `qcraft`
package matched the extraction graph for the configured scenario sweep.

## Re-run from the extraction repository

The test reads every `compute_*` formula attribute from one `Model.from_defaults`
per scenario and compares those values to FormulaEvaluator. It does not drive
Microsoft Excel. Callers still use `compute_*`.

```pwsh
uv run python -m tests.differential.differential_test_exported_library
```

From the root of the exported project, rebuild the graph from the shipped
workbook and bindings and write the comparison reports to `tests/results/local/`:

```pwsh
uv run python -m tests.differential.differential_test_exported_library --layout exported
```
