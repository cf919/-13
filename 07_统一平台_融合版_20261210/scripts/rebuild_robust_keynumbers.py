# -*- coding: utf-8 -*-
"""渠道口径切换后重算稳健统计与关键数字。

- 稳健统计.csv：全部 / 平台（淘宝·天猫·京东）/ 品种 / 等级，共 9 组 × 4 条规则
- key_numbers.json：只更新与报价集合相关的数值块，其余（评分、销量明细）保留原口径
规则：raw / mad（3.5σ，σ=1.4826×MAD）/ iqr（1.5×IQR）/ median3x（3×中位）
"""
from __future__ import annotations

import csv
import json
import statistics as st
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
D = BASE / "data" / "source" / "d"


def rd(name):
    with (D / name).open(encoding="utf-8-sig", newline="") as fh:
        r = csv.DictReader(fh)
        return list(r.fieldnames or []), list(r)


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def stats_block(vals):
    vals = [v for v in vals if v is not None]
    m = st.median(vals)
    mad = st.median([abs(v - m) for v in vals])
    sigma = 1.4826 * mad
    q = st.quantiles(vals, n=4, method="inclusive") if len(vals) >= 4 else [min(vals)] * 3
    q1, q3 = q[0], q[2]
    iqr = q3 - q1
    return {"n": len(vals), "median": round(m, 2), "mean": round(sum(vals) / len(vals), 2),
            "mad": round(mad, 2), "sigma": round(sigma, 2),
            "limit": round(m + 3.5 * sigma, 2) if sigma else round(m, 2),
            "q1": round(q1, 2), "q3": round(q3, 2),
            "lo": round(q1 - 1.5 * iqr, 2), "hi": round(q3 + 1.5 * iqr, 2),
            "median3x": round(3 * m, 2)}


def apply_rule(vals, rule, s):
    if rule == "raw":
        kept = vals
    elif rule == "mad":
        kept = [v for v in vals if abs(v - s["median"]) <= 3.5 * s["sigma"]]
    elif rule == "iqr":
        kept = [v for v in vals if s["lo"] <= v <= s["hi"]]
    else:
        kept = [v for v in vals if v <= s["median3x"]]
    n = len(vals)
    kept_n = len(kept)
    return {
        "n_valid": n, "n_kept": kept_n, "n_excluded": n - kept_n,
        "excluded_pct": round((n - kept_n) / n * 100, 1) if n else 0.0,
        "mean": round(sum(kept) / kept_n, 2) if kept_n else None,
        "median": round(st.median(kept), 2) if kept_n else None,
    }


