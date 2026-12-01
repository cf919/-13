# 给 E：后端怎么用、页面要不要动

D ｜ 2026-11-27

## 一、启动

```powershell
cd backend
python build_db.py        # 只在 04_数据 变了之后跑
python test_api.py        # 49 条自检
python server.py 8083
```

静态目录是 `web/`，接口前缀 `/api`。只读接口全 GET，唯一写接口是 `POST /api/consumers/prefs`。

## 二、13 个接口

| 接口 | 用途 |
|---|---|
| `/api/meta` | 数据版本、口径红线、key_numbers |
| `/api/items`、`/api/items/{sku}` | 商品与三平台价格/净价 |
| `/api/stats` | 原始统计（未剔极端） |
| `/api/robust-stats?rule=median3x|mad|iqr|raw` | 稳健统计（默认 median3x，阈值 675） |
| `/api/outliers?anomaly_class=` | 三类异常逐条（默认只返回异常 287 条） |
| `/api/shops?usable=1` | 京东评分可用性（106 → 35） |
| `/api/estimate` | 参考价区间 + 三平台建议价 |
| `/api/recommend` | 三画像 Top3 |
| `/api/history`、`/api/weather`、`/api/regions`、`/api/pairs/summary` | 行情、气象、区域、配对 |

字段细节见 `backend/api.md`。

## 三、页面三条硬规则

1. **未命中价格显示"—"**，不能显示 ¥0。
2. **净价旁边永远写"中性情景"**，详情页要有"费率为假设"。
3. **区域标注"先验"**，评分继续隐藏（覆盖率 33%，不到 70%）。

## 四、建议接的一件事

比价页加一列"异常类别"（极端报价/规格存疑/价格扰动），数据已就绪：

```
GET /api/outliers?platform=淘宝&limit=50
```

接的时候注意：剔除只影响统计，不删行；三类互斥，不要叠加过滤。

## 五、两个已知差异

- 页面现在显示 432 个 SKU（11/26 重建），`04_数据/SKU净价宽表.csv` 也是 432 行，一致；但 D 早期版本过滤了 <50g 试饮装，如果你看到 395 这个数，那是旧数据。
- `web/` 的 `data.js` 已由 `05_脚本/build_web_data.py` 从 v6 数据重建（432 SKU / 567 条报价），`standalone.html` 同步重建；改数据后重跑该脚本即可，不需要 11/26 的旧脚本。
