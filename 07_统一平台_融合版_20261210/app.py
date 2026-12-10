import json
import os
import re
import sqlite3

import pandas as pd
from flask import (Flask, g, jsonify, redirect, render_template, request, send_file,
                   send_from_directory)

import db
from config import (
    BASE_DIR, CORS_ENABLED, CORS_ORIGIN, DB_PATH, HOST, PORT, DEFAULT_FEE_RATE, DEFAULT_LOGISTICS,
    MIN_SPEC_G_DEFAULT, MONTH_RE, PLATFORM_BARRIER_SCORE, PLATFORM_PAY_DAYS, REPORT_DIR,
)
from services import (
    agent, alerts, caliber, consumer_recommend, pricing, rag, recommend, region, report,
)

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

MONTH_PATTERN = re.compile(MONTH_RE)

SORT_COLUMN_MAP = {
    "unit_price_500g": "cp.unit_price_500g",
    "net_neutral": "np.net_neutral",
    "rating": "cp.shop_dsr_mean_10",
    "spec_g": "cp.spec_g",
    "ch_spread": "it.spread",
    "spread": "it.spread",
    "shop_dsr": "cp.shop_dsr_mean_10",
}
DROP_SORT_FIELDS = ["features.ch_spread"]


class ApiError(Exception):
    def __init__(self, message, *, code="bad_request", param=None, status=400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.param = param
        self.status = status


@app.errorhandler(ApiError)
def handle_api_error(err: ApiError):
    body = {"ok": False, "error": err.message, "code": err.code}
    if err.param:
        body["param"] = err.param
    return jsonify(body), err.status


@app.errorhandler(sqlite3.Error)
def handle_db_error(err: sqlite3.Error):
    return jsonify({"ok": False, "error": "数据库查询失败，请先运行 python init_db.py --force",
                    "code": "db_error", "detail": type(err).__name__}), 500


def parse_int(value, default, *, name, minimum=None, maximum=None, required=False):
    if value in (None, ""):
        if required:
            raise ApiError(f"缺少参数 {name}", code="missing_param", param=name)
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ApiError(f"参数 {name} 必须为整数", code="invalid_param", param=name)
    if not num.is_integer():
        raise ApiError(f"参数 {name} 必须为整数", code="invalid_param", param=name)
    num = int(num)
    if minimum is not None and num < minimum:
        raise ApiError(f"参数 {name} 不得小于 {minimum}", code="invalid_param", param=name)
    if maximum is not None and num > maximum:
        raise ApiError(f"参数 {name} 不得大于 {maximum}", code="invalid_param", param=name)
    return num


def parse_float(value, default, *, name, minimum=None, maximum=None, required=False):
    if value in (None, ""):
        if required:
            raise ApiError(f"缺少参数 {name}", code="missing_param", param=name)
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ApiError(f"参数 {name} 必须为数字", code="invalid_param", param=name)
    if num != num or num in (float("inf"), float("-inf")):
        raise ApiError(f"参数 {name} 必须为有限数字", code="invalid_param", param=name)
    if minimum is not None and num < minimum:
        raise ApiError(f"参数 {name} 不得小于 {minimum}", code="invalid_param", param=name)
    if maximum is not None and num > maximum:
        raise ApiError(f"参数 {name} 不得大于 {maximum}", code="invalid_param", param=name)
    return num


def parse_flag(value, default=True):
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in ("1", "true", "on", "yes")


def parse_month(value, default=None, *, name="month"):
    month = str(value).strip() if value not in (None, "") else (default or "")
    if not month:
        raise ApiError(f"缺少参数 {name}", code="missing_param", param=name)
    if not MONTH_PATTERN.match(month):
        raise ApiError(f"参数 {name} 格式应为 YYYY-MM", code="invalid_param", param=name)
    return month


def get_conn() -> sqlite3.Connection:
    if "conn" not in g:
        g.conn = db.connect()
    return g.conn


@app.teardown_appcontext
def close_conn(_exc):
    conn = g.pop("conn", None)
    if conn is not None:
        conn.close()


@app.context_processor
def inject_runtime_meta():
    try:
        conn = get_conn()
        return {
            "data_snapshot": db.latest_snapshot(conn),
            "data_version": db.meta_value(conn, "data_version", "") or "",
        }
    except sqlite3.Error:
        return {"data_snapshot": None, "data_version": ""}


@app.after_request
def apply_runtime_headers(resp):
    path = request.path
    if path.startswith("/api/") or path.endswith(".js") or path.endswith(".css"):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    if CORS_ENABLED:
        resp.headers["Access-Control-Allow-Origin"] = CORS_ORIGIN
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Access-Control-Max-Age"] = "600"
    return resp


def ok(payload: dict, status: int = 200):
    body = {"ok": True}
    body.update(payload)
    return jsonify(body), status


WEB_DIR = BASE_DIR / "web"


@app.route("/app")
def page_web_app_root():
    return redirect("/app/")


@app.route("/app/")
def page_web_app():
    return send_from_directory(WEB_DIR, "index.html")


@app.route("/app/<path:filename>")
def page_web_asset(filename):
    return send_from_directory(WEB_DIR, filename)


@app.route("/")
def page_root():
    return redirect("/app/")


@app.route("/classic")
def page_classic_index():
    return render_template("index.html", active="index")


@app.route("/classic/consumer")
def page_classic_consumer():
    return render_template("consumer.html", active="consumer")


@app.route("/classic/compare")
def page_classic_compare():
    return render_template("compare.html", active="compare")


@app.route("/classic/calculator")
def page_classic_calculator():
    return render_template("calculator.html", active="calculator")


@app.route("/classic/channels")
def page_classic_channels():
    return render_template("channels.html", active="channels")


@app.route("/classic/regions")
def page_classic_regions():
    return render_template("regions.html", active="regions")


@app.route("/classic/alerts")
def page_classic_alerts():
    return render_template("alerts.html", active="alerts")


@app.route("/classic/agent")
def page_classic_agent():
    return render_template("agent.html", active="agent")


@app.route("/consumer")
def legacy_consumer():
    return redirect("/classic/consumer")


@app.route("/compare")
def legacy_compare():
    return redirect("/classic/compare")


@app.route("/calculator")
def legacy_calculator():
    return redirect("/classic/calculator")


@app.route("/channels")
def legacy_channels():
    return redirect("/classic/channels")


@app.route("/regions")
def legacy_regions():
    return redirect("/classic/regions")


@app.route("/alerts")
def legacy_alerts():
    return redirect("/classic/alerts")


@app.route("/agent")
def legacy_agent():
    return redirect("/classic/agent")


@app.route("/api/health")
def api_health():
    conn = get_conn()
    conn.execute("SELECT 1").fetchone()
    return ok({"status": "ok", "db": str(DB_PATH),
               "snapshot": db.latest_snapshot(conn),
               "items": conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]})