def main():
    _, quotes = rd("净价表.csv")
    # 与 rebuild_derived_tables / init_db 同口径：按 (平台, SKU) 取最新一条
    per_key = {}
    for q in quotes:
        key = (q["platform"], q["sku_key"])
        if q["snapshot_date"] > per_key.get(key, ""):
            per_key[key] = q["snapshot_date"]
    latest = {}
    for (plat, _sku), d in per_key.items():
        if d > latest.get(plat, ""):
            latest[plat] = d
    cur = [q for q in quotes
           if q["snapshot_date"] == per_key[(q["platform"], q["sku_key"])]]
    rows = []
    groups = [("全部", cur)]
    for p in ("淘宝", "天猫", "京东"):
        groups.append((f"平台:{p}", [q for q in cur if q["platform"] == p]))
    for v, cn in (("tieguanyin", "铁观音"), ("rock_tea", "岩茶")):
        groups.append((f"品种:{cn}", [q for q in cur if q["variety"] == v]))
    for g in ("特级", "一级", "未标"):
        groups.append((f"等级:{g}", [q for q in cur if q["grade"] == g]))
    for scope, items in groups:
        vals = [fnum(q["unit_price_500g"]) for q in items]
        vals = [v for v in vals if v]
        if not vals:
            continue
        s = stats_block(vals)
        for rule in ("raw", "mad", "iqr", "median3x"):
            r = apply_rule(vals, rule, s)
            rows.append({"scope": scope, "rule": rule, **r})
    f, _ = rd("稳健统计.csv")
    with (D / "稳健统计.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=f)
        w.writeheader()
        w.writerows(rows)
    print("稳健统计:", len(rows), "行")

    # key_numbers
    kn_path = D / "key_numbers.json"
    kn = json.loads(kn_path.read_text(encoding="utf-8"))
    vals = [fnum(q["unit_price_500g"]) for q in cur]
    vals = [v for v in vals if v]
    s = stats_block(vals)
    # 主快照 = 报价行数最多的采集日（与 db.primary_snapshot 一致）
    by_day = {}
    for q in quotes:
        by_day[q["snapshot_date"]] = by_day.get(q["snapshot_date"], 0) + 1
    primary = sorted(by_day.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)[0][0]
    kn["snapshot"] = primary
    kn["snapshot_by_platform"] = latest
    kn["quotes"] = len(cur)
    kn["skus"] = len({q["sku_key"] for q in cur})
    kn["base_median"] = s["median"]
    kn["mad"] = {"median": s["median"], "mad": s["mad"], "limit": s["limit"]}
    kn["iqr"] = {"q1": s["q1"], "q3": s["q3"], "lo": s["lo"], "hi": s["hi"]}
    kn["median3x"] = s["median3x"]

    def _blk(r):
        b = apply_rule(vals, r, s)
        return {"n": b["n_kept"], "mean": b["mean"], "median": b["median"],
                "n_valid": b["n_valid"], "n_excluded": b["n_excluded"]}
    kn["rules"] = {r: _blk(r) for r in ("raw", "mad", "iqr", "median3x")}
    kn["shipped_rule"] = f"median3x({s['median3x']:.0f})"

    # 异常四分类：直接取 异常分类.csv 的最新快照口径
    try:
        _, anom = rd("异常分类.csv")
        cls: dict[str, int] = {}
        for row in anom:
            c0 = (row.get("anomaly_class") or "").strip()
            if c0:
                cls[c0] = cls.get(c0, 0) + 1
        if cls:
            kn["anomaly_class"] = dict(sorted(cls.items(), key=lambda kv: -kv[1]))
    except (OSError, KeyError):
        pass

    # 评分块：三平台分列，去掉已下线的拼多多
    rc_path = D / "店铺评分可用性.csv"
    if rc_path.exists():
        _, rc = rd("店铺评分可用性.csv")

        def _plat(sku: str) -> str:
            if sku.startswith("tmall:"):
                return "天猫"
            if sku.startswith("chabijia:"):
                return "京东"
            return "淘宝"

        per: dict[str, dict] = {}
        for row in rc:
            p0 = _plat(row.get("sku_key") or "")
            per.setdefault(p0, {"n": 0, "usable": 0})
            per[p0]["n"] += 1
            try:
                per[p0]["usable"] += int(float(row.get("usable") or 0))
            except ValueError:
                pass
        rating = kn.setdefault("rating", {})
        rating["register_by_platform"] = {
            p0: {"n": v["n"], "usable": v["usable"],
                 "coverage_pct": round(v["usable"] / v["n"] * 100, 2) if v["n"] else 0.0}
            for p0, v in per.items()}
        if "天猫" in per:
            tm = per["天猫"]
            rating["tmall_quotes"] = tm["n"]
            rating["tmall_rating_usable"] = tm["usable"]
            rating["tmall_coverage_pct"] = round(tm["usable"] / tm["n"] * 100, 2) if tm["n"] else 0.0
        rating.pop("excluded_platforms", None)
        rating["latest_active_platforms"] = ["淘宝", "天猫", "京东"]

        # 核验表（shops = 京东 + 天猫）口径，与 caliber.check("rating_usable") 对齐
        reg_n = sum(v["n"] for v in per.values())
        reg_u = sum(v["usable"] for v in per.values())
        rating["register_usable"] = reg_u
        rating["register_denominator"] = reg_n
        rating["register_coverage_pct"] = round(reg_u / reg_n * 100, 2) if reg_n else 0.0
        rating["rating_usable"] = reg_u
        rating["coverage_pct"] = round(reg_u / reg_n * 100, 2) if reg_n else 0.0

        # 全平台（三平台各自最新报价行）口径：淘宝/天猫来自报价行评分字段，京东来自核验表
        quote_cov: dict[str, dict] = {}
        for q in cur:
            p0 = q["platform"]
            quote_cov.setdefault(p0, {"n": 0, "rated": 0})
            quote_cov[p0]["n"] += 1
            if (q.get("shop_dsr_mean_10") or "").strip():
                quote_cov[p0]["rated"] += 1
        rating["quote_by_platform"] = {
            p0: {"n": v["n"], "rated": v["rated"],
                 "coverage_pct": round(v["rated"] / v["n"] * 100, 2) if v["n"] else 0.0}
            for p0, v in quote_cov.items()}
        qn = sum(v["n"] for v in quote_cov.values())
        qu = sum(v["rated"] for v in quote_cov.values())
        rating["all_platform_rating_denominator"] = qn
        rating["all_platform_rating_usable"] = qu
        rating["all_platform_rating_coverage_pct"] = round(qu / qn * 100, 2) if qn else 0.0
        eff_n = sum(v["n"] for p0, v in quote_cov.items() if p0 in ("淘宝", "天猫", "京东"))
        eff_u = sum(v["rated"] for p0, v in quote_cov.items() if p0 in ("淘宝", "天猫", "京东"))
        rating["latest_active_rating_usable"] = eff_u
        rating["latest_active_rating_denominator"] = eff_n
        rating["latest_active_rating_coverage_pct"] = round(eff_u / eff_n * 100, 2) if eff_n else 0.0

    if "sales" in kn:
        kn["sales"]["all_platform_latest_quote_rows"] = len(cur)
        with_sales = int(kn["sales"].get("all_platform_latest_rows_with_sales") or 0)
        kn["sales"]["all_platform_latest_sales_coverage_pct"] = round(
            with_sales / len(cur) * 100, 2) if cur else 0.0
        kn["sales"]["excluded_platforms"] = ["天猫"]
    kn_path.write_text(json.dumps(kn, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"key_numbers: 报价 {len(cur)} 条 / {kn['skus']} SKU；中位 {s['median']}；3 倍 {s['median3x']}")

    # 同步 meta 文案里的阈值
    p = BASE / "init_db.py"
    t = p.read_text(encoding="utf-8")
    t = t.replace('"robust_rule": "默认中位3倍（675 元/500g）；MAD3.5 与 IQR1.5 作敏感性对照"',
                  f'"robust_rule": "默认中位3倍（{s["median3x"]:.2f} 元/500g）；MAD3.5 与 IQR1.5 作敏感性对照"')
    t = t.replace('("三类异常", "SELECT COUNT(*) FROM outliers WHERE anomaly_class != \'正常\'")',
                  '("三类异常", "SELECT COUNT(*) FROM outliers WHERE anomaly_class != \'正常\'")')
    p.write_text(t, encoding="utf-8")


if __name__ == "__main__":
    main()
