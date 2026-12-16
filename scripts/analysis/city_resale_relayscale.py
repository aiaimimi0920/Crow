"""Distinguish directional changes from calibration of an unchanged signed prediction."""

from collections import Counter, defaultdict

import numpy as np

from .city_direction_metrics import error, hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_relayfit import COLS, decide

CONTROLS = "LMCDBTQPR"
PAIRS = (
    tuple("S-" + k for k in "A" + CONTROLS)
    + tuple(k + "-A" for k in CONTROLS)
    + ("J-X", "J-K", "J-I", "J-Y", "G-A", "W-A", "N-A")
)


def scale(a, x, agree, est):
    f = dict.fromkeys("S" + CONTROLS, a)
    if est is not None:
        for k in COLS:
            if est[k][2] > 1e-10:
                f[k] = 1.5 * a
        f["T"] = 1.5 * a
        f["Q"] = a / 2
        f["P" if agree < 0 else "R"] = 1.5 * a
    f["X"] = x
    for before, after in zip("SLMT", "JKIY", strict=True):
        f[after] = f[before] if a == x else x
    return f


def replay(rows, prior, bridge, early):
    ledger = prior["all"]["audit"]["brier"]["ledger"]
    scores = {(t, k): (v[3], est) for t, k, _, _, v, est in ledger}
    records = bridge["all"]["audit"]["ledger"] if bridge else []
    moves = {(t, k): src for t, k, src in records}
    if len(ledger) != len(scores) or len(records) != len(moves):
        raise ValueError("duplicate event")
    out = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["A"]
            src = moves.pop((t, k), None)
            if src not in (None, "wave", "veto", "both", "fresh") or (
                (src in ("wave", "both", "veto")) != (a != f["W"])
            ):
                raise ValueError("unmatched wave")
            x = (
                early[t][k]
                if src in ("both", "fresh")
                else f["W"]
                if src == "wave"
                else a
            )
            agree, est = scores.pop((t, k), (None, None))
            values = scale(a, x, agree, est)
            values["G"] = decide(a, f["W"], est)["G"]
            cell = project(c, {**f, **values})
            s = cell["forecast_sign"]
            if any(s[j] != s["A"] for j in "S" + CONTROLS) or any(
                s[j] != s["X"] for j in "JKIY"
            ):
                raise ValueError("direction changed during rescaling")
            cs[k] = {**cell, "agree": agree}
        out.append({**w, "cities": cs})
    if moves or scores:
        raise ValueError("unmatched event")
    return out


def tails(cs):
    def risk(key):
        v = np.array([error(c, key) for c in cs])
        return {
            "p90": float(np.quantile(v, 0.9)),
            "rmse": float(np.sqrt(np.mean(v * v))),
        }

    return {j: risk(j) for j in "ASXMLTJKIY"}


def audit(rows):
    tape = []
    by = defaultdict(list)
    years = Counter()
    cities = Counter()
    monthly = []
    for w in rows:
        total = 0.0
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            if f["S"] == f["A"]:
                continue
            gain = error(c, "A") - error(c, "S")
            total += gain
            years[w["reference_month"][:4]] += gain
            cities[k] += gain
            tape.append([w["issued_on"], w["reference_month"], k, w["origin"], gain])
            for group in (
                "all",
                "correct" if hit(c, "A") else "wrong",
                "agree" if c["agree"] > 0 else "oppose",
            ):
                by[group].append(gain)
        monthly.append(total)
    net = sum(monthly)
    return {
        "ledger": tape,
        "by": {
            g: {"n": len(seq), "worse": sum(x < 0 for x in seq), "gain": sum(seq)}
            for g, seq in by.items()
        },
        "stress": {
            "outside": net - years["2023"],
            "drop_year": net - max([0, *years.values()]),
            "drop_city": net - max([0, *cities.values()]),
            "drop12": net
            - max([0] + [sum(monthly[i : i + 12]) for i in range(len(monthly) - 11)]),
        },
        "tails": tails([c for w in rows for c in w["cities"].values()]),
    }


def unique(tape):
    first = {}
    for _, m, k, _, gain in sorted(tape):
        first.setdefault((m, k), gain)
    return {"n": len(first), "gain": sum(first.values())}


def evaluate(rows, prior, bridge):
    results = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][j] != prior[tag]["scores"][j] for j in "NAWG"):
            raise ValueError("unmatched parent scores")
        if z["scores"]["X"] != (
            bridge[tag]["scores"]["X"] if bridge else prior[tag]["scores"]["A"]
        ):
            raise ValueError("unmatched X")
        results[tag] = {**z, "audit": audit(seq)}
    return results


def accepted(results):
    for tag in ("all", "recent"):
        z = results[tag]
        risk = z["audit"]["tails"]
        for pair in ("S-A", "J-X"):
            k, base = pair.split("-")
            if (
                z["pairs"][pair]["mae_delta_pp"] >= 0
                or risk[k]["rmse"] > risk[base]["rmse"]
            ):
                return False
    full = results["all"]
    return (
        min(full["audit"]["stress"].values()) > 1e-10
        and results["unique"]["gain"] > 0
        and max(full["pairs"]["S-" + k]["mae_delta_pp"] for k in CONTROLS) < 0
        and max(
            v[p]["mae_delta_pp"][1]
            for v in full["intervals"].values()
            for p in ("S-A", "J-X", "S-M", "S-T")
        )
        < 0
    )
