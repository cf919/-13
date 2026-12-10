import json
import statistics
from datetime import datetime

from config import (
    CONSUMER_WEIGHTS,
    CONSUMER_WEIGHTS_WITH_SHOP,
    SHOP_COVERAGE_THRESHOLD,
    SHOP_QUALITY_WEIGHTS,
    SOURCE_D,
)


def _one(conn, sql, args=()):
    row = conn.execute(sql, args).fetchone()
    return row[0] if row else None


def _median(values):
    vals = [float(v) for v in values if v is not None]
    return round(statistics.median(vals), 2) if vals else None


def _mean(values):
    vals = [float(v) for v in values if v is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def load_key_numbers() -> dict:
    try:
        with open(SOURCE_D / "key_numbers.json", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def snapshot_caliber(conn) -> dict:
    latest = _one(conn, "SELECT MAX(snapshot_date) FROM quotes")
    args = (latest,)
    list_prices = [r[0] for r in conn.execute(
        "SELECT unit_price_500g FROM quotes WHERE snapshot_date = ?", args)]
    nets = {col: [r[0] for r in conn.execute(
        "SELECT %s FROM quotes WHERE snapshot_date = ? AND %s IS NOT NULL" % (col, col), args)]
        for col in ("net_opt", "net_neutral", "net_cons")}

    median_list = _median(list_prices)
    median_neutral = _median(nets["net_neutral"])
    mean_list = _mean(list_prices)
    mean_neutral = _mean(nets["net_neutral"])

    robust = {}
    for r in conn.execute("SELECT scope, rule, n_valid, n_kept, n_excluded, mean, median FROM robust"):
        robust.setdefault(r["scope"], {})[r["rule"]] = {
            "n_valid": r["n_valid"], "n_kept": r["n_kept"],
            "n_excluded": r["n_excluded"], "mean": r["mean"], "median": r["median"],
        }

    platforms = []
    for p in ("淘宝", "京东", "拼多多"):
        full = [r[0] for r in conn.execute(
            "SELECT unit_price_500g FROM quotes WHERE snapshot_date = ? AND platform = ?", (latest, p))]
        kept = [r[0] for r in conn.execute(
            "SELECT unit_price_500g FROM quotes WHERE snapshot_date = ? AND platform = ? "
            "AND robust_keep = 1", (latest, p))]
        platforms.append({
            "platform": p, "n_full": len(full), "n_robust": len(kept),
            "median_full": _median(full), "median_robust": _median(kept),
        })

    anomaly = {r["anomaly_class"]: r["n"] for r in conn.execute(
        "SELECT anomaly_class, COUNT(*) n FROM outliers GROUP BY anomaly_class")}
    anomaly_total = sum(v for k, v in anomaly.items() if k != "正常")

    shop = conn.execute("SELECT COUNT(*) n, SUM(usable) u FROM shops").fetchone()
    shop_status = {r["rating_status"]: r["n"] for r in conn.execute(
        "SELECT rating_status, COUNT(*) n FROM shops GROUP BY rating_status")}

    region = conn.execute(
        "SELECT COUNT(DISTINCT province) p, COUNT(*) n, SUM(usable_for_reco) u FROM region_prior").fetchone()
    region_by_variety = {r["variety"]: r["u"] for r in conn.execute(
        "SELECT variety, SUM(usable_for_reco) u FROM region_prior GROUP BY variety")}

    monthly = conn.execute(
        "SELECT MIN(month) a, MAX(month) b, COUNT(*) n, SUM(CASE WHEN suspect_unit = 0 THEN 1 ELSE 0 END) v "
        "FROM monthly").fetchone()
    season = {str(r["month"]): {"index": r["seasonal_index"], "mean_price": r["mean_price"],
                               "n_years": r["n_years"]}
              for r in conn.execute("SELECT * FROM season")}

    spread_median = _median([r[0] for r in conn.execute(
        "SELECT spread FROM items WHERE spread IS NOT NULL AND spread > 1")])

    pairs = conn.execute("SELECT COUNT(*) n, SUM(in_7day_set) w FROM pairs").fetchone()
    negative_n = _one(conn, "SELECT COUNT(*) FROM quotes WHERE snapshot_date = ? AND net_negative = 1", args)

    wide = conn.execute(
        "SELECT COUNT(*) n, SUM(CASE WHEN ch_matched IN ('True','1',1) THEN 1 ELSE 0 END) m "
        "FROM wide_865").fetchone()

    key = load_key_numbers()
    key_mismatch = []

    def check(label, actual, expected):
        if expected is None:
            return
        if str(actual) != str(expected) and not (
                isinstance(actual, float) and isinstance(expected, (int, float))
                and abs(actual - expected) < 0.011):
            key_mismatch.append({"item": label, "db": actual, "key_numbers": expected})

    check("quotes", _one(conn, "SELECT COUNT(*) FROM quotes WHERE snapshot_date = ?", args), key.get("quotes"))
    check("skus", _one(conn, "SELECT COUNT(DISTINCT sku_key) FROM quotes WHERE snapshot_date = ?", args), key.get("skus"))
    for cls, v in (key.get("anomaly_class") or {}).items():
        check("anomaly:" + cls, anomaly.get(cls), v)
    for rule, v in (key.get("rules") or {}).items():
        row = robust.get("全部", {}).get(rule)
        if row:
            check("robust:%s:n" % rule, row["n_kept"], v.get("n"))
            check("robust:%s:median" % rule, row["median"], v.get("median"))
    check("rating_usable", shop["u"], (key.get("rating") or {}).get("rating_usable"))
    check("spread_median", spread_median, None)

    return {
        "snapshot": latest,
        "latest_month": monthly["b"],
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "quotes": {"n": conn.execute("SELECT COUNT(*) FROM quotes WHERE snapshot_date = ?", args).fetchone()[0],
                   "skus": conn.execute(
                       "SELECT COUNT(DISTINCT sku_key) FROM quotes WHERE snapshot_date = ?", args).fetchone()[0],
                   "all_snapshots": conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0],
                   "snapshots": conn.execute("SELECT COUNT(DISTINCT snapshot_date) FROM quotes").fetchone()[0]},
        "wide": {"rows": wide["n"], "matched": wide["m"],
                 "matched_pct": round(wide["m"] / wide["n"] * 100, 1) if wide["n"] else 0},
        "price": {
            "median": {"list": median_list, "opt": _median(nets["net_opt"]),
                       "neutral": median_neutral, "cons": _median(nets["net_cons"])},
            "mean": {"list": mean_list, "neutral": mean_neutral},
        },
        "keep_ratio": {
            "median_pct": round(median_neutral / median_list * 100, 1) if median_list else None,
            "mean_pct": round(mean_neutral / mean_list * 100, 1) if mean_list else None,
            "definition": "median_pct = 中性净价中位 ÷ 挂牌中位；mean_pct = 均值 ÷ 均值",
        },
        "negative": {"n": negative_n,
                     "pct": round(negative_n / len(list_prices) * 100, 1) if list_prices else 0},
        "robust": robust,
        "platforms": platforms,
        "anomaly": anomaly,
        "anomaly_total": anomaly_total,
        "shop": {"quotes": shop["n"], "usable": shop["u"],
                 "coverage_pct": round((shop["u"] or 0) / shop["n"] * 100, 1) if shop["n"] else 0,
                 "status": shop_status,
                 "taobao_rating_records": (key.get("rating") or {}).get("taobao_rating_records"),
                 "target_pct": round(SHOP_COVERAGE_THRESHOLD * 100, 1)},
        "region": {"provinces": region["p"], "rows": region["n"], "usable": region["u"],
                   "usable_by_variety": region_by_variety,
                   "note": "指数 = 行业先验 80% + 新闻提及 20%，标先验，不参与定价"},
        "spread_median": spread_median,
        "monthly": {"n": monthly["n"], "valid": monthly["v"], "first": monthly["a"], "latest": monthly["b"],
                    "suspect_note": "10 月单价疑似单位混用，已单列不进季节指数"},
        "season": season,
        "pairs": {"n": pairs["n"], "in_7day": pairs["w"]},
        "weights": {**CONSUMER_WEIGHTS,
                    "target": dict(CONSUMER_WEIGHTS_WITH_SHOP),
                    "shop_quality": dict(SHOP_QUALITY_WEIGHTS),
                    "coverage_threshold": SHOP_COVERAGE_THRESHOLD,
                    "farmer": {"price": 0.45, "region": 0.15, "payback": 0.15,
                               "barrier": 0.15, "stability": 0.10}},
        "key_numbers": key,
        "key_mismatch": key_mismatch,
        "source": {
            "db": "data/tea_platform.sqlite（SQL 实时计算）",
            "key_numbers": "data/source/d/key_numbers.json",
            "tables": ["quotes", "items", "outliers", "shops", "robust", "region_prior",
                       "monthly", "season", "pairs", "wide_865"],
        },
    }


def footer(conn, extra: str | None = None) -> str:
    c = snapshot_caliber(conn)
    lines = [
        "——",
        "数据来源：%s；口径文件 %s" % (c["source"]["db"], c["source"]["key_numbers"]),
        "口径日期：快照 %s ｜ 月度行情最新 %s（有效 %d/%d 个月）｜ 生成 %s" % (
            c["snapshot"], c["latest_month"], c["monthly"]["valid"], c["monthly"]["n"],
            c["generated_at"][:16].replace("T", " ")),
        "核心口径：报价 %d 条 / %d SKU；中性净价中位 %s（保留率 %s%%）；异常 %d 条；店铺评分可用 %d/%d（%s%%）" % (
            c["quotes"]["n"], c["quotes"]["skus"], c["price"]["median"]["neutral"],
            c["keep_ratio"]["median_pct"], c["anomaly_total"],
            c["shop"]["usable"], c["shop"]["quotes"], c["shop"]["coverage_pct"]),
    ]
    if extra:
        lines.append(extra)
    if c["key_mismatch"]:
        lines.append("警告：key_numbers.json 与库有 %d 处差异，已以库为准" % len(c["key_mismatch"]))
    return "\n".join(lines)

def doc_checks() -> dict:
    from config import BASE_DIR
    path = BASE_DIR / "knowledge" / "docs" / "01_口径与数字.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {"ok": False, "missing": ["文档缺失"], "path": str(path)}
    required = ["567 条", "432", "167.60", "74.5%", "2.05×", "1.30×", "33.0%", "66 个月", "16 省", "287"]
    missing = [x for x in required if x not in text]
    return {"ok": not missing, "missing": missing, "path": str(path)}
