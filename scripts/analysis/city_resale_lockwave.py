"""Count paired entries into reversal before and after refreshing the peer set."""

from collections import Counter
from fractions import Fraction
from math import comb, prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def tail(enter, leave):
    n = enter + leave
    return Fraction(sum(comb(n, k) for k in range(enter, n + 1)), 2**n)


def wave(rows, city, h):
    if len(rows) != 4 or h not in (-1, 1):
        raise ValueError("expected four months and a direction")
    pools: list[set[str]] = [set(), set()]
    changes = {}
    for k in rows[-1]:
        if city == k:
            continue
        path = [r[k] for r in rows]
        for i, pool in enumerate(pools):
            if h * (prod(path[i : i + 3]) - 10**9) > 0:
                pool.add(k)
        prev, now = (h * (v - 1000) < 0 for v in path[-2:])
        changes[k] = int(now) - int(prev)

    def counts(keys):
        n = Counter(changes[k] for k in keys)
        return [n[1], n[-1]]

    old, new = pools
    return [counts(old), counts(new), counts(old - new), counts(new - old)]


def actions(info, record):
    old, new = info[:2]
    locked = tail(*old) <= Fraction(1, 20)
    current = tail(*new) <= Fraction(1, 20)
    yes = (
        record and locked,
        record and current,
        locked,
        record,
        record and old[0] > old[1],
    )
    return "".join(a for a, on in zip("PABCD", yes, strict=True) if on)


def predict(w, cal, groups, lag):
    months = history(cal, w, lag)
    plans = {}
    for name in w["ready"]:
        keys = groups[name]
        days = [add_months(months[0], -1), *months]
        if any(str(cal[m][0]) > w["issued_on"] for m in days):
            raise ValueError("late entry data")
        rows = [{k: cal[m][1][k] for k in keys} for m in days]
        for k in keys:
            c = w["cities"][k]
            flags = c["local_flags"]
            if "C" in flags:
                h = c["forecast_sign"]["U"]
                info = wave(rows, k, h)
                plans[k] = (h, info, actions(info, "P" in flags))
    return plans


def replay(g, cal, lag):
    tape = []
    for w in g["windows"]:
        plans = predict(w, cal, g["groups"], lag)
        cells = {}
        for k, c in w["cities"].items():
            h, info, flags = plans.get(k, (0, None, ""))
            same = h == c["forecast_sign"]["J"]
            result = update(c, flags if same else "")
            if result["forecast_pct"]["C"] != c["forecast_pct"]["P"]:
                raise ValueError("record control mismatch")
            cells[k] = {**result, "wave": info, "on_U": flags, "side": h}
        tape.append({**w, "cities": cells})
    return tape


def envelope(rows, index, need_record):
    bins: Counter = Counter()
    for info, record, gain in rows:
        if record or not need_record:
            bins[tail(*info[index])] += gain
    current = best = 0
    for point in sorted(bins):
        current += bins[point]
        best = max(best, current)
    return best


def bounds(gains, count):
    if not 0 <= count <= len(gains):
        raise ValueError("impossible budget")
    ordered = sorted(gains)
    return sum(ordered[:count]), sum(ordered[len(gains) - count :])


def audit(seq, keys, base):
    rows, events = [], []
    lo = hi = choice = 0
    churn: Counter = Counter()
    for w in seq:
        candidates = []
        n = 0
        for k in keys:
            c = w["cities"][k]
            info, h = c["wave"], c["side"]
            if info is None or (base == "J" and h != c["forecast_sign"]["J"]):
                continue
            v = -h * c["observed_sign"]
            candidates.append(v)
            flags = c["on_U"]
            rec = "C" in flags
            rows.append((info, rec, v))
            if rec:
                n += 1
                for name, (up, down) in zip(
                    ("old", "new", "lost", "added"), info, strict=True
                ):
                    churn[name + "_enter"] += up
                    churn[name + "_exit"] += down
            if flags:
                events.append([w["origin"], k, h, v, flags, info])
        a, b = bounds(candidates, n)
        lo += a
        hi += b
        choice += a != b
    return {
        "events": events,
        "record_peer_counts": dict(churn),
        "record_budget": [lo, hi, choice],
        "best": {
            name: [envelope(rows, j, need) for need in (False, True)]
            for j, name in enumerate(("old", "new"))
        },
    }
