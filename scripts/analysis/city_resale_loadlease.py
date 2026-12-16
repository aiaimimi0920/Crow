"""Union on fixed J decisions. Credit each extra prediction once, not once per reason."""

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_loadwave import segments
from .city_resale_votetwin import CLOCK
from .city_resale_yearmean import update


def union(old, new, sign):
    down = "A" in old
    volume = "B" in old
    first = "A" in new
    broad = "P" in new
    if (
        ("P" in old) != (down or volume)
        or (down and sign != 1)
        or ((first or broad or volume) and sign != -1)
    ):
        raise ValueError("conflicting component")
    choices = (
        down or volume or first,
        down or volume,
        down or first,
        down or volume or broad,
        volume or first,
    )
    return "".join(a for a, f in zip("PABCD", choices, strict=True) if f)


def replay(g, old, cal, lag):
    if g["groups"] != old["groups"]:
        raise ValueError("different panel")
    tape = []
    for w, q in zip(g["windows"], old["windows"], strict=True):
        history(cal, w, lag)
        if any(w[k] != q[k] for k in CLOCK) or w["cities"].keys() != q["cities"].keys():
            raise ValueError("different dates or cities")
        cells = {}
        for k, c in w["cities"].items():
            b = q["cities"][k]
            if any(c["forecast_pct"][a] != b["forecast_pct"][a] for a in "NLJ") or any(
                c[a] != b[a] for a in ("observed_pct", "observed_sign")
            ):
                raise ValueError("different inputs")
            r = update(c, union(b["flags"], c["flags"], c["forecast_sign"]["J"]))
            if r["forecast_pct"]["A"] != b["forecast_pct"]["P"]:
                raise ValueError("changed original combination")
            cells[k] = r
        tape.append({**w, "cities": cells})
    return tape


def additions(seq, members, cal):
    rows = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            f = c["forecast_pct"]
            if f["P"] == f["A"]:
                continue
            if not f["A"] == f["J"] < 0 < f["P"]:
                raise ValueError("not incremental")
            y = c["observed_pct"]
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            rows.append(
                {
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "reference": w["reference_month"],
                    "city": k,
                    "truth": y,
                    "net": c["observed_sign"],
                    "adverse": adverse(ticks, -1),
                    "delta": abs(f["P"] - y) - abs(f["A"] - y),
                }
            )
    return rows


def first(rows, key):
    used = set()
    out = []
    for r in sorted(rows, key=lambda x: (x["issued"], x["city"])):
        group = key(r)
        if group not in used:
            used.add(group)
            out.append(r)
    return out


def describe(rows):
    periods, lookup = segments(r["origin"] for r in rows)
    gains = [0] * len(periods)
    for r in rows:
        gains[lookup[r["origin"]]] += r["net"]
    return {
        "n": len(rows),
        "periods": periods,
        "gains": gains,
        "drop": sum(gains) - max([0, *gains]),
        "net": sum(gains),
        "adverse": sum(r["adverse"] for r in rows),
        "delta": sum(r["delta"] for r in rows),
        "city_once": sum(r["net"] for r in first(rows, lambda r: r["city"])),
        "period_once": sum(
            r["net"] for r in first(rows, lambda r: lookup[r["origin"]])
        ),
    }


def combined(logs):
    rows = first(
        [r for seq in logs for r in seq], lambda r: (r["city"], r["reference"])
    )
    return {"ledger": rows, **describe(rows)}
