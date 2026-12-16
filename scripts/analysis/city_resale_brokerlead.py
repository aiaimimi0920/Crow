"""Lead-only brokerage study. The matching proof is never used for forecasting."""

from .city_resale_broker import LEAD, LISTED
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathbound import partition
from .city_resale_votetwin import CLOCK


def action(k, h, tick, q):
    if not q or h * (tick - 1000) < 0:
        return None
    r = -h * sum(q["relative"])
    a = -h * sum(q["own"])
    if r <= 0 or (a <= 0 and k not in LEAD):
        return None
    flags = "B" if a <= 0 else "PBC" if k in LEAD else "C" if k in LISTED else "D"
    return {"actions": flags, "relative": r, "own": a, "last": -h * q["relative"][-1]}


def replay(g, cal, stage, quotes):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        q = quotes.get(w["origin"])
        if q and q["last"] >= w["issued_on"]:
            raise ValueError("unavailable session")
        rows = {}
        for k, c in w["cities"].items():
            rec = action(k, c["forecast_sign"]["A"], cal[m][1][k], q)
            if rec:
                rows[k] = rec
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def audit(tape, groups):
    samples = []
    for w in tape:
        for k, r in sorted(w["rows"].items()):
            if r["own"] <= 0:
                continue
            c = w["cities"][k]
            h = c["forecast_sign"]["A"]
            samples.append(
                {
                    **r,
                    "t": w["origin"],
                    "city": k,
                    "h": h,
                    "net": -h * c["observed_sign"],
                }
            )
    bins = {k: set(groups[k]) for k in ("primary", "other48", "market16")}
    bins.update(
        leaders=LEAD, beijing={"北京"}, others=LEAD - {"北京"}, rest=LISTED - LEAD
    )
    out = {}
    for key, cities in bins.items():
        rows = [r for r in samples if r["city"] in cities]
        proof = partition(rows, ("relative", "own", "last"), ("h",))
        out[key] = {
            "rows": rows,
            "net": sum(r["net"] for r in rows),
            "without_2019": sum(r["net"] for r in rows if r["t"][:4] != "2019"),
            "errors": sum(r["net"] == 1 for r in rows),
            "proof": proof,
        }
    return out
