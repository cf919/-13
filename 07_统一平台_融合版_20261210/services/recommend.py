import sqlite3
import statistics

from config import (
    DEFAULT_FEE_RATE, DEFAULT_LOGISTICS, PLATFORM_BARRIER_SCORE, PLATFORM_PAY_DAYS,
)

VARIETY_ALIASES = {
    "岩茶": "rock_tea", "武夷岩茶": "rock_tea", "大红袍": "rock_tea", "肉桂": "rock_tea",
    "水仙": "rock_tea", "rock_tea": "rock_tea",
    "铁观音": "tieguanyin", "安溪铁观音": "tieguanyin", "乌龙": "tieguanyin",
    "乌龙茶": "tieguanyin", "tieguanyin": "tieguanyin",
    "其他": "other", "其他茶": "other", "other": "other", "other_tea": "other",
}
VARIETY_CN = {"tieguanyin": "铁观音", "rock_tea": "岩茶", "other": "其他茶"}

FARMER_WEIGHTS = {"price": 0.45, "region": 0.15, "payback": 0.15, "barrier": 0.15, "stability": 0.10}
WEIGHT_LABELS = {"price": "净价", "region": "区域", "payback": "回款",
                 "barrier": "门槛", "stability": "稳定"}


def normalize_variety(value: str) -> str:
    v = (value or "").strip()
    if v in VARIETY_ALIASES:
        return VARIETY_ALIASES[v]
    for alias, code in VARIETY_ALIASES.items():
        if len(alias) >= 2 and alias in v:
            return code
    return ""


def normalize_weights(raw, default: dict | None = None) -> dict:
    base = dict(default or FARMER_WEIGHTS)
    if not isinstance(raw, dict):
        return base
    out = {}
    for k in base:
        try:
            out[k] = max(0.0, float(raw[k])) if k in raw else base[k]
        except (TypeError, ValueError):
            out[k] = base[k]
    total = sum(out.values())
    if total <= 0:
        return base
    return {k: round(v / total, 4) for k, v in out.items()}


def _region_prior(conn: sqlite3.Connection, province: str, variety: str) -> tuple[float | None, str]:
    if province and variety:
        row = conn.execute(
            "SELECT pi_score, confidence FROM region_prior WHERE province = ? AND variety = ?",
            (province, variety)).fetchone()
        if row and row["pi_score"] is not None:
            return float(row["pi_score"]), row["confidence"] or "先验"
    if variety:
        row = conn.execute(
            "SELECT AVG(pi_score) v FROM region_prior WHERE variety = ? AND usable_for_reco = 1",
            (variety,)).fetchone()
        if row and row["v"] is not None:
            return float(row["v"]), "品种均值（未指定省份）"
    return None, "无先验"


def _platform_metric(conn: sqlite3.Connection, platform: str, column: str, default: float) -> float:
    if column not in ("barrier_score", "stability_score", "net_score", "payback_score"):
        return float(default)
    try:
        row = conn.execute(
            "SELECT AVG(%s) v FROM feasible WHERE platform = ?" % column, (platform,)
        ).fetchone()
        return float(row["v"]) if row and row["v"] is not None else float(default)
    except sqlite3.Error:
        return float(default)


