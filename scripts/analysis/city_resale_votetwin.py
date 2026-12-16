"""Paired votes: hold all voters and their release clocks fixed, change their model."""

from collections import Counter

from .city_direction import direction
from .city_direction_metrics import scores
from .city_reversal_metrics import paired

ARMS = "PAUDER"
CLOCK = ("origin", "reference_month", "issued_on")


def audit(rows, reference):
    ledger = {
        (w["origin"], k): (c["forecast_pct"]["N"], c["forecast_pct"]["L"])
        for w in rows
        for k, c in w["cities"].items()
        if c["forecast_sign"]["N"] != c["forecast_sign"]["L"]
    }
    old = reference["ledger"]
    if len(ledger) != len(old) or any(
        ledger.get((e["origin"], e["city"])) != (e["N"], e["L"]) for e in old
    ):
        raise ValueError("unmatched historical disagreements")
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        cells = [c for w in seq for c in w["cities"].values()]
        if any(scores(cells, a) != reference[tag]["scores"][a] for a in "NL"):
            raise ValueError("different reconstructed scores")


def poll(votes, targets):
    counts = Counter(votes.values())
    result = {}
    for k in targets:
        n = len(votes) - int(k in votes)
        result[k] = next(
            (s for s in (-1, 1) if 2 * (counts[s] - int(votes.get(k) == s)) > n), 0
        )
    return result


def decide(n, l, t, f, s):
    def follow(v, vote):
        return -v / 2 if vote * direction(v) < 0 else v

    d = follow(l, f)
    out = {
        "N": n,
        "L": l,
        "T": t,
        "X": follow(t, f),
        "Y": follow(t, s),
        "D": d,
        "E": follow(l, s),
        "P": d if f * s < 0 else l,
        "A": d if f == s else l,
        "U": d if not s else l,
        "R": follow(l, s) if f * s < 0 else l,
    }
    signs = {a: direction(x) for a, x in out.items()}
    if len({bool(signs[a]) for a in "NL" + ARMS}) != 1 or any(
        bool(signs[a]) != bool(signs["T"]) for a in "XY"
    ):
        raise ValueError("vote changed coverage")
    return {
        "forecast_pct": out,
        "forecast_sign": signs,
        "full_vote": f,
        "simple_vote": s,
    }


def replay(g, simple):
    tape = []
    for i, w in enumerate(g["windows"]):
        home = w["cities"]
        peers = {}
        if i >= 19:
            v = simple[i - 19]
            if any(w[k] != v[k] for k in CLOCK) or set(v["cities"]) != set(
                g["groups"]["joint"]
            ):
                raise ValueError("different electorate or clock")
            peers = v["cities"]
        f = poll({k: home[k]["forecast_sign"]["L"] for k in peers}, home)
        s = poll({k: c["forecast_sign"]["L"] for k, c in peers.items()}, home)
        cells = {}
        for k, r in home.items():
            n, l = (r["forecast_pct"][a] for a in "NL")
            t = peers.get(k, r)["forecast_pct"]["L"]
            c = decide(n, l, t, f[k], s[k])
            if c["forecast_pct"]["D"] != r["forecast_pct"]["A" if k in peers else "B"]:
                raise ValueError("different full vote")
            for key in ("observed_pct", "observed_sign"):
                if peers.get(k, r)[key] != r[key]:
                    raise ValueError("different outcome")
                c[key] = r[key]
            cells[k] = c
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    if len(tape) != len(simple) + 19:
        raise ValueError("unexpected comparison length")
    return tape


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    moves = {}
    for a in ARMS + "XY":
        b = "T" if a in "XY" else "L"
        moves[a] = paired(
            [c for c in rows if c["forecast_sign"][a] != c["forecast_sign"][b]], a, b
        )
    if any(
        moves["D"][key] != sum(moves[a][key] for a in "PAU")
        for key in ("n", "gained", "lost")
    ):
        raise ValueError("vote attribution failed")
    return {
        "n": len(rows),
        "months": len(seq),
        "moves": moves,
        "scores": {a: scores(rows, a) for a in "NLTXY" + ARMS},
        "model_gap": paired(rows, "L", "T"),
    }


def timing(tape, groups):
    result = []
    for w in tape:
        z = {}
        for key in ("joint", "market16"):
            rows = [w["cities"][k] for k in groups[key]]
            active = [
                c for c in rows if c["forecast_sign"]["P"] != c["forecast_sign"]["L"]
            ]
            z[key] = paired(active, "P", "L")
        if any(v["n"] for v in z.values()):
            result.append({"origin": w["origin"], **z})
    return result
