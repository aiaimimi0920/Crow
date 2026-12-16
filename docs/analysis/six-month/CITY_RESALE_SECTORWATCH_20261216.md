# 房地产被点名收缩，房贷利率也刚转升：半年预警能提高多少？

2026-12-16，接[两版共同错误](CITY_RESALE_DEMAND35_20261216.md)。**作为研究候选保留，不替换实发 J。** 新的改跌信号与原有改涨信号组合，历史四城初判 / 更新从 SYNTHFOLD 的 604 / 617 提高到 **605 / 618**，覆盖不变，MAE 同降。可是新增收益只来自 2021-06，且设计前已知道当月错例。跨城有响应，跨周期没有复现。以下均为事后研究，非独立新时期验收。

## 同起点回放

北京、武汉、温州、宜昌，2011-10 至 2026-04 共 175 个起点。初判 t 月 12 日见价至 t−2，更新在 t−1 首次价表发布后，均预测 t+1…6 二手住宅环比连乘。两版不可相加。另两组各取后 156 月。缺资料不改，未报方向不剔分母；方向覆盖保持四城 694 / 695、余 48 各 7483、另 16 各 2495。

|方案|四城命中，各 700|末 70 月，各 280|四城 MAE，百分点|余 48，各 7488|简化 16，各 2496|
|---|---:|---:|---:|---:|---:|
|J|579 / 594|265 / 265|2.577755 / 2.419013|6162 / 6257|2071 / 2092|
|DIPCAP|602 / 615|271 / 272|2.536671 / 2.378870|6242 / 6335|2089 / 2108|
|[SYNTHFOLD](CITY_RESALE_SYNTHGAP_20261216.md) 只改涨|604 / 617|273 / 274|2.529309 / 2.378215|6240 / 6333|2088 / 2107|
|[SECTORWATCH](CITY_RESALE_SECTORWATCH_PROTOCOL_20261216.md) 行业警示|598 / 610|267 / 267|2.553424 / 2.395998|6185 / 6273|2067 / 2088|
|[SECTORRATE](CITY_RESALE_SECTORRATE_PROTOCOL_20261216.md) 行业警示加房贷转升|603 / 616|272 / 273|2.529122 / 2.371054|6265 / 6357|2100 / 2119|
|[SECTORJOINT](CITY_RESALE_SECTORJOINT_PROTOCOL_20261216.md) 合并两个方向|605 / 618|274 / 275|2.521760 / 2.370398|6263 / 6355|2099 / 2118|

## 1. 原报披露的是哪些行业，不是房价指数

[取数程序](../../../scripts/analysis/city_sector_source.py)与[逐份指纹](nbs-sector-20261216.csv)按统计月、版本关联[中文目录](CITY_PMI_SOURCES_20261213.csv)与[第二目录](CITY_PMI_DATED_SOURCES_20261213.csv)。2018-01 至 2026-03 共 99 份中文原报或转载；前 61 个月另核 55 份国家统计局英文稿和 6 份中文发布页，两路对房地产收缩的点名完全一致。66 个月明确说低于临界点或处于收缩区间，33 个月没点名。**未点名是未知，不代表扩张。** 这些是同一调查的多份发布记录，不是 160 次独立调查。

