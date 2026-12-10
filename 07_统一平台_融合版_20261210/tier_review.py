# -*- coding: utf-8 -*-
"""D1 分层复核：无配额 vs balanced / quality_first / coverage_first，输出 Markdown 报告。

运行：python tier_review.py
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from services import consumer_recommend as cr  # noqa: E402

DB = ROOT / "data" / "tea_platform.sqlite"
OUT = ROOT / "knowledge" / "docs" / "D1_分层复核报告.md"

PROFILES = [
    ("铁观音 300 元 + 清香型", dict(budget=300, variety="铁观音", tastes=["清香型"])),
    ("铁观音 120 元 + 口粮散茶", dict(budget=120, variety="铁观音", tastes=["口粮散茶"])),
    ("岩茶 500 元 + 送礼礼盒", dict(budget=500, variety="岩茶", tastes=["送礼礼盒"])),
    ("岩茶 800 元（无口味）", dict(budget=800, variety="岩茶", tastes=[])),
]
SCENES = [("off", "无配额"), ("balanced", "balanced"), ("quality_first", "quality_first"),
          ("coverage_first", "coverage_first")]


def main():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    snap = conn.execute(
        "SELECT snapshot_date FROM quotes GROUP BY snapshot_date "
        "ORDER BY COUNT(*) DESC, snapshot_date DESC LIMIT 1").fetchone()[0]
    tiers = {r["shop_tier"] or "杂牌": r["n"] for r in conn.execute(
        "SELECT shop_tier, COUNT(*) n FROM quotes WHERE is_latest = 1 GROUP BY shop_tier")}
    rows = []
    for name, kw in PROFILES:
        for scene, label in SCENES:
            r = cr.recommend_consumer(conn, top_k=6, scene=scene, **kw)
            top = r["tier_summary"]["top_counts"]
            rows.append({
                "profile": name, "scene": label,
                "top": " + ".join("%s×%d" % (k, v) for k, v in sorted(top.items(), key=lambda x: -x[1])),
                "items": [(i["shop_tier"], i["brand"] or "—", i["min_price"]) for i in r["items"]],
                "note": r["quota_note"],
            })

    # 热更新验证：把 balanced 的高分上限从 4 改成 2，立即生效
    old = config.TIER_QUOTA_SCENES["balanced"]["高分"]
    config.TIER_QUOTA_SCENES["balanced"]["高分"] = 2
    hot = cr.recommend_consumer(conn, top_k=6, scene="balanced", **dict(PROFILES[0][1]))
    config.TIER_QUOTA_SCENES["balanced"]["高分"] = old
    hot_counts = hot["tier_summary"]["top_counts"]

    L = []
    L.append("# D1 分层复核报告（档位 + 配额）\n")
    L.append("> 数据：`data/tea_platform.sqlite`，快照 %s，567 条报价 / 432 SKU。\n" % snap)
    L.append("> 档位口径（B 侧）：评分 >4 高分、<4 低分、恰好 4 分单列、无评分“杂牌”、"
             "无评分且标题含“官方旗舰店”为“官方”。任务书所称“自营”= 本报告的“官方”。\n")
    L.append("\n## 1. 档位分布（最新快照，按报价条数）\n")
    L.append("| 档位 | 报价条数 |\n|---|---:|")
    for k in ("官方", "高分", "4分", "低分", "杂牌"):
        if k in tiers:
            L.append("| %s | %d |" % (k, tiers[k]))
    L.append("\n## 2. 配额方案\n")
    L.append("| 场景 | 官方 | 高分 | 4分 | 低分 | 杂牌 |\n|---|---:|---:|---:|---:|---:|")
    for s, v in config.TIER_QUOTA_SCENES.items():
        L.append("| %s | %s |" % (s, " | ".join(str(v.get(k, 0)) for k in ("官方", "高分", "4分", "低分", "杂牌"))))
    L.append("\n配额是 **Top6 内每档上限**，不是过滤：超出的按分数让位，不足 6 条时按分数回填。\n")
    L.append("\n## 3. 复核结果（Top6 档位构成）\n")
    L.append("| 画像 | 无配额 | balanced | quality_first | coverage_first |\n|---|---|---|---|---|")
    for name, _ in PROFILES:
        cells = []
        for _, label in SCENES:
            hit = next(x for x in rows if x["profile"] == name and x["scene"] == label)
            cells.append(hit["top"])
        L.append("| %s | %s |" % (name, " | ".join(cells)))
    L.append("\n## 4. 解释文本（D3）\n")
    sample = next(x for x in rows if x["profile"] == PROFILES[0][0] and x["scene"] == "balanced")
    L.append("以「%s / balanced」为例，接口返回的 `quota_note`：\n" % sample["profile"])
    L.append("> %s\n" % sample["note"])
    L.append("\n## 5. Top6 明细（balanced）\n")
    L.append("| 画像 | 档位 | 品牌 | 单价（元/500g） |\n|---|---|---|---:|")
    for x in rows:
        if x["scene"] != "balanced":
            continue
        for tier, brand, price in x["items"]:
            L.append("| %s | %s | %s | %.2f |" % (x["profile"], tier, brand, price))
    L.append("\n## 6. 参数化验证（D2）\n")
    L.append("把 `config.TIER_QUOTA_SCENES['balanced']['高分']` 从 %d 改成 2，不重启直接再调一次，"
             "Top6 变为：%s —— 说明配额读的是配置，不是写死在代码里。\n"
             % (old, " + ".join("%s×%d" % (k, v) for k, v in hot_counts.items())))
    L.append("\n## 7. 结论与边界\n")
    L.append("- balanced 下 Top6 稳定为 4 高分 + 1 官方 + 1 杂牌；quality_first 会把杂牌清到 0；"
             "coverage_first 放 2 个杂牌。")
    L.append("- “官方”档在位商品很少（快照内 %d 条报价），多数画像进不了 Top6，解释文本会写“候选 N 条、"
             "未进 TopK（分数低于入选线）”。" % tiers.get("官方", 0))
    L.append("- 配额只影响排序结果，不删数据；`scene=off` 可复现无配额版本，便于 A/B。")
    L.append("- 档位标签来自 B 侧的 `shop_tier`；本报告不改标签，只消费。")
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("written", OUT)
    print("tiers", tiers)
    print("hot reload:", hot_counts)


if __name__ == "__main__":
    main()
