"""Distinguish a delayed release from a release with no usable acceleration."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_fundstep as prior
from . import city_resale_pricequantile as price
from .city_fold_harness import project

ARMS = prior.ARMS + "LT"
PAIRS = prior.PAIRS + ("L-N", "T-N", "B-L", "B-T")


def available(index, info, revision):
    m = date.fromisoformat(info["reference_month"] + "-01")
    earlier = str(add_months(m, -1))[:7]
    public = {k: v for k, v in index.items() if v[0] < info["issued_on"]}
    current = prior.signal(public, info)
    lag = prior.signal(public, dict(info, reference_month=earlier))
    if m.month == 1:
        status = "no_report"
    elif info["reference_month"] in public:
        status = "sync" if current else "unusable"
    elif revision and lag:
        status = "added"
    else:
        status = "not_public"
    return current, lag, status, earlier


def decide(f, old, ticks, initial, signals):
    current, lag, status, _ = signals
    x, _ = prior.decide(f, old, current, ticks)
    y, _ = prior.decide(f, old, lag, ticks)
    added = status == "added"
    use = y if added else x
    return {
        "N": f["N"],
        "D": f["D"],
        "A": f["A"],
        "C": x["B"],
        "B": use["B"],
        "Y": y["B"],
        "P": y["B"] if added else f["A"],
        "H": use["C"],
        "R": use["B"] if not added or initial * old > 0 else f["A"],
        "L": x["H"],
        "T": x["R"],
    }


def replay(windows, clock, book, ids, train):
    data, (inputs, index) = book
    stage, seq, panels = data
    revision = stage == "revision"
    rows = price.replay(windows, clock, (data, inputs), ids, train)
    starts = rows
    if revision:
        first = panels["simple" if windows is panels["current"] else "joint"]
        first_data = ("initial", seq, {"joint": windows, "current": None})
        initial_clock = {w["origin"]: w for w in seq["initial"]}
        if any(
            initial_clock[w["origin"]]["issued_on"] >= clock[w["origin"]]["issued_on"]
            for w in windows
        ):
            raise ValueError("initial call not yet available")
        starts = price.replay(first, initial_clock, (first_data, inputs), ids, train)
    prev = {}
    out = []
    for w, first in zip(rows, starts, strict=True):
        t = w["origin"]
        info = clock[t]
        if first["origin"] != t:
            raise ValueError("unmatched initial target")
        signals = available(index, info, revision)
        _, _, status, earlier = signals
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            initial = first["cities"][k]["forecast_pct"]["A"]
            p = decide(f, prev.get(k, 0), c["ticks"], initial, signals)
            prev[k] = f["A"]
            cells[k] = {
                **project(c, p),
                "release": status,
                "issued": info["issued_on"],
                "fund_month": earlier if status == "added" else info["reference_month"],
                "first_a": initial,
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    out = flow.audit(rows)
    actions = []
    status = Counter()
    months = Counter()
    extra = Counter()
    first = {}
    for w in rows:
        t = w["origin"]
        head = next(iter(w["cities"].values()))
        if "release" not in head:
            continue
        status[head["release"]] += 1
        months[head["year_end"]] += 1
        first[t] = {}
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            first[t][k] = c["first_a"]
            if f["B"] == f["A"]:
                continue
            gain = f["B"] * c["observed_sign"]
            actions.append(
                [c["issued"], k, c["year_end"], c["fund_month"], gain, f["B"]]
            )
            if f["B"] != f["C"]:
                extra[t] += gain
    out["funds"] = {
        "months": list(months),
        "status": status,
        "actions": actions,
        "extra": extra,
        "drop_added": sum(extra.values()) - max([0, *extra.values()]),
        "first": first,
    }
    return out


def unique_actions(early, later, col):
    common = set(early["months"]) & set(later["months"])
    if len(common) != 155:
        raise ValueError("misaligned price calendar")
    taken = {}
    repeat = Counter()
    for day, city, m, funds, gain, side in sorted(early["actions"] + later["actions"]):
        if m not in common:
            continue
        key = (city, (m, funds)[col])
        if key in taken:
            if day == taken[key][0]:
                raise ValueError("ambiguous first action")
            repeat.update(n=1, net=gain, opposite=int(side != taken[key][2]))
        else:
            taken[key] = (day, gain, side)
    return {"n": len(taken), "net": sum(v[1] for v in taken.values()), "repeat": repeat}


def reconcile(results):
    initial, revision = (results[s] for s in ("initial", "revision"))
    for name in ("results", "transfer"):
        for panel, g in initial[name].items():
            h = revision[name][panel]
            for period in ("all", "recent"):
                x, y = [z[period]["audit"]["funds"] for z in (g, h)]
                if x.pop("first") != y.pop("first"):
                    raise ValueError("different initial A predictions")
            z = h["all"]
            early, later = [q["all"]["audit"]["funds"] for q in (g, h)]
            kept = {
                k: unique_actions(early, later, i)
                for i, k in enumerate(("price", "fund"))
            }
            later["unique"] = kept
            pair = z["pairs"]["B-C"]
            if sum(later["extra"].values()) != pair["net"]:
                raise ValueError("unmatched added actions")
            if panel in ("joint", "market16"):
                revision["checks"][panel + "_extra"] = (
                    min(
                        pair["net"],
                        later["drop_added"],
                        *(v["net"] for v in kept.values()),
                    )
                    > 0
                )
            elif panel in ("primary", "external"):
                revision["checks"][panel + "_extra"] = (
                    pair["net"] >= 0 and pair["mae_delta_pp"] <= 0
                )


def extra_checks(stats, transfer, checks):
    flow.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        z = g["all"]
        checks.pop(name + "_static")
        checks[name + "_vs_change"] = z["pairs"]["B-L"]["net"] > 0
        checks[name + "_vs_level"] = z["pairs"]["B-T"]["net"] > 0
        monthly = Counter()
        for t, _, net in z["audit"]["actions"]["events"]:
            monthly[t] += net
        checks[name + "_without_month"] = sum(monthly.values()) > max(
            [0, *monthly.values()]
        )
    return {}
