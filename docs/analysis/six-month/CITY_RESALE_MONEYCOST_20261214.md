# 资金成本抓到了早期反转，却把 2023 年的改善当成普涨

2026-12-14 · [约定](CITY_RESALE_MONEYCOST_PROTOCOL_20261214.md) · [取数](../../../scripts/analysis/run_city_resale_moneycost_source.py) · [模型](../../../scripts/analysis/city_resale_moneycost.py) · [回放](../../../scripts/analysis/run_city_resale_moneycost.py)

从央行 178 份同月原报补取同业拆借、质押式回购月加权平均利率 356 个值，逐项核对标题和正文。
兼容[两项利率合写](https://www.pbc.gov.cn/diaochatongjisi/116219/116225/2807848/index.html)、
[同表另有企业贷款利率](https://www.pbc.gov.cn/diaochatongjisi/116219/116225/d3af357ad35b4fb78426c435987af0aa/index.html)
和[回购正文写作“加权均利率”](https://www.pbc.gov.cn/diaochatongjisi/116219/116225/2025121217132789688/index.html)。
保留原始小数位。按原文精度一侧各挪半格，三个月等权均值同比均降、且新房和二手房均是加速城多于减速城，才报涨；
反向才报跌。价格比较用前后三个月环比各自连乘的舍入区间。

|主 52，反对市场方向|发出 初 / 更|救回 初 / 更|误改 初 / 更|漏报 初 / 更|按半年间隔净增 初 / 更|
|---|---:|---:|---:|---:|---:|
|相对已知半年|37 / 37|14 / 12|22 / 25|13 / 12|−1 / −7|
|相对 A|29 / 30|6 / 5|22 / 25|7 / 6|−7 / −9|

初判另有一次市场打平。主组相对 A，2014 年初的反转认出 3/5、3/4，2015 年春 3/4、2/3，
2019 年秋和 2021 年初夏两个时钟都各 0/2。另 16 城相对 A 救 8 误 18、救 8 误 20。
不要求价格确认、只用利率同比，主组相对 A 的市场净增为 −54 / −60。

|本城二手同步才改|初判救 / 误|更新救 / 误|近 70 月净增 初 / 更|同月同向等额期望净增 初 / 更|MAE 变化 初 / 更（百分点）|
|---|---:|---:|---:|---:|---:|
|主 52|36 / 187|46 / 188|−134 / −122|−167.36 / −177.35|+0.006080 / +0.005551|
|四城|4 / 18|4 / 18|−11 / −10|−15.00 / −15.17|+0.010387 / +0.009900|
|外十二|7 / 54|11 / 54|−47 / −41|−50.31 / −52.32|+0.010525 / +0.009356|
|简化同城|67 / 106|61 / 99|−41 / −29|−90.51 / −96.72|−0.000233 / −0.000155|
|另 16|24 / 29|24 / 31|−3 / −9|−20.12 / −24.88|+0.000572 / −0.000123|

四城由 A 的 565 / 575 降至 551 / 561（各 700），覆盖未变。主组去 2018 年仍为 −147 / −141。
仅 2023 年四个相邻起点就净 −99 / −93。**本城筛选比同月等额盲选少错，但不够抵消市场择时损失。**
不采用，保留修订 N。未动冻结留出和已发预测。

独立用 lxml 按利率上下文核对原件和时间，以分数重算同比和季比、枚举最坏价格端点、重建两时钟五组
全期和近期各臂得分、覆盖、幅度、市场净增与同月期望；297 项输入、598 项代码一致。
实际提取时间 2026-12-14 16:35:07 +08:00，历史实际可用窗口为零，公开日回放不是前瞻。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_moneycost_source --cache $pbc --output artifacts/analysis/city-resale-moneycost-source-repeat.json
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_moneycost --output artifacts/analysis/city-resale-moneycost-repeat.json
```

city-resale-moneycost-source-20261214-v1.json SHA-256：`096c8243dc09632bd5cc7b9b011c8b121b8ae783eafe3fd77f035fa178f2eca4`。
city-resale-moneycost-20261214-v1.json SHA-256：`8d5b213415dfe9feb1442080715fa6ace740559253889a4e7c8fc1f2fcaaeccc`。
