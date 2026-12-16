# 先公布的房租没能辨别北京、深圳反弹

2026-12-15 · [约定](CITY_RESALE_RENTCPI_PROTOCOL_20261215.md) · [逐月原表索引](CITY_RESALE_RENTCPI_SOURCES_20261215.csv) · [取列](../../../scripts/analysis/city_resale_rentcpi_source.py) · [信号](../../../scripts/analysis/city_resale_rentcpi.py) · [回放](../../../scripts/analysis/run_city_resale_rentcpi.py)

国家统计局全国 CPI 的“租赁房房租”不同于[房源挂牌报价](CITY_RENT_PRESSURE_20261213.md)。
从 2021-12 至 2026-11 连续 60 期取房租、服务的环比和同比，共 240 格。
CSV 数值单位 0.1 个百分点。全国数不是本城租金；房租与服务不是两份独立证据。

## 谁先公布

- 签发日严格之前必须能看到上月 CPI。按原公告与网址较晚日，2023-02-03 统一迁站用公告日；
  对 13 期迁站记录另按网址日期收紧。2022-01 至 2026-04 的 52 个起点，初判可见 41 次，
  首次更新可见 50 次。不能因有 60 份表就把尚无半年结果的月份计入。
- [2023 年 1 月](https://www.stats.gov.cn/sj/zxfb/202302/t20230220_1913661.html)公告 2 月 10 日，
  网址 20 日；[2024 年 2 月](https://www.stats.gov.cn/sj/zxfb/202403/t20240321_1948077.html)公告 3 月 9 日，
  网址 21 日，连更新也不使用。原件实收为北京时间 2026-12-15 08:49:03 至 08:50:43。
- 房租环比、同比同向且均比服务沿该方向超过一格，本城二手同比同向而 L 反向，P 改报 −L/2。
  只出现在 [2026 年 1 月 CPI](https://www.stats.gov.cn/sj/zxfb/202602/t20260211_1962588.html)对应的
  2 月起点。房租环比 −0.1%、同比 −0.4%，服务 +0.2%、+0.1%，北京、深圳半年却涨 1.10%、1.91%。
  全属基期轮换后同一次信号。含迁站限制的 T 结果相同。

|初判 / 更新|L → P 命中|P 的 MAE，百分点|不比服务净增|只看房租同比净增|
|---|---:|---:|---:|---:|
|四城 / 700|576 → 575 / 592 → 591|2.59245 / 2.43152|−5 / −7|−11 / −15|
|主 52 / 8,112|6,674 → 6,672 / 6,785 → 6,783|2.03852 / 1.92754|−24 / −23|−50 / −81|
|另 16 / 2,496|1,994 → 1,994 / 2,042 → 2,042|2.13578 / 2.01368|+9 / −3|+28 / +2|

固定两份 CPI 同时可用的 41 个初判，主组仅提前一月的 P 救 0 误 2，仅按与房价同月 CPI 的 H 救 1 误 2。
更新信息月相同，动作完全相同。所有分母及方向覆盖不变。**不因发布得更早就采纳。**
下一步[核对同比变化和可救上限](CITY_RESALE_RENTTURN_20261215.md)。

独立以 lxml 和 Decimal 重读所有原件、复核日期与摘要，再重算逐笔时钟、六种决策、半年目标、
同组配对和压力，检查 441 个输入、190 项来源、883 项代码。仅历史公开日回放，前瞻准确率为空，
冻结留出和实发不变。原件目录按 YYYY-MM.html 和 YYYY-MM.json 配对，后者含 url、retrieved_at、sha256。

```powershell
venv/Scripts/python -B -m scripts.analysis.city_resale_rentcpi_source --copies $copies
venv/Scripts/python -B -m scripts.analysis.run_city_resale_rentcpi --output artifacts/analysis/city-resale-rentcpi-repeat.json
```
摘录 SHA-256 `5b8b89a08e85d362a5316f6c762eb68c1aa7dcce2dd7345938da72edc7b48e52`。
回执 SHA-256 `741590242ac53bb42796c7edf289cf3e7b7bf6a0f4f0730d9ee0cd976f65c993`。复跑换新名。
