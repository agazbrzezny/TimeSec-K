#!/usr/bin/env python3
"""Independent finite check for abstract stutter-compressed-history <-> DP.
This is NOT a Lean proof and does not validate native C++ SMT translation.
"""

import random


def history(a):
    out = [a[0]]
    for v in a[1:]:
        if v != out[-1]:
            out.append(v)
    return tuple(out)


def alignment_dp(a, b):
    rows, cols = len(a), len(b)
    dp = [[False for _ in range(cols)] for _ in range(rows)]
    dp[0][0] = a[0] == b[0]
    for i in range(rows):
        for j in range(cols):
            if i == j == 0:
                continue
            chL = i > 0 and a[i] != a[i - 1]
            chR = j > 0 and b[j] != b[j - 1]
            skipL = i > 0 and not chL and dp[i - 1][j]
            skipR = j > 0 and not chR and dp[i][j - 1]
            both = i > 0 and j > 0 and chL and chR and a[i] == b[j] and dp[i - 1][j - 1]
            dp[i][j] = skipL or skipR or both
    return dp


def mutation_dp(a, b, mutation):
    rows, cols = len(a), len(b)
    d = [[False] * cols for _ in range(rows)]
    d[0][0] = (a[0] == b[0]) if mutation != "bad_start" else True
    for i in range(rows):
        for j in range(cols):
            if i == j == 0:
                continue
            chL = i > 0 and a[i] != a[i - 1]
            chR = j > 0 and b[j] != b[j - 1]
            sl = i > 0 and not chL and d[i - 1][j] and mutation != "no_skip_left"
            sr = j > 0 and not chR and d[i][j - 1] and mutation != "no_skip_right"
            both = i > 0 and j > 0 and d[i - 1][j - 1]
            if mutation == "wrong_change_guard":
                both = both and (not chL or not chR)
            else:
                both = both and chL and chR
            if mutation != "missing_equal_guard":
                both = both and a[i] == b[j]
            d[i][j] = sl or sr or both
    return d[-1][-1]


def test():
    rng = random.Random(580958)
    count = 0
    targeted = [
        ([0], [0]),
        ([0, 0, 0], [0]),
        ([0, 1], [0, 0, 1, 1]),
        ([2, 2, 3, 3], [2, 3]),
        ([0], [0, 1]),
        ([0, 1], [0]),
        ([0, 1, 0], [0, 0, 1, 0, 0]),
        ([0, 1, 2], [0, 2, 1]),
        ([0], [1]),
        ([1, 2], [1, 3]),
    ]
    cases = list(targeted)
    for _ in range(12000):
        na = rng.randrange(1, 12)
        nb = rng.randrange(1, 12)
        aa = [rng.randrange(4)]
        bb = [rng.randrange(4)]
        for i in range(1, na):
            aa.append(aa[-1] if rng.randrange(5) < 3 else rng.randrange(4))
        for i in range(1, nb):
            bb.append(bb[-1] if rng.randrange(5) < 3 else rng.randrange(4))
        cases.append((aa, bb))
    for a, b in cases:
        d = alignment_dp(a, b)
        for i in range(len(a)):
            for j in range(len(b)):
                lhs = d[i][j]
                rhs = history(a[: i + 1]) == history(b[: j + 1])
                assert lhs == rhs, (a, b, i, j, lhs, rhs)
                count += 1
    mutants = {
        "bad_start": ([0], [1]),
        "no_skip_left": ([1, 1], [1]),
        "no_skip_right": ([1], [1, 1]),
        "wrong_change_guard": ([0, 1], [0, 1]),
        "missing_equal_guard": ([0, 1], [0, 2]),
    }
    for mutation, (a, b) in mutants.items():
        actual = alignment_dp(a, b)[-1][-1]
        changed = mutation_dp(a, b, mutation)
        assert actual != changed, (mutation, a, b, actual, changed)
    print(
        "PASS V58 independent finite DP/history equivalence:",
        count,
        "prefix pairs; 5 intentional mutants rejected",
    )


if __name__ == "__main__":
    test()
