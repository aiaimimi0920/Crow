"""Equal monthly review budgets. Only the scorer sees current and prior misses."""

from collections import Counter

from .city_decay_stability import blocks
from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_distill_score import separated
from .city_reversal_metrics import paired

ARMS = "LCTD"


def select(fields):
    """Fields are (leader, local, teacher, direct). Preserve cutoff ties."""
    plan = []
    for sign in (-1, 1):
        names = [k for k, row in fields.items() if direction(row[0]) == sign]
        if len(names) < 2:
            continue
        n = (len(names) + 9) // 10
        choices = {}
        for i, method in enumerate(ARMS):
            rank = {k: sign * fields[k][i] for k in names}
            ordered = sorted(names, key=lambda k: (rank[k], k))
            cut = rank[ordered[n - 1]]
            choices[method] = {
                "selected": ordered[:n],
                "tied": [k for k in ordered if rank[k] == cut],
            }
        plan.append({"sign": sign, "names": names, "n": n, "choices": choices})
    return plan


def missed(cell):
    return cell["observed_sign"] * cell["forecast_sign"]["L"] == -1


def count(plan, errors, prior, up):
    result: Counter = Counter()
    events = {
        "all": errors,
        "first": errors - prior[-1],
        "fresh": errors.difference(*prior),
        "up": errors & up,
        "down": errors - up,
        "outside_bj": errors - {"北京"},
    }
    for label, cases in events.items():
        result[label] = len(cases)
        for group in plan:
            n = group["n"]
            names = group["names"]
            result[label + "_random"] += n * len(cases.intersection(names)) / len(names)
            for a, record in group["choices"].items():
                chosen, ties = set(record["selected"]), set(record["tied"])
                fixed = len(cases & (chosen - ties))
                slots = len(chosen & ties)
                key = label + "_" + a
                result[key] += len(chosen & cases)
                if label == "all":
                    result[key + "_min"] += fixed + max(0, slots - len(ties - cases))
                    result[key + "_max"] += fixed + min(slots, len(ties & cases))
        for a in (*ARMS, "random"):
            result[label + "_" + a] += 0
    result["budget"] = sum(g["n"] for g in plan)
    return dict(result)


def overlay(leader, raw, selected):
    if selected and direction(raw[1]) == direction(raw[2]) == -direction(leader):
        return -leader / 2
    return leader


def replay(windows, members):
    history: list[set[str]] = []
    seq = []
    for w in windows:
        rows = {k: w["cities"][k] for k in members}
        active = w["fit"]["months"] >= 36
        plan = []
        if active:
            if len(history) < 6:
                raise ValueError("insufficient event history")
            fields = {
                k: (c["forecast_pct"]["L"], c["forecast_pct"]["C"], *c["raw"][:2])
                for k, c in rows.items()
            }
            plan = select(fields)
        chosen = {k for g in plan for k in g["choices"]["D"]["selected"]}
        cells = {}
        for k, c in rows.items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            f["W"] = overlay(f["L"], c["raw"], k in chosen)
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("different coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        errors = {k for k, c in cells.items() if missed(c)}
        up = {k for k, c in cells.items() if c["observed_sign"] == 1}
        metrics = count(plan, errors, history[-6:], up) if active else None
        history.append(errors)
        seq.append(
            {"origin": w["origin"], "plan": plan, "counts": metrics, "cities": cells}
        )
    return seq


def review(seq, intervals=False):
    total: Counter = Counter()
    delta: dict[str, list[float]] = {k: [] for k in ("all", "first", "fresh")}
    for w in seq:
        z = w["counts"]
        total.update(z)
        for label, series in delta.items():
            series.append(z[label + "_D"] - z[label + "_L"])
    result = {"months": len(seq), "counts": dict(total)}
    series = delta["all"]
    result["without_best12"] = sum(series) - max(
        sum(series[i : i + 12]) for i in range(len(seq) - 11)
    )
    if intervals:
        result["blocks_captures_per_month"] = {
            str(n): blocks(delta, n) for n in (12, 24)
        }
    return result


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "start": seq[0]["origin"],
        "scores": {a: scores(rows, a) for a in "NLW"},
        "pairs": {a: paired(rows, "W", a) for a in "NL"},
        "spaced": separated(seq, "W"),
        "without_bj": paired(
            [c for w in seq for k, c in w["cities"].items() if k != "北京"], "W", "L"
        ),
    }


def report(seq, prior, core):
    fit = [w for w in seq if w["counts"] is not None]
    if len(fit) < 70 or fit != seq[-len(fit) :]:
        raise ValueError("short or non-contiguous tree period")
    z = {"review": review(fit, core), "recent_review": review(fit[-70:])}
    for tag, rows in (("all", seq), ("fit", fit), ("recent", fit[-70:])):
        z[tag] = summary(rows)
        for a in "NL":
            if z[tag]["scores"][a] != prior[tag]["scores"][a]:
                raise ValueError("different benchmark")
    return z


def qualifies(z, core):
    counts = z["review"]["counts"]
    tail = z["recent_review"]["counts"]
    alert = all(counts["all_D"] > counts["all_" + a] for a in ("L", "C", "T", "random"))
    alert &= all(counts[t + "_D"] > counts[t + "_L"] for t in ("first", "fresh"))
    if core:
        alert &= (
            counts["outside_bj_D"] > counts["outside_bj_L"]
            and z["review"]["without_best12"] > 0
            and tail["all_D"] > tail["all_L"]
        )
    call = all(
        p["net"] > 0 and p["mae_delta_pp"] <= 0
        for tag in ("all", "fit", "recent")
        for p in z[tag]["pairs"].values()
    )
    return {
        "alert": alert,
        "call": call
        and z["fit"]["without_bj"]["net"] > 0
        and z["fit"]["spaced"]["net"] > 0,
    }
