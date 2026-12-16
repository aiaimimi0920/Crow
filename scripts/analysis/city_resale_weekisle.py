"""Assess isolated city calls against turnover in the same weekly release."""

from .city_resale_bankyear import outcomes
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def fields(reports, panels):
    data = {}
    for r in reports:
        code = r["code"]
        info = panels.get(code, {}).get("facts", {})
        data[code] = {
            k: [v[4], v[1]]
            for k, v in r["cities"].items()
            if v[0] > 0 and info.get(k, {}).get("revised")
        }
    return data


def vote(k, calls, group):
    h = calls[k]
    peers = [j for j in group if j != k]
    opposed = sum(calls[j] == -h for j in peers)
    return 2 * opposed > len(peers)


def isolate(k, calls, values):
    h = calls[k]
    x, y = values[k]

    def count(side):
        return sum(min(side * (u - x), side * (v - y)) > 1 for u, v in values.values())

    lead, lag = count(-h), count(h)
    n = len(values) - 1
    minority = vote(k, calls, values)
    a = lag * 2 > n
    flags = (
        ("P" if a and minority else "")
        + ("B" if minority else "")
        + ("C" if a else "")
        + ("D" if minority and lead * 2 > n else "")
    )
    return {
        "n": n + 1,
        "actions": flags,
        "ahead": lead,
        "behind": lag,
        "minority": minority,
        "rates": [x, y],
    }


def replay(g, parent, book, keys):
    tape = []
    for w in g["windows"]:
        calls = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        rows = {}
        for k, r in parent["rows"].get(w["origin"], {}).items():
            code = r["code"]
            item = rows[k] = {"code": code, "actions": ""}
            if len(calls) == 68:
                item["fixed"] = vote(k, calls, keys)
                item["external"] = vote(k, calls, calls.keys() - keys)
            values = book.get(code, {})
            if len(values) >= 3 and k in values:
                item.update(isolate(k, calls, values))
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def pressure(rows):
    eligible = [r for r in rows if "fixed" in r]

    def split(data):
        return {
            f"{int(a)}{int(b)}": outcomes(
                [r for r in data if r["fixed"] == a and r["external"] == b]
            )
            for a in (False, True)
            for b in (False, True)
        }

    fired = [r for r in rows if "P" in r["actions"]]
    return {
        "grid": split(eligible),
        "volume_grid": split([r for r in eligible if "n" in r]),
        "outside": outcomes(
            [r for r in fired if not "2022-02" <= r["origin"][:7] <= "2024-01"]
        ),
    }
