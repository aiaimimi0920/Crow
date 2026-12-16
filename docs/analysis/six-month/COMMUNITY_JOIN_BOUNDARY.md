# 小区连接边界与受限合成复现

原始复现日期：2026-11-19。下文先保留当时发现，2026-12-11 的运行时门禁见末节。

## 当前实现与保护

`contracts.Transaction.group` 为 `(city, district, community)`；`dataset.build_examples`
按该键同时归集输入及普通成交标签。README 的规范输入示例要求 community 为已核小区 ID，
但当时这一要求只是接入责任，不是程序已认证的事实。

`aggregate.aggregate_archives` 的原始法拍小区月聚合也按城市、区、小区文本分组，输出已有
`location_resolution=raw_community_or_locality_unverified` 标记。
因此它仅是未核地段/小区名称桶，不能直接充当可跨来源连接的已核小区实体。

现有保护：不同区不共组；若“一期/二期”等完整保留在 community 中，不同字符串不共组。
没有模糊匹配、最近邻强配或自动去掉分期的逻辑。缺失户型或用途不因此新增阻塞条件。

## 已确认缺口及复现

在现有 venv 中执行纯内存合成输入，使用 Transaction.from_dict；未拟合或读取真实记录。
两条拍品分别有独立 record_id/property_id，均为武汉/洪山区/合成花园：

- A：address=甲路1号，phase=一期。
- B：address=乙路99号，phase=二期。

断言 A.group == B.group 通过。from_dict 不保留额外 address/phase 字段，不能察觉二者差异。
对照断言：改为江岸区则键不同；改 community=合成花园二期则键不同，均通过。

这证明同城同区裸同名可能混入不同地址或分期，并非证明真实归档已发生某一宗误配。
原始字段本身省略分期时，仅“精确同名”也不足以认证同小区。property_id 区分资产事件，
不能解决小区聚合身份歧义。不得宣称已有完整同名异址保护。

## 本轮处置与后续接入门槛

保留现有未核法拍聚合及合成端到端流程，不扩大采集，不增加必需户型字段，不改冻结八城。
尚未接入真实普通成交标签，不因新论文解封留出城或拟合无标签数据。

真实跨源标签接入前，需由分析侧提供可追溯、预先冻结的小区映射：原始名称、地址/分期线索、
来源标识、规范小区键、证据与核实状态。地址是核验线索，不是要求整栋/单元完整地址逐字相等；
必须说明连接层级，防止把同小区不同楼栋误拆或同名不同项目误并。
仅地址相近也不足以确认同小区。有证据冲突时拒配；无可靠身份依据时保留未匹配状态，不自动做最近邻、别名合并或补造 ID。
2026-11-19 时尚未实现映射器或运行时门禁；后续实现范围见下节，程序仍不独立认证外部证据。

## 论文证据边界

Qu/Huang (2024)，DOI https://doi.org/10.1016/j.habitatint.2024.103053 。
研究负责人本轮核验 §4.1：使用完整地址制作同小区配对键；该研究不是六个月预测，未发现逐笔下载。
本轮工程审阅未再次阅读全文，不将这一方法证据升级为论文数据可用、Crow 匹配正确或法拍领先证据。
其对本项目的启示是“身份连接须有地址层面的依据”，不是照搬未核公式或使用未知许可数据。

## 已实现：核验映射输入门禁（2026-12-11）

`community_mapping.py` 在 `inputs.load_transactions` 中统一处理输入，因此
`train`、`predict`、`evaluate` 都在建特征、拟合或评分前执行相同的身份校验。
`aggregate` / `current-input` 仍是未核实地段聚合或预览，不因此升级成训练数据。

- 真实记录必须使用下述版本封装；旧数组只兼容明确 `synthetic=true` 的合成数据。
- selector 精确包含 source/city/district/community，以及可选 address/phase/source_community_id；
  所有已提供线索均参与匹配，缺失与空值归为空。仅去首尾空白、兼容城市名末尾“市”，不改写地址、别名或分期。
- 每条映射必须有地址或来源原生小区 ID，只有裸名称或分期不够。
  `review_status=verified`、`match_level=community`、证据引用和连接说明均不可缺。
- 不同源名称或同小区不同楼栋可各用一条显式映射连接同一规范 community_id，
  但必须说明社区层级依据；同名异址/不同项目使用不同 ID。程序不自动认证这一判断。
- 重复 selector、同一规范 ID 跨城市/区、未核验项、未知 selector 字段或无精确命中的记录整批拒收。
  不静默丢掉坏行后训练，也不要求补采户型。
- 最终 available_at 取原始可得日与身份依据可得日的较晚值。先校验原始记录，不能借映射修复
  “可得日早于交易日”等错误。证据可得日不能晚于映射冻结日。
- frozen_at 是人工冻结声明，不是历史发布时间或可信时间戳；程序不读取或下载 evidence_ref，
  不验证外部证据真实性。历史证据必须由操作者核查，不得用当前地址认定倒填旧时期。
- 输入 SHA-256 覆盖整个封装（包括原始身份线索、完整映射和交易），模型与预测回执沿用该哈希。
  这用于复现，不是防篡改签名或证明映射在评分前已冻结；最终留出仍须独立预登记及既有唯一回执门禁。

### 输入示例

以下全部是**合成格式示例**，单条记录不足以训练。地址只用于映射，不作模型数值特征。

```json
{
  "schema_version": "crow-six-month-curated-v1",
  "community_mapping": {
    "version": "crow-community-map-v1",
    "frozen_at": "2023-07-01",
    "entries": [{
      "selector": {
        "source": "synthetic-auction-snapshot",
        "city": "武汉", "district": "洪山区", "community": "合成花园",
        "address": "甲路1号", "phase": "一期"
      },
      "community_id": "synthetic:community:一期",
      "match_level": "community",
      "review_status": "verified",
      "evidence_ref": "synthetic-fixture-only:一期",
      "evidence_available_at": "2022-01-01",
      "resolution_note": "合成夹具：一期与乙路的二期不是同一预测单元。"
    }]
  },
  "transactions": [{
    "record_id": "synthetic:auction:001", "property_id": "synthetic:asset:001",
    "kind": "auction", "source": "synthetic-auction-snapshot",
    "city": "武汉", "district": "洪山区", "community": "合成花园",
    "address": "甲路1号", "phase": "一期",
    "traded_at": "2022-02-02", "available_at": "2022-02-03",
    "unit_price": 8000, "sold": true, "synthetic": true
  }]
}
```

### 迁移与回退边界

所有输入只读，原文件不重写、不移动。将**已经人工核验**的真实数据和映射写入独立的新封装文件，
再把该新文件交给原有 CLI；不得自动给旧数据补 `verified`、地址、资产 ID 或历史可得日。
没有证据的旧数据继续只读聚合，不进入模型。旧合成数组、ridge JSON 模型格式和 CLI 参数保持兼容。
回退到此前读取器时保留新旧输入及模型/回执文件；旧读取器不认识新封装，必须显式选择旧格式输入，
不能把新封装自动拆成失去身份保护的真实数组继续训练。

本片没有新增真实成交标签或真实映射表，也没有真实训练、准确率评分或最终留出测试。
物理资产去重、交易是否实际履约、标签语义和历史可得性仍需各自的真实证据。
