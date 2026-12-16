"""Exact conditional turnover diagnostic on an incomplete city-month panel."""

from collections import Counter
from functools import cache
from itertools import combinations


def distribution(blocks, arm, fixed):
    """Count binary rise tables by their overlap with one fixed selection."""
    totals = Counter(k for block in blocks for k, (up, _) in block.items() if up)
    cities = sorted(totals)
    rows = []
    for block in blocks:
        n = sum(up for up, _ in block.values())
        if not n:
            continue
        eligible = sorted(block.keys() & totals.keys()) if fixed else sorted(block)
        options = Counter()
        for selected in combinations(eligible, n):
            gain = sum(arm in block[k][1] for k in selected)
            code = tuple(int(k in selected) for k in cities) if fixed else ()
            options[code, gain] += 1
        rows.append(options)

    @cache
    def count(i, remaining):
        if i == len(rows):
            return {0: 1} if not any(remaining) else {}
        result = Counter()
        for (used, score), ways in rows[i].items():
            residual = tuple(x - y for x, y in zip(remaining, used, strict=True))
            if any(x < 0 or x > len(rows) - i - 1 for x in residual):
                continue
            for other, n in count(i + 1, residual).items():
                result[score + other] += ways * n
        return result

    start = tuple(totals[k] for k in cities) if fixed else ()
    return count(0, start)


def study(blocks, fixed):
    arms = {}
    sizes = set()
    for a in "PBCD":
        actual = sum(up and a in flags for b in blocks for up, flags in b.values())
        hist = distribution(blocks, a, fixed)
        n = sum(hist.values())
        sizes.add(n)
        if actual not in hist:
            raise ValueError("actual table excluded")
        arms[a] = {
            "actual": actual,
            "hist": {str(k): hist[k] for k in sorted(hist)},
            "expected": sum(k * v for k, v in hist.items()) / n,
            "tail": sum(v for k, v in hist.items() if k >= actual) / n,
        }
    if len(sizes) != 1:
        raise ValueError("inconsistent table counts")
    return {"tables": sizes.pop(), "arms": arms}
