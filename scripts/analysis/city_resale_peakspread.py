"""Cross-market annual spread, with separate direction and magnitude controls."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_peakpeer import HOT, SOURCE

ARMS = "SBCFGPRHOATVD"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N", "K-J")


def decide(d, p, cohort):
    lead = d > 1
    wider = d - p > 2
    both = lead and wider
    hot = cohort == "H"
    flags = (
        both,
        lead,
        wider,
        d < -1,
        d < -1 and d - p < -2,
        lead and p > 1,
        d > 0 and d > p,
        both and hot,
        both and cohort == "O",
        both and cohort == "A",
        both,
        True,
        hot,
    )
    return "".join(a for a, f in zip(ARMS, flags, strict=True) if f)


def spread(cal, new, m, k, issued):
    if cal[m]["public_by_day"] > issued or new[m]["public_by_day"] > issued:
        raise ValueError("unpublished annual prices")
    return cal[m]["ticks"][k][1] - new[m]["ticks"][k][1]


def replay(rows, cal, new):
    if (
        cal[date(2017, 12, 1)]["market_pages"] != SOURCE
        or cal[date(2017, 12, 1)]["public_by_day"] != "2018-01-18"
    ):
        raise ValueError("different grouping source")
    seq = []
    for w in rows:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            j = f["K"]
            values = dict.fromkeys(ARMS, j)
            tag = None
            if f["S"] != j:
                d, p = (
                    spread(cal, new, i, k, w["issued_on"])
                    for i in (m, add_months(m, -3))
                )
                cohort = "A" if t < "2018-02" else "H" if k in HOT else "O"
                active = decide(d, p, cohort)
                for key in active:
                    values[key] = j / 2 if key in "TVD" else -j / 2
                tag = (active, d, p, cohort)
            cs[k] = {
                **project(c, {**values, "K": j, "N": f["N"], "J": f["J"]}),
                "annual": tag,
            }
        seq.append({**w, "cities": cs})
    return seq


def audit(rows):
    tape = []
    by_city = Counter()
    next_month = Counter()
    paired = Counter()
    spaced = other = 0
    blind = 0.0
    monthly = []
    for i, w in enumerate(rows):
        t = w["origin"]
        yes = Counter()
        no = Counter()
        for k, c in w["cities"].items():
            if not c["annual"]:
                continue
            flags, d, p, g = c["annual"]
            y = c["observed_sign"]
            tape.append([t, k, flags, y, d, p, g, c["observed_pct"], c["reverse"]])
            if "S" in flags:
                yes[y] += 1
                by_city[k] += y
                if i >= next_month[k]:
                    spaced += y
                    next_month[k] = i + 6
            else:
                no[y] += 1
        wins = yes[1] * no[-1]
        losses = yes[-1] * no[1]
        paired.update(
            wins=wins,
            losses=losses,
            months=int(bool(yes and no)),
            mixed=int(wins + losses > 0),
        )
        net = yes[1] - yes[-1]
        if yes:
            blind += yes.total() * (net + no[1] - no[-1]) / (yes.total() + no.total())
        monthly.append(net)
        if t[:4] not in ("2021", "2022", "2025"):
            other += net
    return {
        "ledger": tape,
        "paired": paired,
        "blind": blind,
        "spaced": spaced,
        "omit_known": other,
        "drop_city": sum(monthly) - max([0, *by_city.values()]),
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(monthly) - 5)]),
    }


def evaluate(rows, prior, cal, new):
    seq = replay(rows, cal, new)
    gates = {}
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "JNK":
            if z["scores"][k] != prior[tag]["scores"][k]:
                raise ValueError("different frozen scores")
        z["audit"] = audit(batch)
        p = z["pairs"]
        for field in ("gained", "lost"):
            if p["S-K"][field] != sum(p[k + "-K"][field] for k in "HOA") or any(
                p[k + "-K"][field] for k in "TVD"
            ):
                raise ValueError("different spread partitions")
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
    gates["matched"] = out["all"]["pairs"]["S-K"]["net"] > a["blind"]
    return {**out, "gates": gates}
