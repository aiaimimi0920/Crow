"""Test a land proxy against the printed series before transferring it to resale."""

from .city_resale_flatfill import history
from .city_resale_yearmean import update
from .city_resale_zonebuild import safe
from .run_city_buyer_funds import latest


def unanimous(values):
    if min(values) > 0:
        return 1
    if max(values) < 0:
        return -1
    return 0


def distance(a, b):
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


def infer(month, day, x, prior):
    if x is None:
        return [], None, 0
    by_year: dict[str, tuple[int, str, int]] = {}
    training = []
    for row in prior:
        t = row["observation_month"]
        if (
            t[:4] >= month[:4]
            or row["public_by_day"] >= day
            or row["A"] is None
            or row["x"] is None
        ):
            continue
        training.append(row["x"])
        candidate = (distance(x, row["x"]), t, row["A"])
        by_year[t[:4]] = min(candidate, by_year.get(t[:4], candidate))
    selected = sorted(by_year.values())[:3]
    inside = bool(training) and all(
        min(vals) <= v <= max(vals)
        for v, vals in zip(x, zip(*training, strict=True), strict=True)
    )
    vote = unanimous([z for _, _, z in selected]) if len(selected) == 3 else 0
    return selected, inside, vote


def series(records, dev, land):
    out: list[dict] = []
    for r in records:
        m = r["observation_month"]
        d = r["public_by_day"]
        raw = land[m]["land"]
        actual = unanimous(raw[1::2]) if raw is not None else None
        x = None
        if m in dev:
            if dev[m][0] != d:
                raise ValueError("builder date differs")
            x = [
                *dev[m][2],
                r["residential_supply"]["starts"][1],
                r["residential_yoy_tenths"],
            ]
        nearest, inside, relaxed = infer(m, d, x, out)
        proxy = relaxed if inside else 0
        out.append(
            {
                "observation_month": m,
                "public_by_day": d,
                "x": x,
                "neighbors": nearest,
                "inside": inside,
                "P": proxy,
                "A": actual,
                "B": unanimous(x) if x else 0,
                "C": relaxed,
                "D": actual if actual is not None else proxy,
            }
        )
    return out


def validate(rows):
    index = {r["observation_month"]: r for r in rows}
    stats = {}
    for lo, hi in ((2016, 2018), (2019, 2022), (2023, 2026)):
        eligible = [r for m, r in index.items() if lo <= int(m[:4]) <= hi]
        choices = [r for r in eligible if r["P"]]
        scores = None
        if hi < 2023:
            scores = dict.fromkeys(("P", "B", "lag"), 0)
            for row in choices:
                m = row["observation_month"]
                past = index[str(int(m[:4]) - 1) + m[4:]]
                for key in scores:
                    guess = past["A"] if key == "lag" else row[key]
                    scores[key] += int(bool(guess) and guess == row["A"])
        stats[str(lo)] = {
            "reports": len(eligible),
            "choices": len(choices),
            "inside": sum(r["inside"] is True for r in eligible),
            "relaxed": sum(bool(r["C"]) for r in eligible),
            "correct": scores,
        }
    return stats


def flags(j, ticks, r):
    if not j or r is None:
        return ""
    a, b, c = ticks
    own = safe(2 * c - a - b, 2) == -j
    actions = "".join(k for k in "PABCD" if own and r[k] == -j)
    return actions + ("V" if r["P"] == -j else "") + ("W" if r["A"] == -j else "")


def replay(g, cal, lag, rows):
    out = []
    for w in g["windows"]:
        months = history(cal, w, lag)
        r = latest(rows, w["origin"], w["issued_on"])
        cells = {}
        for k, c in w["cities"].items():
            vals = [cal[m][1][k] for m in months]
            cells[k] = update(c, flags(c["forecast_sign"]["J"], vals, r))
        out.append(
            {
                **w,
                "plans": {"report": r["observation_month"] if r else None},
                "cities": cells,
            }
        )
    return out


def split(seq, keys):
    result: dict[str, dict] = {}
    for label in ("reported", "absent"):
        windows = [
            w
            for w in seq
            if (m := w["plans"]["report"]) and (m < "2023") == (label == "reported")
        ]
        items = [w["cities"][k] for w in windows for k in keys]
        result[label] = {"windows": len(windows)}
        for a in "PABCD":
            gains = [
                -c["forecast_sign"]["J"] * c["observed_sign"]
                for c in items
                if a in c["flags"]
            ]
            result[label][a] = {"actions": len(gains), "net": sum(gains)}
    return result


def stronger(stats, z, parts):
    if (
        parts["absent"]["P"]["net"] <= 0
        or z["all"]["scores"]["P"]["hits"] <= z["all"]["scores"]["B"]["hits"]
    ):
        return False
    for year in ("2016", "2019"):
        s = stats[year]["correct"]
        if s["P"] <= max(s["B"], s["lag"]):
            return False
    return True
