# Derivative archive engine (not the unmodified BMC source)

The original archive sources remain in `../../original/`, unchanged apart from the copyright and license comment lines at the top of each file (the compiled engines are byte-identical). The seven engine/parser/translator sources upgraded from the TimeSec-K V61 research baseline are `efoform.{cc,h}`, `efogrammar.cc`, `efotran.{cc,h}`, `ntamodel.cc`, `smtreach4tis.cc`. This tree also adds group macro preprocessing in `ntamodel.cc`. `E[A,B](phi)` is `K[A](phi) & K[B](phi)`; `D[A,B](phi)` is `K[G](phi)` with a declared pooled observer projection; singleton `C[A](phi)` is `K[A](phi)`. `C[A,B]` is explicitly rejected.

The original EF-only semantics and automata source files remain otherwise unchanged. The named observer map must reflect actual protocol roles; test models use manual, documented role assignments only.
