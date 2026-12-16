"""Retain local deviations from quarterly scores but replace their common level."""

from collections import Counter, defaultdict
from datetime import date
from math import fsum

import numpy as np

from .city_deed_limit import TRAIN
from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_halfpath import feature_rows, labels
from .city_resale_modelclash import CLOCK, align, stress

ARMS = "SARMPLHD"
PAIRS = tuple(a + "-K" for a in ARMS) + tuple("S-" + a for a in "NARMPLH") + ("K-N",)


def contrasts(x, signs, beta):
    if len(x) < 2:
        raise ValueError("no anchor peers")
    scores = x @ beta
    n = len(scores) - 1
    deviations = scores - (scores.sum(axis=0) - scores) / n
    anchors = (signs.sum() - signs) / n
    return scores, deviations, anchors


def choose(sign, raw, deviation, next_deviation, anchor):
    if not sign:
        return ""

    def against(value):
        return direction(value) == -sign

    def both(values, first=0):
        return against(values[first]) and against(values[2])

    adjusted = deviation + anchor
    flags = {
        "S": both(raw) and both(adjusted),
        "A": both(adjusted),
        "R": both(raw),
        "M": both(raw) and against(anchor),
        "P": both(raw) and both(next_deviation + anchor),
        "L": both(raw, 1) and both(adjusted, 1),
        "H": against(raw[3]) and against(adjusted[3]),
    }
    return "".join(a for a, ok in flags.items() if ok)


def cell(c, picks=None):
    f = c["forecast_pct"]
    offers = dict.fromkeys(ARMS, f["K"])
    if picks:
        offers.update(dict.fromkeys(picks, -f["K"] / 2))
        if "S" in picks:
            offers["D"] = f["K"] / 2
    return {**project(c, {**f, **offers}), "picks": picks}


def actions(w, cal, groups, stage):
    keys = sorted(w["cities"])
    if groups.keys() != w["cities"].keys() or any(w[k] != stage[k] for k in CLOCK):
        raise ValueError("unmatched anchor panel")
    features = feature_rows(w, cal)
    if not features:
        return {}
    x = np.stack([features[k] for k in keys])
    signs = np.array([w["cities"][k]["forecast_sign"]["K"] for k in keys])
    results = {}
    for cohort, fit in stage["fits"].items():
        if fit["beta"] is None:
            continue
        scores, delta, anchors = contrasts(x, signs, np.asarray(fit["beta"]))
        for i, k in enumerate(keys):
            if (groups[k] if groups[k] in TRAIN else "all") == cohort:
                results[k] = choose(
                    signs[i],
                    scores[i],
                    delta[i],
                    delta[(i + 1) % len(keys)],
                    anchors[i],
                )
    if results and results.keys() != groups.keys():
        raise ValueError("partial training coverage")
    return results


def replay(rows, cal, groups, fitted, main):
    seq = []
    for w in rows:
        day = w["origin"]
        if main is not None and day >= min(main):
            align(w, main[day])
            cs = {k: main[day]["cities"][k] for k in w["cities"]}
            if any(
                cs[k]["forecast_pct"][a] != c["forecast_pct"][a]
                for k, c in w["cities"].items()
                for a in "KN"
            ):
                raise ValueError("changed calls in subset")
        else:
            picks = actions(w, cal, groups, fitted[day]) if main is None else {}
            cs = {k: cell(c, picks.get(k)) for k, c in w["cities"].items()}
        seq.append({**w, "cities": cs})
    return seq


def audit(rows, cal):
    tape = []
    expected = []
    totals = defaultdict(Counter)
    outside = 0
    for w in rows:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        strata = defaultdict(Counter)
        for k, c in w["cities"].items():
            picks = c["picks"]
            if not picks:
                continue
            s = c["forecast_sign"]["K"]
            a, b, y = labels(cal, t, k, 6)
            if y != c["observed_sign"]:
                raise ValueError("changed target truth")
            tape.append([w["issued_on"], w["reference_month"], k, picks, [a, b], s, y])
            if "R" not in picks:
                continue
            selected = "S" in picks
            block = totals["kept" if selected else "removed"]
            block.update(
                n=1,
                gained=int(hit(c, "R")),
                lost=int(hit(c, "K")),
                both=int(a == b == -s),
            )
            strata[s].update(n=1, selected=int(selected), net=-s * y)
            if selected and t.year not in (2021, 2023):
                outside -= s * y
        for counts in strata.values():
            expected.append(counts["net"] * counts["selected"] / counts["n"])
    return {
        "ledger": tape,
        "groups": totals,
        "random_net": fsum(expected),
        "outside": outside,
        "S-K": stress(rows, "S", "K"),
    }


def evaluate(rows, cal, parent, key):
    out = {}
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(
            z["scores"][a] != parent[tag]["scores"][b]
            for a, b in (("K", "K"), ("N", "N"), ("R", "S"))
        ):
            raise ValueError("different pre-anchor comparison")
        a = z["audit"] = audit(batch, cal)
        raw = {(r[0], r[2]) for r in parent[tag]["audit"]["ledger"] if "S" in r[3]}
        if raw != {(r[0], r[2]) for r in a["ledger"] if "R" in r[3]}:
            raise ValueError("different pre-anchor actions")
        gates[tag] = all(
            z["pairs"][p]["net"] > 0 and z["pairs"][p]["mae_delta_pp"] <= 0
            for p in ("S-N", "S-K")
        )
        out[tag] = z
    z = out["all"]
    s = z["audit"]["S-K"]
    gates["stress"] = min(s["drop_two"], s["drop_city"], s["spaced"], *s["phases"]) > 0
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
    )
    if key == "joint":
        gates["controls"] = (
            all(z["pairs"]["S-" + a]["net"] > 0 for a in "ARMPLH")
            and s["net"] > z["audit"]["random_net"]
        )
    return {**out, "gates": gates}