def recommend_channels(
    conn: sqlite3.Connection,
    variety: str = "",
    grade: str = "",
    quantity_jin: float = 1.0,
    has_sc: bool = False,
    can_ship: bool = True,
    advance_days: float | None = None,
    province: str = "",
    top_n: int = 3,
    weights: dict | None = None,
) -> dict:
    latest = conn.execute(
        "SELECT snapshot_date FROM quotes GROUP BY snapshot_date "
        "ORDER BY COUNT(*) DESC, snapshot_date DESC LIMIT 1").fetchone()[0]
    v = normalize_variety(variety)
    weights = normalize_weights(weights)

    sql = (
        "SELECT q.platform, q.sku_key, q.net_neutral, q.unit_price_500g, q.pay_days_used, "
        "q.freshness_flag, q.grade, q.spec_g, it.spread, it.title "
        "FROM quotes q LEFT JOIN items it ON it.sku_key = q.sku_key "
        "WHERE q.is_latest = 1 AND q.unit_price_500g BETWEEN 1 AND 10000 AND q.net_neutral IS NOT NULL"
    )
    args: list = []
    if v:
        sql += " AND q.variety = ?"
        args.append(v)
    if grade:
        sql += " AND q.grade = ?"
        args.append(grade)
    rows = conn.execute(sql, args).fetchall()
    if not rows:
        return {"ok": True, "items": [], "all_n": 0,
                "query": {"variety": v or "全部", "grade": grade or "全部",
                          "quantity_jin": quantity_jin, "province": province or "未指定"},
                "confidence": "low", "weights": weights,
                "note": "当前筛选条件下没有可比价的渠道记录"}

    by_platform: dict[str, list] = {}
    for r in rows:
        by_platform.setdefault(r["platform"], []).append(r)

    nets_by_platform = {
        p: [float(r["net_neutral"]) for r in group] for p, group in by_platform.items()
    }
    meds = [statistics.median(v2) for v2 in nets_by_platform.values()] if nets_by_platform else []
    max_med = max(meds) if meds else 0
    min_med = min(meds) if meds else 0
    prior_score, prior_basis = _region_prior(conn, province, v or "tieguanyin")
    region_basis = ("%s %s 先验 %.1f（%s）" % (province or "未指定省份", VARIETY_CN.get(v or "tieguanyin", ""),
                                              prior_score, prior_basis)
                    if prior_score is not None else "无区域先验，给中性 50")

    items = []
    for platform, group in by_platform.items():
        nets = sorted(nets_by_platform[platform])
        med_net = statistics.median(nets)
        low_net = nets[max(0, int(len(nets) * 0.1) - 1)]
        high_net = nets[min(len(nets) - 1, int(len(nets) * 0.9))]
        pay_days = statistics.median(
            [float(r["pay_days_used"]) for r in group if r["pay_days_used"] is not None]
        ) if any(r["pay_days_used"] is not None for r in group) else PLATFORM_PAY_DAYS.get(platform, 15)

        if max_med > 0:
            price_score = med_net / max_med * 100
        else:
            span = max_med - min_med
            price_score = (med_net - min_med) / span * 100 if span else 0.0
        price_score = max(0.0, min(100.0, price_score))
        region_score = prior_score if prior_score is not None else 50.0
        payback_score = max(0.0, 100.0 - float(pay_days) * 2)
        base_barrier = _platform_metric(conn, platform, "barrier_score",
                                       float(PLATFORM_BARRIER_SCORE.get(platform, 60)))
        barrier_score = base_barrier
        if platform == "京东" and not has_sc:
            barrier_score -= 25
        if not can_ship and platform in ("淘宝", "京东"):
            barrier_score -= 20
        barrier_score = max(0.0, min(100.0, barrier_score))

        stability_score = _platform_metric(conn, platform, "stability_score", 60.0)
        stability_basis = "可行集表 stability_score（字段缺失时给中性 60）"

        breakdown = {
            "price": round(price_score, 1),
            "region": round(region_score, 1),
            "payback": round(payback_score, 1),
            "barrier": round(barrier_score, 1),
            "stability": round(stability_score, 1),
        }
        total = sum(breakdown[k] * weights[k] for k in weights)

        needs = []
        if platform == "京东" and not has_sc:
            needs.append("需补齐 SC 食品生产许可证")
        if not can_ship and platform in ("淘宝", "京东"):
            needs.append("需自行发货或找代发")
        if advance_days is not None and float(pay_days) > float(advance_days):
            needs.append(f"账期 {pay_days:g} 天超过可垫资 {advance_days:g} 天")

        samples = sorted(group, key=lambda r: float(r["net_neutral"]), reverse=True)
        items.append({
            "platform": platform,
            "sku_n": len({r["sku_key"] for r in group}),
            "avg_net": round(med_net, 2),
            "net_low": round(low_net, 2),
            "net_high": round(high_net, 2),
            "net_best": round(samples[0]["net_neutral"], 2),
            "pay_days": int(round(float(pay_days))),
            "fee_rate": DEFAULT_FEE_RATE.get(platform),
            "logistics": DEFAULT_LOGISTICS.get(platform),
            "scores": {WEIGHT_LABELS[k]: breakdown[k] for k in breakdown},
            "score_breakdown": breakdown,
            "weights": weights,
            "total": round(total, 1),
            "reason": _reason(platform, med_net, int(round(float(pay_days))), barrier_score,
                              stability_basis, region_basis),
            "needs": needs,
            "sample_sku": samples[0]["sku_key"],
            "sample_title": samples[0]["title"],
            "grade": samples[0]["grade"],
            "freshness": samples[0]["freshness_flag"],
        })

    items.sort(key=lambda x: x["total"], reverse=True)
    return {
        "ok": True,
        "query": {"variety": v or "全部", "grade": grade or "全部",
                  "quantity_jin": quantity_jin, "province": province or "未指定"},
        "items": items[:top_n],
        "all_n": len(items),
        "confidence": "medium",
        "weights": weights,
        "region_basis": region_basis,
        "snapshot": latest,
        "note": ("区域分来自区域先验表（行业口径 + 新闻提及），非本项目实测需求；"
                 "稳定分取可行集表 stability_score，字段缺失时给中性 60 分。"),
    }


def _reason(platform: str, avg_net: float, pay_days: int, barrier_score: float,
            stability_basis: str, region_basis: str) -> str:
    parts = [f"中性净价 {avg_net:.2f} 元/500g"]
    if pay_days <= 7:
        parts.append("回款快（约 7 天）")
    elif pay_days >= 30:
        parts.append("回款慢（约 30 天），需垫资")
    else:
        parts.append(f"回款约 {pay_days} 天")
    parts.append("门槛分 %.0f" % barrier_score)
    parts.append(stability_basis)
    parts.append("区域依据：" + region_basis)
    return "；".join(parts)