"""EpiTempo: executable epistemic semantics on finite *illustrative* S5 models.

This component is deliberately separate from the archived C++ timed-protocol
SMT encoder. K_a, E_G, D_G, C_G, Boolean negation, and nested formulas are
interpreted exactly over an explicit set of worlds with equivalence relations.
It does NOT lift group knowledge to all runs of the original SP2SP NTA.

S5 modalities on finite Kripke structures:
  K_a f at w: all v in R_a(w) satisfy f.
  E_G f: all v in union_{a in G} R_a(w) satisfy f.
  D_G f: all v in intersection_{a in G} R_a(w) satisfy f.
  C_G f: all v in reflexive/transitive closure of union_{a in G} R_a satisfy f.
Negation is classical Boolean negation at the selected world, not a renaming
of Kbar. In particular NOT K_a(f) = Kbar_a(NOT f).
"""

from __future__ import annotations

from collections import deque
from fractions import Fraction
import re
from typing import Any

CASES = {
    "relay": {
        "label": "The relay: everyone knows, but not commonly",
        "description": "At w0 both individuals know 'accepted'. The A/B indistinguishability chain reaches w2, where it is false: E is true, C is false.",
        "truth": (True, True, False, False),
        "age": ("9", "9", "9.0000005", "9.0000005"),
        "view_b": ("receipt-0", "handoff", "handoff", "isolated"),
    },
    "sealed": {
        "label": "The clock opens a hidden bridge",
        "description": "With exact timing, the true component containing w0 is closed. Quantising A's clock to 10^-6 makes false worlds reachable, changing common knowledge.",
        "truth": (True, True, False, False),
        "age": ("9", "9", "9.0000005", "9.0000005"),
        "view_b": ("receipt-0", "receipt-1", "receipt-2", "receipt-3"),
    },
    "pooled": {
        "label": "Pooling reveals what neither agent knows",
        "description": "At w0, agent A cannot exclude w1 and B cannot exclude w2. Jointly the two observations isolate w0: D is true although K_A and K_B are false.",
        "truth": (True, False, False, True),
        "age": ("9", "9", "9.0000005", "9.0000005"),
        "view_b": ("receipt-0", "receipt-1", "receipt-0", "receipt-1"),
    },
}
GROUP_QUANTA = {"exact": None, "1/1000000": Fraction(1, 1000000)}
OPERATORS = ("K_A", "K_B", "E", "D", "C")
_GROUPS = {"AB": ("A", "B"), "A": ("A",), "B": ("B",)}
_TOKEN_RE = re.compile(r"\s+|->|&&|\|\||[()!~&|]|[A-Za-z_][A-Za-z_0-9]*|.", re.DOTALL)
_MAX_NODES = 120


def _tokenize(source: str) -> list[str]:
    if not isinstance(source, str) or not 1 <= len(source) <= 240:
        raise ValueError("Formula must contain 1 to 240 characters")
    source = (
        source.replace("¬", "!").replace("∧", "&").replace("∨", "|").replace("→", "->")
    )
    source = re.sub(r"\bK\[([AB])\]", r"K_\1", source)
    source = re.sub(r"\b([EDC])_G\b", r"\1", source)
    tokens = [token for token in _TOKEN_RE.findall(source) if not token.isspace()]
    if len(tokens) > _MAX_NODES:
        raise ValueError("Formula has too many tokens")
    return tokens


