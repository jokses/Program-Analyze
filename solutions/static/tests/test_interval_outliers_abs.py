import random

import absOutliers as mod
import pytest
from absIntervals import Interval
from absOutliers import IntervalOutliers as IO

import jvm
from jvm.state import StackInt as SV

B, C = jvm.BinaryOpr, jvm.CmpOpr
GAP, MAX_OUTLIERS = mod.GAP, mod.MAX_OUTLIERS


def val(*ints):
    """Abstract value of the given ints, e.g. val(0, 1, 2, 3, 4, 1234)."""
    return IO.abstract([SV(x) for x in ints])


def ints_of(v):
    """All ints in a small abstract value (only use on small values!)."""
    out = set(v.outliers)
    if not v.iv.is_bot():
        out |= set(range(v.iv.min, v.iv.max + 1))
    return out


def has(v, x):
    return SV(x) in v


def java(x, y, op):
    """What Java computes for x op y on ints."""
    wrap = lambda n: (n + 2**31) % 2**32 - 2**31
    if op == B.Add:
        return wrap(x + y)
    if op == B.Sub:
        return wrap(x - y)
    if op == B.Mul:
        return wrap(x * y)
    if y == 0:
        return "divide by zero"
    q = abs(x) // abs(y)
    q = q if (x >= 0) == (y >= 0) else -q  # Java truncates toward zero
    return wrap(q) if op == B.Div else wrap(x - q * y)


def java_cmp(x, y, op):
    return {
        C.Le: x <= y,
        C.Lt: x < y,
        C.Ge: x >= y,
        C.Gt: x > y,
        C.Eq: x == y,
        C.Ne: x != y,
    }[op]


def result_has(res, r):
    """Does the result list of arithmetic contain the concrete result r?"""
    if isinstance(r, str):
        return r in res
    return any(not isinstance(v, str) and has(v, r) for v in res)


# A point farther than GAP from the interval stays an outlier, a closer one or one
# inside is merged, also when it only comes close after other points are merged.
@pytest.mark.parametrize(
    ("pieces", "interval", "outliers"),
    [
        ([Interval(0, 4), Interval(1234, 1234)], Interval(0, 4), {1234}),
        ([Interval(0, 4), Interval(6, 6)], Interval(0, 6), set()),
        ([Interval(0, 100), Interval(50, 50)], Interval(0, 100), set()),
        ([Interval(0, 4), Interval(20, 25), Interval(30, 30)], Interval(0, 30), set()),
    ],
)
def test_make_keeps_a_point_as_outlier_only_beyond_gap(pieces, interval, outliers):
    v = IO.make(pieces)
    assert v.iv == interval and v.outliers == frozenset(outliers), v


def test_make_keeps_at_most_max_outliers():
    v = val(*[1000 * i for i in range(1, MAX_OUTLIERS + 5)])
    assert len(v.outliers) <= MAX_OUTLIERS, v


def test_make_keeps_every_value_over_max_outliers():
    xs = [1000 * i for i in range(1, MAX_OUTLIERS + 5)] + [0, 1, 2]
    v = val(*xs)
    for x in xs:
        assert has(v, x), (x, v)


def test_make_keeps_no_outlier_inside_the_interval():
    rand = random.Random(0)
    for _ in range(200):
        v = val(*rand.sample(range(-200, 200), 6))
        for o in v.outliers:
            assert not (v.iv.min <= o <= v.iv.max), v


def test_meet_keeps_only_the_shared_values():
    v = val(0, 1, 2, 3, 4, 1234) & val(3, 4, 5, 6, 1234)
    assert has(v, 3) and has(v, 4) and has(v, 1234), v
    assert not has(v, 0), v


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (val(0, 1, 2, 3, 4, 500), val(*range(101), 1000), False),
        (val(*range(200, 205)), val(*range(101), 1000), False),
        (val(1000), val(*range(101), 1000), True),
        (val(*range(101), 1000), val(*range(101), 1000), True),
        (IO(Interval(5, 6)), IO(Interval(0, 4), frozenset({5, 6})), True),
        (IO.bot(), val(*range(101), 1000), True),
        (val(*range(11)), IO(Interval(0, 4), frozenset({10})), False),
    ],
)
def test_le_is_value_inclusion(first, second, expected):
    assert (first <= second) == expected


