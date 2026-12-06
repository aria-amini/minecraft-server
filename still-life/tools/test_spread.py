"""Check that sl_convert.spread_parts reproduces random_patch's spread exactly.

random_patch offset per axis: nextInt(s+1) - nextInt(s+1). Run: python3 -I tools/test_spread.py
"""
import os
import sys
from collections import Counter
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sl_convert as C  # noqa: E402


def dist(p):
    """Distribution of one int provider as {value: probability}."""
    if isinstance(p, int):
        return {p: Fraction(1)}
    t = C.short(p["type"])
    if t == "uniform":
        lo, hi = p["min_inclusive"], p["max_inclusive"]
        return {v: Fraction(1, hi - lo + 1) for v in range(lo, hi + 1)}
    if t == "trapezoid":
        assert p["plateau"] == 0 and p["min"] == -p["max"]
        s = p["max"]
        return conv({v: Fraction(1, s + 1) for v in range(s + 1)}, {-v: Fraction(1, s + 1) for v in range(s + 1)})
    raise ValueError(t)


def conv(a, b):
    out = Counter()
    for x, px in a.items():
        for y, py in b.items():
            out[x + y] += px * py
    return dict(out)


def check(s):
    fine, coarse = C.spread_parts(s)
    for p in fine:
        lo, hi = min(dist(p)), max(dist(p))
        assert -16 <= lo and hi <= 16, (s, p)
    d = {0: Fraction(1)}
    for p in fine:
        d = conv(d, dist(p))
    if coarse:
        tot = sum(w for _, w in coarse)
        d = conv(d, {v: Fraction(w, tot) for v, w in coarse})
    want = conv({v: Fraction(1, s + 1) for v in range(s + 1)}, {-v: Fraction(1, s + 1) for v in range(s + 1)})
    assert d == want, s


for s in range(0, 260):
    check(s)
print("spread_parts exact for s in 0..259")
