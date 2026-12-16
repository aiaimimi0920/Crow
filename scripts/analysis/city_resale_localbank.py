"""Pair dated local balance changes with an as-of resale price reversal."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_beijing_credit import CUTS
from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize

PAIRS = ("B-N", "L-N", "P-N", "T-N", "D-N", "B-L", "B-P")


def evidence(series, at, city):
    visible = {m: r for m, r in series.items() if r[0] < at}
    if not visible:
        return {"state": "unavailable"}
    end = max(visible)
    result = {"month": str(end)[:7]}
    if end < add_months(at.replace(day=1), -2):
        return {**result, "state": "stale"}
    months = [add_months(end, -i) for i in (0, 3, 12, 15)]
    cuts = CUTS if city == "北京" else CUTS[:-1]
    if any(months[-1] < cut <= end for cut in cuts):
        return {**result, "state": "break"}
    if any(m not in visible for m in months):
        return {**result, "state": "missing"}

    def diff(index):
        a, b, c, d = (visible[m][index] for m in months)
        return a - b - c + d

    loan = diff(1)
    result.update(
        loan=loan,
        sign=direction(loan) if abs(loan) > 2 else 0,
        public_by=str(max(visible[m][0] for m in months)),
        state="ready" if abs(loan) > 2 else "rounding",
    )
    if city == "武汉":
        net = loan - diff(2)
        result.update(
            net=net,
            net_sign=direction(net) if abs(net) > 4 else 0,
            mismatch=any("2021-04" <= str(m)[:7] <= "2021-08" for m in months[:2]),
        )
    return result


def decide(n, tick, info, omit_mismatch=False):
    f = dict.fromkeys("NBLPTD", n)
    if not info.get("sign") or (omit_mismatch and info.get("mismatch")):
        return f
    s = direction(n)
    credit = info["sign"] * s < 0
    turn = (tick - 1000) * s < 0
    if credit:
        f["L"] = -n / 2
    if turn:
        f["P"] = -n / 2
    if credit and turn:
        f.update(B=-n / 2, T=n / 2)
        if info.get("net_sign", info["sign"]) == -s:
            f["D"] = f["B"]
    return f


def replay(windows, prices, banks, omit_mismatch=False):
    rows = []
    for w in windows:
        at = date.fromisoformat(w["issued_on"])
        m = date.fromisoformat(w["reference_month"] + "-01")
        cells = {}
        for city, c in w["cities"].items():
            info = evidence(banks[city], at, city) if city in banks else {}
            tick = None
            if info.get("sign"):
                price = prices[m]
                if price["public_by_day"] > w["issued_on"]:
                    raise ValueError("future price bulletin")
                tick = price["ticks"][city][0]
            f = decide(c["forecast_pct"]["N"], tick, info, omit_mismatch)
            cells[city] = {**project(c, f), "bank": info, "tick": tick}
        rows.append({**w, "cities": cells})
    return rows


def audit(rows, city):
    ledger = []
    counts = Counter()
    seen = set()
    for w in rows:
        c = w["cities"][city]
        ev = c["bank"]
        counts[ev["state"]] += 1
        if not ev.get("sign"):
            continue
        signs = c["forecast_sign"]
        action = signs["B"] != signs["N"]
        gain = int(hit(c, "B")) - int(hit(c, "N"))
        counts["newer"] += ev["month"] > w["reference_month"]
        counts["wrong"] += not hit(c, "N")
        counts["credit_rescue"] += not hit(c, "N") and hit(c, "L")
        counts["price_rescue"] += not hit(c, "N") and hit(c, "P")
        if action and ev["month"] not in seen:
            counts["first"] += 1
            counts["first_net"] += gain
            seen.add(ev["month"])
        ledger.append(
            {
                **ev,
                "issued": w["issued_on"],
                "origin": w["origin"],
                "reference": w["reference_month"],
                "tick": c["tick"],
                "truth": c["observed_pct"],
                "predictions": c["forecast_pct"],
                "action": action,
                "gain": gain,
            }
        )
    return {"counts": dict(counts), "ledger": ledger}


def evaluate(rows, cities, baseline):
    result = {}
    for period, group in (("all", rows), ("recent", rows[-70:])):
        panel = summarize(group, PAIRS)
        if panel["scores"]["N"] != baseline[period]["rebuilt"]:
            raise ValueError("different corrected N")
        panel["local"] = {}
        for city in cities:
            sub = [{**w, "cities": {city: w["cities"][city]}} for w in group]
            stats = summarize(sub, PAIRS)
            events = audit(sub, city)
            if sum(r["gain"] for r in events["ledger"]) != stats["pairs"]["B-N"]["net"]:
                raise ValueError("incomplete local ledger")
            panel["local"][city] = {**events, **stats}
        result[period] = panel
    return result


def gates(panel):
    full = panel["all"]
    return {
        "gain": all(p["pairs"]["B-N"]["net"] > 0 for p in panel.values()),
        "error": all(p["pairs"]["B-N"]["mae_delta_pp"] <= 0 for p in panel.values()),
        "coverage": all(
            p["scores"]["B"]["coverage"] == p["scores"]["N"]["coverage"]
            for p in panel.values()
        ),
        "controls": all(full["pairs"][key]["net"] > 0 for key in ("B-L", "B-P")),
        "bounds": all(
            v["B-N"]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
        ),
        "unique": all(
            c["counts"].get("first_net", 0) > 0 for c in full["local"].values()
        ),
    }