@app.route("/api/meta")
def api_meta():
    conn = get_conn()
    meta = {r["k"]: r["v"] for r in conn.execute("SELECT * FROM meta")}
    key = json.loads(meta.get("key_numbers", "{}"))
    return ok({
        "data_version": meta.get("data_version"),
        "package": meta.get("package"),
        "snapshot": meta.get("latest_snapshot"),
        "quotes_all": int(meta.get("quotes_all", 0)),
        "quotes_latest": int(meta.get("quotes_latest", 0)),
        "items": int(meta.get("items", 0)),
        "price_basis": meta.get("price_basis"),
        "fee_basis": meta.get("fee_basis"),
        "region_basis": meta.get("region_basis"),
        "rating_note": meta.get("rating_note"),
        "shop_coverage_pct": float(meta.get("shop_coverage_pct") or 0),
        "rating_coverage": {
            "by_platform": db.shop_rating_coverage(conn)["by_platform"],
            "effective_pct": float(meta.get("rating_coverage_effective_pct") or 0),
            "all_pct": float(meta.get("rating_coverage_all_pct") or 0),
            "scope_note": meta.get("rating_scope_note"),
            "threshold_pct": 70.0,
        },
        "key_numbers": key,
        "consumer_weights": json.loads(meta.get("consumer_weights", "{}")),
        "endpoints": sorted({r.rule for r in app.url_map.iter_rules()}),
    })


@app.route("/api/caliber")
def api_caliber():
    return ok(caliber.snapshot_caliber(get_conn()))


@app.route("/api/summary")
def api_summary():
    conn = get_conn()
    latest = db.latest_snapshot(conn)
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM quotes WHERE is_latest = 1) cp_n, "
        "(SELECT COUNT(DISTINCT sku_key) FROM quotes WHERE is_latest = 1) sku_n, "
        "(SELECT COUNT(*) FROM wide_865) ft_n, "
        "(SELECT COUNT(*) FROM outliers WHERE anomaly_class != '正常') an_n, "
        "(SELECT COUNT(*) FROM poi) poi_n, "
        "(SELECT COUNT(*) FROM poi WHERE tea_relevance IN "
        " ('explicit_tea_category','tea_name_match')) tea_poi_n, "
        "(SELECT COUNT(*) FROM quotes WHERE is_latest = 1) net_n, "
        "(SELECT COUNT(*) FROM kb_chunks) kb_n", ()
    ).fetchone()
    platforms = conn.execute(
        "SELECT platform, COUNT(*) n, ROUND(AVG(unit_price_500g),2) avg_price "
        "FROM channel_prices WHERE is_latest = 1 GROUP BY platform "
        "ORDER BY CASE platform WHEN '淘宝' THEN 0 WHEN '天猫' THEN 1 WHEN '京东' THEN 2 ELSE 9 END"
    ).fetchall()
    meta = {r["k"]: r["v"] for r in conn.execute("SELECT * FROM meta")}
    return ok({
        "counts": {k: row[k] for k in row.keys()},
        "platforms": [{k: r[k] for k in r.keys()} for r in platforms],
        "snapshot": latest,
        "primary_snapshot": meta.get("latest_snapshot"),
        "snapshot_by_platform": json.loads(meta.get("snapshot_by_platform") or "{}"),
        "v6_snapshot": meta.get("latest_snapshot"),
        "rating_coverage": db.shop_rating_coverage(conn),
        # 面向用户：不出现版本号、平台口径、权重等内部说法
        "data_note": "价格来自淘宝、天猫、京东公开页面，为挂牌参考价，非成交价；"
                     "店铺评分仅作参考。",
    })


@app.route("/api/compare")
def api_compare():
    conn = get_conn()
    variety = request.args.get("variety", "").strip()
    grade = request.args.get("grade", "").strip()
    pack = request.args.get("pack", "").strip()
    platform = request.args.get("platform", "").strip()
    keyword = request.args.get("q", "").strip()
    sort = request.args.get("sort", "unit_price_500g").strip() or "unit_price_500g"
    if sort not in SORT_COLUMN_MAP:
        raise ApiError("不支持的排序字段 %s，可选：%s" % (sort, ", ".join(SORT_COLUMN_MAP)),
                       code="invalid_param", param="sort")
    sort_expr = SORT_COLUMN_MAP[sort]
    page = parse_int(request.args.get("page"), 1, name="page", minimum=1)
    size = parse_int(request.args.get("size"), 20, name="size", minimum=1, maximum=100)
    date_mode = request.args.get("date", "latest")
    latest = db.latest_snapshot(conn)

    where = ["1=1"]
    args: list = []
    if date_mode != "all":
        where.append("cp.is_latest = 1")
    if variety:
        v_code = recommend.normalize_variety(variety)
        where.append("(cp.variety = ? OR cp.variety_code = ?)")
        args += [variety, v_code or variety]
    for field, value in (("cp.grade", grade), ("cp.pack", pack), ("cp.platform", platform)):
        if value:
            where.append("%s = ?" % field)
            args.append(value)
    if keyword:
        where.append("(cp.title LIKE ? OR cp.sku_key LIKE ?)")
        args += ["%%%s%%" % keyword, "%%%s%%" % keyword]
    robust = request.args.get("robust", "1") != "0"
    if robust:
        where.append("(cp.anomaly_class IS NULL OR cp.anomaly_class != '极端报价')")
    where_sql = " AND ".join(where)

    total = conn.execute(
        "SELECT COUNT(*) n FROM channel_prices cp WHERE " + where_sql, args
    ).fetchone()["n"]
    rows = conn.execute(
        "SELECT cp.sku_key, cp.platform, cp.channel_type, cp.title, cp.variety, cp.variety_code, "
        "cp.grade, cp.craft, cp.pack, cp.spec_g, cp.unit_price_500g, cp.list_price, "
        "cp.rating, cp.shop_dsr_mean_10, cp.shop_rating_status, cp.shop_tier, cp.anomaly_class, "
        "cp.freshness_flag, cp.source_age_days, cp.url, cp.snapshot_date, "
        "np.net_optimistic, np.net_neutral, np.net_conservative, np.cost_breakdown, it.spread "
        "FROM channel_prices cp "
        "LEFT JOIN net_prices np ON np.sku_key = cp.sku_key AND np.platform = cp.platform "
        "AND np.snapshot_date = cp.snapshot_date "
        "LEFT JOIN items it ON it.sku_key = cp.sku_key "
        "WHERE " + where_sql +
        " ORDER BY (%s IS NULL) ASC, %s DESC, cp.sku_key ASC, cp.platform ASC "
        "LIMIT ? OFFSET ?" % (sort_expr, sort_expr),
        args + [size, (page - 1) * size],
    ).fetchall()

    facets = {}
    for col, key in (("variety", "varieties"), ("grade", "grades"),
                     ("pack", "packs"), ("platform", "platforms")):
        facets[key] = [r[0] for r in conn.execute(
            "SELECT DISTINCT %s FROM channel_prices WHERE %s IS NOT NULL ORDER BY %s"
            % (col, col, col)).fetchall()]

    province_row = conn.execute("SELECT COUNT(region_province), COUNT(*) FROM channel_prices").fetchone()
    coverage = round(province_row[0] / province_row[1], 4) if province_row[1] else 0.0
    return ok({
        "total": total, "page": page, "size": size, "sort": sort, "date": date_mode,
        "robust": robust,
        "robust_note": "默认剔除极端报价（anomaly_class=极端报价）；robust=0 可看原始报价",
        "snapshot": latest,
        "items": [dict(r) for r in rows],
        "facets": facets,
        "province_coverage": coverage,
        "province_note": "销区省份填写比例为 %d%%，比例偏低时不支持按销区省份筛选" % round(coverage * 100),
        "dropped_sort_fields": DROP_SORT_FIELDS,
        "note": "店铺评分统一折算成 10 分制展示；各平台评分方式与采集时间不同，档位只作参考，不宜直接横向排序比较",
    })


