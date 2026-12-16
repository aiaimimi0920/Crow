# 去化变快不等于当月热销，二手房改判和缩幅均未获益

2026-12-14 · [回放约定](CITY_RESALE_DEMANDCLOCK_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_demandclock.py) · [入口](../../../scripts/analysis/run_city_resale_demandclock.py)

继承[同版新房成交面积](CITY_RESALE_MONTHPAIR_20261214.md)，另取[52 份中银 PDF](CITY_RESALE_MONTHLY_SOURCES_20261214.json)
中的新房库存面积和去化月数。按 I/T 推算的速度可能对应滚动均值，不把它当作当月真实成交。
比较两个比率区间时按印出末位半格计，边界相接不判高低。

- [提取入口](../../../scripts/analysis/run_city_resale_demandclock_source.py)找到 26 份标准表。
  [2024 年 1 月报告第 9 页](https://pdf.dfcfw.com/pdf/H3_AP202402201622410156_1.pdf)表头仍为 2023 年 12 月，
  北京 2517 万平、26.0 月及深圳 929、29.3 均与[前表第 12 页](https://pdf.dfcfw.com/pdf/H3_AP202401251618102262_1.pdf)相同。
  只认原期，不作一月数据。其余 25 份中 2 行不全，149 行六个字段双解析一致。
  剔除缺创建戳的一份，余 143 行，同版有合格新房成交面积和增速的 125 行。
- 99 个同商相邻月，库存水平全部能与印出环比相容，去化期有两例不相容：
  韶关 [48.2](https://pdf.dfcfw.com/pdf/H3_AP202410311640634109_1.pdf) →
  [42.5](https://pdf.dfcfw.com/pdf/H3_AP202411211641015319_1.pdf) 月，后表环比 −7.7%；
  [31.1](https://pdf.dfcfw.com/pdf/H3_AP202509251750364967_1.pdf) →
  [30.9](https://pdf.dfcfw.com/pdf/H3_AP202510221766797551_1.pdf) 月，后表 −4%。不把跨版复原当作同版变化，不据此删样。

## 按相同的 t−2 信息检验两次出判

主 52 城北京、深圳、福州各 20 次、韶关 21 次，共 81 次。去化缩短 38 次中，
推算速度升 34 次仅 3 次半年实涨；速度降 1 次实跌，另 3 次速度不定有 1 次实涨。
全部 81 次中，推算速度和当月新房成交环比 **24 次严格反向**，9 次速度不定。
另 16 城中的杭州、宁波 44 行，20 次严格反向。不是新房挂牌或二手卖家行为的直接证据。

- 仅去化缩短就改涨，相对 A 初判净 −31、更新 −30。加推算速度环比同比双增各净 −11，
  再要求实际新房成交面积两项都增，7 次均改错。即使只把这 7 次 A 幅度减半，绝对误差合计也多
  3.550 / 4.060 个百分点，差于同月同向等额盲缩的 +1.567 / +1.590。
- B 还要求新房月价上涨，误改 2025-01 深圳、2025-02 福州，主面板 MAE 增加 0.000134 / 0.000342 个百分点。
  四城均未动作，初判 565、更新 575 / 700，不算改善；外十二均净 −2，另 16 城误改 2025-02 宁波。方向覆盖不变。
  **不使用这一规则改方向或缩幅**。独立用十进制区间除法重算速度、相邻月、分组、缩幅和各臂结果及区块；
  272 项输入、554 份代码摘要核对一致。

库存提取时钟 2026-12-14T14:44:11.334739+08:00，回执 city-resale-demandclock-source-20261214-v1.json SHA-256：
`cae7e40cd8bd4d244b6b86c2c071d3852aae93f612351ec0d1f9cda34afcbf25`。与成交表复用原件缓存目录，重取后实际取得时间不同。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_demandclock_source --cache $cache --output artifacts/analysis/city-resale-demandclock-source-20261214-repeat.json
```

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_demandclock --output artifacts/analysis/city-resale-demandclock-20261214-repeat.json
```

回执 city-resale-demandclock-20261214-v1.json SHA-256：`2fc806cdd430820fb4177f2d71cf24ac408261be0db0ed8d60395f94dfe3dd5d`。
