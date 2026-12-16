# 客运相对改善能缩小预警范围，但不能直接改报上涨

2026-12-14 · [回放约定](CITY_RESALE_RIDERSHIP_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_ridership.py) · [入口](../../../scripts/analysis/run_city_resale_ridership.py)

[上轮](CITY_RESALE_HOLDPAIR_20261214.md)最后 32 个月里，34 次漏涨有 33 次原七版初判都未报涨。新查[交通运输部客运统计](https://www.mot.gov.cn/shuju/tongjishuju/chengshikeyun/)，不用[轨道速报](https://www.mot.gov.cn/shuju/fenxigongbao/yunlifenxi/)回填：例如 2026 年 1 月速报标 2 月 13 日，但[页面和图片路径](https://www.mot.gov.cn/shuju/fenxigongbao/yunlifenxi/202606/t20260612_4207416.html)均为 6 月 12 日。

[原件提取](../../../scripts/analysis/run_city_resale_ridership_source.py)从客运统计改革后 2024-02 至 2026-03 的 17 份 PDF 和 7 份 Excel，读取 29 个省级地区与全国的总量、公交和出租汽车年内累计同比。**不是各市独立客流**；只有京津渝是直辖市，其他城市共用所属省份或自治区的信号。同比统一按 0.1 个百分点四舍五入。取目录、正文、文章和附件中较晚日期，严格早于出判，不在年初跨年推算。2024-02 附件 4 月 11 日才可见；2024 全年表 2025-03-26 才发布，不能倒推一月。

## 直接翻向失败

可比较的 19 个起点，三项同比均改善且相对全国改善、超过舍入边界才改涨。初判和更新都只救回 2026-01 起点北京一次，却误改 17 次。按同地区同月合为一票有 12 票，平均净命中 −0.833；仅京津渝 1 救 3 误，其余 0 救 14 误。用单项总量则 4 救 95 误。四城两时钟各救 1 误 1，外十二各净 −6。52 城相对 D 各净 −16 / 8112，MAE 差 +0.00297 / +0.00341 个百分点。简化同城各净 −16、另 16 城各 −3。覆盖不变，不采用。

## 按同一名额看预警

在 D 判跌行中，按三项累计同比相对全国变化的中位数排前四分之一，名额向下取整，交界处并列均分。下表均为初判 / 更新；小数是预期找回数，不是已经命中的判断。

|组别|可比较判跌|其中漏涨|名额|客运|按 D 跌幅浅|同月随机|
|---|---:|---:|---:|---:|---:|---:|
|52 城|983 / 983|23 / 24|244 / 243|10.29 / 10.29|5 / 7|5.71 / 5.93|
|去直辖市|929 / 928|18 / 18|228 / 228|8.39 / 8.39|4 / 6|4.42 / 4.42|
|四城|73 / 74|5 / 6|16 / 17|3.33 / 4.33|1 / 1|1.25 / 1.50|
|外十二|226 / 226|16 / 16|55 / 55|6.58 / 6.58|5 / 6|3.80 / 3.80|
|另 16 城|304 / 304|5 / 5|76 / 76|0 / 0|2 / 2|1.25 / 1.25|

52 城预警有线索，但另 16 城未复现。直辖市单独不足四城，四分之一名额为零，不能据此比较。需查是否同省重复入选和单轮集中。

独立用 lxml、pypdf 版面提取和 Calamine 复核日期、原件 SHA 及全部 2160 个数值；再按整数链和每城并列权重重算方向、覆盖、幅度、分组名额与期望、相位、间隔和区块。238 份输入和 489 份代码哈希一致。
源回执 city-resale-ridership-source-20261214-v1.json（2026-12-14 10:04:58 +08:00），SHA-256 `048452cac6d46c0a48c6890995b9af59998070e075e9edf1a7ef4a48217e6905`。提取缓存按原 URL 文件名存目录前两页、文章和附件，新提取时钟不同，不直接替换锁定输入。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_ridership_source --cache $MOT --output artifacts/analysis/city-resale-ridership-source-20261214-repeat.json
```

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_ridership --output artifacts/analysis/city-resale-ridership-20261214-repeat.json
```

回执 city-resale-ridership-20261214-v1.json SHA-256：`75d9b18a13209f6bbb2d6637d8b51b7a0d7eecdc4e75415dd3d100120c325f0f`。
