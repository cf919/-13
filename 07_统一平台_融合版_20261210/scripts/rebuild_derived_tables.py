# -*- coding: utf-8 -*-
"""渠道口径切换后重算 D 层派生表：淘宝 / 天猫 / 京东。

前置：scripts/build_tmall_quotes.py 已把 净价表.csv 里的拼多多替换为天猫。
本脚本按平台既有统计口径重算：
  SKU净价宽表.csv / 异常分类.csv / 日汇总.csv / 店铺评分可用性.csv
  宽表_865.csv / 可行集打分.csv / 推荐Top3.csv

天猫口径说明（写进文档，不隐藏）：
- 天猫只有 2026-12-05（75 条）与 2026-11-24（1 条）单点价格，无 7 日序列；
- 异常分类里天猫只会出现「极端报价 / 规格存疑」，不参与「价格扰动」（需跨日）；
- 可行集的天猫稳定性不评分（单日样本），总分按剩余四维权重归一；
- 天猫门槛分 = 同省同组淘宝门槛 + 10（天猫需企业资质与保证金）。
"""
from __future__ import annotations

import csv
import json
import re
import statistics as st
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
D = BASE / "data" / "source" / "d"

VARIETY_CN = {"tieguanyin": "铁观音", "rock_tea": "岩茶", "other": "其他茶"}
W = {"net": 0.45, "region": 0.15, "payback": 0.15, "barrier": 0.15, "stability": 0.10}


def rd(name: str) -> tuple[list[str], list[dict]]:
    with (D / name).open(encoding="utf-8-sig", newline="") as fh:
        r = csv.DictReader(fh)
        return list(r.fieldnames or []), list(r)


def wr(name: str, fields: list[str], rows: list[dict]) -> None:
    with (D / name).open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def fnum(v, default=None):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return default


def med(vals):
    vals = [v for v in vals if v is not None]
    return round(st.median(vals), 2) if vals else None


def q(vals, p):
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    k = max(0, min(len(vals) - 1, int(round((len(vals) - 1) * p))))
    return round(vals[k], 2)


def spec_in_title(title: str) -> bool:
    return bool(re.search(r"\d+(?:\.\d+)?\s*(?:g|G|克|kg|KG|千克|斤)", title or ""))


