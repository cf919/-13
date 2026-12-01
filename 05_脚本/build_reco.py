# -*- coding: utf-8 -*-
"""D5/D6/D7（v5）：区域先验、可行集与 Top3 推荐、月度行情与季节指数。

区域数据仍然是 0：acceptance 的 region_province 全空、POI 只覆盖安溪/武夷。
所以这里只做"先验 + 新闻提及"的弱指数，并明确标注，不进入定价。
"""
from __future__ import annotations

import os
from statistics import mean, median

import d_core as dc


def news_mentions():
    rows = dc.read_csv(os.path.join(dc.DATA_IN, "news_clean.csv"))
    cnt = {p: 0 for p in dc.REGION_PRIOR}
    n = 0
    for r in rows:
        text = (r.get("title") or "") + " " + (r.get("body") or r.get("content") or "")
        if not text.strip():
            continue
        n += 1
        for p in cnt:
            if p in text:
                cnt[p] += 1
    return cnt, n


def build_region():
    cnt, n_articles = news_mentions()
    top = max(cnt.values()) or 1
    rows = []
    for p, (pt, pr, logi, named) in dc.REGION_PRIOR.items():
        for variety, prior in (("tieguanyin", pt), ("rock_tea", pr)):
            pi = 100 * (0.8 * prior + 0.2 * (cnt[p] / top))
            if named and cnt[p] >= 20:
                conf = "高"
            elif named:
                conf = "中"
            elif cnt[p] >= 5:
                conf = "低"
            else:
                conf = "证据不足"
            rows.append({
                "province": p, "variety": variety, "variety_cn": dc.VARIETY_CN[variety],
                "prior": prior, "prior_source": "方案5.4行业说法" if named else "无",
                "news_n": cnt[p], "news_share_pct": round(cnt[p] / max(1, n_articles) * 100, 2),
                "pi_score": round(pi, 1), "confidence": conf,
                "usable_for_reco": 1 if (pi >= 45 and conf != "证据不足") else 0,
                "logistics_delta_cny": logi,
            })
    rows.sort(key=lambda x: (x["variety"], -x["pi_score"]))
    dc.write_csv(os.path.join(dc.OUT, "区域先验.csv"), rows)
    dc.write_json(os.path.join(dc.OUT, "区域先验汇总.json"),
                  {"articles": n_articles, "mentions": cnt,
                   "usable": {v: [r["province"] for r in rows if r["variety"] == v and r["usable_for_reco"] == 1]
                              for v in ("tieguanyin", "rock_tea")}})
    return rows


NEED_PREP = {
    ("P1_小户茶农", "淘宝"): "需营业执照（个体户即可）或代运营；初级农产品可免 SC",
    ("P1_小户茶农", "拼多多"): "个人店可开，保证金可后缴；需 48h 发货与基础包装",
    ("P1_小户茶农", "京东"): "不可行：企业资质 + 商标 + 保证金 1 万 + 30 天账期",
    ("P2_合作社", "淘宝"): "已有 SC，可直接开店",
    ("P2_合作社", "拼多多"): "已有 SC，可直接开店；注意与淘宝控价",
    ("P2_合作社", "京东"): "条件可行：补企业资质 + 保证金 1 万",
    ("P3_中小茶企", "淘宝"): "已有店铺，可直接上架",
    ("P3_中小茶企", "拼多多"): "已有店铺，可做低价引流款",
    ("P3_中小茶企", "京东"): "已有资质，净价最高但账期最长",
}