@app.route("/api/items")
def api_items():
    conn = get_conn()
    v = recommend.normalize_variety(request.args.get("variety", "").strip())
    where, args = ["1=1"], []
    if v:
        where.append("variety = ?")
        args.append(v)
    if request.args.get("grade", "").strip():
        where.append("grade = ?")
        args.append(request.args["grade"].strip())
    if request.args.get("q", "").strip():
        where.append("title LIKE ?")
        args.append("%%%s%%" % request.args["q"].strip())
    sort = request.args.get("sort", "n_quotes")
    if sort not in ("n_quotes", "price_med", "net_neutral", "spread", "days", "spec_g"):
        sort = "n_quotes"
    limit = parse_int(request.args.get("limit"), 50, name="limit", minimum=1, maximum=200)
    offset = parse_int(request.args.get("offset"), 0, name="offset", minimum=0)
    where_sql = " AND ".join(where)
    total = conn.execute("SELECT COUNT(*) n FROM items WHERE " + where_sql, args).fetchone()["n"]
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM items WHERE " + where_sql +
        " ORDER BY (%s IS NULL) ASC, %s DESC, sku_key LIMIT ? OFFSET ?" % (sort, sort),
        args + [limit, offset]).fetchall()]
    return ok({"total": total, "limit": limit, "offset": offset, "items": rows})


@app.route("/api/items/<sku>")
def api_item(sku: str):
    conn = get_conn()
    row = conn.execute("SELECT * FROM items WHERE sku_key = ?", (sku,)).fetchone()
    if not row:
        raise ApiError("未找到该 SKU", code="not_found", status=404, param="sku")
    item = dict(row)
    latest = db.latest_snapshot(conn)
    quotes = [dict(r) for r in conn.execute(
        "SELECT platform, list_price, unit_price_500g, net_opt AS net_optimistic, net_neutral, net_cons AS net_conservative, "
        "commission_cny, pack_cost_500g, logistics_cny, capital_cny, cost_breakdown, "
        "pay_days_used, commission_rate_used, return_rate_used, spec_g, pack, url, "
        "anomaly_class, shop_rating_status, shop_dsr_mean_10, shop_tier, freshness_flag "
        "FROM quotes WHERE sku_key = ? AND is_latest = 1 ORDER BY platform", (sku,)).fetchall()]
    for q in quotes:
        if q.get("cost_breakdown"):
            try:
                q["cost_items"] = json.loads(q["cost_breakdown"])
            except (TypeError, ValueError):
                q["cost_items"] = None
    packaging = conn.execute(
        "SELECT pack_source, confidence, spec_assumed, cbj_id, match_type, similarity, "
        "data_status FROM wide_865 WHERE sku_key = ? LIMIT 1", (sku,)).fetchone()
    item["quotes"] = quotes
    item["packaging"] = dict(packaging) if packaging else None
    item["prices"] = {q["platform"]: q["unit_price_500g"] for q in quotes}
    item["net_prices"] = {q["platform"]: q["net_neutral"] for q in quotes}
    return ok({"item": item, "snapshot": latest})


