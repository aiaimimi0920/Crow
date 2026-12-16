"""Early contract breadth against a frozen bearish peer consensus."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_misscope import majority
from .city_resale_signedrelease import SIGNING, view, weak

ARMS = "SBCIMRP"
PAIRS = tuple(k + "-J" for k in ARMS) + ("S-N", "S-P", "J-N")


def signals(windows, actual, cal):
    result = {}
    for w in windows:
        t = w["origin"]
        if t < "2021-07":
            continue
        if w["issued_on"] != t:
            raise ValueError("contracts must be frozen at first issue")
        for k in SIGNING:
            v = view(actual[k], t, t, 1)
            if v.get("published", "") >= t:
                raise ValueError("late contract")
            result[t, k] = {
                "status": v["status"],
                "weak": weak(cal, k, t, 1),
                "steady": v.get("steady") == 1,
                "robust": v.get("robust") == 1,
                "public": v.get("published"),
            }
    return result


def verify_calls(rows, info, timing):
    for k in SIGNING:
        expected = []
        for w in rows:
            t = w["origin"]
            c = w["cities"][k]
            d = info.get((t, k))
            if d and d["weak"] and d["steady"] and c["forecast_sign"]["A"] == -1:
                expected.append([t, c["observed_sign"]])
        if expected != timing[k]["calls"]["B"]:
            raise ValueError("different early signing events")


def action(j, bearish, local, other):
    f = dict.fromkeys(ARMS, j)
    if j >= 0 or not local["weak"]:
        return f
    if local["steady"]:
        f["B"] = -j / 2
        if bearish:
            f["S"] = -j / 2
            key = "M" if other["status"] != "ok" else "C" if other["steady"] else "I"
            f[key] = -j / 2
            if local["robust"]:
                f["R"] = -j / 2
    if bearish and other["steady"] and local["status"] == "ok":
        f["P"] = -j / 2
    return f


def replay(rows, peers, info):
    result = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            j = f["J"]
            tag = None
            values = dict.fromkeys(ARMS, j)
            if (t, k) in info:
                market, actual, predicted = peers[t]
                if (
                    w["issued_on"] != market["issued_on"]
                    or market["cities"][k]["forecast_pct"]["J"] != j
                ):
                    raise ValueError("different signing panel")
                local = info[t, k]
                other = info[t, SIGNING[1 - SIGNING.index(k)]]
                bearish = majority(predicted, c["forecast_sign"]["J"]) == -1
                values = action(j, bearish, local, other)
                # The actual peer direction is exclusively for error attribution.
                tag = {
                    **local,
                    "bearish": bearish,
                    "other": other["status"],
                    "market_down": majority(actual, c["observed_sign"]) == -1,
                }
            cs[k] = {**project(c, {**values, "J": j, "N": f["N"]}), "signing": tag}
        result.append({**w, "cities": cs})
    return result


def audit(rows):
    tape = []
    totals = defaultdict(Counter)
    last = {}
    monthly = []
    spaced = 0
    before = 0
    large = []
    for w in rows:
        t = w["origin"]
        net = 0
        for k, c in w["cities"].items():
            d = c["signing"]
            if not d:
                continue
            s = c["forecast_sign"]
            j = s["J"]
            y = c["observed_sign"]
            active = "".join(key for key in ARMS if s[key] != j)
            if active:
                tape.append(
                    [t, k, active, y, c["forecast_pct"]["J"], c["observed_pct"]]
                )
            totals[k][d["status"]] += 1
            if j < 0 and d["market_down"] and c["observed_pct"] >= 1:
                large.append(
                    [
                        t,
                        k,
                        d["status"],
                        d["weak"],
                        d["steady"],
                        d["bearish"],
                        "S" in active,
                    ]
                )
            if "S" in active:
                net += y
                at = date.fromisoformat(t)
                if k not in last or at >= add_months(last[k], 6):
                    spaced += y
                    last[k] = at
        monthly.append(net)
        if t < "2025-12":
            before += net
    return {
        "calls": tape,
        "coverage": totals,
        "large": large,
        "before_last_five": before,
        "spaced": spaced,
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(monthly) - 5)]),
    }


def evaluate(rows, peers, info, prior):
    seq = replay(rows, peers, info)
    gates = {}
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "JN":
            if z["scores"][k] != prior[tag]["display"][k]["raw"]:
                raise ValueError("different frozen forecasts")
        z["audit"] = audit(batch)
        p = z["pairs"]
        if p["S-J"]["net"] != sum(p[k + "-J"]["net"] for k in "CIM"):
            raise ValueError("unmatched volume partitions")
        gates[tag] = all(
            p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-J")
        )
        out[tag] = z
    a = out["all"]["audit"]
    p = out["all"]["pairs"]
    gates["matched"] = p["C-J"]["net"] + p["I-J"]["net"] > p["P-J"]["net"]
    gates["stress"] = min(a[k] for k in ("before_last_five", "drop6", "spaced")) > 0
    gates["intervals"] = all(
        v["S-J"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
