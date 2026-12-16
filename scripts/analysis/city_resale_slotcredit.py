"""Filter a single ordinal alert by two dated household credit horizons."""

from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_qrollcredit import roll
from .city_resale_votetwin import CLOCK
from .city_resale_yearspread import changes
from .city_reversal_metrics import paired


def reports(cal, w, ref):
    if any(w[k] != ref[k] for k in CLOCK):
        raise ValueError("unmatched credit clock")
    day = date.fromisoformat(w["issued_on"])
    t = date.fromisoformat(w["origin"]).replace(day=1)
    now = roll(cal, day - timedelta(days=1))
    if now["sign"] != ref["votes"]["C"]:
        raise ValueError("different three-month credit signal")
    old = None
    fresh = False
    if now["month"]:
        m = date.fromisoformat(now["month"] + "-01")
        now["published"] = str(cal[m][0])
        fresh = m in (add_months(t, -1), add_months(t, -2))
        prev = add_months(m, -1)
        if fresh and prev in cal and cal[prev][0] < day:
            previous = roll(cal, cal[prev][0])
            if previous["month"] == str(prev)[:7]:
                old = {**previous, "published": str(cal[prev][0])}
    return {
        "now": now,
        "previous": old,
        "fresh": fresh,
        "ahead": fresh and now["month"] > w["reference_month"],
    }


def both(r):
    return bool(r and r["sign"] < 0 and r["last"] and r["last"]["sign"] < 0)


def decide(c, report):
    f = {a: c["forecast_pct"][a] for a in "NLJAB"}
    current = report["now"]
    ok = report["fresh"]
    for a, on in zip(
        "PCD",
        (ok and both(current), ok and current["sign"] < 0, both(report["previous"])),
        strict=True,
    ):
        f[a] = f["B"] if on else f["J"]
    return {
        **c,
        "forecast_pct": f,
        "forecast_sign": {a: direction(v) for a, v in f.items()},
    }


def replay(g, cal, refs):
    tape = []
    for w, ref in zip(g["windows"], refs, strict=True):
        info = reports(cal, w, ref)
        cells = {k: decide(c, info) for k, c in w["cities"].items()}
        tape.append({**w, "credit": info, "cities": cells})
    return tape


def events(tape, members):
    summary: dict[str, list] = {
        key: [] for key in ("kept", "removed", "added", "exited", "ahead")
    }
    log = []
    for w in tape:
        for k in members:
            c = w["cities"][k]
            if not changes(c, "B"):
                continue
            p, d = changes(c, "P"), changes(c, "D")
            groups = ["kept" if p else "removed"]
            if p != d:
                groups.append("added" if p else "exited")
            if p and w["credit"]["ahead"]:
                groups.append("ahead")
            for tag in groups:
                summary[tag].append(c)
            log.append(
                {
                    "origin": w["origin"],
                    "city": k,
                    "tags": groups,
                    "gain": -c["observed_sign"],
                }
            )
    return {
        "ledger": log,
        "split": {k: paired(rows, "B", "J") for k, rows in summary.items()},
    }