@app.route("/api/stats")
def api_stats():
    conn = get_conn()
    v = recommend.normalize_variety(request.args.get("variety", "").strip())
    grade = request.args.get("grade", "").strip()
    platform = request.args.get("platform", "").strip()
    latest = db.latest_snapshot(conn)
    where, args = ["cp.is_latest = 1"], []
    if v:
        where.append("cp.variety_code = ?")
        args.append(v)
    if grade:
        where.append("cp.grade = ?")
        args.append(grade)
    if platform:
        where.append("cp.platform = ?")
        args.append(platform)
    where_sql = " AND ".join(where)
    base = (" FROM channel_prices cp LEFT JOIN net_prices np "
            "ON np.sku_key = cp.sku_key AND np.platform = cp.platform "
            "AND np.snapshot_date = cp.snapshot_date WHERE " + where_sql)
    out = []
    for r in conn.execute(
        "SELECT cp.platform, COUNT(*) n, AVG(cp.unit_price_500g) avg_u, "
        "AVG(np.net_neutral) avg_n, MIN(cp.unit_price_500g) min_u, "
        "MAX(cp.unit_price_500g) max_u, "
        "SUM(CASE WHEN cp.shop_dsr_mean_10 IS NOT NULL THEN 1 ELSE 0 END) rated" + base +
        " GROUP BY cp.platform", args
    ).fetchall():
        units = [x[0] for x in conn.execute(
            "SELECT cp.unit_price_500g" + base + " AND cp.platform = ?", args + [r["platform"]])]
        nets = [x[0] for x in conn.execute(
            "SELECT np.net_neutral" + base + " AND cp.platform = ? AND np.net_neutral IS NOT NULL",
            args + [r["platform"]])]
        n = int(r["n"] or 0)
        rated = int(r["rated"] or 0)
        out.append({"platform": r["platform"], "n": n,
                    "median_unit": round(pd.Series(units).median(), 2) if units else None,
                    "median_net": round(pd.Series(nets).median(), 2) if nets else None,
                    "min_unit": round(r["min_u"], 2), "max_unit": round(r["max_u"], 2),
                    "neg": sum(1 for x in nets if x < 0),
                    "rated_n": rated,
                    "rating_coverage_pct": round(rated / n * 100, 1) if n else 0.0})
    _order = {"淘宝": 0, "天猫": 1, "京东": 2}
    out.sort(key=lambda x: _order.get(x["platform"], 9))
    spread_where = ["spread IS NOT NULL", "spread > 1"]
    spread_args = []
    if v:
        spread_where.append("variety = ?")
        spread_args.append(v)
    if grade:
        spread_where.append("grade = ?")
        spread_args.append(grade)
    spreads = [r[0] for r in conn.execute(
        "SELECT spread FROM items WHERE " + " AND ".join(spread_where), spread_args)]
    return ok({
        "platforms": out, "n_quotes": sum(x["n"] for x in out), "snapshot": latest,
        "spread_median": round(pd.Series(spreads).median(), 2) if spreads else None,
        "spread_ge_1_8": sum(1 for s in spreads if s >= 1.8),
        "rating_coverage": db.shop_rating_coverage(conn),
        "note": "价格单位为元/500g；净价为扣除常见费用后的估算，实际到手以下单为准。",
    })


@app.route("/api/robust-stats")
def api_robust_stats():
    conn = get_conn()
    rule = request.args.get("rule") or ("median3x" if request.args.get("robust", "1") != "0" else "raw")
    if rule not in ("raw", "mad", "iqr", "median3x"):
        raise ApiError("rule 只能是 raw / mad / iqr / median3x", code="invalid_param", param="rule")
    scope = "全部"
    if request.args.get("platform"):
        scope = "平台:" + request.args["platform"].strip()
    elif request.args.get("variety"):
        v = recommend.normalize_variety(request.args["variety"].strip())
        scope = "品种:" + {"tieguanyin": "铁观音", "rock_tea": "岩茶"}.get(v, "")
    elif request.args.get("grade"):
        scope = "等级:" + request.args["grade"].strip()
    row = conn.execute("SELECT * FROM robust WHERE scope = ? AND rule = ?", (scope, rule)).fetchone()
    if not row:
        raise ApiError("没有该范围的统计", code="not_found", status=404, param="scope")
    latest = db.latest_snapshot(conn)
    vals = [r[0] for r in conn.execute(
        "SELECT unit_price_500g FROM quotes WHERE is_latest = 1 AND unit_price_500g > 0",
        ())]
    median = pd.Series(vals).median() if vals else None
    mad = (pd.Series([abs(v - median) for v in vals]).median()) if vals else None
    return ok({
        "stat": dict(row), "scope": scope, "rule": rule, "snapshot": latest,
        "thresholds": {
            "median_500g": round(median, 2) if median is not None else None,
            "median3x": round(3 * median, 2) if median is not None else None,
            "mad": round(mad, 3) if mad is not None else None,
            "scope": "全部有效报价（不随筛选变化）",
        },
        "platform_stats": [dict(r) for r in conn.execute(
            "SELECT * FROM robust WHERE scope LIKE '平台:%' AND rule = ?", (rule,)).fetchall()],
        "note": "价格合理性校验基于最近一次数据，按固定阈值计算；调整筛选只改变展示范围",
    })


@app.route("/api/outliers")
def api_outliers():
    conn = get_conn()
    where, args = [], []
    anomaly_class = request.args.get("anomaly_class", "").strip()
    if anomaly_class and anomaly_class != "all":
        where.append("anomaly_class = ?")
        args.append(anomaly_class)
    elif request.args.get("all") != "1":
        where.append("anomaly_class != '正常'")
    if request.args.get("platform", "").strip():
        where.append("platform = ?")
        args.append(request.args["platform"].strip())
    v = recommend.normalize_variety(request.args.get("variety", "").strip())
    if v:
        where.append("variety = ?")
        args.append(v)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute("SELECT COUNT(*) FROM outliers" + clause, args).fetchone()[0]
    limit = parse_int(request.args.get("limit"), 50, name="limit", minimum=1, maximum=300)
    offset = parse_int(request.args.get("offset"), 0, name="offset", minimum=0)
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM outliers" + clause +
        " ORDER BY (unit_price_500g IS NULL) ASC, unit_price_500g DESC LIMIT ? OFFSET ?",
        args + [limit, offset]).fetchall()]
    counts = {r["anomaly_class"]: r["n"] for r in conn.execute(
        "SELECT anomaly_class, COUNT(*) n FROM outliers GROUP BY 1")}
    # 去重商品数始终按"异常"算：即便调用方传了 all=1（含正常行），也只统计异常商品，
    # 否则这个数字会变成 404，和旁边的 186 条放在一起读更乱。
    sku_extra = [] if any("anomaly_class" in w for w in where) else ["anomaly_class <> '正常'"]
    sku_where = where + sku_extra
    sku_clause = (" WHERE " + " AND ".join(sku_where)) if sku_where else ""
    total_skus = conn.execute(
        "SELECT COUNT(DISTINCT sku_key) FROM outliers" + sku_clause, args).fetchone()[0]
    return ok({"total": total, "total_skus": total_skus,
               "limit": limit, "offset": offset, "rows": rows,
               "counts": counts,
               "classes": ["价格扰动", "极端报价", "规格存疑"],
               "note": "异常是对报价的提示，不是对商品的判定；类别互斥，按严重度取主类。"
                       "total 是报价条数（(平台, SKU) 行级），total_skus 是去重后的商品数，"
                       "两者不可互换引用"})