- 最新两份分别为 t−1、t−2，均须在签发日前可见。主对照取两路标注日和网址日晚者，原路 2023-02-03 批量迁站按公告日、仍要求另一路可见。仅原路且迁站按公告时各 97 期；两路合核为 94 / 96 期。初判少 2018-10、2019-05 和 06，更新少 2019-05。单看原路且连迁站也取较晚日仅各 39 期。
- [2020-07 中文](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1900804.html)与[英文](https://www.stats.gov.cn/english/PressRelease/202007/t20200731_1779910.html)在 08-03 满足两路；[2021-05 中文](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1901116.html)与[英文](https://www.stats.gov.cn/english/PressRelease/202106/t20210601_1818052.html)在 06-01 满足。新取文件均于 2026-12-16 实际获取，不能证明过去网页版本不变。冻结留出未打开，实际取得时钟没有成熟窗口，historical_vintage_verified=false，verified_forecast_accuracy=null。

## 2. 能抓住误报，不等于应该整月改判

[第一轮](../../../scripts/analysis/city_resale_sectorwatch.py)要求前一期未点名、最新一期明确点名房地产收缩，且服务业新订单指数超过 50（非房地产订单）。将 DIPCAP 报涨改为跌，幅度减半。命中三处已知共同误报，四城初判却只改对 5、改错 9，更新改对 5、改错 10。2020-08 宜昌救回一次，同时误改北京、武汉、温州。2020-12 三次误改。2021-06 救回武汉和温州，误改北京。以下是七个月各组净增，含无原报涨时的零。

|起点|四城|余 48|简化 16|
|---|---:|---:|---:|
|2018-08|0 / 0|−36 / −36|−10 / −10|
|2020-08|−2 / −2|−19 / −23|−8 / −9|
|2020-12|−3 / −3|−25 / −23|−14 / −12|
|2021-06|+1 / +1|+23 / +22|+11 / +11|
|2022-07|0 / −1|+1 / 0|0 / −1|
|2023-02|0 / 0|−1 / −2|−1 / 0|
|2023-05|0 / 0|0 / 0|0 / +1|

同年等额随机选月的四城期望净增为 −9.19 / −9.68；年内循环平移整组警示，达到或超过实测的占 1.02% / 2.00%。但**不改判**比它们都好。即便事后任选每个月是否把当月四城全部报涨改跌，上限也仅 +1 / +2。不能从相对随机选月的优势推断适合交易。

## 3. 利率交叉核验与反证

[第二轮](../../../scripts/analysis/city_resale_sectorrate.py)再要求[央行房贷利率](CITY_RESALE_MORTGAGECOST_20261215.md)季比由上升不超过 1 bp 变为上升超过 1 bp。三份连续报告须先于签发，最新季末距起点不超过五个月。2020Q3、Q4、2021Q1 分别 5.36%、5.34%、5.37%，末份 2021-05-11 已可见。与点名重合只剩 2021-06，早于 06-12 初判、06-17 更新。否决原报涨共四城 3 / 3 次、余 48 组 33 / 32 次、简化组 13 / 13 次，逐月向不利方向移动半格后仍净 +1 / +1、+19 / +18、+7 / +7。

- 2021-06 若同幅但不翻向，四城 MAE 为 2.531411 / 2.373343，高于翻向的 2.529122 / 2.371054。若只要求利率季比上升而不要求刚转升，四城净增仍是 +1 / +1，但余 48 降到 −13 / −14，简化组仅 +1 / +1。
- 同年平移，2021 年 12 个月只有一个月达到这次结果；移动半年窗口、删除任一所用季报或排除已知错例后增益全部归零。只用原路含迁站日，第二轮信号没有触发，不能当作成功复现。
- 取消行业条件，把每次利率刚转升后的第二个可见签发月机械改跌：四城 2012Q4、2017Q1、2019Q3、2021Q1 分别净 −3、−3、−1、+1，两版一致。若改为首次可见就否决，四城四次均负。2018 年前没有本批行业时间轴，不能说当时行业条件不成立。

## 4. 合并之后的证据边界

[组合](../../../scripts/analysis/city_resale_sectorjoint.py)仅在 DIPCAP 原报跌时用 SYNTHFOLD、原报涨时用 SECTORRATE，不允许互相覆盖。四城每版只动 5 行，4 对 1 错。相对 DIPCAP 全期三组方向、MAE 均改善；相对仅用 SECTORRATE，四城多对两次来自北京，另两组各少对 2、1 次。

- 相对 J 的 24 月同步循环区块 4,000 次，四城初判 / 更新命中率差的 95% 区间分别 +0.71…+7.86、+0.71…+6.86 个百分点；相对 DIPCAP 则为 0…+1.14、0…+1.00。六种每半年取一月的相位有四种净增为零。区间均未校正多次研究选择。
- 去掉 2020-08 和 2021-06，再相对 DIPCAP，四城 +2 / +2，余 48 −2 / −2，简化 16 −1 / −1。2022 年起四城 208 / 208 两版全部命中，外组却分别净 −1 / −1、0 / 0；且四城只有 3 个不同错例，不能外推。去掉贡献最大的连续 24 起点，四城只剩 0 / +1。
- 下一步应核实 2017 年及更早的房地产行业点名与当期日期，或另找重复出现的信贷收紧周期。不能按 2021-06 的赢家改阈值、把同一月份的不同城市当独立行情，也不宜直接发布该组合。

## 复算

需要封存上游回执。原件目录由 CROW_SECTOR_CACHE 指定，含 160 组 HTML 与同名 JSON（url、taken_at、sha256）；原件取数和检查另需 lxml。第二路以 copy-YYYY-MM.html 命名，中文页用来源文件名，两份 index.shtml 转载用 YYYY-MM.html。重跑时换未占用文件名。独立程序分别核对[原件及年内平移](../../../tests/analysis/test_city_resale_sectorwatch_replay.py)、[季报链和延迟](../../../tests/analysis/test_city_resale_sectorrate_replay.py)、[联合决策与抽样](../../../tests/analysis/test_city_resale_sectorjoint_replay.py)。

```powershell
venv/Scripts/python -B -m scripts.analysis.city_sector_source --cache $env:CROW_SECTOR_CACHE --output artifacts/analysis/nbs-sector-repeat.csv
venv/Scripts/python -B -m scripts.analysis.run_city_resale_sectorwatch --output artifacts/analysis/city-resale-sectorwatch-repeat.json
venv/Scripts/python -B -m scripts.analysis.run_city_resale_sectorrate --output artifacts/analysis/city-resale-sectorrate-repeat.json
venv/Scripts/python -B -m scripts.analysis.run_city_resale_sectorjoint --output artifacts/analysis/city-resale-sectorjoint-repeat.json
venv/Scripts/python -B -m pytest -q tests/analysis/test_city_resale_sectorwatch.py tests/analysis/test_city_resale_sectorwatch_replay.py tests/analysis/test_city_resale_sectorrate.py tests/analysis/test_city_resale_sectorrate_replay.py tests/analysis/test_city_resale_sectorjoint.py tests/analysis/test_city_resale_sectorjoint_replay.py
```

SHA-256：

- nbs-sector-20261216.csv：864ec919dafc4225dbec46b31b4b11ca0a5cfe8fa2e9ed120e5bb4778825c881
- city-resale-sectorwatch-20261216-v1.json：8c226c74dda3fa358c9907cb3bb097e9019b658497dea27e16cc94f0a1ca88d0
- city-resale-sectorrate-20261216-v1.json：de059442324d82c824b24e9d5e707a926e440079f57b1bb67ff1479aeb3cc9a4
- city-resale-sectorjoint-20261216-v1.json：c7734a8b0df8750a5ece15dfe323f3aace6c37a69fdffd873bcf81ebe21ea089