class _Parser:
    """Tiny non-evaluating parser: no eval(), code execution or network calls."""

    def __init__(self, expression: str):
        self.tokens = _tokenize(expression)
        self.cursor = 0
        self.nodes = 0

    def _peek(self) -> str:
        return self.tokens[self.cursor] if self.cursor < len(self.tokens) else ""

    def _pop(self, expected: str | None = None) -> str:
        t = self._peek()
        if not t or (expected is not None and t != expected):
            raise ValueError(
                f"Expected {expected or 'token'} at position {self.cursor}"
            )
        self.cursor += 1
        return t

    def _node(self, *values: Any) -> tuple:
        self.nodes += 1
        if self.nodes > _MAX_NODES:
            raise ValueError("Formula exceeds the supported complexity")
        return tuple(values)

    def parse(self) -> tuple:
        node = self._implication(0)
        if self._peek():
            raise ValueError(f"Unexpected token {self._peek()!r} in formula")
        return node

    def _implication(self, depth: int) -> tuple:
        left = self._disjunction(depth + 1)
        if self._peek() == "->":
            self._pop()
            return self._node("implies", left, self._implication(depth + 1))
        return left

    def _disjunction(self, depth: int) -> tuple:
        left = self._conjunction(depth + 1)
        while self._peek() in ("|", "||"):
            self._pop()
            left = self._node("or", left, self._conjunction(depth + 1))
        return left

    def _conjunction(self, depth: int) -> tuple:
        left = self._unary(depth + 1)
        while self._peek() in ("&", "&&"):
            self._pop()
            left = self._node("and", left, self._unary(depth + 1))
        return left

    def _unary(self, depth: int) -> tuple:
        if depth > 30:
            raise ValueError("Formula nesting is too deep")
        t = self._peek()
        if t in ("!", "~", "not"):
            self._pop()
            return self._node("not", self._unary(depth + 1))
        if t in OPERATORS:
            self._pop()
            self._pop("(")
            child = self._implication(depth + 1)
            self._pop(")")
            return self._node("modal", t, child)
        if t == "(":
            self._pop()
            child = self._implication(depth + 1)
            self._pop(")")
            return child
        if t in ("accepted", "not_accepted", "true", "false"):
            return self._node("atom", self._pop())
        raise ValueError(
            f"Unexpected token {t!r}; use K_A, K_B, E, D, C and 'accepted'"
        )


def parse_formula(expression: str) -> tuple:
    """Parse nested modal formulas, allowing only known atoms and operators."""
    return _Parser(expression).parse()


def _world_ids(worlds: set[int] | list[int] | tuple[int, ...]) -> list[str]:
    return [f"w{v}" for v in sorted(worlds)]


def _closure(
    source: int, relations: dict, group: tuple[str, ...]
) -> tuple[set[int], dict[int, tuple[int, str] | None]]:
    visited = {source}
    predecessor: dict[int, tuple[int, str] | None] = {source: None}
    pending = deque([source])
    while pending:
        current = pending.popleft()
        for agent in group:
            for next_world in sorted(relations[agent][current]):
                if next_world not in visited:
                    visited.add(next_world)
                    predecessor[next_world] = (current, agent)
                    pending.append(next_world)
    return visited, predecessor


def _path(
    destination: int, predecessors: dict[int, tuple[int, str] | None]
) -> list[dict[str, str]]:
    path = []
    current = destination
    while predecessors[current] is not None:
        previous, agent = predecessors[current]  # type: ignore[misc]
        path.append({"from": f"w{previous}", "to": f"w{current}", "agent": agent})
        current = previous
    path.reverse()
    return path