@app.route("/api/shops")
def api_shops():
    conn = get_conn()
    usable = request.args.get("usable") in ("1", 1, "true")
    clause = " WHERE usable = 1" if usable else ""
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM shops" + clause +
        " ORDER BY (dsr_mean_10 IS NULL) ASC, dsr_mean_10 DESC").fetchall()]
    coverage = db.shop_coverage(conn)
    cov = db.shop_rating_coverage(conn)
    return ok({"rows": rows, "n": len(rows), "usable": sum(1 for r in rows if r["usable"] == 1),
               "coverage_pct": round(coverage * 100, 1), "target_pct": 70.0,
               "coverage_scope": "店铺评分来源（京东 + 天猫）",
               "coverage_by_platform": cov["by_platform"],
               "coverage_effective_pct": round(cov["effective"]["pct"] * 100, 1),
               "coverage_all_pct": round(cov["all_platforms"]["pct"] * 100, 1),
               "coverage_scope_note": cov["scope_note"],
               "note": "京东评分按四项 10 分制取均值，与淘宝、天猫的 5 分制不能直接合并计算；"
                       "店铺评分只作商品参考标注，不参与推荐排序"})


@app.route("/api/history")
def api_history():
    conn = get_conn()
    limit = parse_int(request.args.get("months"), 24, name="months", minimum=1, maximum=120)
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM monthly ORDER BY month DESC LIMIT ?", (limit,)).fetchall()]
    rows.reverse()
    return ok({"months": len(rows), "series": rows,
               "note": "行业协会公布的产地月均价（元/斤），含全部品类；10 月单价异常已标记"})


@app.route("/api/daily")
def api_daily():
    conn = get_conn()
    rows = [dict(r) for r in conn.execute("SELECT * FROM daily ORDER BY date, platform").fetchall()]
    return ok({"rows": rows, "note": "最近 7 日 3 个平台的日中位数；单日数据不代表趋势"})


@app.route("/api/weather")
def api_weather():
    """两县 7 日天气。数据来自 B3 的 weather_daily（Open-Meteo 模型日值）。"""
    conn = get_conn()
    region = (request.args.get("region") or "anxi").strip()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT date, region, region_name, weather_code, temperature_max_c, "
            "temperature_min_c, precipitation_mm, precipitation_hours, "
            "wind_speed_max_kmh, data_type, source "
            "FROM weather_daily WHERE region = ? ORDER BY date DESC LIMIT 7",
            (region,)).fetchall()]
    except sqlite3.OperationalError:
        rows = []
    rows.reverse()
    return ok({
        "region": region,
        "series": rows,
        "n": len(rows),
        "data_date": rows[-1]["date"] if rows else None,
        "data_type": rows[-1]["data_type"] if rows else None,
        "note": ("Open-Meteo 模型日值，非气象站实测；只作采摘/摊晾提示，不进入价格模型"
                 if rows else "weather_daily 暂无数据（B3 天气未入库）"),
    })


@app.route("/api/season")
def api_season():
    conn = get_conn()
    rows = [dict(r) for r in conn.execute("SELECT * FROM season ORDER BY month").fetchall()]
    return ok({"months": rows,
               "note": "月度季节指数（100 = 全年均值）；10 月样本缺失，未给出指数"})


@app.route("/api/reco/weights")
def api_reco_weights():
    conn = get_conn()
    rows = [dict(r) for r in conn.execute("SELECT * FROM reco_weights ORDER BY scheme").fetchall()]
    meta = {r["k"]: r["v"] for r in conn.execute("SELECT * FROM meta")}
    return ok({"schemes": rows, "recommended": json.loads(meta.get("consumer_weights", "{}")),
               "note": "权重不是主要杠杆：改定义比改权重有效；店铺权重覆盖不足时为 0"})


@app.route("/api/pairs/summary")
def api_pairs_summary():
    conn = get_conn()
    row = conn.execute(
        "SELECT COUNT(*) n, SUM(pass) p, SUM(in_7day_set) w FROM pairs").fetchone()
    return ok({"pairs": row["n"], "passed": row["p"], "in_7day": row["w"],
               "note": "配对来自 2026-11-13 全量抓取；7 日序列只覆盖其中 57 个 SKU"})


@app.route("/api/net-price", methods=["GET", "POST"])
def api_net_price():
    conn = get_conn()
    if request.method == "GET":
        return ok({
            "options": pricing.list_net_price_options(conn),
            "platform_summary": pricing.platform_net_summary(conn),
            "defaults": {"fee_rate": 0.13, "pay_days": 15, "logistics_cost": 5.0, "pack_cost": 10.2},
            "note": "费率/账期/物流为三档情景假设；默认值由该行 cost_breakdown 反推",
        })
    payload = request.get_json(silent=True) or request.form
    sku_key = str(payload.get("sku_key", "")).strip()
    platform = str(payload.get("platform", "")).strip()
    if not sku_key or not platform:
        raise ApiError("sku_key 与 platform 必填", code="missing_param")
    result = pricing.get_net_price(
        conn, sku_key, platform,
        fee_rate=parse_float(payload.get("fee_rate"), None, name="fee_rate", minimum=0, maximum=1),
        pay_days=parse_float(payload.get("pay_days"), None, name="pay_days", minimum=0, maximum=365),
        logistics_cost=parse_float(payload.get("logistics_cost"), None, name="logistics_cost",
                                   minimum=0, maximum=500),
        pack_cost=parse_float(payload.get("pack_cost"), None, name="pack_cost", minimum=0, maximum=500),
        quantity_jin=parse_float(payload.get("quantity_jin"), 1.0, name="quantity_jin",
                                 minimum=0.01) or 1.0,
    )
    if not result.get("ok"):
        raise ApiError(result.get("error", "无法计算净价"), code=result.get("code", "not_found"), status=404)
    return ok(result)


