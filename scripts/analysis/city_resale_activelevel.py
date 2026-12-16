"""Use the most recently published local month, including low and mixed prints."""

from collections import Counter, defaultdict
from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_peakphase import breadth
from .run_city_contract_floor import LEVELS

ARMS = "STYDLPFGR"
PAIRS = tuple(k + "-K" for k in ARMS) + ("S-N", "S-P", "K-N")


def snapshot(data, k, t, delay=0):
    day = date.fromisoformat(t)
    if k not in LEVELS or t < "2021-07" or LEVELS[k][0] >= t:
        return None
    limit = LEVELS[k][1]

    def month(lag):
        m = add_months(day.replace(day=1), -lag)
        visible = [
            v
            for v in data[k].get(m, ())
            if not v.indexed and v.public + timedelta(days=delay) < day
        ]
        if not visible:
            return None
        if any(
            v.start != m or v.end + timedelta(days=1) != add_months(m, 1)
            for v in visible
        ):
            raise ValueError("not a full local month")
        lo = min(v.units for v in visible)
        hi = max(v.units for v in visible)
        return {
            "month": str(m)[:7],
            "lower": lo,
            "upper": hi,
            "last": str(max(v.public for v in visible)),
            "state": "high" if lo >= limit else "low" if hi < limit else "mixed",
        }

    recent, old = month(1), month(2)
    return {
        "recent": recent,
        "old": old,
        "state": (recent or old or {}).get("state", "missing"),
    }


def high(v):
    return bool(v and v["state"] == "high")


def choose(own, bear, wide, v, delayed, other):
    if v is None or not own:
        return ""
    b = bear and wide
    t, y = high(v["recent"]), high(v["old"])
    flags = (
        b and high(v),
        b and t,
        b and y,
        b and high(delayed),
        b and t and y,
        b and high(other),
        bear and high(v),
        wide and high(v),
        b,
    )
    return "".join(a for a, f in zip(ARMS, flags, strict=True) if f)


def replay(rows, history, ledger):
    wide = {(t, k): (flags, own, run) for t, k, flags, _, own, run, *_ in ledger}
    if len(wide) != len(ledger):
        raise ValueError("duplicate price confirmation")
    seq = []
    for w in rows:
        t = w["origin"]
        keys = w["cities"]
        current = {k: snapshot(history, k, t) for k in LEVELS if k in keys}
        bears = breadth({k: c["forecast_sign"]["J"] < 0 for k, c in keys.items()})
        cells = {}
        for k, c in keys.items():
            f = c["forecast_pct"]
            values = dict.fromkeys(ARMS, f["K"])
            info = None
            item = wide.pop((t, k), None)
            own = c["forecast_sign"]["K"] < 0 and c["forecast_sign"]["J"] < 0
            if item and (item[1] != own or bool(item[2]) != bears[k]):
                raise ValueError("inconsistent historical eligibility")
            v = current.get(k)
            if v is not None:
                other = next(j for j in LEVELS if j != k)
                delayed = snapshot(history, k, t, 7)
                flags = choose(own, bears[k], bool(item), v, delayed, current[other])
                if ("R" in flags) != bool(item and "B" in item[0]):
                    raise ValueError("inconsistent local pool")
                values.update(dict.fromkeys(flags, -f["K"] / 2))
                info = [flags, v, delayed, own, bears[k], bool(item)]
            cells[k] = {**project(c, {**f, **values}), "level": info}
        seq.append({**w, "cities": cells})
    if wide:
        raise ValueError("unmatched historical eligibility")
    return seq


def subset(rows, index):
    seq = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            if t < min(index):
                cs[k] = {
                    **project(c, {**f, **dict.fromkeys(ARMS, f["K"])}),
                    "level": None,
                }
            else:
                src = index[t]
                cell = src["cities"][k]
                if (
                    src["issued_on"] != w["issued_on"]
                    or any(cell["forecast_pct"][a] != f[a] for a in "KNJ")
                    or cell["observed_pct"] != c["observed_pct"]
                ):
                    raise ValueError("misaligned local subset")
                cs[k] = cell
        seq.append({**w, "cities": cs})
    return seq


def audit(rows):
    tape = []
    by = defaultdict(Counter)
    later = Counter()
    spaced = other = 0
    monthly = []
    for i, w in enumerate(rows):
        t = w["origin"]
        net = 0
        for k, c in w["cities"].items():
            if c["level"] is None:
                continue
            flags, v, delayed, own, bear, wide = c["level"]
            y = c["observed_sign"]
            tape.append(
                [
                    t,
                    k,
                    flags,
                    y,
                    v,
                    delayed,
                    own,
                    bear,
                    wide,
                    c["forecast_pct"]["K"],
                    c["observed_pct"],
                ]
            )
            counts = by[k]
            counts.update(n=1)
            counts[v["state"]] += 1
            if "R" in flags:
                counts["eligible_" + v["state"]] += 1
            if "S" in flags:
                net += y
                counts.update(changed=1, net=y)
                if i >= later[k]:
                    spaced += y
                    later[k] = i + 6
                if t[:4] != "2021":
                    other += y
                    counts.update(other_n=1, other_net=y)
        monthly.append(net)
    return {
        "ledger": tape,
        "by": by,
        "spaced": spaced,
        "omit_2021": other,
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(rows) - 5)]),
    }


def evaluate(seq, parent, key):
    out = {}
    gates = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        if any(z["scores"][k] != parent[tag]["scores"][k] for k in "KN"):
            raise ValueError("different baseline scores")
        p = z["pairs"]
        a = z["audit"] = audit(batch)
        if sum(v["net"] for v in a["by"].values()) != p["S-K"]["net"]:
            raise ValueError("wrong local direction totals")
        if key == "market16":
            if a["ledger"] or any(z["scores"][k] != z["scores"]["K"] for k in ARMS):
                raise ValueError("unexpected transfer")
        else:
            gates[tag] = all(
                p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-K")
            )
        out[tag] = z
    if key == "market16":
        return {**out, "gates": {"unchanged_control": True}}
    a = out["all"]["audit"]
    gates["stress"] = (
        min(a["spaced"], a["omit_2021"], a["drop6"], out["all"]["pairs"]["S-P"]["net"])
        > 0
    )
    if key == "joint":
        gates["both"] = all(a["by"][k]["net"] > 0 for k in LEVELS)
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
