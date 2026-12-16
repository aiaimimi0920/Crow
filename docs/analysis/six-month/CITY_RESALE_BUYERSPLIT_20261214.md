# 二手和新房成交同时增加，仍会误报反转

2026-12-14 · [回放约定](CITY_RESALE_BUYERSPLIT_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_buyersplit.py) · [入口](../../../scripts/analysis/run_city_resale_buyersplit.py)

从[150 份国金证券原件](CITY_VOLUME_CHAIN_SOURCES_20261213.csv)重新提取了同周新房成交面积及周同比，核对原件摘要、单位、数据商、列序及[旧二手表](CITY_RESALE_TURNSPAN_20261214.md)。[提取器](../../../scripts/analysis/run_city_resale_buyersplit_source.py)保留 1,159 个新房和二手同城同周配对，PyMuPDF 与 pypdf 对保留的数值完全一致。另有 [2025-08-30 扬州](https://pdf.dfcfw.com/pdf/H3_AP202508301736893716_1.pdf)一行 pypdf 完整、PyMuPDF 年累计尾列只读出 06，按完整行规则未用。

- 41 个[当月锚表](CITY_WEEKLY_TURNOVER_SOURCES_20261213.csv)共 309 个锚城月，完整四周 162、共同三周 79，仅一或两周 68 个不使用。共 241 个可比城月：主 52 城中的北京、青岛、成都各 32，深圳 31、扬州 30、韶关 3；另 16 城中的杭州 32、南宁 31、南京 18。厦门、无锡没有可用窗口。登记口径可能不同，不能解释为真实买家迁移。
- 还核对了[国盛证券 2026W4…13 的十份报告](CITY_RESALE_BUYERSPLIT_LATE_20261214.csv)，报告页 PDF 链接时间均落在 2026-12-10，晚于 2…4 月出判。即使封面及文件修改日较早，也不按目录日补进历史。不能据链接时间推断原报告实际在 12 月首发。

**共同回暖没有补足新增需求的证据。** 同一组周内二手与新房面积都同比增长，且二手增幅更高的 25 行，实际半年上涨 4 行。二手增长而新房下降 56 行，实涨 19 行，直接筛到原判跌的上行和名单后，初判只剩 4 / 24、更新 4 / 23。全体实涨率不是纠错成功率。

|同时增长且二手更强，名单内相对 A|初判救 / 误|更新救 / 误|
|---|---:|---:|
|四城|0 / 4|1 / 3|
|外十二|2 / 6|2 / 6|
|主 52 城|2 / 13|3 / 12|
|简化同城|4 / 13|4 / 11|
|另 16 城|0 / 5|0 / 4|

52 城同月等数盲选净期望 −11.67 / −8.67，实际 −11 / −9；仅修正深圳 2024-09、11 和更新北京 2024-09，去京深均净 −7，原分母和方向覆盖不变，MAE 增加 0.000129 / 0.000400 个百分点。不限名单净 −18 / −16。**不采用。**

原件回执 `city-resale-buyersplit-source-20261214-v1.json` SHA-256：`14b9e03906159e2b701495678789d7768e0a9ea6a74278a9e698340f00ed1a60`，取数 2026-12-14T11:18:08.557769+08:00。以 `H3_编号_1.pdf` 命名的原件目录为 `$cache`，安装 PyMuPDF 后可重取；新时间不替换原回执。独立以全部舍入端点重算两类合计、周组、各臂结果、分层、间隔与区块，258 项输入、527 项代码一致。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_buyersplit_source --cache $cache --output artifacts/analysis/city-resale-buyersplit-source-20261214-repeat.json
```

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_buyersplit --output artifacts/analysis/city-resale-buyersplit-20261214-repeat.json
```

回执 city-resale-buyersplit-20261214-v1.json SHA-256：`cc23f958dd994d1118a107a4150f151a93df1cd5fdb476e5233edfac5a156d26`。
