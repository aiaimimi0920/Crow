"""Compare local price strength to other cities within the same size tier."""

from datetime import date
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_signedrelease import SIGNING

ARMS = "SGADPIHBR"


def side(x, margin):
    return int(x > margin) - int(x < -margin)


def relative(city, values, margin=1):
    others = [v for k, v in values.items() if k != city and v is not None]
    current = values[city]
    if current is None or len(others) < 26:
        return 0
    return side(current - median(others), margin)


def majority(signs):
    return int(signs.count(1) >= 2) - int(signs.count(-1) >= 2)


def features(city, bands, total):
    if set(bands) != set(total) or len(bands) != 52:
        raise ValueError("different reference cities")
    cols = [{k: v[j] for k, v in bands.items()} for j in range(3)]
    gaps = [relative(city, col) for col in cols]
    return {
        "S": majority(gaps),
        "G": relative(city, total),
        "A": majority(
            [side(v - 1000, 0.5) if v is not None else 0 for v in bands[city]]
        ),
        "D": gaps[0] if len(set(gaps)) == 1 else 0,
        "P": majority([relative(city, col, 0) for col in cols]),
    }


def signal(w, stage, k, cal, sizes):
    m = add_months(
        date.fromisoformat(w["origin"]).replace(day=1), -2 if stage == "initial" else -1
    )
    when = cal[m]["public_by_day"]
    if (
        w["reference_month"] != str(m)[:7]
        or when > w["issued_on"]
        or (stage == "initial" and when >= w["origin"])
        or (stage == "revision" and when != w["issued_on"])
    ):
        raise ValueError("different price clock")
    total = {city: seq[0] for city, seq in cal[m]["ticks"].items()}
    return features(k, sizes[m], total)


def predict(j, f, k, loan, flags):
    veto = {a: v < 0 for a, v in flags.items()}
    veto.update(I=flags["S"] > 0, H=flags["S"] <= 0, B=flags["S"] < 0, R=flags["S"] < 0)
    out = {}
    for a, blocked in veto.items():
        base = k if a == "R" else f
        out[a] = j if j < 0 < base and blocked and (a == "B" or not loan) else base
    return out


def replay(stage, rows, restored, ref, cal, sizes, news):
    active = {(r["origin"], r["city"]): r["credit"] for r in ref if "F" in r["active"]}
    seq = []
    ledger = []
    matches = []
    for w, prior in zip(rows, restored, strict=True):
        t = w["origin"]
        cells = {}
        for city, c in w["cities"].items():
            j, k, n = (c["forecast_pct"][a] for a in "JKN")
            f = prior["cities"][city]["forecast_pct"]["F"]
            calls = {**dict.fromkeys(ARMS, f), "R": k}
            flip = j < 0 < f
            report = city == "北京" and t in news
            if city in SIGNING and (flip or j < 0 < k or report):
                flags = signal(w, stage, city, cal, sizes)
                if report:
                    matches.append({"origin": t, "flags": flags, **news[t]})
                if flip or j < 0 < k:
                    if not flip:
                        raise ValueError("check K-only credit status")
                    loan = active.pop((t, city))
                    calls = predict(j, f, k, loan, flags)
                    ledger.append(
                        {
                            "origin": t,
                            "city": city,
                            "flags": flags,
                            "credit": loan,
                            "reverted": "".join(
                                a for a in ARMS if calls[a] == j and (a != "R" or k > 0)
                            ),
                            "observed": c["observed_pct"],
                        }
                    )
            cells[city] = project(c, {**calls, "F": f, "K": k, "N": n})
        seq.append({**w, "cities": cells})
    if active:
        raise ValueError("missing F intervention")
    return seq, ledger, matches


def agreement(matches):
    out = {}
    for key in "SGADP":
        signs = [r["flags"][key] * r["firm"] for r in matches]
        out[key] = {
            "same": signs.count(1),
            "opposite": signs.count(-1),
            "none": signs.count(0),
        }
    return out
