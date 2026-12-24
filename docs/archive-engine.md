# Archive integration scope (2 December 2026)

The archive of the historical engines contains the source trees of the `smtreach4tis` and `smtreach4tiis` programs and four small NTA test automata per engine. It does not include the BMC4TimeSec 2026 library of security protocols. The native source branches are retained separately in `tool/bmc_archive/original` (without generated objects/SMT outputs) and `tool/bmc_archive/extended` (the additional bounded epistemic fragment).

For both engines, the derivative C++ sources support the original EF reachability input and formula-level K, Kbar, E, D and singleton C. For E and D, only A/B observers and their pooled group G are implemented. The C++ source itself expands `E[A,B](phi)` to `K[A](phi) & K[B](phi)` and `D[A,B](phi)` to `K[G](phi)`. `G` must be explicitly present as the union of A's and B's local state observations. Classical negation is syntactic `~` and is preserved. Multi-agent `C[A,B]` is rejected; it is not approximated by E or D. Arbitrarily nested epistemic formulas and unbounded reasoning are unsupported. All verdicts are scoped to a finite bound and a declared observation policy.

The archived NTA fixture observers are COMPONENTS 0 and 1, not protocol principals. No age-based quantization is offered for them. The original security-protocol demonstration remains SP2SP LF9 under the V61 research implementation, with original named observers and curated time-quantization controls. SAT on a test fixture is not a security exploit or a theorem.

The API uses an explicit allowlist to prevent arbitrary file paths and untrusted model execution through the local UI. A model file is copied into a temporary working directory before C++ translation and solver execution, and the user may download both the SMT-LIB encoding and observer map.

## Validated outcomes

- Both archive-derived C++ engines compile on the current Linux environment.
- Regression: eight EF(p1) configurations (4 test automata times 2 engines) have matching SAT/UNSAT statuses between original and derivative implementations.
- `tool/tests/test_archive_integration.py`: seven tests; includes compiled engine invocation and SMT/Z3 solve, 4x2 real archive cases, native modal E/D/negative and singleton C, file-byte checks, and unsupported-input checks.
- `tool/quick_check.sh`: the archive tests above and six selected original TimeSec-K tests, including SP2SP exact vs time-quantised checks.
- Local HTTP smoke test: `/api/config` publishes model and binary metadata; POST `/api/run` executed TIIS/test1/E and returned SAT with a generated SMT hash; multiagent C returns HTTP 400.

Do not treat these tests as proving full soundness of the C++-to-SMT translation, completeness for arbitrary security protocols, common knowledge over timed runs, or correct principal-to-component mapping for unseen models.
