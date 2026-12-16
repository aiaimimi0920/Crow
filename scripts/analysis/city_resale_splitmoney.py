"""A published monetary filter for the pre-existing local divergence tape."""

from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_liquidity import impulse

ARMS = "PHDASYQ"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-N",)


def window(cal, issued):
    point = date.fromisoformat(issued)
    if point.day == 1:
        raise ValueError("unexpected first-day issue")
    v = impulse(cal, point - timedelta(days=1))
    if v["state"] not in ("usable", "rounding"):
        return {"month": v["month"], "state": v["state"], "flags": ""}
    end = date.fromisoformat(v["month"] + "-01")
    negative = all(
        2 * spread + steps < 0
        for _, spread, steps in (cal[add_months(end, -i)] for i in range(3))
    )
    return {**v, "flags": ("H" if negative else "") + ("D" if v["sign"] < 0 else "")}


def schedule(seq, cal):
    table = {}
    for w in seq:
        t = w["origin"]
        table[t] = window(cal, w["issued_on"])
    return table


def decide(prior, now, lag):
    split = "P" in prior
    weak = now == "HD"
    mask = (
        weak and split,
        split and "H" in now,
        split and "D" in now,
        split,
        weak and "S" in prior,
        weak,
        split and lag == "HD",
    )
    return "".join(a for a, yes in zip(ARMS, mask, strict=True) if yes)


def replay(rows, events, calendar):
    lookup = {(r["origin"], r["city"]): r for r in events}
    seq = []
    log = []
    for w in rows:
        t = w["origin"]
        now = calendar[t]["flags"]
        past = str(add_months(date.fromisoformat(t), -3))
        lag = calendar[past]["flags"] if past in calendar else ""
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            b = f["L"]
            active = ""
            if (r := lookup.get((t, k))) is not None:
                if b != r["baseline"] or c["observed_pct"] != r["pct"]:
                    raise ValueError("unmatched opportunity")
                active = decide(r["flags"], now, lag)
                if active:
                    log.append(
                        {
                            **{
                                a: r[a]
                                for a in ("origin", "city", "baseline", "truth", "pct")
                            },
                            "prior": r["flags"],
                            "flags": active,
                            "offsets": r["offsets"] if now == "HD" else [],
                        }
                    )
            p = {a: f[a] for a in "LBNJK"}
            p.update({a: -b / 2 if a in active else b for a in ARMS})
            cells[k] = project(c, p)
        seq.append({**w, "cities": cells})
    return seq, log