def build_reco(regions):
    net = dc.read_csv(os.path.join(dc.OUT, "净价表_基础.csv"))
    latest = [r for r in net if r["snapshot_date"] == dc.LATEST]
    stats = {}
    for r in latest:
        k = (r["variety"], r["grade"], r["platform"])
        stats.setdefault(k, []).append(float(r["net_中性"]))
    cand, reco = [], []
    for profile, cfg in dc.PROFILES.items():
        for v in ("tieguanyin", "rock_tea"):
            for g in ("特级", "未标"):
                base = {p: (len(stats.get((v, g, p), [])),
                            median(stats.get((v, g, p), [0]))) for p in dc.PLATFORMS}
                if sum(1 for p in dc.PLATFORMS if base[p][0]) < 2:
                    continue
                regs = [r for r in regions if r["variety"] == v and r["usable_for_reco"] == 1]
                maxnet = max(base[p][1] for p in dc.PLATFORMS if base[p][0])
                combos = []
                for p in dc.PLATFORMS:
                    n, med = base[p]
                    if not n:
                        continue
                    state, barrier = cfg["state"][p]
                    if state == "排除":
                        continue
                    for reg in regs:
                        delta = float(reg["logistics_delta_cny"])
                        netr = med - delta
                        total = dc.composite(netr / maxnet * 100 if maxnet else 0,
                                             float(reg["pi_score"]), dc.payback_score(p), barrier)
                        combos.append({
                            "profile": profile, "variety": v, "variety_cn": dc.VARIETY_CN[v],
                            "grade": g, "platform": p, "province": reg["province"],
                            "state": state, "n_quotes": n,
                            "net_neutral_500g": round(netr, 2),
                            "logistics_delta": delta,
                            "net_score": round(netr / maxnet * 100 if maxnet else 0, 1),
                            "region_score": float(reg["pi_score"]),
                            "region_confidence": reg["confidence"],
                            "payback_score": round(dc.payback_score(p), 1),
                            "pay_days": dc.SCENARIOS["中性"][p][2],
                            "barrier_score": barrier,
                            "stability_score": dc.STABILITY_NEUTRAL,
                            "total_score": round(total, 1),
                            "income_500jin": round(netr * 500, 0),
                            "need_prep": NEED_PREP.get((profile, p), ""),
                        })
                combos.sort(key=lambda x: -x["total_score"])
                cand.extend(combos)
                best, used = [], set()
                for c in combos:
                    if c["platform"] not in used:
                        best.append(dict(c, same_channel=0))
                        used.add(c["platform"])
                chosen = sorted(best, key=lambda x: -x["total_score"])[:3]
                if len(chosen) < 3:
                    pool = [dict(c, same_channel=1) for c in combos
                            if (c["platform"], c["province"]) not in {(x["platform"], x["province"]) for x in chosen}]
                    pool.sort(key=lambda x: -x["total_score"])
                    chosen += pool[:3 - len(chosen)]
                chosen.sort(key=lambda x: -x["total_score"])
                for i, c in enumerate(chosen, 1):
                    reco.append({"profile": profile, "variety": v, "variety_cn": dc.VARIETY_CN[v],
                                 "grade": g, "rank": i, "platform": c["platform"],
                                 "province": c["province"], "state": c["state"],
                                 "total_score": c["total_score"],
                                 "net_neutral_500g": c["net_neutral_500g"],
                                 "income_500jin": c["income_500jin"],
                                 "region_pi": c["region_score"],
                                 "region_confidence": c["region_confidence"],
                                 "pay_days": c["pay_days"], "n_quotes": c["n_quotes"],
                                 "same_channel": c["same_channel"],
                                 "reason": "%s净价 ¥%.2f/500g；区域先验 %.0f（%s）；账期 %d 天"
                                           % (c["platform"], c["net_neutral_500g"], c["region_score"],
                                              c["region_confidence"], c["pay_days"]),
                                 "need_prep": c["need_prep"]})
    dc.write_csv(os.path.join(dc.OUT, "可行集打分.csv"), cand)
    dc.write_csv(os.path.join(dc.OUT, "推荐Top3_基础.csv"), reco)
    return cand, reco


def build_history():
    rows = dc.read_csv(os.path.join(dc.DATA_IN, "s1_monthly.csv"))
    out = []
    for r in rows:
        mk = (r.get("month_key") or "").strip()
        p = dc.fnum(r.get("avg_price_yuan_per_jin"))
        if len(mk) != 7 or p is None:
            continue
        out.append({"month": mk, "price_yuan_per_jin": p,
                    "index_value": dc.fnum(r.get("index_value"), ""),
                    "volume_ton": dc.fnum(r.get("volume_ton"), ""),
                    "suspect_unit": 1 if mk[5:7] == "10" else 0})
    out.sort(key=lambda x: x["month"])
    dc.write_csv(os.path.join(dc.OUT, "月度行情.csv"), out)

    others = [x["price_yuan_per_jin"] for x in out if x["month"][5:7] != "10"]
    base = mean(others)
    months = []
    for m in range(1, 13):
        v = [x["price_yuan_per_jin"] for x in out if int(x["month"][5:7]) == m and x["month"][5:7] != "10"]
        if v:
            months.append({"month": m, "n_years": len(v), "mean_price": round(mean(v), 2),
                           "seasonal_index": round(mean(v) / base * 100, 1)})
    dc.write_json(os.path.join(dc.OUT, "季节指数.json"),
                  {"months": len(out), "range": [out[0]["month"], out[-1]["month"]],
                   "october_rows": [x for x in out if x["suspect_unit"]],
                   "seasonal": months,
                   "peak": max(months, key=lambda x: x["seasonal_index"]),
                   "low": min(months, key=lambda x: x["seasonal_index"])})
    return out


def main():
    regions = build_region()
    cand, reco = build_reco(regions)
    hist = build_history()
    print("区域 %d 行；候选 %d；推荐 %d；月行情 %d 个月" % (len(regions), len(cand), len(reco), len(hist)))


if __name__ == "__main__":
    main()
