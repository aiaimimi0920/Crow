"""Separate mechanical ties from genuine majorities in a fixed city jury."""

from collections import Counter
from functools import lru_cache
from math import comb, fsum

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def jury(no, yes):
    return (no >= 5, no >= 6, no >= 6 and yes >= 30, no == 9 and yes >= 30)


@lru_cache(None)
def chances(no, yes):
    skip = 67 - no - yes
    ways = [0] * 4
    for i in range(5, min(no, 9) + 1):
        for j in range(min(9 - i, yes) + 1):
            if no - i > 29 or 9 - i - j > skip:
                continue
            w = comb(no, i) * comb(yes, j) * comb(skip, 9 - i - j)
            for k, ok in enumerate(jury(i, yes - j)):
                if ok:
                    ways[k] += w
    return tuple(ways)


def flags(against, size, no, yes, external):
    full = against * 2 > size
    leave = against * 2 > size - 1
    support = yes * 2 > external
    return (
        ("P" if full and support else "")
        + ("B" if leave and no * 2 <= external else "")
        + ("C" if full and no * 2 <= external else "")
        + ("D" if against == size - 1 and support else "")
    )


def replay(g, cal, stage, ten):
    pools = [set(g["groups"][key]) for key in ("joint", "market16")]
    all_cities = set.union(*pools)
    if len(all_cities) != 68 or not ten <= all_cities or len(ten) != 10:
        raise ValueError("different panel")
    tape = []
    for w in g["windows"]:
        rows = {}
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        if w["cities"].keys() == all_cities:
            signs = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
            total = Counter(signs.values())
            outer = Counter(signs[k] for k in all_cities - ten)
            for group in pools:
                local = Counter(signs[k] for k in group)
                for k in sorted(group):
                    h = signs[k]
                    if (cal[m][1][k] - 1000) * h <= 0:
                        continue
                    a = local[-h]
                    choices = ""
                    kind = None
                    if k in ten and outer[-h] <= 29:
                        count = total[-h] - outer[-h]
                        choices = "".join(
                            x
                            for x, y in zip("1234", jury(count, outer[h]), strict=True)
                            if y
                        )
                        if choices:
                            kind = (
                                "strict"
                                if count >= 6
                                else "tie"
                                if total[h] - outer[h] == 5
                                else "abstention"
                            )
                    rows[k] = {
                        "actions": flags(
                            a,
                            len(group),
                            total[-h] - a,
                            total[h] - local[h],
                            68 - len(group),
                        ),
                        "reference": str(m)[:7],
                        "ten": k in ten,
                        "choices": choices,
                        "kind": kind,
                        "no": total[-h],
                        "yes": total[h] - 1,
                    }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def expected(rows, idx, global_draw):
    selected = [r for r in rows if global_draw or r["ten"]]
    weights = [chances(r["no"], r["yes"])[idx] for r in selected]
    denom = comb(67, 9) * (68 if global_draw else 1)
    mult = 10 if global_draw else 1
    return {
        "denominator": denom,
        "events": sum(weights) * mult,
        "net": sum(r["net"] * w for r, w in zip(selected, weights, strict=True)) * mult,
        "delta": fsum(r["delta"] * w for r, w in zip(selected, weights, strict=True))
        * mult
        / denom,
    }


def summarize(z):
    for tag, q in z["signal"].items():
        rows = z["audit"][tag]["ledger"]
        q["observed"] = {
            str(i + 1): outcomes([r for r in rows if str(i + 1) in r["choices"]])
            for i in range(4)
        }
        q["split"] = {
            key: outcomes([r for r in rows if r["kind"] == key])
            for key in ("tie", "abstention", "strict")
        }
        for label in ("same_targets", "random_ten"):
            q[label] = [expected(rows, i, label == "random_ten") for i in range(4)]
        seq = [r for r in rows if "P" in r["actions"]]
        q["outside"] = outcomes(
            [
                r
                for r in seq
                if not (
                    "2013-10" <= r["reference"] <= "2014-08"
                    or "2014-11" <= r["reference"] <= "2015-09"
                )
            ]
        )
        q["later"] = outcomes([r for r in seq if r["origin"] >= "2023-03"])
