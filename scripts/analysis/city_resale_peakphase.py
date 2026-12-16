"""Separate forecast onset from published declines and local demand."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_resale_localcredit import prior
from .city_resale_peakspread import spread
from .city_resale_peakwidth import signal

ARMS = "SBDEHPLCVFA"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "S-A", "K-N")


def breadth(flags):
    n = len(flags) - 1
    if not n:
        raise ValueError("need other markets")
    total = sum(flags.values())
    return {k: 3 * (total - yes) >= 2 * n for k, yes in flags.items()}


def declining(cal, m, keys, at):
    if add_months(m, -2) < min(cal):
        return dict.fromkeys(keys)
    return breadth(
        {k: prod(2 * v + 1 for v in prices(cal, m, k, 3, at)) < 2000**3 for k in keys}
    )


def choose(own, run, now, old, wide, peak, local):
    available = local and local["loan"]["state"] == "usable"
    credit = local["loan"]["after"][0] > 0 if available else None
    volume = local["rise"] if local and local["status"] == "ok" else None
    both = bool(credit and volume)
    fire = now or both
    if not (own and run and wide):
        return "", credit, volume
    votes = (
        fire,
        True,
        now,
        not now,
        now and old,
        run >= 3,
        both,
        peak and fire,
        volume,
        credit,
        peak,
    )
    return "".join(a for a, yes in zip(ARMS, votes, strict=True) if yes), credit, volume


def replay(rows, pair, sizes, actual, loans):
    cal, new = pair
    run = Counter()
    seq = []
    for w in rows:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        if seq and (
            add_months(date.fromisoformat(seq[-1]["origin"]), 1).isoformat() != t
            or w["cities"].keys() != seq[-1]["cities"].keys()
        ):
            raise ValueError("inconsistent market schedule")
        cs = w["cities"]
        bearish = breadth({k: c["forecast_sign"]["J"] < 0 for k, c in cs.items()})
        now = declining(cal, m, cs, w["issued_on"])
        old = declining(cal, add_months(m, -3), cs, w["issued_on"])
        local = (
            prior(w, actual, loans)
            if t >= "2021-07" and cs.keys() & loans.keys()
            else {}
        )
        cells = {}
        for k, c in cs.items():
            run[k] = run[k] + 1 if bearish[k] else 0
            f = c["forecast_pct"]
            peak = f["S"] != f["K"]
            own = max(c["forecast_sign"][a] for a in "JK") < 0
            gap = spread(cal, new, m, k, w["issued_on"])
            bands = [sizes[add_months(m, j)][k] for j in (-2, -1, 0)]
            total = prices(cal, m, k, 3, w["issued_on"])
            wide = "S" in signal(bands, total, gap, 0)[0]
            flags, credit, volume = choose(
                own, run[k], now[k], old[k], wide, peak, local.get(k)
            )
            if ("A" in flags) != (peak and wide):
                raise ValueError("unexpected peak cohort")
            values = dict.fromkeys(ARMS, f["K"])
            values.update(dict.fromkeys(flags, -f["K"] / 2))
            cells[k] = {
                **project(c, {**f, **values}),
                "phase": (flags, own, run[k], now[k], old[k], credit, volume)
                if wide
                else None,
            }
        seq.append({**w, "cities": cells, "local": local})
    return seq


def subset(rows, index):
    result = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            if t < min(index):
                cs[k] = {
                    **project(c, {**f, **dict.fromkeys(ARMS, f["K"])}),
                    "phase": None,
                }
            else:
                src = index[t]
                ref = src["cities"][k]
                if (
                    src["issued_on"] != w["issued_on"]
                    or c["observed_pct"] != ref["observed_pct"]
                    or any(f[j] != ref["forecast_pct"][j] for j in "JKN")
                ):
                    raise ValueError("inconsistent parent call")
                cs[k] = ref
        result.append({**w, "cities": cs})
    return result


def audit(rows):
    later = Counter()
    cities = Counter()
    groups = defaultdict(Counter)
    tape = []
    monthly = []
    spaced = outside = 0
    for i, w in enumerate(rows):
        t = w["origin"]
        net = 0
        for k, c in w["cities"].items():
            if c["phase"] is None:
                continue
            flags, own, run, now, old, credit, volume = c["phase"]
            y = c["observed_sign"]
            tape.append(
                [
                    t,
                    k,
                    flags,
                    y,
                    own,
                    run,
                    now,
                    old,
                    credit,
                    volume,
                    c["forecast_pct"]["K"],
                    c["observed_pct"],
                ]
            )
            if "B" in flags:
                label = ("continued" if run >= 3 else "early") + (
                    "/down" if now else "/other"
                )
                groups[label].update(n=1, net=y, up=int(y > 0), down=int(y < 0))
            if "S" in flags:
                cities[k] += y
                net += y
                if i >= later[k]:
                    spaced += y
                    later[k] = i + 6
        monthly.append(net)
        if t[:4] not in ("2021", "2022"):
            outside += net
    return {
        "ledger": tape,
        "groups": groups,
        "monthly": monthly,
        "spaced": spaced,
        "outside": outside,
        "omit_two": sum(monthly) - cities["北京"] - cities["成都"],
        "drop_city": sum(monthly) - max([0, *cities.values()]),
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(rows) - 5)]),
    }


def compare(main, simple):
    def index(rows):
        return {
            (t, k): (flags, y, own, run, now, old)
            for t, k, flags, y, own, run, now, old, *_ in rows
        }

    left, right = index(main), index(simple)
    if left.keys() != right.keys():
        raise ValueError("different pre-selection")
    groups = defaultdict(Counter)
    for key, (a, y, own, run, now, old) in left.items():
        b, z, other, streak, d, e = right[key]
        if (y, now, old) != (z, d, e):
            raise ValueError("different markets")
        if "A" not in a + b:
            continue
        if "A" in a and "A" in b:
            tag = "both"
        else:
            local = own != other
            market = bool(run) != bool(streak)
            if not (local or market):
                raise ValueError("unexplained peak difference")
            reason = "both" if local and market else "local" if local else "market"
            tag = ("main" if "A" in a else "simple") + "/" + reason
        groups[tag].update(n=1, net=y)
    return groups


def evaluate(seq, parent):
    gates = {}
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "KNA":
            if z["scores"][k] != parent[tag]["scores"]["S" if k == "A" else k]:
                raise ValueError("unmatched prior scores")
        a = z["audit"] = audit(batch)
        p = z["pairs"]
        if sum(a["monthly"]) != p["S-K"]["net"] or any(
            p["B-K"][k] != p["D-K"][k] + p["E-K"][k] for k in ("gained", "lost")
        ):
            raise ValueError("inconsistent onset totals")
        gates[tag] = all(
            p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-K")
        )
        out[tag] = z
    a = out["all"]["audit"]
    gates["stress"] = (
        min(a[k] for k in ("omit_two", "outside", "spaced", "drop6", "drop_city")) > 0
    )
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
