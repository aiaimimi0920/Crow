"""At a fixed issuance, separate reports of more cuts from proxy quote declines."""

from collections import Counter
from datetime import date, timedelta
from math import fsum

from .city_direction import direction
from .city_resale_askturn import CITIES, evidence, weekly
from .city_resale_landentry import GROUPS, labels
from .city_resale_mortgagecost import change, snapshot
from .city_resale_sectorjoint import draft, scores

ARMS = "PHBNWDAV"


def direct(row):
    text = row["anchor"]
    return (
        row["period"] != "L"
        and row["quote"] == row["volume"] == "-1"
        and ("降价" in text or "下调" in text)
        and ("占比" in text or "比例" in text)
    )


def local(reports, weeks, t, city):
    week = None
    if city == "北京" and weekly.START <= t <= weekly.END:
        entry = weekly.signal(weeks, date.fromisoformat(t))
        if entry["state"] == "proxy":
            if entry["actual_available"]:
                raise ValueError("review weekly acquisition")
            week = entry
    rs = [r for r in reports.get((city, t), []) if r["period"] != "L"]
    data = evidence(rs, week)
    q, v = data["both"]["q"], data["both"]["v"]
    if not v:
        return None
    days = [r["published"] for r in rs]
    if week:
        days.append(week["proxy_day"])
    if max(days) >= t:
        raise ValueError("late local evidence")
    return {
        "quote": q,
        "volume": v,
        "direct": [r["id"] for r in rs if direct(r)],
        "news": bool(data["news"]["v"]),
        "weekly": bool(data["catalog"]["v"]),
        "ids": data["ids"],
        "week_end": week["end"] if week else None,
        "by": max(days),
    }


def mask(x, tight):
    if x["volume"] >= 0:
        return ""
    weak = x["quote"] < 0
    literal = weak and bool(x["direct"])
    choices = {
        "P": literal and tight,
        "H": literal and tight,
        "B": weak and tight,
        "N": weak and tight and x["news"],
        "W": weak and tight and x["weekly"],
        "D": literal,
        "A": weak,
        "V": tight,
    }
    return "".join(k for k in ARMS if choices[k])


def early(day, cutoff):
    return str(date.fromisoformat(day) + timedelta(days=7)) < cutoff


def decisions(tape, reports, weeks, loans):
    rows = []
    for t, d, cells in tape:
        info = snapshot(loans, t, d, "strict")
        tight = change(info, "prior") == 1
        pair = [info["prior"], info] if info and info["prior"] else []
        for k in CITIES:
            if k not in cells:
                continue
            x = local(reports, weeks, t, k)
            if x is None:
                continue
            ready = early(x["by"], t)
            delayed = tight and all(early(r["by"], d) for r in pair)
            rows.append(
                {
                    **x,
                    "city": k,
                    "origin": t,
                    "issued": d,
                    "base": cells[k]["joint"],
                    "quarters": [r["quarter"] for r in pair],
                    "bp": info["bp"] - info["prior"]["bp"] if pair else None,
                    "actions": mask(x, tight),
                    "delayed": mask(x, delayed) if ready else "",
                }
            )
    return rows


def evaluate(rows, arm, seq, ref):
    signals = [r for r in rows if arm in r["actions"]]
    moves = [r for r in signals if direction(r["base"]) > 0]
    contributions = Counter()
    source = Counter()
    dates = Counter()
    losses = []
    late = 0
    for r in moves:
        x, y = r["base"], r["y"]
        z = x / 2 if arm == "H" else -x / 2
        if not direction(z):
            raise ValueError("lost coverage")
        gain = int(direction(z) == direction(y)) - int(direction(x) == direction(y))
        contributions[r["city"]] += gain
        dates[r["origin"]] += gain
        if arm not in "AD":
            for q in r["quarters"]:
                source[q] += gain
        if arm in r["delayed"]:
            late += gain
        losses.append(abs(z - y) - abs(x - y))
    net = dates.total()
    base = ref["scores"]["joint"]
    return {
        "signals": len(signals),
        "moves": len(moves),
        "net": net,
        "city": dict(contributions),
        "hits": base["hits"] + net,
        "coverage": base["coverage"],
        "mae": base["mae"] + fsum(losses) / ref["n"],
        "delayed_net": late,
        "drop_report": net - max([0, *source.values()]),
        "drop_six": net
        - max(
            [0, *(sum(dates[t] for t in seq[j : j + 6]) for j in range(len(seq) - 5))]
        ),
    }


def compare(rows, tape, truth, keys, prior):
    part = [r for r in rows if r["city"] in keys and r["origin"] >= tape[0][0]]
    q = {"ledger": part}
    for tag, block in (("all", tape), ("recent", tape[-70:])):
        base = prior[tag]
        if scores(block, truth, keys) != base:
            raise ValueError("different joint score")
        seq = [t for t, _, _ in block]
        sample = [r for r in part if r["origin"] >= seq[0]]
        result = {a: evaluate(sample, a, seq, base) for a in ARMS}
        expectation = 0.0
        for k in CITIES:
            pool = [
                r
                for r in sample
                if r["city"] == k and "A" in r["actions"] and direction(r["base"]) > 0
            ]
            if pool:
                take = sum("B" in r["actions"] for r in pool)
                expectation -= take * sum(direction(r["y"]) for r in pool) / len(pool)
        q[tag] = {
            "base": base["scores"]["joint"],
            "n": base["n"],
            "arms": result,
            "random_B": expectation,
        }
    return q


def replay(panel, old, cal, prior, book, loans, span, mirror, reports, weeks):
    results = {}
    for s, g in panel.items():
        tape, _ = draft(s, g, old[s], cal, book, loans, span[s], mirror[s])
        rows = decisions(tape, reports, weeks, loans)
        truth = {j: v[0] for j, v in labels(g["windows"], cal).items()}
        for r in rows:
            r["y"] = truth[r["origin"], r["city"]]
        z = results[s] = {"checks": {"independent": False}}
        for a in GROUPS:
            subset = tape if a == "primary" else tape[19:]
            q = z[a] = compare(rows, subset, truth, g["groups"][a], prior[s][a])
            p = q["all"]["arms"]["P"]
            z["checks"][a] = (
                min(p[k] for k in ("net", "delayed_net", "drop_report", "drop_six")) > 0
                and p["mae"] <= q["all"]["base"]["mae"]
                and q["recent"]["arms"]["P"]["net"] >= 0
            )
        z["checks"]["transfer"] = (
            sum(
                v > 0 for a in GROUPS for v in z[a]["all"]["arms"]["P"]["city"].values()
            )
            >= 2
        )
    return results
