"""Evaluate credit share against a local stall in weak, majority-aligned forecasts."""

from collections import Counter, defaultdict
from itertools import combinations

from .city_resale_flatfill import history
from .city_resale_loanslice import evidence
from .city_resale_rankreliability import bands
from .city_resale_yearmean import update


def ranks(calls, provinces):
    provincial: Counter = Counter()
    for k, v in calls.items():
        provincial[provinces[k]] += (v > 0) - (v < 0)
    total = provincial.total()
    quartiles = {}
    for h in (-1, 1):
        group = {
            k: abs(v)
            for k, v in calls.items()
            if v * h > 0 and h * (total - provincial[provinces[k]]) > 0
        }
        if len(group) >= 8:
            quartiles.update(bands(group))
    return quartiles


def flags(h, tick, share, flow):
    stalled = (tick - 1000) * h <= 0
    s, f = h * share < 0, h * flow < 0
    choices = (stalled and s, s, stalled and f, stalled, stalled and s and f)
    return "".join(a for a, yes in zip("PABCD", choices, strict=True) if yes)


def reports(e):
    if not e["s"]:
        return []
    for k, values in e["bands"].items():
        # With positive input ticks, cancellation would hide a shared source
        # in the difference, so the sum of the two radii must agree exactly.
        if sum(r for _, r in values) != 2 * e["panels"][k]["radius_yi"]:
            raise ValueError("shared source cancelled in the credit difference")
    return sorted(e["panels"]["C"]["coefficients"])


def replay(g, cal, lag, provinces, streams, loans):
    tape = []
    for i, (w, prior) in enumerate(zip(g["windows"], loans, strict=True)):
        m = history(cal, w, lag)[-1]
        e = evidence(streams[0], w["issued_on"])
        if (
            w["origin"] != prior["origin"]
            or w["issued_on"] != prior["issued_on"]
            or e != prior["evidence"]
            or evidence(streams[1], w["issued_on"])["month"] is not None
        ):
            raise ValueError("loan evidence changed or actual retrieval available")
        calls = {k: c["forecast_pct"]["J"] for k, c in w["cities"].items()}
        if i >= 19 and calls.keys() != provinces.keys():
            raise ValueError("incomplete joint panel")
        ranks_now = ranks(calls, provinces) if i >= 19 else {}
        cells = {}
        for k, c in w["cities"].items():
            q = ranks_now.get(k)
            if w["breadth"] and q != c["quartile"]:
                raise ValueError("different common ranks")
            h = c["forecast_sign"]["J"]
            x = cal[m][1][k]
            arm = flags(h, x, e["s"], e["c"]) if q == 0 else ""
            phase = "early" if not w["breadth"] else "scored" if c["risk"] else "warm"
            cells[k] = {
                **update(c, arm),
                "quartile": q,
                "phase": phase,
                "tick": x,
            }
        tape.append({**w, "cities": cells, "credit": e, "credit_sources": reports(e)})
    return tape


def leave_two(events):
    total = sum(x for x, _ in events)
    effects: Counter = Counter()
    overlap: Counter = Counter()
    for value, keys in events:
        for k in keys:
            effects[k] += value
        for pair in combinations(sorted(keys), 2):
            overlap[pair] += value
    worst = max(
        [(0, ()), *((v, (k,)) for k, v in effects.items())]
        + [
            (effects[a] + effects[b] - overlap[a, b], (a, b))
            for a, b in combinations(sorted(effects), 2)
        ]
    )
    return {"net": total - worst[0], "excluded": list(worst[1])}


def audit(seq, members):
    totals: dict[str, Counter] = defaultdict(Counter)
    events = []
    seen = set()
    ledger = []
    for i, w in enumerate(seq):
        month = w["credit"]["month"]
        batches: Counter = Counter()
        for k in members:
            c = w["cities"][k]
            if c["quartile"] != 0:
                continue
            h = c["forecast_sign"]["J"]
            gain = -h * c["observed_sign"]
            if "C" in c["flags"]:
                batches[h] += gain
            selected = "P" in c["flags"]
            tags = ["all", c["phase"], "up" if h == 1 else "down"]
            if i >= len(seq) - 70:
                tags.append("recent")
            if selected:
                if (month, k) not in seen:
                    seen.add((month, k))
                    tags.append("first")
                if month[:4] not in ("2014", "2019"):
                    tags.append("retained")
                events.append((gain, w["credit_sources"]))
                ledger.append([w["origin"], k, h, gain, month])
            for tag in tags:
                r = totals[tag]
                r["eligible"] += 1
                r["share_known"] += int(bool(w["credit"]["s"]))
                for a in c["flags"]:
                    r[a] += gain
                    r[a + "_n"] += 1
        for h, gain in batches.items():
            for tag in ("all", "up" if h == 1 else "down"):
                totals[tag]["ceiling"] += max(0, gain)
    return {"split": totals, "events": ledger, "leave_two": leave_two(events)}
