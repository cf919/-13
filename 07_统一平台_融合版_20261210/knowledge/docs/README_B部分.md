# B 部分（S3 / S5 / S6 / S8）交付说明

本交付包保留原有 S3 茶价、S5 气象、S6 新闻政策、S8 POI 数据，并按 2026-11-09 渠道比价新方案接入 C 的 SKU 清单。旧数据作为可复用背景源；新渠道价另存为 `channel_price`，不覆盖或混淆旧 S3 的产地、月度统计和零售快照口径。

## 当前结论

B 的原有采集、断点续跑、限速、原始响应留痕、数据字典和 QA 可继续使用。新增的真实采集日期为 2026-11-11、2026-11-12，均覆盖淘宝、京东、拼多多三个平台。每次 1,047 行，其中 567 行有规格并可折算到 500g；两日去重后仍为 776 个候选 SKU、432 个可折算 SKU、115 个多平台 SKU 和 155 个独立跨平台两两组合。两日组合观测共 310 次，但 11 月 12 日的 1,047 个挂牌价格与前一日全部相同，因此不构成价格变动或趋势证据。接口未返回抖音价格。该结果证明链路已接通，但还没有达到新方案的 4 平台、7 日、至少 300 个独立有效配对组等验收目标。

## 原有 B 数据

截至 2026-11-03 的原有结构化数据：S3/S5/S6/S8 分别为 797 / 3,697 / 1,500 / 1,266 条。S3 混合惠农网产地行情、泉州月度市场统计与电商零售挂牌价，使用 `record_type` 分开；S5 是周边气象站观测，不能表述为茶园网格实测；S8 持久化使用 OSM，1,266 条区域背景 POI 中茶业相关标记为 28 条。

## 新增渠道价数据

- 两个真实采集日分别有 1,047 行；C 的 672 条铁观音候选全部命中，132 条岩茶候选命中 104 条。
- 两日合计 2,094 条观测；跨日去重后为 776 个候选 SKU、432 个可折算 SKU、115 个多平台 SKU、155 个独立 SKU×平台两两组合。逐日配对观测 310 次不能写成 310 个独立组合。
- 每日单价公式核查 567 行、错误 0；每日报价中 480 个报价位规格缺失。两天同一组 1,047 个报价全部没有价格变化，不作为趋势证据。
- 11 月 12 日有 17 行的上游更新时间在 7 日内；仍无两侧均新鲜的配对。接口只返回淘宝、京东、拼多多，没有抖音。
- 价格是第三方聚合页给出的平台挂牌参考价，不是成交价。`salesCount` 无明确统计周期，因此不填 `sales_30d`；`rating_count` 两日合并只有 80/2,094 行非空。佣金、账期和物流数值保持未知，对应状态字段明确标记 `unknown`。

首日记录见 `01_交接说明/B部分_方案调整与数据验收.md`；最新两日对账及 B1–B7 状态见 `01_交接说明/B部分_第二轮整合验收_20261112.md`；逐项自评见 `交付自评说明.md`。C 的第二轮原始交接材料完整保存在 `data/reference/C给B第二轮_20261112/`。

## 复现渠道价采集

```powershell
python 02_脚本/collect_chabijia_candidates.py --query "铁观音" --candidate-file "data/reference/C给B/C铁观音_672.csv" --label tieguanyin --interval 1.7 --capture-date YYYY-MM-DD
python 02_脚本/collect_chabijia_candidates.py --query "岩茶" --candidate-file "data/reference/C给B/C待配对SKU_865.csv" --variety-filter rock_tea --label rock_tea --interval 1.7 --capture-date YYYY-MM-DD
python 02_脚本/build_channel_price_delivery.py
```

每个采集日单独保存，不能回填成未实际采集的历史日期。合并候选表包括缺规格的原始行；真正参与单位价比较应使用 `channel_price_unit_ready_YYYY-MM-DD.csv`。两日合并版独立报告位于 `data/processed/channel_price/channel_price_audit_2026-11-11_2026-11-12.md`。C5v2 和 C8v2 最新表的复跑方法见第二轮验收文档。数值未知的费用字段保持空值并使用 `_status=unknown`，不要填 0。

## 原有 B 采集

```powershell
python 02_脚本/run_sources.py --sources S3,S5,S6,S8
python 02_脚本/run_sources.py --schedule --sources S3,S5,S6,S8
```

## S8 与密钥

持久化 POI 使用 OSM，并保留 ODbL 署名。高德脚本仅作在线预览，不把 API 返回结果写入数据集；在取得书面保存许可前，不将高德 POI 作为持久化交付数据。不要分享 `.env`、Key 或含密钥的配置。
