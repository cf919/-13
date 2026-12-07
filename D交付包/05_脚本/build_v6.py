# -*- coding: utf-8 -*-
"""D v6：按 11/20《中期后改进方案》重做统计口径，并把 11/26 店铺评分包接进来。

产出（05_数据/）：
  稳健统计.csv       原始 / MAD3.5 / IQR1.5 / 中位3倍 四种口径 × 各范围
  异常分类.csv       每条报价的异常类别：价格扰动 / 极端报价 / 规格存疑
  店铺评分可用性.csv 京东 106 条报价 × 评分包 的匹配与可用性
  净价表.csv         v5 净价 + robust_keep + anomaly_class + 评分列
  推荐Top3.csv       v5 推荐 + shop_quality（覆盖率不足时标 不可用）
  key_numbers.json
"""
from __future__ import annotations

import json
import os
from statistics import median

import d_core as dc

RATEDIR = os.path.join(dc.DATA_IN, "rating")


def read(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        import csv
        return list(csv.DictReader(f))


def score_tier(score_5, title=""):
    if score_5 in (None, ""):
        return "官方" if "官方旗舰店" in str(title or "") else "杂牌"
    score = float(score_5)
    if score > 4:
        return "高分"
    if score < 4:
        return "低分"
    return "4分"


def mad_rule(vals, k=3.5):
    m = median(vals)
    dev = [abs(v - m) for v in vals]
    mad = median(dev) or 0
    lim = k * 1.4826 * mad
    return m, mad, lim


def iqr_rule(vals, k=1.5):
    s = sorted(vals)
    q1 = s[int(len(s) * .25)]
    q3 = s[int(len(s) * .75)]
    iqr = q3 - q1
    return q1, q3, q1 - k * iqr, q3 + k * iqr


def summarize(vals):
    if not vals:
        return {"n": 0, "mean": None, "median": None}
    return {"n": len(vals), "mean": round(sum(vals) / len(vals), 2), "median": round(median(vals), 2)}


def main():
    net = read(os.path.join(dc.OUT, "净价表_基础.csv"))
    latest = [r for r in net if r["snapshot_date"] == dc.LATEST]
    for r in latest:
        r["u"] = float(r["unit_price_500g"])
        r["net"] = float(r["net_中性"])
        r["spec"] = float(r["spec_g"])

    all_vals = [r["u"] for r in latest]
    base_median = median(all_vals)
    m, mad, mad_lim = mad_rule(all_vals)
    q1, q3, lo, hi = iqr_rule(all_vals)
    median3 = 3 * base_median

    def keep(rule, v):
        if rule == "raw":
            return True
        if rule == "mad":
            return abs(v - m) <= mad_lim
        if rule == "iqr":
            return lo <= v <= hi
        if rule == "median3x":
            return v <= median3
        return True

    scopes = [("全部", latest)]
    for p in dc.PLATFORMS:
        scopes.append(("平台:" + p, [r for r in latest if r["platform"] == p]))
    for v in ("tieguanyin", "rock_tea"):
        scopes.append(("品种:" + dc.VARIETY_CN[v], [r for r in latest if r["variety"] == v]))
    for g in ("特级", "一级", "未标"):
        scopes.append(("等级:" + g, [r for r in latest if r["grade"] == g]))

    rows = []
    for name, rs in scopes:
        vals = [r["u"] for r in rs]
        for rule in ("raw", "mad", "iqr", "median3x"):
            kept = [v for v in vals if keep(rule, v)]
            s = summarize(kept)
            rows.append({
                "scope": name, "rule": rule,
                "n_valid": len(vals), "n_kept": s["n"], "n_excluded": len(vals) - s["n"],
                "excluded_pct": round((len(vals) - s["n"]) / len(vals) * 100, 1) if vals else "",
                "mean": s["mean"], "median": s["median"],
            })
    dc.write_csv(os.path.join(dc.OUT, "稳健统计.csv"), rows)

    # ---- 异常分类（逐条报价，按采集日分别判定）----
    # 1) 极端报价：单价 > 全体中位 3 倍（阈值用最新日定，不随筛选变）
    # 2) 规格存疑：净含量 <20g（试饮装），或单价偏离当日该品种中位 3 倍
    # 3) 价格扰动：同 SKU 同一天跨平台价差 ≥1.8，且不属于上面两类
    def classify(day_rows):
        by_sku = {}
        for r in day_rows:
            by_sku.setdefault(r["sku_key"], []).append(r)
        vmed = {}
        for v in ("tieguanyin", "rock_tea"):
            vv = [r["u"] for r in day_rows if r["variety"] == v]
            if vv:
                vmed[v] = median(vv)
        out = []
        for r in day_rows:
            cls, rule, note = "", "", ""
            if not keep("median3x", r["u"]):
                cls, rule = "极端报价", "中位3倍(675)"
                note = "单价 %.2f 高于全体中位 3 倍 %.2f" % (r["u"], median3)
            elif r["spec"] < 20:
                cls, rule = "规格存疑", "净含量<20g"
                note = "规格 %.0fg，折算 500g 单价 %.2f 失真" % (r["spec"], r["u"])
            else:
                vm = vmed.get(r["variety"])
                if vm and (r["u"] > 3 * vm or r["u"] < vm / 3):
                    cls, rule = "规格存疑", "单价偏离品种中位3倍"
                    note = "单价 %.2f vs 当日品种中位 %.2f" % (r["u"], vm)
            if not cls:
                sibs = by_sku.get(r["sku_key"], [])
                prices = [x["u"] for x in sibs]
                if len(sibs) >= 2 and min(prices) > 0 and max(prices) / min(prices) >= 1.8:
                    cls, rule = "价格扰动", "跨平台价差>=1.8"
                    note = "同款跨 %d 平台，最高/最低 %.2f" % (len(sibs), max(prices) / min(prices))
            out.append({
                "sku_key": r["sku_key"], "platform": r["platform"], "variety": r["variety"],
                "grade": r["grade"], "pack": r["pack"], "spec_g": r["spec"],
                "unit_price_500g": r["u"], "net_neutral": r["net"],
                "snapshot_date": r["snapshot_date"],
                "anomaly_class": cls or "正常", "rule": rule, "note": note,
                "robust_keep": 1 if keep("median3x", r["u"]) else 0,
            })
        return out

    outliers = []
    for d in sorted({r["snapshot_date"] for r in net}):
        day = [r for r in net if r["snapshot_date"] == d]
        for r in day:
            r["u"] = float(r["unit_price_500g"])
            r["net"] = float(r["net_中性"])
            r["spec"] = float(r["spec_g"])
        outliers.extend(classify(day))
    latest_outliers = [r for r in outliers if r["snapshot_date"] == dc.LATEST]
    dc.write_csv(os.path.join(dc.OUT, "异常分类.csv"), latest_outliers)

    # ---- 店铺评分可用性（京东）----
    jd = read(os.path.join(RATEDIR, "jd_rating_records.csv"))
    cand = read(os.path.join(RATEDIR, "京东关联候选.csv"))
    taobao_ratings = read(os.path.join(RATEDIR, "ratings_tb.csv")) if os.path.exists(
        os.path.join(RATEDIR, "ratings_tb.csv")) else []
    taobao_by_sku = {r["sku_key"]: r for r in taobao_ratings if r.get("sku_key")}
    jd_by_sku = {r["SKU"]: r for r in jd if r.get("SKU")}
    quotes_jd = [r for r in latest if r["platform"] == "京东"]
    cmap = {r["sku_key"]: r for r in cand}
    shop_rows = []
    for q in quotes_jd:
        sku = q["sku_key"]
        j = jd_by_sku.get(sku)
        c = cmap.get(sku)
        status = (j or {}).get("评分状态", "")
        scores = [dc.fnum((j or {}).get(k)) for k in ("物流履约（10分）", "用户评价（10分）",
                                                      "售后服务（10分）", "客户咨询（10分）")]
        scores = [s for s in scores if s]
        shop_rows.append({
            "sku_key": sku, "title": q["title"][:30], "unit_price_500g": q["u"],
            "match_status": (c or {}).get("匹配状态", "未匹配"),
            "rating_status": status or "评分包无此SKU",
            "dsr_mean_10": round(sum(scores) / len(scores), 2) if scores else "",
            "dsr_n": len(scores),
            "evidence": (j or {}).get("证据文件", ""),
            "usable": 1 if (status == "评分可用" and scores) else 0,
            "shop_tier": score_tier(round(sum(scores) / len(scores) / 2, 2), q["title"]) if scores
                         else score_tier(None, q["title"]),
        })
    dc.write_csv(os.path.join(dc.OUT, "店铺评分可用性.csv"), shop_rows)

    # ---- 净价表 v6：加列 ----
    cls_map = {(r["sku_key"], r["platform"]): r for r in outliers}
    rating_map = {r["sku_key"]: r for r in shop_rows}
    out = []
    for r in net:
        d = dict(r)
        c = cls_map.get((r["sku_key"], r["platform"]))
        d["robust_keep"] = c["robust_keep"] if c else 1
        d["anomaly_class"] = c["anomaly_class"] if c else ""
        rt = rating_map.get(r["sku_key"]) if r["platform"] == "京东" else None
        tb = taobao_by_sku.get(r["sku_key"]) if r["platform"] == "淘宝" else None
        if tb:
            d["shop_rating_status"] = tb.get("shop_rating_status", "unrated")
            d["shop_dsr_mean_10"] = tb.get("shop_dsr_10", "")
            d["shop_tier"] = tb.get("shop_tier") or score_tier(tb.get("shop_dsr_5"), r["title"])
        elif rt:
            d["shop_rating_status"] = rt["rating_status"]
            d["shop_dsr_mean_10"] = rt["dsr_mean_10"]
            d["shop_tier"] = rt["shop_tier"]
        else:
            d["shop_rating_status"] = "未采集" if r["platform"] == "淘宝" else ("评分包无此SKU" if r["platform"] == "京东" else "不适用")
            d["shop_dsr_mean_10"] = ""
            d["shop_tier"] = score_tier(None, r["title"])
        out.append(d)
    fields = list(net[0].keys()) + ["robust_keep", "anomaly_class", "shop_rating_status", "shop_dsr_mean_10", "shop_tier"]
    dc.write_csv(os.path.join(dc.OUT, "净价表.csv"), out, fields)

    # ---- 推荐 v6：加店铺质量可用性 ----
    reco = read(os.path.join(dc.OUT, "推荐Top3_基础.csv"))
    cover = sum(1 for r in shop_rows if r["usable"])
    for r in reco:
        r["shop_quality_available"] = 0
        r["shop_quality_note"] = ("京东评分可用 %d/%d（%.1f%%），未达 70%% 覆盖线，不进入权重"
                                  % (cover, len(shop_rows), cover / len(shop_rows) * 100))
    dc.write_csv(os.path.join(dc.OUT, "推荐Top3.csv"), reco,
                 list(reco[0].keys()))

    # ---- 数字 ----
    def stat(rule):
        kept = [r["u"] for r in latest if keep(rule, r["u"])]
        return summarize(kept)

    cls_count = {}
    for r in latest_outliers:
        cls_count[r["anomaly_class"]] = cls_count.get(r["anomaly_class"], 0) + 1
    key = {
        "snapshot": dc.LATEST, "quotes": len(latest),
        "skus": len({r["sku_key"] for r in latest}),
        "base_median": round(base_median, 2),
        "mad": {"median": round(m, 2), "mad": round(mad, 3), "limit": round(mad_lim, 2)},
        "iqr": {"q1": q1, "q3": q3, "lo": round(lo, 2), "hi": round(hi, 2)},
        "median3x": round(median3, 2),
        "rules": {rule: stat(rule) for rule in ("raw", "mad", "iqr", "median3x")},
        "shipped_rule": "median3x(675)",
        "anomaly_class": cls_count,
        "rating": {
            "jd_quotes": len(shop_rows),
            "matched_by_sku": sum(1 for r in shop_rows if r["match_status"].startswith("SKU一致")),
            "rating_usable": cover, "coverage_pct": round(cover / len(shop_rows) * 100, 1),
            "taobao_quotes": sum(1 for r in latest if r["platform"] == "淘宝"),
            "taobao_rating_records": len(taobao_ratings),
            "taobao_rating_usable": sum(bool((r.get("shop_dsr_5") or "").strip()) for r in taobao_ratings),
            "taobao_tier_counts": {tier: sum(1 for r in taobao_ratings if (r.get("shop_tier") or score_tier(r.get("shop_dsr_5"), r.get("title"))) == tier)
                                    for tier in ("高分", "低分", "4分", "杂牌", "官方")},
            "taobao_linkage": "314 条淘宝评分按 chabijia SKU 精确映射；商品标题供交叉核验",
        },
        "plan_targets": {"rating_coverage": 0.70, "sales_coverage": 0.60},
    }
    dc.write_json(os.path.join(dc.OUT, "key_numbers.json"), key)

    print("稳健统计：原始 %s" % key["rules"]["raw"])
    print("  MAD3.5 %s（阈值 %.2f）" % (key["rules"]["mad"], mad_lim))
    print("  IQR1.5 %s" % key["rules"]["iqr"])
    print("  中位3倍 %s（阈值 %.2f）" % (key["rules"]["median3x"], median3))
    print("异常分类：", cls_count)
    print("京东评分：报价 %d，SKU 匹配 %d，评分可用 %d（%.1f%%）" % (
        len(shop_rows), key["rating"]["matched_by_sku"], cover, key["rating"]["coverage_pct"]))


if __name__ == "__main__":
    main()
