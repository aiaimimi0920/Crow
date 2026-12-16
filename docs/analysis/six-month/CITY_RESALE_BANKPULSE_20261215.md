# 银行家问卷：房企融资需求转弱不代表二手住宅不会反弹

2026-12-15 · [事前约定](CITY_RESALE_BANKPULSE_PROTOCOL_20261215.md) · [22 季来源](CITY_RESALE_BANKPULSE_SOURCES_20261215.csv) · [原件核验](../../../scripts/analysis/city_resale_bankpulse_source.py) · [回放入口](../../../scripts/analysis/run_city_resale_bankpulse.py)

从[中国人民银行调查与分析](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/index.html)
核对 2020Q3 至 2025Q4 银行家问卷 22 份，逐份取当期房地产企业贷款需求指数与贷款总体需求指数。
两者都不是居民按揭或本地成交。按当期与上年同季的原表相减，不用下一份报告的环比倒推。
当房企同比与房企减总体的差值同比都严格反对 L 的新方向，P 才暂缓一次换向，改报 −L/2。

**不采用。** 四城只有北京被触发，三次全部误改。两版各有 42 个起点可比较同比，
来自 15 个当季，不是 42 份独立证据。下面均为这 42 个月内的命中数，初判 / 首次更新。

|面板|分母|N|L|P|P 救回|P 误改|当季首次可用月 P−L|
|---|---:|---:|---:|---:|---:|---:|---:|
|四城|168|152 / 151|162 / 162|161 / 160|0 / 0|1 / 2|0 / 0|
|主 52|2184|2012 / 2016|2034 / 2045|2029 / 2042|5 / 3|10 / 6|−5 / +1|
|外十二|504|423 / 428|434 / 438|432 / 437|2 / 1|4 / 2|−2 / +1|
|另 16|672|590 / 595|590 / 613|590 / 600|0 / 1|0 / 14|0 / +1|

- [2023Q1](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/f9071e84c443415d8d5061bf9be9e918/index.html)
  房企指数升至 55.3%，北京 2023-06 更新被误改涨。
  [2025Q3](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/5878574/index.html)
  降至 41.1%，2025-12 北京两版又被误改跌。两版共用同一未来半年，不能当作两次独立验证。
- 四城全期各 700 行，命中 575 / 590，方向覆盖仍 694 / 695，MAE 2.59319 / 2.43270 个百分点。
  主 52 全期 MAE 虽由 2.03807 / 1.92712 略降至 2.03783 / 1.92698，但方向净 −5 / −3；
  同城隔半年 −4 / −3，去最有利单份报告 −6 / −5。改以末月环比反向作触发会净 −103 / −89。
- [2023Q3](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/5300697/index.html)
  和[2023Q4](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/5300722/index.html)
  的页面日期均为 2024-03-22；2024Q3/Q4、2025Q1/Q2 也分别同日。用当时最新季，不补迟发月份。
  老季仅在真正可见之后才可作同比基期。超过四个月不沿用。

PyMuPDF 逐份提取，另用 lxml 复核日期和附件、PDFium 复核 21 份。[2020Q4](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/542f98b664a942f2a130b33e5be03b8f/index.html)
有跨列重复字形，锁定附件摘要，目读第 2 页房企 51.1%、总体 71.6%。另按季度索引、有理数差分和月价表
独立复核两版所有动作、得分、去报告和间隔。419 个输入、174 项来源、850 项代码。实际取得时间为
北京时间 2026-12-15 07:09:28 至 07:10:00；这只是公开日历史模拟，未改实发或冻结留出。

核验 `python -m scripts.analysis.city_resale_bankpulse_source --copies $copies`，需要归档 HTML、PDF 和取得凭据。
复跑换名 `venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_bankpulse --output artifacts/analysis/city-resale-bankpulse-20261215-repeat.json`。
CSV SHA-256 `360fdb497fed512764c5e6247ab1a03043e09b97c1e59dc31538813ea5b055cd`；
回执 `3d9685d06338c2565a2abbca949945434336679a66ed880a53112a0d6baeb9fc`。
