# -*- coding: utf-8 -*-
"""D v5：7 日渠道价（11-11—11-17）→ 净价表、SKU 净价宽表、宽表 v5、配对质检、日汇总。

输入（data_in/）：
  acceptance_2026-11-17.csv   3,969 行 / 432 SKU / 7 日
  c8v5_feature_table.csv      865 × 40
  pairs_2026-11-17.csv        300 组
  c4v5_net_price_preview.csv  C 的净价预演（复算对照）

输出（05_数据/）：
  净价表.csv            3,969 行三档净价
  SKU净价宽表.csv      432 行（平台用）
  宽表_865.csv              865 行（C 的契约，命中 91）
  配对质检.csv          300 组
  日汇总.csv            7 日 × 3 平台
  key_numbers.json
"""
from __future__ import annotations

import json
import os
from statistics import median

import d_core as dc

PACK_ALIAS = {"礼盒": "gift_box", "罐": "can", "袋": "bag", "散茶": "loose",
              "gift_box": "gift_box", "can": "can", "bag": "bag", "loose": "loose"}


def pack_of(raw, sku_pack):
    p = PACK_ALIAS.get((raw or "").strip())
    if p:
        return p
    p2 = PACK_ALIAS.get((sku_pack or "").strip())
    return p2 or "未标"


