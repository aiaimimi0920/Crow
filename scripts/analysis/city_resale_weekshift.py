"""Can an implied change to last week's volume jointly reconcile two totals?"""

from fractions import Fraction


def reconcile(x, y, wow, year, month):
    # All bounds use twice the area in thousand square metres.
    x, y = 2 * x, 2 * y
    f = 200 + 2 * wow
    if min(x, y, f) <= 1:
        return {"state": "unidentified"}
    lo, hi = 20 * (year - 1), 20 * (year + 1)
    if month is not None:
        lo, hi = max(lo, 2 * month - 2), min(hi, 2 * month + 2)
    # With unchanged x the SAME current quantity must satisfy the rate and both totals.
    low = Fraction((x - 1) * (f - 1), 200)
    high = Fraction((x + 1) * (f + 1), 200)
    fixed = max(low, y - 1) <= min(high, y + 1)
    original = max(low, y - 1, lo) <= min(high, y + 1, hi)

    # If last week changed to y/r, reported totals must both increase by y+y/r-x.
    def bound(s):
        return y + s + Fraction(200 * (y + s), f - s) - (x - s)

    revised = max(lo, bound(-1)) <= min(hi, bound(1))
    return {
        "state": "ok",
        "fixed": fixed,
        "original": original,
        "revised": revised,
        "direct": int(y - x > 2) - int(x - y > 2),
        "published": int(wow > 0) - int(wow < 0),
        "shift": 0 if fixed else 1 if y - 1 > high else -1,
    }


def arms(info, h):
    if not info["revised"]:
        return ""
    a, b = info["direct"] == h, info["published"] == -h
    return (
        ("P" if b and a and not info["fixed"] else "")
        + ("B" if b and not info["fixed"] else "")
        + ("C" if b else "")
        + ("D" if info["direct"] == -h and info["published"] == h else "")
    )


def prepare(reports, annual, index):
    by_code = {r["code"]: r for r in reports}
    pools = {}
    for code, r in index.items():
        if "week" not in r:
            continue
        prev = r["week"]
        now, old = by_code[code], by_code[prev]
        same = now["end"][:7] == old["end"][:7]
        pool = pools[code] = {
            "previous": prev,
            "same_month": same,
            "facts": {},
            "arms": {},
        }
        for k, q in r["rows"].items():
            if "wow" not in q:
                continue
            if now["end"][:4] != old["end"][:4]:
                info = {"state": "new_year"}
            elif not q["week_clean"]:
                info = {"state": "conflict"}
            else:
                x, y = old["cities"][k], now["cities"][k]
                info = reconcile(
                    x[2],
                    y[2],
                    y[4],
                    annual[code][k] - annual[prev][k],
                    y[0] - x[0] if same else None,
                )
            pool["facts"][k] = info
            if info["state"] == "ok":
                if info["fixed"] != q["wow"] or (
                    info["original"] and not info["revised"]
                ):
                    raise ValueError("inconsistent area bounds")
                pool["arms"][k] = [arms(info, h) for h in (-1, 1)]
    return pools


def support(z, pools):
    for tag, q in z["signal"].items():
        rows = z["audit"][tag]["ledger"]
        for key, cut in (("all", ""), ("later", "2023-03")):
            seq = [r for r in rows if r["origin"] >= cut and "n" in r]

            def values(r):
                return pools[r["code"]]["facts"][r["city"]]

            for name, subset in (
                ("consistent", [r for r in seq if values(r)["revised"]]),
                (
                    "changed",
                    [r for r in seq if values(r)["revised"] and not values(r)["fixed"]],
                ),
                (
                    "reversal",
                    [
                        r
                        for r in seq
                        if values(r)["revised"]
                        and values(r)["direct"] * values(r)["published"] < 0
                    ],
                ),
            ):
                q[key][name] = [
                    len(subset),
                    sum(r["net"] == 1 for r in subset),
                    sum(r["adverse"] == 1 for r in subset),
                ]
