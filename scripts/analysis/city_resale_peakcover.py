"""Test full recovery from a pre-rally high without inferring turning dates."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices

# project() reserves U for the original coverage reference. T is protocol U.
ARMS = "SRYWFTBA"
PAIRS = tuple(k + "-K" for k in ARMS) + ("S-N", "K-N", "K-J")


def recover(ticks):
    if len(ticks) != 18:
        raise ValueError("need eighteen monthly rates")

    def above(offset, length):
        return prod(2 * v + offset for v in ticks[-length:]) > 2000**length

    # Compare each prior level with the endpoint via its unique suffix.
    lower = [above(-1, n) for n in range(6, 19)]
    upper = [above(1, n) for n in range(6, 19)]
    return {
        "S": all(lower),
        "R": all(above(0, n) for n in range(6, 19)),
        "Y": lower[6],
        "W": all(lower[:7]),
        "F": not all(upper),
        "T": not all(lower) and all(upper),
        "B": True,
    }


def replay(rows, cal, carry, original):
    seq = []
    actions = []
    for w in rows:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            base = f["S"]
            values = dict.fromkeys(ARMS, base)
            sig = carry.get((t, k))
            if sig and all(sig[0]):
                actions.append((t, k, c["observed_sign"]))
                if base < 0:
                    values["A"] = -base / 2
                    if add_months(m, -17) >= min(cal):
                        votes = recover(prices(cal, m, k, 18, w["issued_on"]))
                        for arm, yes in votes.items():
                            if yes:
                                values[arm] = -base / 2
            cs[k] = project(c, {**values, "K": base, "N": f["N"], "J": f["J"]})
        seq.append({**w, "cities": cs})
    if actions != [(t, k, y) for t, k, active, y, _ in original if "S" in active]:
        raise ValueError("different pre-recovery candidates")
    return seq


def audit(rows):
    tape = []
    monthly = []
    by_city = Counter()
    next_month = Counter()
    spaced = other = 0
    pair = Counter()
    for i, w in enumerate(rows):
        t = w["origin"]
        net = 0
        groups = {"S": Counter(), "F": Counter()}
        for k, c in w["cities"].items():
            s = c["forecast_sign"]
            y = c["observed_sign"]
            if s["A"] == s["K"]:
                continue
            active = "".join(a for a in ARMS if s[a] != s["K"])
            tape.append([t, k, active, y, c["observed_pct"], c["reverse"]])
            for key, counts in groups.items():
                if key in active:
                    counts[y] += 1
            if "S" in active:
                net += y
                by_city[k] += y
                if i >= next_month[k]:
                    spaced += y
                    next_month[k] = i + 6
        high, low = groups["S"], groups["F"]
        win = high[1] * low[-1]
        lose = high[-1] * low[1]
        pair.update(
            wins=win,
            losses=lose,
            mixed=int(win + lose > 0),
            months=int(bool(high and low)),
        )
        monthly.append(net)
        if t[:4] not in ("2021", "2022", "2025"):
            other += net
    return {
        "ledger": tape,
        "paired": pair,
        "spaced": spaced,
        "omit_known": other,
        "drop_city": sum(monthly) - max([0, *by_city.values()]),
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(monthly) - 5)]),
    }


def evaluate(rows, prior):
    gates = {}
    out = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        for k in "JNK":
            if z["scores"][k] != prior[tag]["scores"]["S" if k == "K" else k]:
                raise ValueError("different frozen scores")
        z["audit"] = audit(batch)
        p = z["pairs"]
        for field in ("gained", "lost"):
            if p["B-K"][field] != sum(p[k + "-K"][field] for k in "SFT"):
                raise ValueError("inconsistent peak partition")
        gates[tag] = all(
            p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-K")
        )
        out[tag] = z
    a = out["all"]["audit"]
    gates["stress"] = (
        min(a[k] for k in ("spaced", "omit_known", "drop6", "drop_city")) > 0
    )
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
