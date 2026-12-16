# 能预告短期价格换向，不等于能预告半年反转

2026-12-15 · [预先口径](CITY_RESALE_ROLLMARGIN_PROTOCOL_20261215.md) · [压力计算](../../../scripts/analysis/city_resale_rollmargin.py) · [入口](../../../scripts/analysis/run_city_resale_rollmargin.py)

**不采用，保留修订 N。** 在连续两月 N、J 方向相同的城月，检查从三月价格中移出最老一个月后是否反向。
考虑舍入误差，再用本城过去十二个月逐一模拟新进入的一个月。至少九种情景都反向才预警（B）。
主 52 城初判 9 次有 8 次预告对了下张表三月方向，更新 10 次有 9 次。**但两版各只改对 4 次半年方向。**

|面板|B 对 J 初判救 / 误|更新救 / 误|初判 / 更新 MAE 变化，百分点|
|---|---:|---:|---:|
|四城|0 / 1|0 / 1|+0.000213 / +0.000213|
|主 52|4 / 5|4 / 6|+0.000016 / +0.000037|
|外十二|0 / 1|0 / 1|+0.000160 / +0.000160|
|简化同城|2 / 3|2 / 3|−0.000119 / −0.000094|
|另 16|2 / 1|2 / 1|+0.000148 / +0.000211|

- 四城两次都是北京同一张 2018-09 价格表，2018-10 更新和 2018-11 初判都提前报跌，但各自半年涨 0.30% 和 0.90%。
  两版命中降至 564、578 / 700，覆盖仍为 694、695。主组近 70 期两版各少对 2 次。
- 不管舍入直接移旧月（P），主组初判 / 更新相对 J 净 −111 / −107；计舍入（R）−50 / −47；
  R 加重复上月压力（H）−36 / −33；R 且末月已反向（L）−35 / −31。

## 为什么连下张价格表也不够

下表只在回放结束后看下期，按本期半年价格结算。稳定池须有 12 个月可见价格。末月 52 行没有下期，不进四格，
照常计入上面的模型分数。反向指与当前 J 相反；下期 N 对应的半年目标已平移一个月。

|假设能事后点出这批并全部改向|主组初判行数 / 净增|更新行数 / 净增|
|---|---:|---:|
|下期三个月累计反向，N 也反向|162 / +2|161 / +21|
|三个月累计反向，N 没反向|599 / −257|582 / −202|
|三个月累计没反向，N 反向|195 / +85|190 / +80|
|两者都没反向|6014 / −4456|6126 / −4728|

照搬下期三个月累计反向，主组净 −255 / −181，四城 −32 / −28。**第三行才是值得继续追踪的前置信息**，
但不能提前读取下月 N，不能把该行报成预测增益。

### 事后补查第三行：到底是哪一步改了方向？

按下一期 U→Q→T→D→Z→X→N 最后改向处归类，没有改向记 U。不是各模块的因果贡献。
195 / 190 行的下期三月累计均与原判同向，无持平。来自 59 / 62 个起点，删掉最有利连续十二月后仍净 +46 / +43。
其中本期 U 已与 N 一致的就有 186 / 182 行，净 +82 / +76，不能靠选择本期 U 替代。

|下期最后改向处|初判行数 / 净增|更新行数 / 净增|各自去最佳连续一年净增|近 70 期净增|
|---|---:|---:|---:|---:|
|Q|93 / +31|94 / +28|+9 / +9|+19 / +15|
|U（没有改向）|65 / +23|60 / +22|+9 / +5|+5 / 0|
|N|24 / +24|24 / +24|0 / 0|0 / 0|

其余 T、Z、X 合计初判 13 行净 +7，更新 12 行净 +6。末层 N 的 24 次全对只有三个起点；不据此选规则。
下一步应查 Q 的组外市场与本地价格条件，区分在本次出判日前能知道的部分与下一张表才能知道的部分。

<details><summary>补查复算（仓库根目录，输出依次为版、层、次数、净增、月数、去最佳一年、近 70 期）</summary>

```python
from collections import defaultdict
from datetime import date
from itertools import pairwise
from math import prod
from scripts.analysis.run_city_resale_rollmargin import (
    PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA, corrected, frozen)
from scripts.analysis.run_city_cycle_stress import join
from scripts.analysis.city_pmi_once import prices
from scripts.analysis.city_resale_rollmargin import replay

doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
for stage, key, rows, _, _ in frozen(doc, proxy, markets, books):
    if key != "joint":
        continue
    seq = replay(rows, books[0])
    raw = {w["origin"]: w["cities"] for w in join(proxy, stage)}
    events = defaultdict(list)
    for i, (w, v) in enumerate(pairwise(seq)):
        m = date.fromisoformat(v["reference_month"]+"-01")
        for k, c in w["cities"].items():
            s = c["forecast_sign"]["N"]
            if not c["eligible"] or v["cities"][k]["forecast_sign"]["N"] != -s:
                continue
            q = prod(prices(books[0], m, k, 3, v["issued_on"])) - 10**9
            if q*s < 0:
                continue
            a, b = (raw[z["origin"]][k]["forecast_sign"] for z in (w,v))
            path = [j for h,j in pairwise("UQTDZXN") if b[h]!=b[j]]
            layer = path[-1] if path else "U"
            gain = -s*c["observed_sign"]
            for group in ("all",layer,"old_agree" if a["U"]==s else "old_dissent",
                          "not_flat" if q else "flat"):
                events[group].append((i,gain))
    for group, vals in events.items():
        net = sum(g for i,g in vals)
        best = max(sum(g for i,g in vals if j<=i<j+12) for j in range(145))
        print(stage,group,len(vals),net,len(set(i for i,g in vals)),net-best,
              sum(g for i,g in vals if i>=86))
```

</details>

独立复核复用冻结上游预测，以分数运算和第九个有序情景重算决策、目标、事后分格、命中、覆盖、
MAE 和区块，校验 373 份输入、114 份来源、750 份代码摘要。补查另算，未用作规则或门槛。
只作历史公开日回放，真实取得时钟准确率仍为 null，冻结城市和实发预测不动。

回执 city-resale-rollmargin-20261215-v1.json SHA-256：`2e9808e549e2b84a23b47f7f4d243479e10d64f0696c7711601bab016496d393`。复算指定空闲路径：

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_rollmargin --output artifacts/analysis/city-resale-rollmargin-20261215-repeat.json
```
