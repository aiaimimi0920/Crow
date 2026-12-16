"""Price-only same-province controls for the maturity shock experiment."""

from math import prod

from .city_resale_cashplace import action
from .city_resale_flatfill import history
from .city_resale_loancapital import AREAS, CAPITAL, LONG, summarize
from .city_resale_yearmean import update

MEMBERS = {p: tuple(k for k, v in AREAS.items() if v == p) for p in CAPITAL}


def compare(cal, months, city):
    peers = [k for k in MEMBERS[AREAS[city]] if k != city]
    if len(months) != 3 or not peers:
        raise ValueError("incomplete peer definition")
    if any(k not in cal[m][1] for m in months for k in [city, *peers]):
        return {"ready": False, "behind": False}
    own = prod(2 * cal[m][1][city] + 1 for m in months)
    others = {k: prod(2 * cal[m][1][k] - 1 for m in months) for k in peers}
    return {
        "ready": True,
        "upper": own,
        "lower": others,
        "behind": own * len(peers) < sum(others.values()),
    }


def decide(city, info, behind, prior):
    p = AREAS[city]
    ready = info["state"] == "ok"
    long = ready and p in LONG and info["long_flow"] < -20
    total = ready and info["all_flow"] < -20
    if long != bool(set(prior) & set("PB")) or total != bool(set(prior) & set("CD")):
        raise ValueError("different full province exposure")
    eligible = ("P" if long else "") + ("B" if total else "")
    if not behind:
        return eligible, ""
    return eligible, eligible + ("C" if ready and p in LONG else "") + (
        "D" if long and CAPITAL[p] == city else ""
    )


def replay(seq, cal, lag):
    tape = []
    for w in seq:
        months = history(cal, w, lag)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            old = f["A"] != f["J"]
            eligible = acts = ""
            comp = None
            if c["price_gate"]:
                info = w["loancapital"][AREAS[k]]
                if old or f["J"] <= 0 or info.get("last_day", "") >= w["issued_on"]:
                    raise ValueError("changed price or release clock")
                comp = compare(cal, months, k)
                eligible, acts = decide(k, info, comp["behind"], c["capital_actions"])
            elif c["capital_actions"]:
                raise ValueError("missing price gate")
            r = update(c, "PABCD" if old else acts)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("different A")
            cells[k] = dict(r, relative_price=comp, exposed=eligible, loanlocal=acts)
        tape.append({**w, "cities": cells})
    return tape


def audit(tape, cal):
    rows = []
    for w in tape:
        for k, c in w["cities"].items():
            if c["relative_price"] is None:
                continue
            p = AREAS[k]
            rows.append(
                {
                    **action(w, k, cal),
                    "province": p,
                    "month": w["loancapital"][p].get("month"),
                    "comparison": c["relative_price"],
                    "actions": c["loanlocal"],
                    "eligible": c["exposed"],
                }
            )

    def subset(provinces):
        group = [r for r in rows if r["province"] in provinces]
        return {a: summarize(group, a) for a in "PBCD"}

    cut = [
        dict(r, actions=r["eligible"]) for r in rows if not r["comparison"]["behind"]
    ]
    return {
        "ledger": rows,
        "all": subset(CAPITAL),
        "zhejiang": subset({"浙江"}),
        "proxy": subset({"湖北", "湖南"}),
        "excluded": {a: summarize(cut, a) for a in "PB"},
    }
