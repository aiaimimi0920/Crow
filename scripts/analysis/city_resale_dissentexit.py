"""First exit from minority upside; keep original consecutive issues as decision inputs."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_tailout import period, sample
from .city_resale_tailturn import POOLS, summarize
from .city_resale_tailvote import poll
from .city_resale_yearmean import update


def snapshot(calls, pools):
    signs = {k: (j > 0) - (j < 0) for k, (j, _) in calls.items()}
    if calls.keys() != set.union(*pools):
        raise ValueError("incomplete voting pools")
    bulls = {k for k, s in signs.items() if s > 0}
    up, down = set(), set()
    for k, (j, a) in calls.items():
        if j != a or not j:
            continue
        if all(2 * x > n for x, n in (poll(s, signs, k, -1) for s in pools)):
            (up if j > 0 else down).add(k)
    return {"up": up, "down": down, "bulls": bulls}


def candidates(old, now):
    if not old:
        return {}
    survivors = old[-1]["bulls"] & now["bulls"]
    return {
        k: {
            "persistent": len(old) >= 3 and all(k in v["up"] for v in old[-3:]),
            "survivors": len(survivors),
        }
        for k in old[-1]["up"] & now["down"]
    }


def decide(ticks, exit_info):
    if len(ticks) != 3:
        raise ValueError("expected one quarter")
    floor = prod(2 * v - 1 for v in ticks) - 2000**3
    flags = "B"
    if floor > 0:
        flags = (
            "PB"
            + ("C" if exit_info["persistent"] else "")
            + ("D" if exit_info["survivors"] else "")
        )
    return dict(exit_info, ticks=ticks, floor=floor, actions=flags)


def replay(g, cal, lag):
    pools = [set(g["groups"][key]) for key in POOLS]
    tape, old = [], []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        if i and (
            add_months(date.fromisoformat(tape[-1]["origin"]), 1)
            != date.fromisoformat(w["origin"])
            or tape[-1]["issued_on"] >= w["issued_on"]
        ):
            raise ValueError("nonconsecutive issues")
        moves = {}
        if i >= 19:
            calls = {
                k: (c["forecast_pct"]["J"], c["forecast_pct"]["A"])
                for k, c in w["cities"].items()
            }
            now = snapshot(calls, pools)
            moves = candidates(old, now)
            old = old[-2:] + [now]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            info = (
                decide([cal[m][1][k] for m in months], moves[k]) if k in moves else None
            )
            flags = "PABCD" if f["A"] != f["J"] else ""
            if info:
                flags = info["actions"]
            r = update(c, flags)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("changed A")
            cells[k] = dict(r, dissent_exit=info)
        tape.append({**w, "cities": cells})
    return tape


def upper(rows):
    levels: Counter[int] = Counter()
    for r in rows:
        levels[prod(r["ticks"])] += r["net"]
    best = net = 0
    for key in sorted(levels, reverse=True):
        net += levels[key]
        best = max(net, best)
    return {"levels": len(levels), "best_net": best}


def evaluate_slices(seq, members, rows):
    out = {"ledger": rows, **{a: summarize(rows, a) for a in "PBCD"}}
    for name in ("before", "after", "clean", "overlap"):

        def keep(x, key=name):
            part = period(x["origin"])
            return part != "overlap" if key == "clean" else part == key

        chosen = list(filter(keep, rows))
        z = out[name] = sample(list(filter(keep, seq)), members, chosen)
        p = [r for r in chosen if "P" in r["actions"]]
        z["without_beijing"] = sum(r["net"] for r in p if r["city"] != "北京")
        z["without_discovery_years"] = sum(
            r["net"] for r in p if r["origin"][:4] not in ("2015", "2022")
        )
    return out


def audit(seq, members, cal):
    rows = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            z = c["dissent_exit"]
            if not z:
                continue
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            f, y = c["forecast_pct"]["A"], c["observed_pct"]
            rows.append(
                {
                    **z,
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "city": k,
                    "price_month": w["reference_month"],
                    "h": -1,
                    "net": c["observed_sign"],
                    "adverse": adverse(ticks, -1),
                    "delta": abs(-f / 2 - y) - abs(f - y),
                }
            )
    out = evaluate_slices(seq, members, rows)
    out["post_hoc"] = upper([r for r in rows if period(r["origin"]) != "overlap"])
    return out