# Comparing with top must not list every int.
def test_le_returns_with_top_without_enumerating():
    assert IO.top() <= IO.top()
    assert val(5) <= IO.top()


def test_arithmetic_reports_divide_by_zero_once_and_alone_for_a_zero_divisor():
    assert val(10, 20).arithmetic(val(0), B.Div) == ["divide by zero"]
    res = val(0, 1, 2, 3, 4, 1234).arithmetic(IO(Interval(-1, 5)), B.Div)
    assert res.count("divide by zero") == 1, res


# Plain intervals would say both True and False.
def test_compare_excludes_true_for_a_point_in_a_hole():
    assert set(val(0, 1, 2, 3, 4, 1234).compare(val(32), C.Eq)) == {False}


def test_refine_separates_interval_and_outlier_at_the_constant():
    a, b = val(0, 1, 2, 3, 4, 1234), val(100)
    na, _ = a.refine(b, C.Gt, True)
    assert ints_of(na) == {1234}, na
    na, _ = a.refine(b, C.Gt, False)
    assert ints_of(na) == {0, 1, 2, 3, 4}, na


def test_widen_is_an_upper_bound():
    a = val(0, 1, 2, 3, 4, 1234)
    b = val(0, 1, 2, 3, 4, 5, 1234, 5000)
    w = a.widen(b, {0, 10, 10000})
    assert a <= w and b <= w, w


def test_widen_adds_no_new_outliers():
    a = val(0, 1, 2, 3, 4, 1234)
    b = val(0, 1, 2, 3, 4, 1234, 5000)
    w = a.widen(b, {0, 100})
    assert w.outliers <= a.outliers, f"new outliers appeared: {w}"


def test_widen_stops_when_values_grow():
    x = val(0)
    for n in range(1, 200):
        nxt = x | val(10 * n * n) | x.arithmetic(val(1), B.Add)[0]
        w = x.widen(nxt, {0, 100})
        if w == x:
            return
        x = w
    raise AssertionError(f"widening did not stabilise after 200 steps: {x}")


def test_split_partitions_the_values():
    v = val(0, 1, 2, 3, 4, 1234)
    ranges = v.split({0, 2, 50})
    for x in ints_of(v):
        hits = sum(r.min <= x <= r.max for r in ranges)
        assert hits == 1, f"{x} is in {hits} ranges: {[str(r) for r in ranges]}"
    covered = set().union(*(range(r.min, r.max + 1) for r in ranges))
    assert covered == ints_of(v), ranges


# Random small sets: every result Java gives must be in the abstract result, for
# arithmetic, compare, refine and join.
def test_operations_keep_every_java_result():
    rnd = random.Random(1)
    for _ in range(500):
        X = [
            rnd.choice([rnd.randint(-20, 20), rnd.randint(-3000, 3000)])
            for _ in range(rnd.randint(1, 5))
        ]
        Y = [
            rnd.choice([rnd.randint(-20, 20), rnd.randint(-3000, 3000)])
            for _ in range(rnd.randint(1, 5))
        ]
        a, b = val(*X), val(*Y)
        for op in B:
            res = a.arithmetic(b, op)
            for x in X:
                for y in Y:
                    assert result_has(res, java(x, y, op)), (str(a), op, str(b), x, y)
        for op in [C.Le, C.Lt, C.Ge, C.Gt, C.Eq, C.Ne]:
            cs = set(a.compare(b, op))
            for outcome in (True, False):
                na, nb = a.refine(b, op, outcome)
                for x in X:
                    for y in Y:
                        if java_cmp(x, y, op) == outcome:
                            assert outcome in cs, ("compare", str(a), op, str(b), x, y)
                            assert has(na, x) and has(nb, y), ("refine", x, y, outcome)
        j = a | b
        assert all(has(j, x) for x in X + Y), ("join", str(a), str(b))
