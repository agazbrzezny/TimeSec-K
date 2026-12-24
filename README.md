# TimeSec-K

TimeSec-K is an interactive tool for verifying timed security protocols, with
the emphasis on what the participants of a protocol know. A protocol is given
in Alice–Bob notation together with key ownership, receiver policies and timing
constraints such as deadlines and the maximum age of a nonce. For a bounded
number of sessions and an intruder who captures messages and can inject or drop
them at declared points, the tool

- checks reachability and epistemic queries with the operators K, E, D and C
  over dense time,
- shows a witness execution, or the chain of indistinguishable worlds that
  explains a verdict,
- computes the exact regions of timing parameters in which a set of properties
  holds.

It runs on your own machine and is used from a browser. The analysis behind the
guided demonstration is written in Python (zones represented by difference-bound
matrices, exact rational arithmetic) and needs nothing outside the standard
library. A second, optional mode translates models to SMT with C++ engines
derived from BMC4TimeSec and solves them with Z3.

<p align="center">
  <img src="docs/img/knowledge-gap.png" width="760"
       alt="Guided demonstration, experiment 2: both agents know p, yet p is not common knowledge">
</p>

## What is new since BMC4TimeSec?

The [AAMAS 2026 demonstration](https://arxiv.org/abs/2602.17590) tracked
which terms an agent acquired and returned a trace for a reachable event.
TimeSec-K also checks whether a fact holds in every reachable world an
agent considers possible. Try the second experiment to see why A can know
a fact without knowing that B knows it. The third experiment computes
which timing limits make a particular rejection recognisable to A.

## Guided demonstration

Requirements: Python 3.10 or newer and a current browser. Nothing has to be
installed or compiled. The review build was checked with Python 3.12 and Chromium.
The verification code is unchanged from the 1.0.0 package.

```sh
make demo                      # same as: bash tool/run_aamas_demo.sh
```

Open <http://127.0.0.1:8765/demo>, or let `make demo OPEN=1` open it. Ctrl+C
in the terminal stops the server; `make demo PORT=8766` uses another port, and
`python3 tool/app.py --version` prints the release number. On macOS you can
also double-click `scripts/demo.command`. Without make or bash,
`python3 tool/app.py --open` starts the same service.

The page contains three experiments. Each one is computed when you press its
button and takes a few seconds.

1. **Repairing a replay.** Three concurrent sessions of a four-message
   protocol. A receiver that only checks the shape of a ciphertext accepts a
   message captured in another session; a receiver that checks the session
   nonce does not. Four reachability queries are compared under both policies,
   and the replay can be followed step by step.
2. **Everyone knows, but it is not common knowledge.** The existential
   query `EF(E[A,B](p76) & ~C[A,B](p76))` returns SAT. Its inner conjunction
   holds in 162 of 2,430 reachable worlds. A records nonce #1 at step 2 of
   session 3. At the displayed root both A and B know that fact, yet A
   cannot tell whether B has already recorded the relayed value.
3. **Timing regions.** With a deadline d and a maximum nonce age f as
   parameters, the square [0, 5]² is divided exactly into 77 cells (open
   regions, boundary segments and vertices). In 40 cells both age
   rejections can occur together. In 24 of those, A can fail to recognise that
   the nonce rejected for age in session 2 belongs to the other session.
   This leaves 16 cells meeting both requirements. These counts do not measure
   area.

At d = 3/2, compare the first two presets to isolate the knowledge condition.
Then compare the last two to see why the reachability condition matters.
The second query searches for a counterexample, so UNSAT is the desired result.

| Age limit f | Both rejections possible | Knowledge counterexample | Joint goal |
| --- | --- | --- | --- |
| 7/5 | SAT | SAT | fails |
| 3/2 | SAT | UNSAT | met |
| 12/5 | SAT | UNSAT | met |
| 5/2 | UNSAT | UNSAT | fails |

The point table also shows a third query for exploration. Only the first two
queries determine the highlighted cells.

The chain of worlds and the parameter map can each be saved as an SVG file
for slides or a paper. Their text stays text: it is set in Libertinus where
that typeface is installed, and in a similar system typeface otherwise.

<p align="center">
  <img src="docs/img/timing-regions.png" width="760"
       alt="Guided demonstration, experiment 3: exact partition of the parameter square">
</p>

The same server offers three more pages:

| Page | Address | Purpose |
| --- | --- | --- |
| Protocol Studio | `/studio` | pick a protocol, change its receiver policy, verify a property and export the evidence |
| Timed Epistemic Lab | `/timed-lab` | edit the messages of a protocol, generate its timed automata, explain an epistemic verdict and classify the parameter space, also with private binding segments and more than two parameters |
| Workbench | `/` | model library, network automata and agent views, formula editor, DBM and native verification, import of your own protocol |

Symbolic (DBM) verification in the Workbench applies to models imported with
intruder delivery choices. On a fresh copy the *Verify · DBM* tab offers to
add the three models of the guided demonstration. In the lab the regions
come with a first two-axis section, cut where a goal changes if it changes
anywhere. Evidence exported from any of the pages records the version of
TimeSec-K that produced it.

## Native C++/SMT mode

The Workbench can also run the bounded model checking engines written in C++.
They need a C++23 compiler, GNU Make, `patch`, Boost.Filesystem and Z3, and
are compiled on your machine; the repository contains no binaries.

```sh
make deps          # apt, dnf or Homebrew
make native        # build the engines
make workbench     # start the server, http://127.0.0.1:8765/
```

`bash scripts/install-deps.sh --check` only reports what is present.
`make workbench` builds missing engines by itself, so after `make deps` the
second step is optional. Without make, run the scripts directly:
`tool/native/BUILD_NATIVE.sh`, `tool/bmc_archive/BUILD_ARCHIVE_EXTENDED.sh`,
`tool/build_nested_native.sh` (experimental translator for nested modalities)
and `tool/run_workbench.sh`.

## Tests

```sh
make test          # 44 tests, standard library only, a few seconds
make test-all      # 438 tests, about five minutes; needs the engines and Node.js
```

Seven slower comparisons between the Python and C++ analyses are skipped unless
`TIMESEC_NATIVE_TESTS=1` is set. `make quick-check` is a short run of the
native regression tests.

## Numbers quoted in the paper

```sh
make paper-numbers                 # about seven minutes
make paper-numbers ARGS=--quick    # under a minute
```

The script starts the service, sends the requests of the guided demonstration
and of the lab, and compares each answer with the value printed in the paper:
the verdicts of Table 1, the zone and world counts of the knowledge
experiment, the knowledge chain, the timing map with four example points, and
the cell counts and verdicts of Section 4. The long run also evaluates every
synthesised cell again at its rational representative (the 5,848 and 688
agreeing verdicts); `--quick` leaves that out. It uses the Python standard
library only. The comparison with the native SMT engine uses a separate script,
`tool/experiments/benchmark_native_points.py`, because it needs the engines
and its outcome depends on the time limit. It runs 15 query/valuation cases across three models.
The interior and epistemic queries reuse one valuation per model.

```sh
for model in segment_shape independent_shape five; do
  python3 tool/experiments/benchmark_native_points.py --model "$model" --output "results/native_points/$model"
done
```

The scripts `tool/tests/check_*_browser.py` drive the interface in a headless
browser. They need Playwright and a Chromium build:

```sh
python3 -m pip install -r requirements-dev.txt
python3 -m playwright install chromium
export CHROMIUM_PATH="$(python3 -c 'from playwright.sync_api import sync_playwright as p
with p() as pw: print(pw.chromium.executable_path)')"
python3 tool/tests/check_aamas_demo_browser.py --output results/demo_check
```

Python, JavaScript, CSS and the C++ files in `tool/native_exact/` are formatted
with pinned versions of Black, Prettier and clang-format: `make format`, or
`make format-check` to verify only.

## Repository layout

```
tool/                 server (app.py), analysis modules, launch and build scripts
tool/web/             browser interface
tool/experiments/     scripts that regenerate the reference results
tool/tests/           unit tests and browser checks
tool/native/          C++ engines (TIS and TIIS) with their own regression tests
tool/bmc_archive/     original engines and their epistemic extension
tool/sstis_library/   protocol models and catalogues
examples/             protocol sources and request files
evidence/             reference results used by the tests and experiments
docs/                 semantics and scope of each part of the tool
scripts/              dependency installer, macOS launchers
```

## Reading the results

SAT means that an execution satisfying the query exists in the selected model
and scope; UNSAT means that none exists in that scope; UNKNOWN means that the
analysis was inconclusive, for instance because a resource limit was reached. Models are finite: a fixed number of sessions, a
finite set of terms and declared intruder actions. A result is therefore exact
for the model that was analysed and is not a statement about unbounded
sessions. The C++/SMT mode supports a narrower set of modalities than the
Python analysis.

The notes in `docs/` state what is modelled and what is not:

- [scope.md](docs/scope.md): relation to the formalisms in the literature and
  the limits of the implementation
- [epistemic-semantics.md](docs/epistemic-semantics.md): the operators K, E, D
  and C and how they are evaluated
- [source-semantics.md](docs/source-semantics.md),
  [binding-segments.md](docs/binding-segments.md),
  [timed-lab.md](docs/timed-lab.md): the timed source fragment used by the lab
- [parameter-synthesis.md](docs/parameter-synthesis.md): synthesis of timing
  regions
- [translation-obligations.md](docs/translation-obligations.md),
  [compositional-nta.md](docs/compositional-nta.md),
  [factored-observers.md](docs/factored-observers.md): translation to networks
  of timed automata
- [archive-engine.md](docs/archive-engine.md),
  [native-points.md](docs/native-points.md),
  [nested-native.md](docs/nested-native.md): the C++ engines and the
  cross-checks against them

## Local use

The server listens on the loopback interface and answers only requests whose
`Host` header names a loopback address and its own port; `--allow-host NAME`
adds a name. It is a research application for one user and should not be
exposed to a network. Imported projects stay in
`tool/sstis_library/user_projects/`, which git ignores.

The Workbench can ask a language model for a plain-English reading of a
formula. This is off unless `OPENAI_API_KEY` is set and the button is pressed;
only the formula and its fixed English interpretation are sent, never a model
or a solver trace. Verdicts do not depend on it.

## Background and citation

TimeSec-K continues the work on SAT- and SMT-based verification of timed
security protocols:

- A. M. Zbrzezny. BMC4TimeSec: Verification of Timed Security Protocols.
  AAMAS 2026, pp. 4173–4175.
- A. M. Zbrzezny. From Synchronous to Interleaved: Rethinking Time and
  Concurrency in Protocol Verification. Logic Journal of the IGPL 34(6), 2026.
  [doi:10.1093/jigpal/jzag054](https://doi.org/10.1093/jigpal/jzag054)
- A. M. Zbrzezny. From Timed Interpreted Systems to Split-Step Timed
  Interpreted Systems: Making Delivery Delay Explicit and Deciding
  Realizability in Security Protocol Verification. IEEE Access 14, 2026,
  pp. 162339–162355.
  [doi:10.1109/ACCESS.2026.3738640](https://doi.org/10.1109/ACCESS.2026.3738640)
- A. M. Zbrzezny, O. Siedlecka-Lamch, S. Szymoniak, A. Zbrzezny, M. Kurkowski.
  Timed Interpreted Systems as a New Agent-Based Formalism for Verification of
  Timed Security Protocols. Applied Sciences 14(22), 2024.
  [doi:10.3390/app142210333](https://doi.org/10.3390/app142210333)
- M. Kurkowski, W. Penczek. Timed Automata Based Model Checking of Timed
  Security Protocols. Fundamenta Informaticae 93(1–3), 2009.
  [doi:10.3233/FI-2009-0100](https://doi.org/10.3233/FI-2009-0100)

To cite the software, use [CITATION.cff](CITATION.cff).

## Licence

Copyright (c) 2020–2026 Agnieszka M. Zbrzezny (<aga.zbrzezny@gmail.com>).
Released under the [BSD 3-Clause License](LICENSE). [NOTICE.md](NOTICE.md)
describes the origin of the C++ sources, the third-party fonts and the use of
AI assistance.
