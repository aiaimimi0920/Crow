"""Absolute local breadth and the ex-post limit of same-month swaps."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_resale_peakspread import spread

ARMS = "SBDTRLZP"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N")


def signal(bands, total, gap, slots):
    if len(bands) != 3 or len(total) != 3 or any(len(row) != 3 for row in bands):
        raise ValueError("expected three months and three sizes")

    def up(ticks, half):
        return prod(2 * v - half for v in ticks) > 2000**3

    complete = all(None not in row for row in bands)
    count = sum(up(col, 1) for col in zip(*bands)) if complete else None
    leader = gap > 1
    fire = count == 3 and leader
    flags = (
        fire,
        count == 3,
        leader,
        up(total, 1) and leader,
        complete and gap > 0 and all(up(col, 0) for col in zip(*bands)),
        complete and count >= 2 and leader,
        fire and not slots,
        fire and bool(slots),
    )
    return "".join(a for a, yes in zip(ARMS, flags, strict=True) if yes), count


def slots_by_month(rows):
    return {
        w["origin"]: sum(c["forecast_sign"]["K"] == 1 for c in w["cities"].values())
        for w in rows
    }


def replay(rows, books, sizes, slots):
    cal, new = books
    out = []
    for w in rows:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            values = dict.fromkeys(ARMS, f["K"])
            info = None
            if f["S"] != f["K"]:
                total = prices(cal, m, k, 3, w["issued_on"])
                gap = spread(cal, new, m, k, w["issued_on"])
                bands = [sizes[add_months(m, j)][k] for j in (-2, -1, 0)]
                flags, count = signal(bands, total, gap, slots[t])
                values.update(dict.fromkeys(flags, -f["K"] / 2))
                info = (flags, count, gap, slots[t])
            cs[k] = {**project(c, {**f, **values}), "width": info}
        out.append({**w, "cities": cs})
    return out


def audit(rows, full):
    months = []
    tape = []
    later = Counter()
    spaced = omit = 0
    ceiling = Counter()
    monthly = []
    for i, w in enumerate(rows):
        t = w["origin"]
        pos = [c for c in w["cities"].values() if c["forecast_sign"]["K"] == 1]
        wrong = sum(c["observed_sign"] == -1 for c in pos)
        missed = n = net = 0
        for k, c in w["cities"].items():
            if c["width"] is None:
                continue
            flags, count, gap, slots = c["width"]
            if full and len(pos) != slots:
                raise ValueError("wrong market size")
            y = c["observed_sign"]
            missed += y == 1
            n += 1
            tape.append([t, k, flags, y, count, gap, slots, c["observed_pct"]])
            if "S" in flags:
                net += y
                if k not in ("北京", "成都"):
                    omit += y
                if i >= later[k]:
                    spaced += y
                    later[k] = i + 6
        if full and n:
            months.append([t, n, missed, len(pos), wrong, min(missed, wrong)])
            ceiling.update(peak=n, up=missed, pairs=min(missed, wrong))
            if not pos:
                ceiling.update(no_slot=n, up_no_slot=missed)
            elif not wrong:
                ceiling.update(up_no_wrong=missed)
        monthly.append(net)
    return {
        "ledger": tape,
        "months": months if full else None,
        "ceiling": ceiling if full else None,
        "spaced": spaced,
        "omit_two": omit,
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(rows) - 5)]),
    }


def evaluate(seq, prior, full):
    gates = {}
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "KN":
            if z["scores"][k] != prior[tag]["scores"][k]:
                raise ValueError("unmatched control")
        a = z["audit"] = audit(batch, full)
        p = z["pairs"]
        if len(a["ledger"]) != prior[tag]["audit"]["peak"]["n"] or any(
            p["S-K"][field] != p["Z-K"][field] + p["P-K"][field]
            for field in ("gained", "lost")
        ):
            raise ValueError("inconsistent peak or slot counts")
        gates[tag] = all(
            p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-K")
        )
        out[tag] = z
    a = out["all"]["audit"]
    gates["stress"] = min(a["spaced"], a["omit_two"], a["drop6"]) > 0
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