@app.route("/api/channels")
def api_channels():
    conn = get_conn()
    latest = db.latest_snapshot(conn)
    df = pd.read_sql_query(
        "SELECT platform, sku_key, unit_price_500g, shop_dsr_mean_10, shop_tier, net_neutral "
        "FROM channel_prices WHERE is_latest = 1 AND unit_price_500g BETWEEN 1 AND 3000",
        conn)
    profiles = []
    for platform, group in df.groupby("platform"):
        price = group["unit_price_500g"].dropna()
        net = group["net_neutral"].dropna()
        dsr = group["shop_dsr_mean_10"].dropna()
        tier_counts = {str(k): int(v) for k, v in group["shop_tier"].value_counts().items()}
        profiles.append({
            "platform": platform,
            "n": int(len(group)),
            "sku_n": int(group["sku_key"].nunique()),
            "avg_price": round(float(price.median()), 2),
            "p10_price": round(float(price.quantile(0.1)), 2),
            "p90_price": round(float(price.quantile(0.9)), 2),
            "avg_rating": None,
            "avg_dsr_10": round(float(dsr.mean()), 2) if len(dsr) else None,
            "dsr_n": int(len(dsr)),
            "rating_coverage_pct": round(len(dsr) / len(group) * 100, 1) if len(group) else 0.0,
            "tier_counts": tier_counts,
            "top_tier": (max(tier_counts, key=tier_counts.get) if tier_counts else None),
            "barrier_score": round(recommend._platform_metric(
                conn, platform, "barrier_score",
                float(PLATFORM_BARRIER_SCORE.get(platform, 60))), 1),
            "stability_score": round(recommend._platform_metric(
                conn, platform, "stability_score", 60.0), 1),
            "avg_net": round(float(net.median()), 2) if len(net) else None,
            "fee_rate_assumed": DEFAULT_FEE_RATE.get(platform),
            "logistics_assumed": DEFAULT_LOGISTICS.get(platform),
            "pay_days_assumed": PLATFORM_PAY_DAYS.get(platform, 15),
            "suitable": {
                "淘宝": "有稳定货源、能做详情页与客服，追求比价透明",
                "京东": "有 SC 与发票能力、可承受 30 天账期",
                "天猫": "有品牌授权与企业资质，愿意交保证金换取旗舰店流量",
            }.get(platform, "数据不足，未给出画像"),
            "data_status": "有真实挂牌价",
        })
    _order = {"淘宝": 0, "天猫": 1, "京东": 2}
    profiles.sort(key=lambda x: (_order.get(x["platform"], 9), -x["n"]))
    missing = [
        {"platform": "抖音", "data_status": "未采集", "note": "无公开可回链报价，页面不虚构画像"},
        {"platform": "产地收购", "data_status": "未采集", "note": "需线下访谈或合作社报价"},
        {"platform": "批发市场", "data_status": "未采集", "note": "茶都/芳村行情页未入库"},
    ]
    return ok({"profiles": profiles, "missing": missing, "snapshot": latest,
               "rating_coverage": db.shop_rating_coverage(conn),
               "note": "价格为中位数（1–3000 元/500g 区间）；评分列统一用店铺 DSR 10 分制，"
                       "rating_coverage_pct 为该平台有评分报价占比；档位按 B 侧统一规则，"
                       "天猫为 B6 一一匹配的 76 条（12-05 批量 75 + 11-24 核验 1），无多日序列，解读需注明"})


@app.route("/api/regions/tree")
def api_regions_tree():
    """E3：8 个县/区级产区点，供地图打点与下钻。"""
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        "SELECT id, name, city, county, level, latitude, longitude, tea_types, cover_img "
        "FROM tea_region ORDER BY city, id").fetchall()]
    cities: dict = {}
    for row in rows:
        cities.setdefault(row["city"], []).append(row)
    return ok({"cities": [{"city": c, "regions": v} for c, v in cities.items()],
               "n": len(rows),
               "note": "8 个县/区级产区点；图片为省市政府/媒体发布图，已在弹窗内标注来源与许可"})


REGION_VARIETY = {"wuyishan": "rock_tea", "anxi": "tieguanyin"}


@app.route("/api/regions/<region_id>")
def api_region_detail(region_id):
    """E3：产区详情（简介、代表茶、当季均价、天气、媒体列表）。"""
    if region_id == "tree":
        return api_regions_tree()
    conn = get_conn()
    row = conn.execute("SELECT * FROM tea_region WHERE id = ?", (region_id,)).fetchone()
    if not row:
        raise ApiError("没有这个产区点", code="not_found", status=404, param="region_id")
    data = dict(row)
    variety = REGION_VARIETY.get(region_id, "other")
    prices = [float(r[0]) for r in conn.execute(
        "SELECT price_med FROM items WHERE variety = ? AND price_med IS NOT NULL",
        (variety,)).fetchall()]
    median = round(sorted(prices)[len(prices) // 2], 2) if prices else None
    media = [dict(m) for m in conn.execute(
        "SELECT path, caption, credit, license, sort, source_url FROM region_media "
        "WHERE region_id = ? ORDER BY sort", (region_id,)).fetchall()]
    weather = None
    if region_id in ("anxi", "wuyishan"):
        w = conn.execute(
            "SELECT date, weather_code, temperature_max_c, temperature_min_c, "
            "precipitation_mm, data_type FROM weather_daily "
            "WHERE region = ? ORDER BY date DESC LIMIT 1", (region_id,)).fetchone()
        weather = dict(w) if w else None
    return ok({
        "region": data,
        "variety": variety,
        "price": {"median": median, "n": len(prices),
                  "basis": "该品种近期报价中位（挂牌价，非成交价）"},
        "media": media,
        "weather": weather,
        "note": "库内只有铁观音/岩茶/其他茶三类，白茶、绿茶按“其他茶”汇总；无报价时为 —，不估算",
    })


@app.route("/api/regions")
def api_regions():
    conn = get_conn()
    data = region.region_profiles(conn)
    data["series"] = region.region_price_series(conn)
    data["prior"] = [{"province": r["province"], "prior": r["prior"], "pi_score": r["pi_score"],
                      "variety": r["variety_cn"], "confidence": r["confidence"]}
                     for r in data["province_prior"]]
    return ok(data)


@app.route("/api/map/poi")
def api_map_poi():
    return ok(region.map_payload(get_conn()))


@app.route("/api/recommend", methods=["GET", "POST"])
def api_recommend():
    conn = get_conn()
    if request.method == "GET":
        profile = request.args.get("profile") or "P1_小户茶农"
        where, args = ["profile = ?"], [profile]
        v = recommend.normalize_variety(request.args.get("variety", "").strip())
        if v:
            where.append("variety = ?")
            args.append(v)
        if request.args.get("grade", "").strip():
            where.append("grade = ?")
            args.append(request.args["grade"].strip())
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM reco WHERE " + " AND ".join(where) + " ORDER BY variety, grade, rank",
            args).fetchall()]
        return ok({"rows": rows, "profile": profile,
                   "note": "净价 45 / 区域 15 / 回款 15 / 门槛 15 / 稳定 10；稳定不可测给中性 60 分"})

    payload = request.get_json(silent=True) or request.form
    result = recommend.recommend_channels(
        conn,
        variety=str(payload.get("variety", "")).strip(),
        grade=str(payload.get("grade", "")).strip(),
        quantity_jin=parse_float(payload.get("quantity_jin"), 1.0, name="quantity_jin",
                                 minimum=0.01) or 1.0,
        has_sc=parse_flag(payload.get("has_sc"), False),
        can_ship=parse_flag(payload.get("can_ship"), True),
        advance_days=parse_float(payload.get("advance_days"), None, name="advance_days", minimum=0),
        province=str(payload.get("province", "")).strip(),
        top_n=parse_int(payload.get("top_n"), 3, name="top_n", minimum=1, maximum=20),
        weights=payload.get("weights"),
    )
    return ok(result)


