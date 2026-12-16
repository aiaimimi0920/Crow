"""Credit transition at the previous signing cutoff, with explicit overlap."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_contract_finance import credit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_localbreak import replay as signing
from .city_resale_signedrelease import SIGNING, view

ARMS = "SBCDVLHP"
PAIRS = tuple(k + "-J" for k in ARMS) + ("S-B", "S-N", "S-P", "J-N")


def crossing(loan):
    return loan["state"] == "usable" and loan["before"][1] < 0 < loan["after"][0]


def prior(w, actual, loans):
    t = w["origin"]
    first = date.fromisoformat(t).replace(day=1)
    months = [str(add_months(first, i))[:7] for i in range(-8, -1)]
    evidence = {}
    for k in SIGNING:
        loan = credit(loans[k], k, months, w["issued_on"])
        v = view(actual[k], t, t, 2)
        if loan.get("last_day", "") >= w["issued_on"] or v.get("published", "") >= t:
            raise ValueError("late local evidence")
        evidence[k] = {
            "cross": crossing(loan),
            "loan": loan,
            "rise": v.get("net") == 1,
            "status": v["status"],
            "published": v.get("published"),
        }
    return evidence


def action(j, b, d, own, other):
    values = dict.fromkeys(ARMS, j)
    if not d or not d["bearish"] or j >= 0:
        if j != b:
            raise ValueError("unexpected parent change")
        return values
    volume = own["rise"]
    loan = own["cross"]
    both = volume and loan
    base = b != j
    flags = {
        "S": base or both,
        "B": base,
        "C": both,
        "D": base and both,
        "V": volume,
        "L": loan,
        "H": base or (both and d["status"] != "ok"),
        "P": base or (loan and own["status"] == "ok" and other["rise"]),
    }
    for key, yes in flags.items():
        if yes:
            values[key] = -j / 2
    if values["B"] != b:
        raise ValueError("different intervention scale")
    return values


def replay(rows, peers, info, actual, loans):
    seq = []
    for w in signing(rows, peers, info):
        t = w["origin"]
        record = prior(w, actual, loans) if t >= "2021-07" else {}
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            j = f["J"]
            d = c["signing"]
            other = SIGNING[1 - SIGNING.index(k)] if d else None
            values = action(j, f["S"], d, record.get(k), record.get(other))
            cs[k] = {
                **project(c, {**values, "J": j, "N": f["N"]}),
                "loan_info": record.get(k),
            }
        seq.append({**w, "cities": cs})
    return seq


def audit(rows, reference):
    monthly = []
    next_month = Counter()
    before = outside = both = spaced = 0
    tape = []
    expected = []
    for i, w in enumerate(rows):
        t = w["origin"]
        net = 0
        for k, c in w["cities"].items():
            s = c["forecast_sign"]
            if s["B"] != s["J"]:
                expected.append((t, k, c["observed_sign"]))
            active = "".join(a for a in ARMS if s[a] != s["J"])
            if not active:
                continue
            y = c["observed_sign"]
            tape.append(
                [
                    t,
                    k,
                    active,
                    y,
                    c["observed_pct"],
                    c["signing"]["status"],
                    c["loan_info"],
                ]
            )
            if "S" in active:
                net += y
                if i >= next_month[k]:
                    spaced += y
                    next_month[k] = i + 6
        monthly.append(net)
        first = t[:7] in ("2024-09", "2024-10")
        late = t >= "2025-12"
        before += net * int(not late)
        outside += net * int(not first)
        both += net * int(not late and not first)
    if expected != [(t, k, y) for t, k, active, y, *_ in reference if "S" in active]:
        raise ValueError("different parent events")
    return {
        "calls": tape,
        "spaced": spaced,
        "omit_2024": outside,
        "omit_last5": before,
        "omit_both": both,
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(monthly) - 5)]),
    }


def evaluate(seq, prior):
    gates = {}
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "JNB":
            if z["scores"][k] != prior[tag]["scores"]["S" if k == "B" else k]:
                raise ValueError("unmatched prior predictions")
        z["audit"] = audit(batch, prior[tag]["audit"]["calls"])
        p = z["pairs"]
        if p["S-J"]["net"] != p["B-J"]["net"] + p["C-J"]["net"] - p["D-J"]["net"]:
            raise ValueError("overlap mismatch")
        gates[tag] = all(
            p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-J", "S-B")
        )
        out[tag] = z
    a = out["all"]["audit"]
    gates["stress"] = (
        min(a[k] for k in ("omit_both", "omit_last5", "omit_2024", "drop6", "spaced"))
        > 0
    )
    gates["intervals"] = all(
        v["S-J"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
