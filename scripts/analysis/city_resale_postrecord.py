"""Check prior extremes before, never after, consuming a city release."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def pressure(level, h):
    a, b, c, d = level
    return (
        (Fraction(-b, c), Fraction(-a, d))
        if h == -1
        else (Fraction(a, d), Fraction(b, c))
    )


def batch(old, m, values, h):
    if old and old[-1][0] > m:
        raise ValueError("out of order release")
    fresh = not old or old[-1][0] != m
    before = [(t, x) for t, x in old if t < m]
    record = max((x for _, x in before), default=None)
    first = before[0][0] if before else None
    long = bool(
        first and str(add_months(date.fromisoformat(first + "-01"), 12))[:7] <= m
    )
    result = {}
    for k, (lo, hi) in values.items():
        others = [v[1] for j, v in values.items() if j != k]
        top = not others or lo > max(others)
        hit = fresh and record is not None and lo > h and lo > record
        result[k] = {
            "peers": len(others),
            "fresh": fresh,
            "first": first,
            "history": len(before),
            "record": [record.numerator, record.denominator]
            if record is not None
            else None,
            "winner": top,
            "signal": hit,
            "seasoned": long,
        }
    old.extend((m, hi) for _, hi in values.values())
    return result


def update(old, m, groups, h):
    merged = {k: v for group in groups.values() for k, v in group.items()}
    overall = batch(old[h, "all"], m, merged, h)
    rows = {}
    for name, pool in groups.items():
        local = batch(old[h, name], m, pool, h)
        for k, r in local.items():
            own = r["winner"] and r["signal"]
            broad = overall[k]["winner"] and overall[k]["signal"]
            rows[k] = {
                "month": m,
                "local": r,
                "overall": overall[k],
                "actions": ("P" if own else "")
                + ("B" if r["signal"] else "")
                + ("C" if own and r["seasoned"] else "")
                + ("D" if broad else ""),
            }
    return rows


def replay(g, cal, stage, inputs):
    tape = []
    state = defaultdict(list)
    tags = {
        k: tag for tag in ("primary", "other48", "market16") for k in g["groups"][tag]
    }
    previous = ""
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        if w["issued_on"] <= previous:
            raise ValueError("out of order issue")
        previous = w["issued_on"]
        raw = {k: v for k, v in inputs.get(w["origin"], {}).items() if "ratios" in v}
        rows = {}
        if raw:
            (m,) = {r["month"] for r in raw.values()}
            pools = {1: defaultdict(dict), -1: defaultdict(dict)}
            for k, r in raw.items():
                c = w["cities"][k]
                h = c["forecast_sign"]["A"]
                if h * (cal[end][1][k] - 1000) <= 0 or r["magnitude"] != abs(
                    c["forecast_pct"]["A"]
                ):
                    raise ValueError("different panel")
                pools[h][tags[k]][k] = pressure(r["ratios"][0], h)
            for h, pool in pools.items():
                if pool:
                    rows.update(update(state, m, pool, h))
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def summarize(z):
    for tag, v in z["signal"].items():
        seq = [r for r in z["audit"][tag]["ledger"] if "P" in r["actions"]]
        v["first"] = outcomes(list({r["city"]: r for r in reversed(seq)}.values()))
        v["outside"] = outcomes(
            [r for r in seq if not "2026-01" <= r["origin"][:7] <= "2026-02"]
        )
        for k in ("广州", "杭州"):
            v[k] = outcomes([r for r in seq if r["city"] != k])
