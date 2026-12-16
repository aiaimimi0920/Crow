"""Separate city-specific price carry from a common bearish forecast."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_resale_misscope import majority

ARMS = "SABCPREF"
PAIRS = tuple(k + "-J" for k in ARMS) + ("S-N", "J-N")


def evidence(ticks, half):
    old = prod(2 * v - half for v in ticks[:3])
    lo = prod(2 * v - half for v in ticks[3:])
    hi = prod(2 * v + half for v in ticks[3:])
    return old > 2000**3, old * lo > 2000**6, lo, hi


def tests(panel, half):
    values = {k: evidence(ticks, half) for k, ticks in panel.items()}
    result = {}
    for k, (past, carry, lo, _) in values.items():
        beats = sum(lo > hi for *_, hi in values.values())
        result[k] = (past, carry, 3 * beats >= 2 * (len(values) - 1))
    return result


def signals(book, cal):
    result = {}
    history = defaultdict(list)
    for t, (w, _, v) in sorted(book.items()):
        m = date.fromisoformat(w["reference_month"] + "-01")
        keys = w["cities"]
        ok = add_months(m, -5) >= min(cal)
        if ok:
            ticks = {k: prices(cal, m, k, 6, w["issued_on"]) for k in keys}
            strict = tests(ticks, 1)
            raw = tests(ticks, 0)
        for k, c in keys.items():
            bearish = majority(v, c["forecast_sign"]["J"]) == -1
            prev = history[k][-6:]
            if ok and bearish and c["forecast_sign"]["J"] < 0:
                result[t, k] = (strict[k], raw[k], len(prev) == 6 and not any(prev))
            history[k].append(bearish)
    return result


def action(j, signal):
    f = dict.fromkeys(ARMS, j)
    if not signal:
        return f
    if j >= 0:
        raise ValueError("ineligible local price signal")
    (a, b, c), raw, early = signal
    fire = a and b and c
    flags = (
        fire,
        a and b,
        a and c,
        b and c,
        c,
        all(raw),
        fire and early,
        fire and not early,
    )
    for key, yes in zip(ARMS, flags, strict=True):
        if yes:
            f[key] = -j / 2
    return f


def replay(rows, book, info):
    seq = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            j = f["J"]
            signal = info.get((t, k))
            offers = action(j, signal)
            down = False
            if t in book:
                market, truth, _ = book[t]
                if (
                    w["issued_on"] != market["issued_on"]
                    or market["cities"][k]["forecast_pct"]["J"] != j
                ):
                    raise ValueError("different panel clock or prediction")
                down = majority(truth, c["observed_sign"]) == -1
            cs[k] = {
                **project(c, {**offers, "J": j, "N": f["N"]}),
                "signal": signal,
                "down": down,
            }
        seq.append({**w, "cities": cs})
    return seq


def audit(rows):
    months = []
    by_city = Counter()
    next_month = Counter()
    tape = []
    large = []
    spaced = other = 0
    expected = 0.0
    for i, w in enumerate(rows):
        t = w["origin"]
        pool = []
        n = net = 0
        for k, c in w["cities"].items():
            sig = c["signal"]
            s = c["forecast_sign"]
            active = "".join(a for a in ARMS if s[a] != s["J"])
            if s["J"] < 0 and c["down"] and c["observed_pct"] >= 1:
                large.append([t, k, sig, "S" in active])
            if not sig:
                continue
            y = c["observed_sign"]
            pool.append(y)
            if active:
                tape.append([t, k, active, y, c["observed_pct"]])
            if "S" in active:
                net += y
                n += 1
                by_city[k] += y
                if i >= next_month[k]:
                    spaced += y
                    next_month[k] = i + 6
        if pool:
            expected += n * sum(pool) / len(pool)
        if t[:4] not in ("2021", "2022"):
            other += net
        months.append(net)
    return {
        "calls": tape,
        "large": large,
        "spaced": spaced,
        "omit_2021_22": other,
        "drop_city": sum(months) - max([0, *by_city.values()]),
        "drop6": sum(months)
        - max([0] + [sum(months[j : j + 6]) for j in range(len(months) - 5)]),
        "blind": expected,
    }


def evaluate(rows, book, info, prior):
    seq = replay(rows, book, info)
    gates = {}
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "JN":
            if z["scores"][k] != prior[tag]["scores"][k]:
                raise ValueError("different frozen scores")
        z["audit"] = audit(batch)
        p = z["pairs"]
        if p["S-J"]["net"] != p["E-J"]["net"] + p["F-J"]["net"]:
            raise ValueError("inconsistent time split")
        gates[tag] = all(
            p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-J")
        )
        out[tag] = z
    a = out["all"]["audit"]
    gates["matched"] = out["all"]["pairs"]["S-J"]["net"] > a["blind"]
    gates["stress"] = (
        min(a[k] for k in ("spaced", "omit_2021_22", "drop6", "drop_city")) > 0
    )
    gates["intervals"] = all(
        v["S-J"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
