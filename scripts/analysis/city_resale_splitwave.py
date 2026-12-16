"""Remove the focal city before comparing breadth to its trailing record."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project

ARMS = "PCORAWVQ"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-N",)


def breadth(groups, city):
    if len(groups) != 15:
        raise ValueError("expected fifteen decision months")
    counts = [
        len((a | b | c) - {city}) for a, b, c in zip(groups, groups[1:], groups[2:])
    ]
    return counts[-1], max(counts[:-1])


def wave(now, past):
    return now >= 2 and now > past


def decisions(flags, local, remote):
    n, previous = local
    active = wave(*local)
    slow = "S" in flags
    both = "P" in flags
    fire = active and slow
    answers = (
        fire,
        fire and both,
        fire and not both,
        slow and n >= 2 and n >= previous,
        slow and n >= 2,
        active,
        fire,
        slow and remote is not None and wave(*remote),
    )
    return "".join(a for a, v in zip(ARMS, answers, strict=True) if v)


def timeline(rows, cal, tape):
    events = defaultdict(set)
    lookup = {}
    for r in tape:
        key = r["origin"], r["city"]
        if key in lookup:
            raise ValueError("duplicate city-month")
        lookup[key] = r
        if "P" in r["flags"]:
            events[r["origin"]].add(r["city"])
    history = []
    out: dict[str, tuple[str, list[set[str]] | None]] = {}
    for w in rows:
        t = w["origin"]
        day = date.fromisoformat(t)
        if out and str(add_months(day, -1)) not in out:
            raise ValueError("missing decision month")
        m = date.fromisoformat(w["reference_month"] + "-01")
        if add_months(m, -5) >= min(cal):
            if cal[m]["public_by_day"] > w["issued_on"]:
                raise ValueError("unreleased signal")
            history.append(events[t])
        out[t] = (w["issued_on"], history[-15:] if len(history) >= 15 else None)
    return lookup, out


def replay(rows, source, control):
    lookup, local = source
    seq = []
    log = []
    for w in rows:
        t = w["origin"]
        cells = {}
        history = None
        remote = None
        if t in local:
            at, history = local[t]
            if at != w["issued_on"]:
                raise ValueError("different decision clock")
            when, other = control[t]
            if other and when <= at:
                remote = breadth(other, None)
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            b = f["L"]
            active = ""
            if history and (r := lookup.get((t, k))) is not None:
                if b != r["baseline"] or c["observed_pct"] != r["pct"]:
                    raise ValueError("different parent call")
                span = breadth(history, k)
                active = decisions(r["flags"], span, remote)
                if active:
                    log.append(
                        {
                            "city": k,
                            "origin": t,
                            "local": span,
                            "remote": remote,
                            "previous": r["flags"],
                            "flags": active,
                            "truth": r["truth"],
                            "pct": r["pct"],
                            "baseline": b,
                        }
                    )
            values = {a: f[a] for a in "LBNJK"}
            for a in ARMS:
                values[a] = b if a not in active else b / 2 if a == "V" else -b / 2
            cells[k] = project(c, values)
        seq.append({**w, "cities": cells})
    return seq, log
