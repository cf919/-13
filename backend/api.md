# 后端 API 文档（v5 / 2026-11-17 数据）

启动：`python backend/server.py 8083`，页面 `http://127.0.0.1:8083/`，接口前缀 `/api`。
只读接口全部 GET；唯一的写接口是 `POST /api/consumers/prefs`（本地 SQLite，不联网）。

返回统一为 `{"ok": true, "data": ...}`；出错为 `{"ok": false, "error": "..."}` + 4xx/5xx。

## 一、接口一览

| 接口 | 参数 | 说明 |
|---|---|---|
| GET `/api/health` | — | 存活检查，返回 items 数 |
| GET `/api/meta` | — | 数据版本、口径红线、`key_numbers`、接口清单 |
| GET `/api/items` | `variety` `grade` `platform` `q` `max_price` `sort` `limit` `offset` | 商品列表（432 个 SKU），带三平台挂牌价与净价 |
| GET `/api/items/{sku_key}` | — | 单个商品详情，含 `prices` / `net_prices` / `urls` |
| GET `/api/stats` | `variety` `grade` `platform` | 平台均价/中位/最小/最大、价差中位、异常数 |
| GET `/api/history` | `months`（默认 24，最大 120） | 协会月均价序列（元/斤） |
| GET `/api/weather` | `region`（`anxi`/`wuyishan`）`days` | 气象实况（不是预报），只返回有气温的行 |
| GET `/api/regions` | `variety` | 区域先验指数（16 省 × 2 品种） |
| GET `/api/recommend` | `profile` `variety` `grade` | 三画像 × 品种 × 等级的 Top3（渠道×区域） |
| GET `/api/estimate` | `variety` `grade` `spec_g` `quantity_jin` `season` | 参考价区间 + 三平台建议价 + 收入估算 |
| GET `/api/pairs/summary` | — | 配对总数、通过数、落在 7 日序列内的组数 |
| GET `/api/consumers/profile` | — | 真实填写记录的聚合（没有就是 0，不造假） |
| POST `/api/consumers/prefs` | body: `region` `variety` `budget` `crafts` | 记录一次偏好 |

## 二、典型返回

### `/api/items/chabijia:309`

```json
{"ok": true, "data": {
  "sku_key": "chabijia:309", "title": "正宗武夷山肉桂岩茶…500g", "variety": "rock_tea",
  "variety_cn": "岩茶", "grade": "特级", "craft": "浓香型", "pack": "gift_box", "spec_g": 500.0,
  "price_min": 56.8, "price_max": 170.2, "price_med": 154.0, "spread": 3.0,
  "net_opt": 132.97, "net_neutral": 118.5, "net_cons": 99.81,
  "best_platform": "京东", "days": 7, "n_quotes": 3,
  "prices": {"淘宝": 154.0, "京东": 170.2, "拼多多": 56.8},
  "net_prices": {"淘宝": 118.5, "京东": 126.14, "拼多多": 35.73},
  "urls": {"淘宝": "https://…"}
}}
```

### `/api/estimate?variety=铁观音&grade=特级&season=spring`

```json
{"ok": true, "data": {
  "reference_price_per_500g": {"low": 216.74, "mid": 230.58, "high": 244.41},
  "season_factor": 1.159, "sample": 163,
  "platforms": [
    {"platform": "淘宝", "n": 95, "price_per_500g": 245.95, "net_neutral": 191.84, "pay_days": 15},
    {"platform": "京东", "n": 29, "price_per_500g": 232.14, "net_neutral": 181.07, "pay_days": 30},
    {"platform": "拼多多", "n": 39, "price_per_500g": 92.87, "net_neutral": 72.44, "pay_days": 7}
  ],
  "method": "同款挂牌价中位 × 季节系数（月均价季节指数）",
  "disclaimer": "参考价，不构成交易承诺；挂牌价来自公开聚合页，非成交价"
}}
```

## 三、口径约定（前端照读）

1. 所有价格单位是**元/斤 = 元/500g**；商品表里的 `spec_g` 是包装规格，价格已折算。
2. `net_*` 三档是情景值，页面必须显示"中性情景"字样。
3. `prices` 里缺平台的值为 `null`，页面显示"—"，**不能显示 ¥0**。
4. `region.pi_score` 是先验，`confidence` 是证据强度；`usable=0` 的省不进 Top3。
5. `/api/weather` 是实况，`as_of` 是数据截止日；不要写成"未来 7 天"。
6. `/api/consumers/profile` 在没人填写时返回 `n=0` 并说明，**不要用前端示例样本冒充**。

## 四、前端接法

现在 `web/assets/js/data.js` 已由脚本从同一份数据生成，**静态打开也能看到真数据**。
若要改成运行时取数，把 `data.js` 的导出换成 `fetch("/api/...")` 的适配层即可，字段一一对应：

| data.js | API |
|---|---|
| `ITEMS[].pdd/tb/jd` | `items[].prices.拼多多/淘宝/京东` |
| `ITEMS[].net` | `items[].net_neutral` |
| `MONTHLY` | `/api/history?months=24` |
| `WEATHER` | `/api/weather?region=wuyishan&days=7` |
| `MODEL` | 由 `/api/estimate` 直接给结果，可不再本地算 |

## 五、自检

```powershell
cd backend
python test_api.py      # 49 条断言，全部通过才算部署完成
```

## 六、v6 新增接口（2026-11-27）

### GET /api/robust-stats

参数：`rule` = `median3x`（默认）/ `mad` / `iqr` / `raw`；可选 `platform` / `variety` / `grade`。

```json
{"scope":"全部","rule":"median3x","n_valid":567,"n_kept":473,"n_excluded":94,
 "excluded_pct":16.6,"mean":216.22,"median":178.36,
 "thresholds":{"median_500g":225.0,"median3x":675.0,"mad":150.0,
               "mad_limit_abs":778.37,"iqr_low":-447.24,"iqr_high":1009.4}}
```

阈值固定按**全体有效报价**算，不随筛选变化，所以不同范围之间可以直接比。

### GET /api/outliers

参数：`anomaly_class`（价格扰动 / 极端报价 / 规格存疑）、`platform`、`variety`、`limit`、`offset`；`all=1` 返回全部（含正常）。

```json
{"total":287,"classes":["价格扰动","极端报价","规格存疑"],
 "rows":[{"sku_key":"chabijia:34081","platform":"淘宝","unit_price_500g":12600.0,
          "anomaly_class":"极端报价","rule":"中位3倍(675)",
          "note":"单价 12600.00 高于全体中位 3 倍 675.00","robust_keep":0}]}
```

### GET /api/shops

参数：`usable=1` 只返回评分可用的行。

```json
{"n":106,"usable":35,"coverage_pct":33.0,"target_pct":70.0,
 "note":"京东四项 10 分制，与淘宝/天猫 5 分制不可混算；覆盖率未达 70%，不进入推荐权重",
 "rows":[{"sku_key":"chabijia:30145","dsr_mean_10":9.88,"dsr_n":4,
          "match_status":"SKU一致_待核验商品链接","rating_status":"评分可用","usable":1}]}
```
