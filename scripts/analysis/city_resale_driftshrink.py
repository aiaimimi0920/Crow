"""Compare historical residual reversal with shrinkage to today's peer median."""

from datetime import date
from math import copysign
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_chainbias import ARMS, metrics, paired
from .city_resale_citydrift import replay as drift
from .city_resale_loadbridge import adverse
from .city_resale_origintrace import clean


def predict(a, offset, center):
    if not direction(a) or offset is None:
        return dict.fromkeys(ARMS, a)
    p = a - offset / 2
    d = (a + center) / 2
    p = p if direction(p) else a
    d = d if direction(d) else a
    return {"A": a, "P": p, "B": copysign(d, a), "C": copysign(p, a), "D": d}


def replay(g, cal, lag, prior):
    tape, donors, _ = drift(g, cal, lag)
    out = []
    for w in tape:
        t = w["origin"]
        if w["rows"] != prior["rows"].get(t, {}) or w["blocks"] != prior["blocks"].get(
            t, []
        ):
            raise ValueError("unmatched history")
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        center = median(calls[k] for k in donors) if w["rows"] else None
        moves = {k: r["offset"] for k, r in w["rows"].items() if direction(calls[k])}
        cells = {}
        for k, c in w["cities"].items():
            f = predict(calls[k], moves.get(k), center)
            signs = {a: direction(v) for a, v in f.items()}
            if any(bool(h) != bool(signs["A"]) for h in signs.values()):
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        out.append({"origin": t, "cities": cells, "moves": moves, "center": center})
    return out


def pressure(rows, keys, cal, a):
    after = {}
    spaced = worst = saved = lost = 0
    for w in rows:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in keys:
            c = w["cities"][k]
            h = c["forecast_sign"]["A"]
            if h == c["forecast_sign"][a]:
                continue
            gain = -h * c["observed_sign"]
            saved += int(gain == 1)
            lost += int(gain == -1)
            worst += adverse([cal[add_months(t, j)][1][k] for j in range(1, 7)], h)
            if t >= after.get(k, t):
                spaced += gain
                after[k] = add_months(t, 6)
    return {"saved": saved, "lost": lost, "adverse": worst, "spaced": spaced}


def gates(parts, pairs, stress):
    checks = {}
    for a, controls in (("P", "AD"), ("C", "AB"), ("D", "A"), ("B", "A")):
        size = a in "BC"
        ok = size or min(stress[a]["spaced"], stress[a]["adverse"]) > 0
        for b in controls:
            pair = pairs[a + b]
            hit, mae = pair["ci"][0]
            ok &= mae > 0 and (size or min(hit, pair["drop_year"]) > 0)
            for q in parts.values():
                x, y = q["scores"][a], q["scores"][b]
                ok &= (
                    x["hits"] >= y["hits"]
                    and x["mae_pp"] <= y["mae_pp"]
                    and q["wrong_delta"][a] <= 0
                )
        checks[a] = ok
    return checks


def audit(rows, keys, cal):
    parts = {
        "all": metrics(rows, keys),
        "recent": metrics(rows[-70:], keys),
        "outside": metrics([w for w in rows if clean(w["origin"])], keys),
        "no_beijing": metrics(rows, [k for k in keys if k != "北京"]),
        "late": metrics([w for w in rows if w["origin"] >= "2022-01"], keys),
    }
    pairs = {
        a + b: paired(rows, keys, a, b) for a, b in ("PA", "PD", "DA", "CA", "CB", "BA")
    }
    stress = {a: pressure(rows, keys, cal, a) for a in "PD"}
    return dict(parts, pairs=pairs, stress=stress, gates=gates(parts, pairs, stress))
