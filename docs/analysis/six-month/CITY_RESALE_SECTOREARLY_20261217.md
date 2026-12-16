# 房贷转升时，能否把连续收缩当成新的下跌预警？

2026-12-17。**不能。** 四城初判和更新各少判对 6 次，另两组也下降；原来的“重新点名”规则也仍只有 2021 年 6 月一个月提供正收益。保留 J，不启用这两种改跌规则。

## 早期证据

按[核验协议](CITY_RESALE_SECTOREARLY_PROTOCOL_20261217.md)重建[上一轮](CITY_RESALE_SECTORWATCH_20261216.md)房贷利率刚转升的四个季度。每季只看连续三季报告均早于签发、最近季末距起点最多五个月的窗口。初判 11 个、更新 12 个，不当作 23 次独立事件。区别在于 2017 年 5 月只有更新时已经见到一季度利率。

[八份国家统计局原页的日期及指纹](nbs-sector-early-20261217.csv)中，七份有正文：

- [2017-03](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899461.html)、[04](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899498.html)、[05](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899529.html)、[06](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899564.html) 的商务活动段连续点名房地产低于临界点。服务业新订单分别 51.7、49.7、50.3、50.7。6 月及 7 月签发前，服务业订单已高于 50，但房地产并非重新被点名。
- [2012-12](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898247.html) 原页有标题、公告日，正文显示“无内容”。[2013-01](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898261.html) 说房地产等行业企业业务总量减少，没有明说商务活动指数低于临界点。服务业新订单为 53.0。两者均不能填成“未点名”。
- [2013-02](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898267.html) 和 [03](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898278.html) 均未在商务活动段点名房地产。两期提及的房地产新订单分别低于、高于临界点，不能混进商务活动。未点名不代表扩张。

只在敏感性分析中按早期公告日和 2018 年起双路日期较晚者的原规则分别回放。早期没有取得第二份可定年的同文，不能补入双路主时间轴。若坚持按中文原网址迁站日延后，四轮均无连续两期可用。八份均在 2026-12-17 实际取得；不推断历史版本未变。

## 同一批起点，改跌的代价

初判为 t 月 12 日见价到 t−2，更新为 t−1 价表发布后。目标均为 t+1 至 t+6 二手住宅环比连乘。原报涨才改为 −DIPCAP/2，要求房贷刚转升、当期服务业新订单 > 50 且商务活动段点名房地产收缩。P 还要求前一期未点名；W 不要求。资料不完整就保留基线。下表是相对 DIPCAP 的命中次数差，初判 / 更新分列，覆盖不变。

|规则及贡献|四城，各 700|余 48，各 7488|另 16，各 2496|
|---|---:|---:|---:|
|P，仅 2021-06|+1 / +1|+23 / +22|+11 / +11|
|W 新增 2017-06、07|−5 / −6|−65 / −67|−22 / −22|
|W 新增 2019-12|−2 / −1|−11 / −14|−12 / −11|
|W 合计|−6 / −6|−53 / −59|−23 / −22|

W 四城每版改动 12 次，命中 596 / 609，MAE 从 2.536671 / 2.378870 升至 2.542322 / 2.391984 个百分点。覆盖仍为 694 / 695，外组分别 7483 / 7483、2495 / 2495。不同城市对同一个月份的响应不是独立周期。

## 缺失证据会翻转判断吗？

把 2012-12 是否点名、2013-01 定性描述是否算点名各设两种可能，四种情景均跨月、两版、跨城共用。只有前否后是时 P 在 2013-02 额外触发：两版各把三次正确报涨改错。2013-03 虽缺上期明确口径，但当期未点名，四种情景都不触发。另两组从 2013-05 起计，不受影响。

|四城假设|P 相对 DIPCAP|P 加原改涨，命中|组合 MAE，百分点|
|---|---:|---:|---:|
|前否后是|−2 / −2|602 / 615|2.526913 / 2.379012|
|其余三种，或资料不足不动作|+1 / +1|605 / 618|2.521760 / 2.370398|

这是缺报和口径不确定性的**情景范围**，不是置信区间，也不是各情景等概率。即使按有利情景，去掉 2021Q1 这一轮房贷报告后，P 也没有额外收益。没有打开冻结留出；历史回放不是前瞻验收，真实取得时钟没有成熟窗口，verified_forecast_accuracy=null。

## 复算

[程序](../../../scripts/analysis/city_resale_sectorearly.py)使用[封存输入](../../../scripts/analysis/run_city_resale_sectorearly.py)，需要上游回执。设置 CROW_SECTOR_EARLY 指向八组 YYYY-MM.html 与同名 JSON（url、taken_at、sha256），原页检查另需 lxml。[原文与边界检查](../../../tests/analysis/test_city_resale_sectorearly.py)和[独立逐行复算](../../../tests/analysis/test_city_resale_sectorearly_replay.py)分别要求原页、原始 v1 回执；未就绪的相关测试会跳过。复跑输出使用不同空闲文件名。

```powershell
venv/Scripts/python -B -m scripts.analysis.run_city_resale_sectorearly --output artifacts/analysis/city-resale-sectorearly-repeat.json
venv/Scripts/python -B -m pytest -q tests/analysis/test_city_resale_sectorearly.py tests/analysis/test_city_resale_sectorearly_replay.py
```

- nbs-sector-early-20261217.csv SHA-256：44d552e36e7c16197c549d8a41ef9bf78ea1e20719d6b52ae09a77c2da079807
- city-resale-sectorearly-20261217-v1.json SHA-256：ef03edc3eab0d90baef8db750a748c67ceae5ba09cb564382b49f39f1fda110c