def main() -> None:
    _, quotes = rd("净价表.csv")
    # “最新快照”= 每个 (平台, SKU) 自己的最新一条报价，而不是“平台最新采集日”。
    # 天猫有 75 条在 2026-12-05、1 条在 2026-11-24（人工核验），按采集日取会漏掉后者，
    # 导致该 SKU 在比价表里整条消失；按 SKU 取最新则 76 条全部进入最新口径。
    latest = {}
    for q_ in quotes:
        key = (q_["platform"], q_["sku_key"])
        if q_["snapshot_date"] > latest.get(key, ""):
            latest[key] = q_["snapshot_date"]
    plat_latest = {}
    for (plat, _sku), d in latest.items():
        if d > plat_latest.get(plat, ""):
            plat_latest[plat] = d
    print("各平台最新采集日:", plat_latest)
    cur = [q_ for q_ in quotes
           if q_["snapshot_date"] == latest[(q_["platform"], q_["sku_key"])]]
    print("最新快照条数:", len(cur))

    # ---------- 1. SKU 净价宽表 ----------
    by_sku = defaultdict(list)
    for q_ in quotes:
        by_sku[q_["sku_key"]].append(q_)
    item_rows = []
    for sku, rows in by_sku.items():
        rows.sort(key=lambda x: x["snapshot_date"])
        units = [fnum(r["unit_price_500g"]) for r in rows]
        units = [u for u in units if u is not None]
        nets = [(r["platform"], fnum(r["net_中性"])) for r in rows]
        nets = [(p, n) for p, n in nets if n is not None]
        best = max(nets, key=lambda x: x[1])[0] if nets else ""
        first, last = units[0], units[-1]
        head = rows[0]
        item_rows.append({
            "sku_key": sku, "title": head["title"], "variety": head["variety"],
            "variety_cn": VARIETY_CN.get(head["variety"], "其他茶"),
            "grade": head["grade"], "craft": head["craft"], "pack": head["pack"],
            "spec_g": head["spec_g"], "platform_n": len({r["platform"] for r in rows}),
            "platforms": "、".join(sorted({r["platform"] for r in rows})),
            "price_min": min(units), "price_max": max(units), "price_med": med(units),
            "spread": round(max(units) / min(units), 2) if units and min(units) > 0 else None,
            "net_opt_med": med([fnum(r["net_乐观"]) for r in rows]),
            "net_neutral_med": med([fnum(r["net_中性"]) for r in rows]),
            "net_cons_med": med([fnum(r["net_保守"]) for r in rows]),
            "net_best_platform": best,
            "net_best": max((n for _, n in nets), default=None),
            "net_worst": min((n for _, n in nets), default=None),
            "days": len({r["snapshot_date"] for r in rows}), "n_quotes": len(rows),
            "price_first": first, "price_last": last,
            "price_change_pct": round((last - first) / first * 100, 2) if first else None,
            "url": head["url"], "negative": sum(1 for _, n in nets if n < 0),
        })
    f, _ = rd("SKU净价宽表.csv")
    item_rows.sort(key=lambda x: x["sku_key"])
    wr("SKU净价宽表.csv", f, item_rows)
    print("SKU 宽表:", len(item_rows), "行")

    # ---------- 2. 异常分类（各平台最新快照） ----------
    units_all = [fnum(r["unit_price_500g"]) for r in cur if fnum(r["unit_price_500g"])]
    med_all = st.median(units_all)
    thr_all = round(med_all * 3, 2)
    var_med = {}
    for v in {r["variety"] for r in cur}:
        vals = [fnum(r["unit_price_500g"]) for r in cur if r["variety"] == v]
        var_med[v] = st.median([x for x in vals if x]) if vals else None
    # 跨平台价差
    by_sku_cur = defaultdict(list)
    for r in cur:
        by_sku_cur[r["sku_key"]].append(r)
    spread_hit = {}
    for sku, rows in by_sku_cur.items():
        vals = [fnum(r["unit_price_500g"]) for r in rows if fnum(r["unit_price_500g"])]
        if len(vals) >= 2 and min(vals) > 0:
            ratio = max(vals) / min(vals)
            if ratio >= 1.8:
                spread_hit[sku] = (round(ratio, 2), len({r["platform"] for r in rows}))

    anomaly_rows = []
    for r in cur:
        unit = fnum(r["unit_price_500g"]) or 0
        spec = fnum(r["spec_g"]) or 0
        cls, rule, note = "正常", "", ""
        if unit > thr_all:
            cls, rule = "极端报价", f"中位3倍({thr_all:.0f})"
            note = f"单价 {unit:.2f} 高于全体中位 3 倍 {thr_all:.2f}"
        elif (var_med.get(r["variety"]) and unit > var_med[r["variety"]] * 3):
            cls, rule = "规格存疑", "单价偏离品种中位3倍"
            note = f"单价 {unit:.2f} 高于{VARIETY_CN.get(r['variety'],'该品种')}中位 {var_med[r['variety']]:.2f} 的 3 倍"
        elif spec and spec < 20:
            cls, rule, note = "规格存疑", "净含量<20g", f"净含量 {spec:.0f}g 低于 20g"
        elif r["pack"] == "未标" and spec == 500 and not spec_in_title(r["title"]):
            cls, rule, note = "规格存疑", "标题未标净含量", "标题未标净含量，按 500g 假设折算"
        elif r["sku_key"] in spread_hit:
            ratio, n = spread_hit[r["sku_key"]]
            cls, rule = "价格扰动", "跨平台价差>=1.8"
            note = f"同款跨 {n} 平台，最高/最低 {ratio}"
        anomaly_rows.append({
            "sku_key": r["sku_key"], "platform": r["platform"], "variety": r["variety"],
            "grade": r["grade"], "pack": r["pack"], "spec_g": r["spec_g"],
            "unit_price_500g": r["unit_price_500g"], "net_neutral": r["net_中性"],
            "snapshot_date": r["snapshot_date"], "anomaly_class": cls,
            "rule": rule, "note": note, "robust_keep": r["robust_keep"] or "1",
        })
    f, _ = rd("异常分类.csv")
    wr("异常分类.csv", f, anomaly_rows)
    cnt = defaultdict(int)
    for r in anomaly_rows:
        cnt[r["anomaly_class"]] += 1
    print("异常分类:", dict(cnt), "合计", len(anomaly_rows))

    # ---------- 3. 日汇总 ----------
    day = defaultdict(list)
    for r in quotes:
        day[(r["snapshot_date"], r["platform"])].append(r)
    daily_rows = []
    for (date, pf), rows in sorted(day.items()):
        nets = [fnum(r["net_中性"]) for r in rows]
        nets = [n for n in nets if n is not None]
        neg = sum(1 for n in nets if n < 0)
        daily_rows.append({
            "date": date, "platform": pf, "n": len(rows),
            "skus": len({r["sku_key"] for r in rows}),
            "unit_median": med([fnum(r["unit_price_500g"]) for r in rows]),
            "net_median": med(nets), "net_p10": q(nets, 0.1), "net_p90": q(nets, 0.9),
            "neg_pct": round(neg / len(nets) * 100, 1) if nets else 0.0,
        })
    f, _ = rd("日汇总.csv")
    wr("日汇总.csv", f, daily_rows)
    print("日汇总:", len(daily_rows), "行")

    # ---------- 4. 配对标定：保留淘宝/京东，剔除拼多多 ----------
    f, pairs = rd("配对质检.csv")
    keep = [p for p in pairs if "拼多多" not in (p["platform_hi"], p["platform_lo"])]
    for i, p in enumerate(keep, 1):
        p["pair_id"] = f"B2-{i:03d}"
    wr("配对质检.csv", f, keep)
    print("配对质检:", len(keep), "行（剔除", len(pairs) - len(keep), "行拼多多）")

    # ---------- 5. 店铺评分可用性：京东 + 天猫 ----------
    f, shops = rd("店铺评分可用性.csv")
    # 保留京东（chabijia:）部分，天猫部分整体重建，脚本可重复执行
    shops = [s for s in shops if not s["sku_key"].startswith("tmall:")]
    tmall_cur = {}
    for x in cur:
        if x["platform"] == "天猫":
            tmall_cur[x["sku_key"]] = x
    for i, r in enumerate(sorted(tmall_cur.values(), key=lambda x: x["sku_key"]), 1):
        dsr = fnum(r["shop_dsr_mean_10"])
        shops.append({
            "sku_key": r["sku_key"], "title": r["title"],
            "unit_price_500g": r["unit_price_500g"],
            "match_status": "B6商品ID与天猫商品页ID一一匹配",
            "rating_status": r["shop_rating_status"],
            "dsr_mean_10": "" if dsr is None else f"{dsr:.2f}",
            "dsr_n": "1" if dsr is not None else "0",
            "evidence": f"data/source/d/天猫商品信息_20261205.csv 第{i}行",
            "usable": "1" if dsr is not None else "0",
            "shop_tier": r["shop_tier"],
        })
    wr("店铺评分可用性.csv", f, shops)
    print("店铺评分可用性:", len(shops), "行")

    # ---------- 6. 宽表 865：刷新渠道列 ----------
    f, wide = rd("宽表_865.csv")
    for row in wide:
        sku = row["sku_key"]
        rows = by_sku.get(sku, [])
        if not rows:
            row.update({"ch_matched": "0", "ch_platform_n": "0", "ch_platforms": "",
                        "ch_price_min": "", "ch_price_max": "", "ch_price_med": "",
                        "ch_spread": "", "ch_spec_g": "", "ch_days": "",
                        "ch_latest_date": "", "ch_latest_price_med": "",
                        "ch_anomaly_rules": "", "ch_anomaly_sev": "",
                        "net_neutral_med": "", "net_opt_med": "", "net_cons_med": "",
                        "net_best_platform": "", "net_best": "", "net_worst": "",
                        "n_quotes": "0", "days": "0", "price_change_pct": "",
                        "keep_ratio_pct": "", "data_status": "无匹配报价"})
            continue
        units = [fnum(r["unit_price_500g"]) for r in rows]
        units = [u for u in units if u]
        nets = [(r["platform"], fnum(r["net_中性"])) for r in rows]
        nets = [(p, n) for p, n in nets if n is not None]
        last_date = max(r["snapshot_date"] for r in rows)
        last_rows = [r for r in rows if r["snapshot_date"] == last_date]
        cls = sorted({a["anomaly_class"] for a in anomaly_rows if a["sku_key"] == sku})
        row.update({
            "platform_n": str(len({r["platform"] for r in rows})),
            "price_min": f"{min(units):.2f}", "price_max": f"{max(units):.2f}",
            "unit_price_500g_min": f"{min(units):.2f}",
            "net_neutral_med": f"{med([n for _, n in nets]):.2f}" if nets else "",
            "net_opt_med": f"{med([fnum(r['net_乐观']) for r in rows]):.2f}",
            "net_cons_med": f"{med([fnum(r['net_保守']) for r in rows]):.2f}",
            "net_best_platform": max(nets, key=lambda x: x[1])[0] if nets else "",
            "net_best": f"{max(n for _, n in nets):.2f}" if nets else "",
            "net_worst": f"{min(n for _, n in nets):.2f}" if nets else "",
            "n_quotes": str(len(rows)), "days": str(len({r["snapshot_date"] for r in rows})),
            "ch_matched": "1", "ch_platform_n": str(len({r["platform"] for r in rows})),
            "ch_platforms": "、".join(sorted({r["platform"] for r in rows})),
            "ch_price_min": f"{min(units):.2f}", "ch_price_max": f"{max(units):.2f}",
            "ch_price_med": f"{med(units):.2f}",
            "ch_spread": f"{max(units)/min(units):.2f}" if min(units) > 0 else "",
            "ch_spec_g": rows[0]["spec_g"], "ch_days": str(len({r['snapshot_date'] for r in rows})),
            "ch_latest_date": last_date,
            "ch_latest_price_med": f"{med([fnum(r['unit_price_500g']) for r in last_rows]):.2f}",
            "ch_anomaly_rules": "、".join(c for c in cls if c != "正常"),
            "ch_anomaly_sev": str(max([3 if c == "极端报价" else 2 if c == "规格存疑" else 1
                                       for c in cls] or [0])),
            "data_status": "有报价",
        })
    wr("宽表_865.csv", f, wide)
    print("宽表 865 刷新完成")

    # ---------- 7. 可行集：拼多多行 → 天猫行 ----------
    f, feas = rd("可行集打分.csv")
    tmall_rows = [r for r in quotes if r["platform"] == "天猫"]
    # 天猫按 (variety, grade) 的净价中位
    tg = defaultdict(list)
    for r in tmall_rows:
        tg[(r["variety"], r["grade"])].append(fnum(r["net_中性"]))
    tmall_net = {k: med(v) for k, v in tg.items()}
    tmall_n = {k: len(v) for k, v in tg.items()}
    # 淘宝门槛分索引
    tb_barrier = {(x["profile"], x["variety"], x["grade"], x["province"]): fnum(x["barrier_score"])
                  for x in feas if x["platform"] == "淘宝"}
    new_feas = []
    for x in feas:
        if x["platform"] != "拼多多":
            new_feas.append(x)
            continue
        key = (x["variety"], x["grade"])
        base_net = tmall_net.get(key)
        if base_net is None:
            continue
        delta = fnum(x["logistics_delta"], 0.0) or 0.0
        net = round(base_net - delta, 2)
        row = dict(x)
        row["platform"] = "天猫"
        row["n_quotes"] = str(tmall_n.get(key, 0))
        row["net_neutral_500g"] = f"{net:.2f}"
        row["pay_days"] = "15"
        row["payback_score"] = "66.7"
        tb = tb_barrier.get((x["profile"], x["variety"], x["grade"], x["province"]))
        row["barrier_score"] = f"{min(100.0, (tb or 60) + 10):.0f}"
        row["stability_score"] = ""
        row["state"] = "条件可行"
        row["income_500jin"] = f"{net * 500:.1f}"
        row["need_prep"] = "需企业营业执照与品牌授权/商标；保证金按类目 5–15 万；稳定性待补 7 日序列"
        new_feas.append(row)
    # 重新归一 net_score 与 total_score（天猫缺稳定性 → 按剩余四维归一）
    groups = defaultdict(list)
    for x in new_feas:
        groups[(x["profile"], x["variety"], x["grade"])].append(x)
    for key, rows in groups.items():
        max_net = max((fnum(r["net_neutral_500g"], 0) or 0) for r in rows) or 1
        for r in rows:
            net_score = round((fnum(r["net_neutral_500g"], 0) or 0) / max_net * 100, 1)
            r["net_score"] = f"{net_score:.1f}"
            wsum = W["net"] + W["region"] + W["payback"] + W["barrier"]
            total = (W["net"] * net_score
                     + W["region"] * (fnum(r["region_score"], 0) or 0)
                     + W["payback"] * (fnum(r["payback_score"], 0) or 0)
                     + W["barrier"] * (fnum(r["barrier_score"], 0) or 0))
            stab = fnum(r["stability_score"])
            if stab is not None:
                wsum += W["stability"]
                total += W["stability"] * stab
            r["total_score"] = f"{round(total / wsum, 1):.1f}"
    wr("可行集打分.csv", f, new_feas)
    by_pf = defaultdict(int)
    for r in new_feas:
        by_pf[r["platform"]] += 1
    print("可行集:", len(new_feas), dict(by_pf))

    # ---------- 8. 推荐 Top3 ----------
    f, old_reco = rd("推荐Top3.csv")
    note = "店铺评分按平台分列：天猫 74/76 可用、淘宝 304/314、京东 35/106；店铺权重仍按京东口径回退为 0"
    reason_tpl = "{pf}净价 ¥{net:.2f}/500g；区域先验 {pi:.0f}（{conf}）；账期 {pay} 天"
    prep = {
        "淘宝": "需营业执照（个体户即可）或代运营；初级农产品可免 SC",
        "天猫": "需企业营业执照与品牌授权/商标；保证金按类目 5–15 万",
        "京东": "需营业执照、SC 与开票能力，可承受 30 天账期",
    }
    reco_rows = []
    order = sorted(groups.items(), key=lambda kv: kv[0])
    for key, rows in order:
        rows_sorted = sorted(rows, key=lambda r: fnum(r["total_score"], 0), reverse=True)[:3]
        for rank, r in enumerate(rows_sorted, 1):
            pay = fnum(r["pay_days"], 15)
            reco_rows.append({
                "profile": r["profile"], "variety": r["variety"],
                "variety_cn": VARIETY_CN.get(r["variety"], "其他茶"), "grade": r["grade"],
                "rank": str(rank), "platform": r["platform"], "province": r["province"],
                "state": r["state"], "total_score": r["total_score"],
                "net_neutral_500g": r["net_neutral_500g"], "income_500jin": r["income_500jin"],
                "region_pi": r["region_score"], "region_confidence": r["region_confidence"],
                "pay_days": r["pay_days"], "n_quotes": r["n_quotes"], "same_channel": "0",
                "reason": reason_tpl.format(pf=r["platform"], net=fnum(r["net_neutral_500g"], 0),
                                            pi=fnum(r["region_score"], 0),
                                            conf=r["region_confidence"], pay=f"{pay:.0f}"),
                "need_prep": prep.get(r["platform"], ""),
                "shop_quality_available": "0", "shop_quality_note": note,
            })
    f, _ = rd("推荐Top3.csv")
    wr("推荐Top3.csv", f, reco_rows)
    print("推荐Top3:", len(reco_rows), "行")
    print("平台分布:", {p: sum(1 for r in reco_rows if r['platform'] == p) for p in ('淘宝', '天猫', '京东')})


if __name__ == "__main__":
    main()
