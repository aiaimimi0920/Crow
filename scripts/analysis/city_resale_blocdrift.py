"""Confirm early warnings from a panel using only prices outside that panel."""

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_votemass import SOURCES

ARMS = "PJADBECFMGH"


def evidence(keys, old, new, current, previous):
    if not keys:
        raise ValueError("empty outside pool")
    slow = sum(int(new[k] - old[k] > 1) - int(old[k] - new[k] > 1) for k in keys)
    now = sum(direction(new[k] - 1000) for k in keys)
    before = sum(direction(old[k] - 1000) for k in keys)
    trend = None
    if previous is not None:
        trend = sum(current[k] - previous[k] for k in keys)
    return {
        "n": len(keys),
        "pace": slow,
        "breadth": now - before,
        "now": now,
        "model": trend,
    }


def decisions(l, n, j, proof, whole):
    if j != l:
        return dict.fromkeys(ARMS, j)
    if not proof:
        return dict.fromkeys(ARMS, l)

    def both(x):
        return x["pace"] < 0 and x["breadth"] < 0

    data = list(proof.values())
    p = all(map(both, data))
    conditions = {
        "P": p,
        "J": False,
        "A": True,
        "D": all(x["pace"] < 0 for x in data),
        "B": all(x["breadth"] < 0 for x in data),
        "E": all(min(x["pace"], x["breadth"]) < 0 for x in data),
        "C": any(map(both, data)),
        "F": all(x["model"] is not None and x["model"] < 0 for x in data),
        "M": all(x["now"] < 0 for x in data),
        "G": both(whole),
        "H": p,
    }
    return {
        a: -l / 2 if ok and (a == "H" or n > 0) else l for a, ok in conditions.items()
    }


def replay(g, bloc, cal, lag):
    tape = []
    previous = None
    main = set(g["groups"]["joint"])
    panels = {
        a: set(bloc["voters"][name]) for a, name in zip("rft", SOURCES, strict=True)
    }
    for i, (w, v) in enumerate(zip(g["windows"], bloc["windows"], strict=True)):
        if any(w[k] != v[k] for k in ("origin", "reference_month", "issued_on")):
            raise ValueError("unaligned early warning")
        m = history(cal, w, lag)
        old, new = [cal[month][1] for month in m[-2:]]
        current = {k: c["forecast_sign"]["L"] for k, c in w["cities"].items()}
        if previous is not None and tape[-1]["issued_on"] >= w["issued_on"]:
            raise ValueError("previous vote unavailable")
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            p = v["cities"][k]
            proof = {}
            whole = None
            if r["forecast_pct"]["A"] != f["J"]:
                keys = main - {k}
                for a, pool in panels.items():
                    if p["forecast_sign"][a] < 0:
                        proof[a] = evidence(keys - pool, old, new, current, previous)
                if not proof or f["L"] <= 0 or not p["eligible"]:
                    raise ValueError("missing warning source")
                whole = evidence(keys, old, new, current, previous)
            f.update(decisions(f["L"], f["N"], f["J"], proof, whole))
            if f["A"] != r["forecast_pct"]["P"] or f["J"] != p["forecast_pct"]["J"]:
                raise ValueError("unmatched prior actions")
            signs = {a: direction(x) for a, x in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("different coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "evidence": proof,
                "whole": whole,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
        if i >= 19:
            previous = current
    return tape
