# Experiment scripts

Command-line scripts that are not needed by the server: they rebuild the
reference results in `evidence/`, compare the Python analysis with the C++
engines and time selected analyses.

| Prefix | Purpose |
| --- | --- |
| `reproduce_` | rerun one experiment and write its models, verdicts and audit files |
| `benchmark_` | timing and scaling measurements |
| `verify_`, `check_`, `audit_` | independent checks of stored results or of a catalogue |
| `plot_`, `rebuild_` | figures and regenerated models |
| `paper_numbers.py` | recompute the numbers quoted in the paper (`make paper-numbers`) |

Start a script from anywhere and pass `--help` for its options, e.g.

```sh
python3 tool/experiments/reproduce_kp_binding.py --output results/kp_binding
```

Most scripts that compare with the native mode need the engines built by
`make native`. `plot_kp_affine_cells.py` needs matplotlib. `_paths.py` puts
`tool/` on the import path, which is why the scripts that use the tool's
modules import it first.
