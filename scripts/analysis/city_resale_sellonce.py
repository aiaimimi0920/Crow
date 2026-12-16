"""Issue on evidence arrival, not on disagreement with a particular price forecast."""

from datetime import date

from src.analysis.six_month.contracts import add_months

from . import run_city_beijing_owner_quote as weekly


def emit(next_date, key, t, side):
    if not side or t < next_date.get(key, t):
        return 0
    next_date[key] = str(add_months(date.fromisoformat(t), 6))
    return side


def combine(news, week):
    if news * week < 0:
        return 0
    return news or week


def prepare(origins, news):
    weeks = weekly.load()
    signals = {}
    next_date = {}
    if origins != sorted(set(origins)):
        raise ValueError("unordered dates")
    for t in origins:
        stories = news.get(t, {}).get("rows", {})
        record = None
        if weekly.START <= t <= weekly.END:
            r = weekly.signal(weeks, date.fromisoformat(t))
            if r["state"] == "proxy":
                if r["actual_available"] or r["proxy_day"] >= t:
                    raise ValueError("unexpected weekly clock")
                record = r
        for k in sorted(stories.keys() | ({"北京"} if record else set())):
            q = stories[k]["signals"][0] if k in stories else 0
            v = 0
            if k == "北京" and record and record["quote"] == record["units"]:
                v = record["quote"]
            if not (v or q):
                continue
            b = combine(q, v)
            sides = [
                emit(next_date, (k, "P"), t, b),
                b,
                emit(next_date, (k, "C"), t, q),
                emit(next_date, (k, "D"), t, v),
            ]
            signals.setdefault(t, {"rows": {}})["rows"][k] = {
                "news": q,
                "weekly": v,
                "signals": sides,
            }
    return signals


def raw(g, signals):
    changes = []
    for w in g["windows"]:
        t = w["origin"]
        r = signals.get(t, {}).get("rows", {}).get("北京")
        if not r or not r["weekly"]:
            continue
        c = w["cities"]["北京"]
        h = c["forecast_sign"]["A"]
        if h * r["weekly"] < 0:
            changes.append([t, r["weekly"] * c["observed_sign"]])
    return changes
