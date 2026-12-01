# -*- coding: utf-8 -*-
"""个性化推荐权重评估（11/20 方案 §3 与 11/26 前端 30:25:15）。

没有真实点击数据，所以不做"训练"；做三件事：
1. 复现前端的**分量定义**，指出与方案不一致的地方；
2. 在明示为**合成**的画像网格上，比较"改定义"和"改权重"各自带来的变化；
3. 用方案自己的验收口径（价位命中 ≥60%）+ 品类纯度、口味命中、覆盖率、稳定性，给出建议权重。

输出：
  04_数据/推荐权重评估.csv
  04_数据/推荐权重_推荐.json
  04_数据/推荐样例_前6.csv
"""
from __future__ import annotations

import csv
import json
import os
from statistics import mean

import d_core as dc

OUT = dc.OUT
ITEMS = os.path.join(OUT, "净价表.csv")


def rd(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_items():
    rows = [r for r in rd(ITEMS) if r["snapshot_date"] == dc.LATEST]
    by = {}
    for r in rows:
        k = r["sku_key"]
        d = by.setdefault(k, {"sku": k, "variety": r["variety"], "grade": r["grade"],
                              "craft": r["craft"], "pack": r["pack"],
                              "spec": float(r["spec_g"]), "prices": {}, "rating": None})
        d["prices"][r["platform"]] = float(r["unit_price_500g"])
        if r.get("shop_dsr_mean_10"):
            d["rating"] = float(r["shop_dsr_mean_10"])
    out = [d for d in by.values() if d["spec"] >= 50 and d["prices"]]
    for d in out:
        d["min_price"] = min(d["prices"].values())
    rated = sorted([d["rating"] for d in out if d["rating"]])
    for d in out:
        d["rating_pct"] = (sum(1 for x in rated if x <= d["rating"]) / len(rated)) if d["rating"] else None
    return out


def profiles(items):
    grid = []
    for v in ("tieguanyin", "rock_tea"):
        ps = sorted(d["min_price"] for d in items if d["variety"] == v)
        if not ps:
            continue
        for q in (0.15, 0.35, 0.6, 0.85):
            b = ps[int(len(ps) * q)]
            for cs in (["清香型"], ["浓香型"], ["送礼礼盒"], ["口粮散茶"]):
                grid.append({"variety": v, "budget": b, "crafts": cs})
    return grid


def parts(i, p, legacy=False):
    cat = 1.0 if i["variety"] == p["variety"] else 0.0
    d = abs(i["min_price"] - p["budget"]) / p["budget"]
    if legacy:
        price = max(0.0, 1 - d)          # 前端现状：线性、20% 内不满分
        hits = 1 if (i["craft"] in p["crafts"]
                     or ("送礼礼盒" in p["crafts"] and i["pack"] == "gift_box")
                     or ("口粮散茶" in p["crafts"] and i["pack"] in ("loose", "bag"))) else 0
        taste = float(hits)              # 前端现状：0/1
    else:
        price = 1.0 if d <= 0.2 else max(0.0, 1 - (d - 0.2) / 0.8)   # 方案：20% 内满分
        hits = 0
        if i["craft"] in p["crafts"]:
            hits += 1
        if "送礼礼盒" in p["crafts"] and i["pack"] == "gift_box":
            hits += 1
        if "口粮散茶" in p["crafts"] and i["pack"] in ("loose", "bag"):
            hits += 1
        taste = min(1.0, 0.5 * hits)     # 方案：命中一项 0.5，封顶 1
    shop = 0.5 if i["rating_pct"] is None else 0.45 * i["rating_pct"] + 0.35 * 0.5 + 0.20 * 0.5
    return cat, price, taste, shop, d


def score(i, p, w, legacy=False):
    cat, price, taste, shop, d = parts(i, p, legacy)
    return w["cat"] * cat + w["price"] * price + w["taste"] * taste + w["shop"] * shop


def rank(items, p, w, hard=False, legacy=False, k=6):
    cand = [i for i in items if (i["variety"] == p["variety"] or not hard)]
    # 平手规则：同分按 价差 → 评分（有则高优先）→ sku，保证排序确定、可解释
    ranked = sorted(cand, key=lambda i: (-score(i, p, w, legacy), parts(i, p, legacy)[4],
                                         -(i["rating"] or 0), i["sku"]))
    return ranked[:k]


def evaluate(items, profs, w, hard=False, legacy=False):
    hit = purity = taste_hit = gap = rank1_hit = 0.0
    seen, tie = set(), 0
    for p in profs:
        top = rank(items, p, w, hard, legacy)
        if not top:
            continue
        hits = [i for i in top if parts(i, p, legacy)[4] <= 0.2]
        hit += len(hits) / len(top)
        purity += sum(1 for i in top if i["variety"] == p["variety"]) / len(top)
        taste_hit += sum(1 for i in top if parts(i, p, legacy)[2] > 0) / len(top)
        gap += mean(abs(i["min_price"] - p["budget"]) / p["budget"] for i in top)
        rank1_hit += 1 if parts(top[0], p, legacy)[4] <= 0.2 else 0
        seen.update(i["sku"] for i in top)
        cand = [i for i in items if (i["variety"] == p["variety"] or not hard)]
        full = sorted(cand, key=lambda i: (-score(i, p, w, legacy), i["sku"]))
        if len(full) > len(top) and abs(score(full[len(top) - 1], p, w, legacy)
                                        - score(full[len(top)], p, w, legacy)) < 1e-12:
            tie += 1
    n = len(profs)
    jac = []
    for p in profs:
        base = {i["sku"] for i in rank(items, p, w, hard, legacy)}
        w2 = {k: (v * 1.1 if k != "shop" else v) for k, v in w.items()}
        s = sum(w2.values())
        w2 = {k: v / s for k, v in w2.items()}
        alt = {i["sku"] for i in rank(items, p, w2, hard, legacy)}
        if base | alt:
            jac.append(len(base & alt) / len(base | alt))
    return {"price_hit6": round(hit / n, 3), "rank1_hit": round(rank1_hit / n, 3),
            "purity6": round(purity / n, 3), "taste_hit6": round(taste_hit / n, 3),
            "avg_gap": round(gap / n, 3), "coverage": round(len(seen) / len(items), 3),
            "stability": round(mean(jac), 3) if jac else None,
            "tie_profile_pct": round(tie / n * 100, 1)}


def main():
    items = load_items()
    profs = profiles(items)
    print("items", len(items), "profiles", len(profs))

    schemes = [
        ("S0 前端现状：30:25:15 + 旧定义（1-diff、口味0/1）",
         {"cat": .30, "price": .25, "taste": .15, "shop": 0}, False, True),
        ("S1 只改定义（20%满分区、口味0.5/项），权重不变",
         {"cat": .30, "price": .25, "taste": .15, "shop": 0}, False, False),
        ("S2 定义已修 + 方案原版权重 30:25:15:30（店铺缺失按0.5）",
         {"cat": .30, "price": .25, "taste": .15, "shop": .30}, False, False),
        ("S3 品类硬过滤 + 50:20:30",
         {"cat": 0, "price": .50, "taste": .20, "shop": .30}, True, False),
        ("S4 品类硬过滤 + 65:35（不用店铺）",
         {"cat": 0, "price": .65, "taste": .35, "shop": 0}, True, False),
        ("S5 品类硬过滤 + 55:25:20",
         {"cat": 0, "price": .55, "taste": .25, "shop": .20}, True, False),
    ]
    rows = []
    for name, w, hard, legacy in schemes:
        m = evaluate(items, profs, w, hard, legacy)
        m.update({"scheme": name, "w_cat": w["cat"], "w_price": w["price"], "w_taste": w["taste"],
                  "w_shop": w["shop"], "hard_filter": int(hard), "legacy_def": int(legacy)})
        rows.append(m)
        print(name, {k: m[k] for k in ("price_hit6", "rank1_hit", "purity6", "taste_hit6", "avg_gap", "coverage")})

    best = None
    for wp in [i / 20 for i in range(5, 16)]:
        for wt in [i / 20 for i in range(1, 9)]:
            for ws in [i / 20 for i in range(0, 7)]:
                if abs(wp + wt + ws - 1) > 1e-9:
                    continue
                m = evaluate(items, profs, {"cat": 0, "price": wp, "taste": wt, "shop": ws}, True, False)
                if m["price_hit6"] < 0.6 or m["purity6"] < 0.99:
                    continue
                obj = 0.35 * m["price_hit6"] + 0.30 * m["taste_hit6"] + 0.20 * m["stability"] + 0.15 * m["coverage"]
                if best is None or obj > best[0]:
                    best = (obj, wp, wt, ws, m)
    if best is None:
        print("网格内无满足并列约束的组合，回退到 S5")
        best = (0.0, 0.55, 0.25, 0.20, rows[5])
    obj, wp, wt, ws, m = best
    rows.append({**m, "scheme": "S6 网格最优（硬过滤 %.2f:%.2f:%.2f）" % (wp, wt, ws),
                 "w_cat": 0, "w_price": wp, "w_taste": wt, "w_shop": ws,
                 "hard_filter": 1, "legacy_def": 0})
    print("grid best", wp, wt, ws, m, round(obj, 4))

    fields = ["scheme", "w_cat", "w_price", "w_taste", "w_shop", "hard_filter", "legacy_def",
              "price_hit6", "rank1_hit", "purity6", "taste_hit6", "avg_gap", "coverage",
              "stability", "tie_profile_pct"]
    dc.write_csv(os.path.join(OUT, "推荐权重评估.csv"), rows, fields)

    rec_w = {"price": wp, "taste": wt, "shop": ws}
    dc.write_json(os.path.join(OUT, "推荐权重_推荐.json"), {
        "recommended": {
            "hard_filter_variety": True,
            "weights": rec_w,
            "effective_without_shop": {"price": round(wp / (wp + wt), 3), "taste": round(wt / (wp + wt), 3)},
            "shop_available": False,
            "shop_note": "京东评分覆盖 33%，店铺分量按 0.5 中性；覆盖率到 70% 再启用真实分位",
            "formula": "score = %.2f×价位 + %.2f×口味 + %.2f×店铺；品类做硬过滤" % (wp, wt, ws),
        },
        "metrics": m,
        "baseline": rows[0],
        "constraints": {"price_hit6_min": 0.6, "purity6_min": 0.99},
        "profile_grid": {"n": len(profs), "synthetic": True,
                         "note": "按品种价格分位取 4 档预算 × 4 组口味；只用于比较方案，不是真实用户"},
        "item_pool": len(items),
    })

    samples = []
    for p in ({"variety": "tieguanyin", "budget": 300, "crafts": ["清香型"]},
              {"variety": "rock_tea", "budget": 500, "crafts": ["送礼礼盒"]},
              {"variety": "tieguanyin", "budget": 120, "crafts": ["口粮散茶"]}):
        for tag, w, hard, legacy in (("基线", {"cat": .30, "price": .25, "taste": .15, "shop": 0}, False, True),
                                     ("推荐", {"cat": 0, "price": wp, "taste": wt, "shop": ws}, True, False)):
            for r, i in enumerate(rank(items, p, w, hard, legacy), 1):
                samples.append({
                    "profile": "%s/¥%d/%s" % (dc.VARIETY_CN[p["variety"]], p["budget"], "+".join(p["crafts"])),
                    "scheme": tag, "rank": r, "sku": i["sku"], "variety": i["variety"],
                    "craft": i["craft"], "pack": i["pack"], "price": round(i["min_price"], 2),
                    "budget_diff_pct": round(abs(i["min_price"] - p["budget"]) / p["budget"] * 100, 1)})
    dc.write_csv(os.path.join(OUT, "推荐样例_前6.csv"), samples,
                 ["profile", "scheme", "rank", "sku", "variety", "craft", "pack", "price", "budget_diff_pct"])
    print("done")


if __name__ == "__main__":
    main()
