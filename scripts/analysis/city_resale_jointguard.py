"""Join the two frozen interventions without carrying a multiplier across a reversal."""

from collections import Counter

import numpy as np

from .city_direction import direction
from .city_direction_metrics import error
from .city_fold_harness import project
from .city_paired_study import summarize

PAIRS = ("J-X", "J-N", "J-D", "J-L", "D-X", "L-X", "X-N")


def combine(x, d, l):
    if direction(l) != direction(x) or (d != x and direction(d) * direction(x) != -1):
        raise ValueError("unmatched intervention directions")
    return d if d != x else l


def join(directions, levels):
    rows = []
    for a, b in zip(directions, levels, strict=True):
        if (
            any(
                a[k] != b[k]
                for k in (
                    "origin",
                    "issued_on",
                    "reference_month",
                    "target_month",
                    "label_ready",
                )
            )
            or a["cities"].keys() != b["cities"].keys()
        ):
            raise ValueError("different intervention clocks")
        cs = {}
        for k, c in a["cities"].items():
            ref = b["cities"][k]
            f = c["forecast_pct"]
            if (
                any(f[j] != ref["forecast_pct"][j] for j in "XNA")
                or c["observed_pct"] != ref["observed_pct"]
            ):
                raise ValueError("different intervention cells")
            d, l = f["S"], ref["forecast_pct"]["S"]
            j = combine(f["X"], d, l)
            cs[k] = project(c, {"X": f["X"], "N": f["N"], "L": l, "J": j, "D": d})
        rows.append({**a, "cities": cs})
    return rows


def audit(rows):
    tape = []
    by_city = Counter()
    monthly = []
    errors = {k: [] for k in "NXDLJ"}
    for row in rows:
        net = 0
        for k, c in row["cities"].items():
            f = c["forecast_pct"]
            e = {key: error(c, key) for key in errors}
            for key, err in e.items():
                errors[key].append(err)
            gain = e["X"] - e["J"]
            net += gain
            by_city[k] += gain
            if f["D"] == f["X"]:
                continue
            tape.append(
                [
                    row["issued_on"],
                    row["report"],
                    k,
                    row["origin"],
                    c["forecast_sign"]["D"] * c["observed_sign"],
                    f["X"],
                    f["D"],
                    f["L"],
                    e["X"] - e["L"],
                ]
            )
        monthly.append(net)
    total = sum(monthly)
    return {
        "ledger": tape,
        "overlap": sum(t[5] != t[7] for t in tape),
        "interaction_pp": sum(t[8] for t in tape) / len(errors["X"]),
        "drop_city": total - max([0, *by_city.values()]),
        "drop12": total
        - max([0] + [sum(monthly[i : i + 12]) for i in range(len(monthly) - 11)]),
        "tails": {
            k: {
                "p90": float(np.quantile(v, 0.9)),
                "rmse": float(np.mean(np.square(v)) ** 0.5),
            }
            for k, v in errors.items()
        },
    }


def evaluate(rows, direction_parent, level_parent):
    out = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        a = audit(seq)
        for key, parent in [("D", direction_parent), ("L", level_parent)]:
            if (
                any(z["scores"][j] != parent[tag]["scores"][j] for j in "XN")
                or z["scores"][key] != parent[tag]["scores"]["S"]
            ):
                raise ValueError("unmatched frozen comparator")
        d = direction_parent[tag]["audit"]
        if [v[:5] for v in a["ledger"]] != [v[:5] for v in d["ledger"]]:
            raise ValueError("different direction events")
        interaction = (
            z["pairs"]["J-L"]["mae_delta_pp"] - z["pairs"]["D-X"]["mae_delta_pp"]
        )
        if abs(interaction - a["interaction_pp"]) > 1e-10:
            raise ValueError("inconsistent interaction")
        out[tag] = {
            **z,
            "audit": a,
            "direction_stress": d["stress"],
            "direction_reports": d["reports"],
        }
    return out


def checks(result, update, parents):
    gates = {"parents": parents}
    for tag in ("all", "recent"):
        z = result[tag]
        risk = z["audit"]["tails"]
        gates[tag + "_mae"] = (
            max(z["pairs"]["J-" + key]["mae_delta_pp"] for key in "NXD") < 0
            and z["pairs"]["J-L"]["mae_delta_pp"] <= 1e-10
        )
        gates[tag + "_rmse"] = risk["J"]["rmse"] <= risk["X"]["rmse"]
        if update:
            gates[tag + "_hits"] = min(z["pairs"][j]["net"] for j in ("J-N", "J-X")) > 0
    gates["intervals"] = (
        max(v["J-X"]["mae_delta_pp"][1] for v in result["all"]["intervals"].values())
        < 0
    )
    return gates