class FiniteModel:
    def __init__(self, scenario: str, quantum: str, group: str):
        case = CASES[scenario]
        self.group = _GROUPS[group]
        self.case = case
        ages = tuple(Fraction(t) for t in case["age"])
        q = GROUP_QUANTA[quantum]
        # Fractions retain exact rational arithmetic; quantisation uses floor.
        views_a = tuple(str(v) if q is None else str(v // q) for v in ages)
        views_b = tuple(case["view_b"])
        self.views = {"A": views_a, "B": views_b}
        self.relations = {
            name: {i: {j for j in range(4) if obs[i] == obs[j]} for i in range(4)}
            for name, obs in self.views.items()
        }
        self.truth = tuple(case["truth"])
        self._cache: dict[tuple[tuple, int], bool] = {}

    def accessibility(
        self, operator: str, world: int
    ) -> tuple[set[int], dict[int, tuple[int, str] | None]]:
        if operator in ("K_A", "K_B"):
            return set(self.relations[operator[-1]][world]), {world: None}
        options = [self.relations[a][world] for a in self.group]
        if operator == "E":
            return set().union(*options), {world: None}
        if operator == "D":
            return set.intersection(*(set(s) for s in options)), {world: None}
        if operator == "C":
            return _closure(world, self.relations, self.group)
        raise ValueError("Unsupported knowledge modality")

    def truth_at(self, formula: tuple, world: int) -> bool:
        key = (formula, world)
        if key in self._cache:
            return self._cache[key]
        op = formula[0]
        if op == "atom":
            value = {
                "accepted": self.truth[world],
                "not_accepted": not self.truth[world],
                "true": True,
                "false": False,
            }[formula[1]]
        elif op == "not":
            value = not self.truth_at(formula[1], world)
        elif op == "and":
            value = self.truth_at(formula[1], world) and self.truth_at(
                formula[2], world
            )
        elif op == "or":
            value = self.truth_at(formula[1], world) or self.truth_at(formula[2], world)
        elif op == "implies":
            value = not self.truth_at(formula[1], world) or self.truth_at(
                formula[2], world
            )
        elif op == "modal":
            accessible, _ = self.accessibility(formula[1], world)
            value = all(self.truth_at(formula[2], target) for target in accessible)
        else:
            raise ValueError("Unsupported formula AST node")
        self._cache[key] = value
        return value

    def modal_details(self, operator: str, world: int, subformula: tuple) -> dict:
        accessible, predecessors = self.accessibility(operator, world)
        counter = sorted(
            target for target in accessible if not self.truth_at(subformula, target)
        )
        witness = counter[0] if counter else None
        details = {
            "holds": not bool(counter),
            "negated_holds": bool(counter),
            "worlds": _world_ids(accessible),
            "counterexamples": _world_ids(counter),
            "witness": None if witness is None else f"w{witness}",
            "path": (
                _path(witness, predecessors)
                if operator == "C" and witness is not None
                else []
            ),
        }
        return details


def evaluate(
    scenario: str = "relay",
    quantum: str = "exact",
    world: str = "w0",
    proposition: str = "accepted",
    operator: str = "E",
    polarity: str = "positive",
    group: str = "AB",
    expression: str | None = None,
) -> dict:
    """Compute exact modal truth on four finite worlds and return checkable provenance.

    Legacy positional arguments (scenario, quantum, world, proposition) continue to
    work. Group formulas can use K_A, K_B, E, D, C, !, &, |, ->, parentheses.
    """
    if (
        scenario not in CASES
        or quantum not in GROUP_QUANTA
        or world not in {"w0", "w1", "w2", "w3"}
        or proposition not in ("accepted", "not_accepted")
        or operator not in OPERATORS
        or polarity not in ("positive", "negative")
        or group not in _GROUPS
    ):
        raise ValueError("Unsupported finite epistemic laboratory option")
    selected = int(world[1])
    model = FiniteModel(scenario, quantum, group)
    formula_str = (
        expression
        if expression is not None
        else (("!" if polarity == "negative" else "") + f"{operator}({proposition})")
    )
    formula = parse_formula(formula_str)
    atom = parse_formula(proposition)
    results = {op: model.modal_details(op, selected, atom) for op in OPERATORS}
    # Add actual complementary operators as explicit results for clients/tests.
    for op in OPERATORS:
        pos = results[op]
        results["not_" + op] = {
            "holds": pos["negated_holds"],
            "worlds": pos["worlds"],
            "counterexamples": pos["counterexamples"],
            "witness": pos["witness"],
            "path": pos["path"],
        }
    truth_by_world = {f"w{i}": model.truth_at(formula, i) for i in range(4)}
    focus_modal = (
        formula[1]
        if formula[0] == "modal"
        else (
            formula[1][1] if formula[0] == "not" and formula[1][0] == "modal" else None
        )
    )
    focused = None
    if focus_modal is not None:
        inner = formula[2] if formula[0] == "modal" else formula[1][2]
        focused = model.modal_details(focus_modal, selected, inner)
    edges = [
        {"from": f"w{i}", "to": f"w{j}", "agent": agent}
        for agent in ("A", "B")
        for i in range(4)
        for j in range(i + 1, 4)
        if j in model.relations[agent][i]
    ]
    case = model.case
    return {
        "scenario": scenario,
        "scenario_label": case["label"],
        "description": case["description"],
        "quantum": quantum,
        "world": world,
        "proposition": proposition,
        "operator": operator,
        "polarity": polarity,
        "group": list(model.group),
        "expression": formula_str,
        "expression_result": {
            "holds": truth_by_world[world],
            "truth_by_world": truth_by_world,
            "operator": focus_modal,
            "details": focused,
        },
        "worlds": [
            {
                "id": f"w{i}",
                "accepted": model.truth[i],
                "satisfies": model.truth_at(atom, i),
                "age": case["age"][i],
                "view_b": model.views["B"][i],
                "observation_a": model.views["A"][i],
            }
            for i in range(4)
        ],
        "relations": {
            agent: {f"w{i}": _world_ids(model.relations[agent][i]) for i in range(4)}
            for agent in ("A", "B")
        },
        "edges": edges,
        "results": results,
        "agent_group": list(model.group),
        "scope": "Exact finite S5 semantics on four illustrative worlds (not SMT/NTAs, protocol witnesses or SP2SP verification).",
    }
