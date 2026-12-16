"""Check missed rebounds, sharing a single calendar across all markets and vintages."""

from collections import Counter
from datetime import date
from itertools import product
from math import prod

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_resale_springprint import events, permutation
from .city_reversal_metrics import paired

CONTROLS = "GLQBMOC"
PAIRS = (
    tuple("S-" + k for k in "AN" + CONTROLS)
    + tuple(k + "-A" for k in CONTROLS)
    + ("J-W", "W-A", "J-A")
)


def decide(a, w, month, holiday, rebound, majority):
    out = dict.fromkeys("S" + CONTROLS, a)
    out.update(W=w, J=w)
    if direction(a) >= 0 or not rebound:
        return out
    spring = month == holiday + 1
    flags = {
        "S": spring and majority,
        "G": spring,
        "L": majority,
        "Q": True,
        "B": month == 2 and majority,
        "M": month == 3 and majority,
        "O": month in (2, 3) and majority,
        "C": spring and not majority,
    }
    for key, v in flags.items():
        if v:
            out[key] = -a / 2
    if w == a:
        out["J"] = out["S"]
    return out


def signals(row, book):
    month = date.fromisoformat(row["reference_month"] + "-01")
    start = min(book)
    if (month.year - start.year) * 12 + month.month - start.month < 3:
        return {}
    ticks = {k: prices(book, month, k, 4, row["issued_on"]) for k in row["cities"]}
    up = {k: x[-1] > 1000 for k, x in ticks.items()}
    total = sum(up.values())
    return {
        k: (up[k] and prod(v[:3]) < 10**9, 2 * (total - up[k]) > len(ticks) - 1)
        for k, v in ticks.items()
    }


def replay(rows, signal, holidays):
    out = []
    for w in rows:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        cs = {}
        for k, c in w["cities"].items():
            rebound, majority = signal[t][k] if signal.get(t) else (False, False)
            a = c["forecast_pct"]["A"]
            wv = c["forecast_pct"]["W"]
            f = decide(a, wv, m.month, holidays.get(m.year, 0), rebound, majority)
            spring = rebound and m.month == holidays[m.year] + 1
            cs[k] = {
                **project(c, {**c["forecast_pct"], **f}),
                "spring": spring,
                "majority": majority,
            }
        out.append({**w, "cities": cs})
    return out


def audit(rows):
    tape = events(rows)
    years = Counter()
    for _, m, _, _, gain, _ in tape:
        years[m[:4]] += gain
    by_side = Counter()
    outside = 0
    for w in rows:
        year = w["reference_month"][:4]
        for c in w["cities"].values():
            if not c["spring"]:
                continue
            a = c["forecast_sign"]["A"]
            key = f"{year}/{a}/{int(c['majority'])}/{c['observed_sign']}"
            by_side[key] += 1
            if a < 0 and year != "2023":
                outside += c["observed_sign"]
    return {
        "ledger": tape,
        "outside": sum(years.values()) - years["2023"],
        "outside_g": outside,
        "drop_year": sum(years.values()) - max([0, *years.values()]),
        "years": dict(years),
        "by_side": dict(by_side),
    }


def evaluate(rows, holidays, prior):
    z = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        summary = summarize(seq, PAIRS)
        if any(summary["scores"][j] != prior[tag]["scores"][j] for j in "NAW"):
            raise ValueError("unmatched prior forecast")
        z[tag] = {**summary, "audit": audit(seq)}
    months = {}
    for w in rows:
        d = date.fromisoformat(w["reference_month"] + "-01")
        if d.month in (2, 3) and 2014 <= d.year <= 2025:
            months[d.year, d.month] = paired(list(w["cities"].values()), "L", "A")[
                "net"
            ]
    if len(months) != 24:
        raise ValueError("incomplete year pair")
    z["randomization"] = {
        tag: permutation(
            months, holidays, [y for y in range(2014, 2026) if y != excluded]
        )
        for tag, excluded in (("all", None), ("outside", 2023))
    }
    return z, months


def ceiling(panels, years):
    keys = list(panels)
    core = [k for k in keys if k.split("/")[1] in ("primary", "external")]
    if len(core) != 4 or len(keys) != 10:
        raise ValueError("require the same calendar on all panels")
    positive = Counter()
    best = {}
    jointly = full = 0
    for selection in product((2, 3), repeat=len(years)):
        cells = list(zip(years, selection, strict=True))
        score = {k: sum(panel[c] for c in cells) for k, panel in panels.items()}
        for k, v in score.items():
            best[k] = max(best.get(k, v), v)
            positive[k] += int(v > 0)
        jointly += int(all(score[k] > 0 for k in core))
        full += int(min(score.values()) > 0)
    return {
        "draws": 2 ** len(years),
        "best": best,
        "positive": dict(positive),
        "core": jointly,
        "all": full,
    }


def accepted(result):
    for period in ("all", "recent"):
        z = result[period]
        for pair in ("S-A", "S-N", "J-W"):
            if z["pairs"][pair]["net"] <= 0 or z["pairs"][pair]["mae_delta_pp"] > 1e-10:
                return False
    full = result["all"]
    return (
        min(full["pairs"]["S-" + k]["net"] for k in CONTROLS) > 0
        and min(full["audit"][k] for k in ("outside", "drop_year")) > 0
        and result["unique"]["net"] > 0
        and max(v["fraction"] for v in result["randomization"].values()) <= 0.05
        and min(v["S-A"]["hit_delta_pp"][0] for v in full["intervals"].values()) > 0
    )