def main():
    acc = dc.read_csv("acceptance_2026-11-17.csv")
    c8 = dc.read_csv("c8v5_feature_table.csv")
    pairs = dc.read_csv("c5v5_pair_spread.csv")
    b2 = {r["pair_id"]: r for r in dc.read_csv("pairs_2026-11-17.csv")}
    c4 = dc.read_csv("c4v5_net_price_preview.csv")

    c8_pack = {r["sku_key"]: r["pack"] for r in c8}

    # ---------------- 1. 净价表（全部 7 日） ----------------
    rows = []
    for r in acc:
        spec = dc.fnum(r["spec_g"])
        lp = dc.fnum(r["list_price"])
        plat = r["platform"]
        if not spec or not lp or spec <= 0 or lp <= 0 or plat not in dc.PLATFORMS:
            continue
        pack = pack_of(r["pack"], c8_pack.get(r["sku_key"]))
        base = {
            "sku_key": r["sku_key"], "platform": plat, "snapshot_date": r["snapshot_date"],
            "title": r["title"], "variety": dc.norm_variety(r["variety"]),
            "variety_raw": r["variety"], "grade": r["grade"] or "未标",
            "craft": r["craft"] or "未标", "pack": pack,
            "pack_row": r["pack"] or "未标", "spec_g": round(spec, 2),
            "list_price": round(lp, 2),
            "unit_price_500g": round(lp / spec * 500.0, 2),
            "url": r.get("url", ""), "trace_id": r.get("trace_id", ""),
            "freshness_flag": r.get("freshness_flag", ""),
        }
        for sc in ("乐观", "中性", "保守"):
            d = dc.net_price(lp, spec, pack, plat, sc)
            base["net_" + sc] = round(d["net"], 2)
        d = dc.net_price(lp, spec, pack, plat, "中性")
        base.update({
            "commission_cny": round(d["commission"], 2),
            "pack_cost_500g": round(d["pack"], 2),
            "logistics_cny": round(d["logistics"], 2),
            "capital_cny": round(d["capital"], 2),
            "cost_breakdown": json.dumps({"佣金退货": round(d["commission"], 2),
                                          "包装": round(d["pack"], 2),
                                          "物流": round(d["logistics"], 2),
                                          "资金": round(d["capital"], 2)}, ensure_ascii=False),
            "pay_days_used": dc.SCENARIOS["中性"][plat][2],
            "commission_rate_used": dc.SCENARIOS["中性"][plat][0],
            "return_rate_used": dc.SCENARIOS["中性"][plat][1],
            "logistics_used": dc.SCENARIOS["中性"][plat][3],
            "net_negative": 1 if d["net"] < 0 else 0,
            "scenario_note": "费率/账期/物流为三档情景假设，源站未公开",
        })
        rows.append(base)

    rows.sort(key=lambda x: (x["snapshot_date"], x["platform"], x["sku_key"]))
    dc.write_csv(os.path.join(dc.OUT, "净价表_基础.csv"), rows)

    # ---------------- 2. 与 C 的 c4v5 逐行对照 ----------------
    latest = [r for r in rows if r["snapshot_date"] == dc.LATEST]
    idx = {(r["sku_key"], r["platform"]): r for r in latest}
    diffs = []
    for r in c4:
        k = (r["sku_key"], r["platform"])
        if k not in idx:
            continue
        m = idx[k]
        diffs.append({sc: abs(float(r["net_" + sc]) - m["net_" + sc]) for sc in ("乐观", "中性", "保守")})
    maxdiff = {s: round(max(d[s] for d in diffs), 3) for s in ("乐观", "中性", "保守")} if diffs else {}

    # ---------------- 3. SKU 净价宽表（432 行，平台用） ----------------
    by_sku = {}
    for r in latest:
        by_sku.setdefault(r["sku_key"], []).append(r)
    sku_rows = []
    for sku, rs in by_sku.items():
        per_plat = {}
        for r in rs:
            per_plat.setdefault(r["platform"], []).append(r)
        plat_med = {p: median([x["net_中性"] for x in v]) for p, v in per_plat.items()}
        best = max(plat_med, key=lambda p: plat_med[p])
        prices = [r["unit_price_500g"] for r in rs]
        # 7 日价格变化：首日 vs 末日同平台中位
        day_med = {}
        for d in dc.DATES:
            v = [r["unit_price_500g"] for r in rows if r["sku_key"] == sku and r["snapshot_date"] == d]
            if v:
                day_med[d] = round(median(v), 2)
        first = day_med.get(dc.DATES[0])
        last = day_med.get(dc.DATES[-1])
        sku_rows.append({
            "sku_key": sku, "title": rs[0]["title"], "variety": rs[0]["variety"],
            "variety_cn": dc.VARIETY_CN.get(rs[0]["variety"], "其他"),
            "grade": rs[0]["grade"], "craft": rs[0]["craft"], "pack": rs[0]["pack"],
            "spec_g": rs[0]["spec_g"], "platform_n": len(per_plat),
            "platforms": ",".join(sorted(per_plat)),
            "price_min": min(prices), "price_max": max(prices),
            "price_med": round(median(prices), 2),
            "spread": round(max(prices) / min(prices), 2) if min(prices) > 0 else "",
            "net_opt_med": round(median([r["net_乐观"] for r in rs]), 2),
            "net_neutral_med": round(median([r["net_中性"] for r in rs]), 2),
            "net_cons_med": round(median([r["net_保守"] for r in rs]), 2),
            "net_best_platform": best, "net_best": round(plat_med[best], 2),
            "net_worst": round(min(plat_med.values()), 2),
            "days": len(day_med), "n_quotes": len(rs),
            "price_first": first or "", "price_last": last or "",
            "price_change_pct": round((last / first - 1) * 100, 2) if first and last else "",
            "url": rs[0]["url"], "negative": 1 if min(plat_med.values()) < 0 else 0,
        })
    sku_rows.sort(key=lambda x: -x["n_quotes"])
    dc.write_csv(os.path.join(dc.OUT, "SKU净价宽表.csv"), sku_rows)

    # ---------------- 4. 宽表 v5（865 行，C 的契约） ----------------
    net_by_sku = {r["sku_key"]: r for r in sku_rows}
    wide = []
    for r in c8:
        out = dict(r)
        s = net_by_sku.get(r["sku_key"])
        if s:
            out.update({
                "net_neutral_med": s["net_neutral_med"], "net_opt_med": s["net_opt_med"],
                "net_cons_med": s["net_cons_med"], "net_best_platform": s["net_best_platform"],
                "net_best": s["net_best"], "net_worst": s["net_worst"],
                "n_quotes": s["n_quotes"], "days": s["days"],
                "price_change_pct": s["price_change_pct"],
            })
            med = dc.fnum(r.get("ch_latest_price_med"))
            out["keep_ratio_pct"] = round(s["net_neutral_med"] / med * 100, 1) if med else ""
            out["data_status"] = "full"
        else:
            for k in ("net_neutral_med", "net_opt_med", "net_cons_med", "net_best_platform",
                      "net_best", "net_worst", "n_quotes", "days", "price_change_pct",
                      "keep_ratio_pct"):
                out[k] = ""
            out["data_status"] = "unmatched"
        wide.append(out)
    dc.write_csv(os.path.join(dc.OUT, "宽表_865.csv"), wide)

    # ---------------- 5. 日汇总（7 日 × 3 平台） ----------------
    daily = []
    for d in dc.DATES:
        for p in dc.PLATFORMS:
            v = [r for r in rows if r["snapshot_date"] == d and r["platform"] == p]
            if not v:
                continue
            daily.append({
                "date": d, "platform": p, "n": len(v),
                "skus": len({r["sku_key"] for r in v}),
                "unit_median": round(median([r["unit_price_500g"] for r in v]), 2),
                "net_median": round(median([r["net_中性"] for r in v]), 2),
                "net_p10": round(sorted(r["net_中性"] for r in v)[max(0, int(len(v) * .1) - 1)], 2),
                "net_p90": round(sorted(r["net_中性"] for r in v)[min(len(v) - 1, int(len(v) * .9))], 2),
                "neg_pct": round(sum(1 for r in v if r["net_中性"] < 0) / len(v) * 100, 1),
            })
    dc.write_csv(os.path.join(dc.OUT, "日汇总.csv"), daily)

    # ---------------- 6. 配对质检 ----------------
    # 300 组配对是 2026-11-13 的单日产物（capture_date 全部 11-13），所以要在 11-13 的
    # 全量抓取（2,872 行 / 876 SKU）里核，而不是 7 日 432 SKU 序列——两者只有 57 个 SKU 交集。
    broad = dc.read_csv("acceptance_2026-11-13_broad.csv")
    bprice = {}
    bspec = {}
    for r in broad:
        if r["snapshot_date"] != "2026-11-13":
            continue
        bprice[(r["sku_key"], r["platform"])] = dc.fnum(r["unit_price_500g"])
        bspec[(r["sku_key"], r["platform"])] = dc.fnum(r["spec_g"])
    week_skus = {r["sku_key"] for r in acc}
    qc = []
    for p in pairs:
        hi, lo = dc.fnum(p.get("price_hi")), dc.fnum(p.get("price_lo"))
        sku, ph, pl = p["sku_key"], p["platform_hi"], p["platform_lo"]
        sp = dc.fnum(p.get("spec_g"))
        checks = {
            "spec_equal": bspec.get((sku, ph)) == bspec.get((sku, pl)) == sp,
            "price_positive": bool(hi and lo and hi > 0 and lo > 0),
            "in_1113_table": (sku, ph) in bspec and (sku, pl) in bspec,
            "price_table_matches": (abs((bprice.get((sku, ph)) or -1) - hi) < 0.02
                                    and abs((bprice.get((sku, pl)) or -1) - lo) < 0.02),
        }
        qc.append({"pair_id": p["pair_id"], "sku_key": sku, "variety": p["variety"],
                   "spec_g": sp, "platform_hi": ph, "platform_lo": pl,
                   "price_hi": hi, "price_lo": lo,
                   "spread": round(hi / lo, 3) if hi and lo else "",
                   "in_7day_set": 1 if sku in week_skus else 0,
                   **{k: int(v) for k, v in checks.items()},
                   "pass": int(all(checks.values()))})
    dc.write_csv(os.path.join(dc.OUT, "配对质检.csv"), qc)

    # ---------------- 7. 关键数字 ----------------
    spreads = sorted(float(x["spread"]) for x in qc if x["spread"])
    neg = [r for r in latest if r["net_中性"] < 0]
    keep = sorted(r["net_中性"] / r["unit_price_500g"] * 100 for r in latest if r["unit_price_500g"])
    key = {
        "acc_rows": len(acc), "acc_skus": len({r["sku_key"] for r in acc}),
        "dates": dc.DATES, "net_rows": len(rows), "net_skus": len(by_sku),
        "net_median": round(median([r["net_中性"] for r in latest]), 2),
        "net_opt": round(median([r["net_乐观"] for r in latest]), 2),
        "net_cons": round(median([r["net_保守"] for r in latest]), 2),
        "keep_ratio_pct": round(median(keep), 1),
        "neg_rows": len(neg), "neg_pct": round(len(neg) / len(latest) * 100, 2),
        "pairs": len(qc), "pairs_pass": sum(1 for x in qc if x["pass"]),
        "spread_median": round(median(spreads), 3), "spread_p90": round(spreads[int(len(spreads) * .9)], 3),
        "spread_max": round(spreads[-1], 3),
        "obs_total": sum(x["in_7day_set"] for x in qc),
        "wide_rows": len(wide), "wide_hit": sum(1 for r in wide if r["data_status"] == "full"),
        "platform_net_median": {p: round(median([r["net_中性"] for r in latest if r["platform"] == p]), 2)
                                for p in dc.PLATFORMS},
        "platform_unit_median": {p: round(median([r["unit_price_500g"] for r in latest if r["platform"] == p]), 2)
                                 for p in dc.PLATFORMS},
        "c4v5_maxdiff": maxdiff,
        "c4v5_rows_matched": len(diffs),
        "c5v5_platform_level": json.load(open(os.path.join(dc.DATA_IN, "c5v5_summary.json"),
                                              encoding="utf-8"))["platform_level"],
    }
    dc.write_json(os.path.join(dc.OUT, "key_numbers_基础.json"), key)

    print("净价 %d 行 / %d SKU；宽表 865 行命中 %d" % (len(rows), len(by_sku), key["wide_hit"]))
    print("中性中位 %.2f（乐/保 %.2f/%.2f），保留率 %.1f%%，负价 %d" % (
        key["net_median"], key["net_opt"], key["net_cons"], key["keep_ratio_pct"], key["neg_rows"]))
    print("配对 %d 组，通过 %d，观测合计 %d，价差中位 %.3f" % (
        key["pairs"], key["pairs_pass"], key["obs_total"], key["spread_median"]))
    print("与 C4v5 逐行对照：匹配 %d 行，最大误差 %s" % (len(diffs), maxdiff))
    print("平台净价中位", key["platform_net_median"], "平台挂牌中位", key["platform_unit_median"])


if __name__ == "__main__":
    main()
