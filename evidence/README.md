# Reference data

This directory contains inputs for tests and experiments, together with the
reference results cited in the documentation. The translation checks discover
models recursively by looking for `observer_metadata.json`. Keep each model
with its companion files, even when its directory name does not appear in
the test code.

Use `results/` for local runs. For example, from the repository root:

```sh
python3 tool/experiments/reproduce_kp_binding.py --output results/kp_binding
```

Git ignores `results/` and `make clean` removes it. Save any results you want
to keep elsewhere before cleaning. Only add a new reference case to
`evidence/` when a test, an experiment or the documentation needs it.

The script `tool/experiments/check_paper_formulas.py` writes
`PAPER_MODAL_FORMULAS_VERIFIED.json`.