@app.route("/api/consumer/recommend", methods=["POST"])
def api_consumer_recommend():
    conn = get_conn()
    payload = request.get_json(silent=True) or request.form
    budget = parse_float(payload.get("budget"), None, name="budget",
                         minimum=0.01, maximum=1000000, required=True)
    top_k = parse_int(payload.get("top_k"), 6, name="top_k", minimum=1, maximum=50)
    min_spec_g = parse_float(payload.get("min_spec_g"), MIN_SPEC_G_DEFAULT,
                             name="min_spec_g", minimum=0, maximum=100000)
    tastes = payload.get("tastes")
    if tastes in (None, ""):
        tastes = payload.get("crafts")
    try:
        result = consumer_recommend.recommend_consumer(
            conn, budget=budget,
            variety=str(payload.get("variety") or "").strip(),
            tastes=tastes, top_k=top_k, min_spec_g=min_spec_g,
            weights=payload.get("weights"),
            # E1：消费者端去地区化，接口忽略 region / province，区域权重不参与推荐
            province="",
            scene=str(payload.get("scene") or "balanced").strip(),
            tier_quotas=payload.get("tier_quotas"),
        )
    except ValueError as err:
        raise ApiError(str(err), code="invalid_param", param="budget")
    return ok(result)


@app.route("/api/consumer/rules")
def api_consumer_rules():
    """推荐规则的当前配置：权重、档位配额、场景。"""
    from config import (CONSUMER_WEIGHTS, CONSUMER_WEIGHTS_WITH_SHOP, MIN_SPEC_G_DEFAULT,
                        SHOP_COVERAGE_THRESHOLD, TIER_ORDER, TIER_QUOTA_ENABLED,
                        TIER_QUOTA_SCENES, TIER_QUOTAS)
    return ok({
        "weights_default": CONSUMER_WEIGHTS,
        "weights_with_shop": CONSUMER_WEIGHTS_WITH_SHOP,
        "shop_coverage_threshold": SHOP_COVERAGE_THRESHOLD,
        "min_spec_g": MIN_SPEC_G_DEFAULT,
        "tier_enabled": TIER_QUOTA_ENABLED,
        "tier_order": list(TIER_ORDER),
        "tier_quotas": TIER_QUOTAS,
        "tier_scenes": TIER_QUOTA_SCENES,
        "tier_note": "“官方”指标题含官方旗舰店但暂无评分的店铺；配额是每档在推荐结果中的上限",
    })


@app.route("/api/estimate")
def api_estimate():
    conn = get_conn()
    v = recommend.normalize_variety(request.args.get("variety", "").strip()) or "tieguanyin"
    grade = request.args.get("grade", "").strip()
    spec = parse_float(request.args.get("spec_g"), 500.0, name="spec_g", minimum=1)
    quantity = parse_float(request.args.get("quantity_jin"), 500.0, name="quantity_jin", minimum=0.01)
    season = request.args.get("season") or "other"
    if season not in ("spring", "autumn", "other"):
        raise ApiError("season 只能是 spring / autumn / other", code="invalid_param", param="season")
    latest = db.latest_snapshot(conn)

    def sample(grade_filter):
        where = ["is_latest = 1", "variety = ?"]
        args = [v]
        if grade_filter:
            where.append("grade = ?")
            args.append(grade_filter)
        return [r[0] for r in conn.execute(
            "SELECT unit_price_500g FROM quotes WHERE " + " AND ".join(where) +
            " AND unit_price_500g > 0", args)]

    units, used_grade = sample(grade), grade
    if len(units) < 10:
        units, used_grade = sample(""), "全部等级"
    if not units:
        raise ApiError("没有该品种的挂牌价", code="not_found", status=404, param="variety")
    units.sort()
    base = pd.Series(units).median()
    p25, p75 = pd.Series(units).quantile(0.25), pd.Series(units).quantile(0.75)

    month_map = {"spring": 5, "autumn": 9, "other": 12}
    row = conn.execute("SELECT seasonal_index FROM season WHERE month = ?", (month_map[season],)).fetchone()
    factor = round(float(row[0]) / 100.0, 3) if row and row[0] else 1.0
    mid = base * factor

    platforms = []
    for p in ("淘宝", "天猫", "京东"):
        nets = [r[0] for r in conn.execute(
            "SELECT net_neutral FROM quotes WHERE is_latest = 1 AND variety = ? "
            "AND platform = ? AND net_neutral IS NOT NULL" +
            (" AND grade = ?" if grade and used_grade == grade else ""),
            [v, p] + ([grade] if grade and used_grade == grade else [])).fetchall()]
        platforms.append({
            "platform": p, "n": len(nets),
            "net_neutral": round(pd.Series(nets).median(), 2) if nets else None,
            "pay_days": PLATFORM_PAY_DAYS.get(p, 15),
        })
    unit_500g = round(quantity, 1)
    pack_count = round(quantity * 500 / spec, 1) if spec else round(quantity, 1)
    gross = round(mid * quantity, 0)
    return ok({
        "input": {"variety": v, "variety_cn": {"tieguanyin": "铁观音", "rock_tea": "岩茶",
                                              "other": "其他茶"}.get(v, v),
                  "grade": grade or "未标", "grade_used": used_grade,
                  "spec_g": spec, "quantity_jin": quantity, "season": season},
        "reference_price_per_500g": {"low": round(mid * 0.94, 2), "mid": round(mid, 2),
                                     "high": round(mid * 1.06, 2)},
        "range_p25_p75": [round(float(p25), 2), round(float(p75), 2)],
        "season_factor": factor,
        "sample": len(units),
        "platforms": platforms,
        "income_estimate": {
            "unit_500g": unit_500g,
            "pack_count": pack_count,
            "gross": gross,
            "note": "毛收入 = 参考价中位 × 斤数（每斤 500g）；pack_count 只是包装件数，不参与货值；未扣费用，到手价见 net_neutral",
        },
        "method": "同款挂牌价中位 × 季节指数（season 表）",
        "disclaimer": "参考价，不构成交易承诺；挂牌价来自公开聚合页，非成交价",
    })


@app.route("/api/consumers/profile")
def api_consumers_profile():
    conn = get_conn()
    n = conn.execute("SELECT COUNT(*) FROM prefs").fetchone()[0]
    if not n:
        return ok({"n": 0, "regions": [], "varieties": [], "tastes": [],
                   "budget_bands": [], "budget": None,
                   "note": "还没有真实填写记录；前端示例样本是演示数据，不要当作调研结论"})
    regions = [dict(r) for r in conn.execute(
        "SELECT region, COUNT(*) n FROM prefs GROUP BY region ORDER BY n DESC").fetchall()]
    varieties = [dict(r) for r in conn.execute(
        "SELECT variety, COUNT(*) n FROM prefs GROUP BY variety ORDER BY n DESC").fetchall()]
    budget = conn.execute("SELECT AVG(budget) FROM prefs").fetchone()[0]
    # E1：画像改看品类 / 口味 / 预算，地区统计保留在返回里兼容旧数据，但前端不再展示
    taste_counts: dict = {}
    bands = {"≤300": 0, "300–600": 0, "600–1000": 0, ">1000": 0}
    for row in conn.execute("SELECT budget, crafts FROM prefs").fetchall():
        try:
            tags = json.loads(row["crafts"] or "[]")
        except (TypeError, ValueError):
            tags = []
        for tag in tags if isinstance(tags, list) else []:
            key = str(tag).strip()
            if key:
                taste_counts[key] = taste_counts.get(key, 0) + 1
        b = row["budget"] or 0
        if b <= 300:
            bands["≤300"] += 1
        elif b <= 600:
            bands["300–600"] += 1
        elif b <= 1000:
            bands["600–1000"] += 1
        else:
            bands[">1000"] += 1
    tastes = [{"taste": k, "n": v}
              for k, v in sorted(taste_counts.items(), key=lambda kv: -kv[1])]
    budget_bands = [{"band": k, "n": v} for k, v in bands.items()]
    return ok({"n": n, "regions": regions, "varieties": varieties,
               "tastes": tastes, "budget_bands": budget_bands,
               "budget": round(budget, 0) if budget else None})


@app.route("/api/consumers/prefs", methods=["POST"])
def api_consumers_prefs():
    conn = get_conn()
    body = request.get_json(silent=True) or request.form
    budget = parse_float(body.get("budget"), None, name="budget", minimum=0, maximum=1000000)
    conn.execute("INSERT INTO prefs (region, variety, budget, crafts) VALUES (?,?,?,?)",
                 (str(body.get("region") or "").strip(), str(body.get("variety") or "").strip(),
                  budget, json.dumps(body.get("crafts") or [], ensure_ascii=False)))
    conn.commit()
    return ok({"saved": True, "n": conn.execute("SELECT COUNT(*) FROM prefs").fetchone()[0]})


@app.route("/api/alerts")
def api_alerts():
    conn = get_conn()
    limit = parse_int(request.args.get("limit"), 30, name="limit", minimum=1, maximum=100)
    return ok(alerts.list_alerts(conn, limit))


@app.route("/api/kb/search")
def api_kb_search():
    conn = get_conn()
    q = request.args.get("q", "").strip()
    if not q:
        return ok({"query": "", "hits": [], "hit_n": 0})
    top_k = parse_int(request.args.get("top_k"), 5, name="top_k", minimum=1, maximum=20)
    return ok(rag.search(conn, q, top_k))


@app.route("/api/agent/ask", methods=["POST"])
def api_agent_ask():
    conn = get_conn()
    payload = request.get_json(silent=True) or request.form
    q = str(payload.get("q", "")).strip()
    if not q:
        raise ApiError("问题不能为空", code="missing_param", param="q")
    api_key = (str(payload.get("llm_key", "") or "") or request.headers.get("X-LLM-Key", "")).strip()[:200]
    return ok(agent.ask(conn, q, api_key=api_key or None))


@app.route("/api/agent/trace")
def api_agent_trace():
    conn = get_conn()
    limit = parse_int(request.args.get("limit"), 10, name="limit", minimum=1, maximum=50)
    return ok({"logs": agent.trace_logs(conn, limit)})


@app.route("/api/report/export", methods=["POST"])
def api_report_export():
    conn = get_conn()
    payload = request.get_json(silent=True) or request.form
    month = parse_month(payload.get("month"), (db.latest_snapshot(conn) or "2026-11")[:7])
    result = report.export_monthly_report(conn, month)
    result["download"] = "/api/report/download?month=%s" % month
    return ok(result)


@app.route("/api/report/download")
def api_report_download():
    month = parse_month(request.args.get("month"), (db.latest_snapshot(get_conn()) or "2026-11")[:7])
    path = report.REPORT_DIR / ("月报_%s.docx" % month)
    if not path.exists():
        raise ApiError("报告尚未生成，请先导出", code="not_found", status=404, param="month")
    return send_file(path, as_attachment=True, download_name=path.name)


def ensure_knowledge_base():
    if not DB_PATH.exists():
        print("[kb] 数据库不存在，跳过知识库初始化（请先运行 python init_db.py --force）")
        return
    try:
        conn = db.connect()
        n = conn.execute("SELECT COUNT(*) FROM kb_chunks").fetchone()[0]
        if not n:
            info = rag.index_knowledge_base(conn)
            print("[kb] kb_chunks 为空，已自动索引：%s" % info)
        conn.close()
    except sqlite3.Error as exc:
        print("[kb] 知识库初始化失败：%s" % exc)


ensure_knowledge_base()


if __name__ == "__main__":
    db.ensure_db()
    app.run(host=HOST, port=PORT, debug=False, threaded=True)