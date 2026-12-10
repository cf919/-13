import pathlib
import re
import sqlite3
import statistics

import app as app_module
import db
from config import CONSUMER_WEIGHTS, CONSUMER_WEIGHTS_WITH_SHOP, SHOP_QUALITY_WEIGHTS
from services import agent, caliber, consumer_recommend, llm, report as report_svc

client = app_module.app.test_client()
ROOT = pathlib.Path(__file__).resolve().parents[1]


def _conn():
    conn = sqlite3.connect(db.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ---------------- 数据库完整性 ----------------

def test_database_integrity():
    conn = _conn()
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    views = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='view'")}
    assert len(tables) == 25, sorted(tables)  # E2/E3 新增 weather_daily / tea_region / region_media
    assert views == {"channel_prices", "net_prices", "features", "anomalies", "monthly_index"}
    expected = {"quotes": 3016, "items": 404, "outliers": 496, "shops": 182, "robust": 36,
                "monthly": 66, "region_prior": 32, "reco": 36, "feasible": 240,
                "pairs": 215, "wide_865": 865, "poi": 1266, "season": 11, "regions": 2}
    for table, n in expected.items():
        got = conn.execute("SELECT COUNT(*) FROM `%s`" % table).fetchone()[0]
        assert got == n, (table, got, n)
    for view in ("channel_prices", "net_prices", "features", "anomalies", "monthly_index"):
        assert conn.execute("SELECT COUNT(*) FROM `%s`" % view).fetchone()[0] > 0
    conn.close()


def test_mysql_schema_matches_sqlite():
    sql = (ROOT / "deploy" / "schema_mysql.sql").read_text(encoding="utf-8")
    mysql_tables = {}
    for m in re.finditer(r"CREATE TABLE IF NOT EXISTS `(\w+)` \((.*?)\n\) ENGINE", sql, re.S):
        mysql_tables[m.group(1)] = re.findall(r"^  `(\w+)` ", m.group(2), re.M)
    mysql_views = set(re.findall(r"CREATE OR REPLACE VIEW `(\w+)`", sql))
    conn = _conn()
    sqlite_tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    assert set(mysql_tables) == sqlite_tables
    for t in sorted(sqlite_tables):
        assert mysql_tables[t] == [r[1] for r in conn.execute("PRAGMA table_info(`%s`)" % t)], t
    assert mysql_views == {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='view'")}
    conn.close()


def test_caliber_matches_key_numbers():
    conn = _conn()
    c = caliber.snapshot_caliber(conn)
    # 最新快照口径：淘宝/京东 11-17 + 天猫 12-05，共 495 条 / 403 SKU
    assert c["quotes"]["n"] == 496 and c["quotes"]["skus"] == 404
    assert c["quotes"]["all_snapshots"] == 3016
    assert c["snapshot"] == "2026-11-17"
    assert c["snapshot_by_platform"] == {"淘宝": "2026-11-17", "京东": "2026-11-17",
                                         "天猫": "2026-12-05"}
    assert c["anomaly_total"] == 186
    assert c["price"]["median"]["neutral"] == 166.62
    assert c["keep_ratio"]["median_pct"] == 77.1
    assert c["shop"]["usable"] == 109 and c["shop"]["coverage_pct"] == 59.9
    assert c["spread_median"] == 1.88
    assert c["key_mismatch"] == []
    conn.close()


def test_doc_matches_caliber():
    checks = caliber.doc_checks()
    assert checks["ok"] is True, checks["missing"]


# ---------------- 公共 API 与页面 ----------------

def test_health_and_summary():
    assert client.get("/api/health").status_code == 200
    body = client.get("/api/summary").get_json()
    counts = body["counts"]
    assert counts["cp_n"] == 496 and counts["sku_n"] == 404
    assert counts["an_n"] == 186 and counts["ft_n"] == 865
    assert counts["tea_poi_n"] == 28
    assert body["snapshot"] == "2026-11-17"
    # 页面面向用户：data_note 不能出现内部口径/版本/权重等说法
    note = body["data_note"]
    assert "挂牌参考价" in note
    for bad in ("口径", "核验表", "权重", "快照", "v8", "is_latest", "shops"):
        assert bad not in note, bad


def test_static_frontend_and_cache_headers():
    for path in ("/app", "/app/assets/js/api.js", "/app/assets/js/app.js"):
        assert client.get(path).status_code in (200, 302), path
    api = client.get("/api/summary")
    assert "no-store" in api.headers["Cache-Control"]
    assert api.headers["Access-Control-Allow-Origin"] == "*"


def test_entry_points():
    root = client.get("/")
    assert root.status_code == 302 and root.headers["Location"].endswith("/app/")
    assert client.get("/app/").status_code == 200
    assert client.get("/classic").status_code == 200
    assert client.get("/classic/compare").status_code == 200
    assert client.get("/compare").status_code == 302


def test_compare_sort_robust_and_bad_params():
    body = client.get("/api/compare", query_string={"sort": "net_neutral", "size": 50}).get_json()
    values = [i["net_neutral"] for i in body["items"] if i["net_neutral"] is not None]
    assert len(values) == len(body["items"])
    assert values == sorted(values, reverse=True)
    assert body["robust"] is True
    raw = client.get("/api/compare", query_string={"size": 1, "robust": 0}).get_json()
    filtered = client.get("/api/compare", query_string={"size": 1}).get_json()
    assert raw["total"] > filtered["total"]
    assert client.get("/api/compare", query_string={"sort": "cp.unit_price_500g;--"}).status_code == 400
    bad = client.get("/api/compare", query_string={"page": "abc"})
    assert bad.status_code == 400 and bad.get_json()["param"] == "page"


def test_compare_filters():
    body = client.get("/api/compare", query_string={"variety": "岩茶", "size": 5}).get_json()
    assert body["total"] > 0
    assert all(i["variety"] == "岩茶" for i in body["items"])
    platform = client.get("/api/compare", query_string={"platform": "京东", "size": 5}).get_json()
    assert all(i["platform"] == "京东" for i in platform["items"])


def test_pricing_recomputes_csv_net_neutral():
    body = client.post("/api/net-price",
                       json={"sku_key": "chabijia:26144", "platform": "京东"}).get_json()
    assert body["ok"] is True and body["same_as_csv"] is True
    assert body["net_current"] == body["net_neutral"]
    assert "gross_margin_cny" in body["score_breakdown"]
    assert client.post("/api/net-price", json={"sku_key": "chabijia:26144", "platform": "京东",
                                              "fee_rate": "abc"}).status_code == 400


def test_estimate_and_map():
    est = client.get("/api/estimate", query_string={"variety": "铁观音", "spec_g": 500}).get_json()
    assert est["ok"] is True and est["reference_price_per_500g"]["mid"] > 0
    assert est["season_factor"] > 0
    poi = client.get("/api/map/poi").get_json()
    assert len(poi["points"]) == 28 and len(poi["regions"]) == 2


# ---------------- C 端推荐与权重边界 ----------------

def test_consumer_high_budget_excludes_sample_packs():
    body = client.post("/api/consumer/recommend", json={"budget": 5000, "top_k": 6}).get_json()
    assert len(body["items"]) == 6
    assert all(i["spec_g"] >= 100 for i in body["items"])
    assert body["meta"]["cold_start"] is True
    assert body["meta"]["normalized_weights"]["category"] > 0


def test_consumer_hard_filter():
    body = client.post("/api/consumer/recommend", json={
        "budget": 300, "variety": "铁观音", "crafts": ["清香型"], "top_k": 6,
    }).get_json()
    assert len(body["items"]) == 6
    assert all(i["variety_code"] == "tieguanyin" for i in body["items"])
    assert body["items"][0]["score_breakdown"]["taste"] > 0
    assert any("清香型" in i["reason_tags"] for i in body["items"])
    assert body["meta"]["normalized_weights"].get("category", 0) == 0


def test_consumer_invalid_inputs():
    missing = client.post("/api/consumer/recommend", json={"budget": 300})
    assert missing.status_code == 200 and len(missing.get_json()["items"]) > 0
    wrong = client.post("/api/consumer/recommend", json={"budget": 300, "tastes": {"a": 1}})
    assert wrong.status_code == 200
    assert wrong.get_json()["meta"]["warnings"]
    bad = client.post("/api/consumer/recommend", json={"budget": "abc"})
    assert bad.status_code == 400 and bad.get_json()["param"] == "budget"


def test_consumer_weight_boundaries():
    shop = client.post("/api/consumer/recommend", json={
        "budget": 300, "weights": {"price": 0.5, "taste": 0.2, "shop": 0.3},
    }).get_json()
    assert shop["meta"]["weights"]["shop"] == 0
    assert shop["items"][0]["score_breakdown"]["shop_weight_enabled"] is False
    assert any("不参与推荐排序" in w for w in shop["meta"]["warnings"])

    zero = client.post("/api/consumer/recommend", json={
        "budget": 300, "weights": {"price": 0, "taste": 0, "shop": 0, "region": 0},
    }).get_json()
    assert zero["items"], "全 0 权重应回退默认值"
    assert abs(sum(zero["meta"]["normalized_weights"].values()) - 1.0) < 0.01

    regional = client.post("/api/consumer/recommend", json={
        "budget": 300, "region": "福建", "top_k": 2,
    }).get_json()
    # E1：消费者端已去地区化，region 参数被接口忽略
    assert regional["meta"]["weights"]["region"] == 0
    assert regional["meta"]["region"] == ""
    assert regional["items"][0]["score_breakdown"]["region"] == 0

    too_big = client.post("/api/consumer/recommend", json={"budget": 300, "top_k": 999})
    assert too_big.status_code == 400

    strict = client.post("/api/consumer/recommend", json={
        "budget": 300, "min_spec_g": 100000,
    }).get_json()
    assert strict["items"] == [] and strict["pool_stats"]["candidate_count"] == 0


def test_consumer_shop_quality_target_weights():
    """店铺评分不进入推荐打分：覆盖率再高也不会启用 shop 权重。"""
    assert CONSUMER_WEIGHTS_WITH_SHOP == CONSUMER_WEIGHTS
    assert CONSUMER_WEIGHTS["shop"] == 0.0 and CONSUMER_WEIGHTS["region"] == 0.0
    assert SHOP_QUALITY_WEIGHTS == {"rating": 0.45, "sales": 0.35, "fulfillment": 0.20}

    # 覆盖率 100% 也不启用
    base, info, warns = consumer_recommend.normalize_consumer_weights(None, 1.0, False)
    assert base["shop"] == 0.0
    assert abs(info["weights"]["shop"]) < 1e-9
    assert warns == []

    # 显式传 shop/region 权重会被忽略并给出提示
    raw = {"price": 0.45, "taste": 0.25, "shop": 0.30, "region": 0.10}
    ignored, _, ignored_warns = consumer_recommend.normalize_consumer_weights(raw, 0.5999, False)
    assert ignored["shop"] == 0.0 and ignored["region"] == 0.0
    assert any("不参与推荐排序" in w for w in ignored_warns)


def test_shop_quality_map_uses_rating_percentile():
    conn = _conn()
    quality, sample, missing = consumer_recommend._shop_quality_map(conn)
    conn.close()
    # shops 核验表 = 京东 106 + 天猫 76；其中可用 109（京东 35 + 天猫 74）
    assert sample["rating"] == 109
    assert "销量" in missing and "履约" in missing
    rated = [q for q in quality.values() if q["parts"]["rating"] is not None]
    assert len(rated) == 109
    assert max(q["parts"]["rating"] for q in rated) > 0.9
    assert all(0.0 <= q["quality"] <= 1.0 for q in quality.values())


def test_consumer_meta_marks_shop_rating_as_annotation():
    body = client.post("/api/consumer/recommend", json={"budget": 300}).get_json()
    meta = body["meta"]
    assert meta["target_weights"]["shop"] == 0.0
    assert meta["shop_weight_enabled"] is False
    assert "不参与推荐排序" in meta["shop_rating_note"]
    assert "shop_quality_weights" not in meta and "shop_fallback_reason" not in meta
    assert meta["shop_missing_factors"] == ["销量", "履约"]

    # 评分仍然逐条标注出来（DSR + 档位），供页面显示
    rated = [i for i in body["items"] if i["shop_dsr_10"] is not None]
    assert rated and all(i["shop_tier"] for i in body["items"])


def test_shop_rating_does_not_enter_total_score():
    """总分必须能由价位/口味（含冷启动品类分）还原，不能混入店铺分。"""
    body = client.post("/api/consumer/recommend",
                       json={"budget": 300, "variety": "铁观音", "top_k": 5}).get_json()
    w = body["meta"]["normalized_weights"]
    for item in body["items"]:
        sb = item["score_breakdown"]
        expect = (sb["price"] * w["price"] + sb["taste"] * w["taste"]
                  + sb["category"] * w.get("category", 0.0))
        assert abs(item["total_score"] - expect) < 1e-3, item["sku_key"]


# ---------------- F 端 ----------------

def test_farmer_recommend_get_and_post():
    got = client.get("/api/recommend", query_string={"profile": "P1_小户茶农"}).get_json()
    assert got["ok"] is True and got["rows"]
    body = client.post("/api/recommend", json={
        "variety": "铁观音", "province": "福建", "quantity_jin": 10,
        "weights": {"price": 0.6, "stability": 0.4},
    }).get_json()
    assert len(body["items"]) == 3
    assert abs(sum(body["weights"].values()) - 1.0) < 0.01
    assert body["items"][0]["score_breakdown"]["stability"] == 60.0


# ---------------- 智能体：正常与降级 ----------------

def test_agent_new_tools_and_footer():
    c = caliber.snapshot_caliber(_conn())
    cases = [
        ("预算 300 元/斤买铁观音，福建，推荐哪款", "top3", "consumer_top3"),
        ("铁观音跨平台净价差多少", "net_compare", "cross_platform_net"),
        ("有哪些高风险极端报价", "high_risk", "high_risk_alerts"),
        ("产区季节行情和核心汇总指标", "region_season", "region_season"),
        ("最新快照有多少条报价", "summary", "core_summary"),
    ]
    conn = _conn()
    for question, intent, tool in cases:
        result = agent.ask(conn, question)
        assert result["intent"] == intent, question
        assert result["tools"][0] == tool, question
        answer = result["answer"]
        assert "数据来源：" in answer and "口径日期：" in answer
        assert c["snapshot"] in answer
        assert "78.3%" not in answer and "2.03×" not in answer
    conn.close()


def test_agent_footer_numbers_match_caliber():
    conn = _conn()
    c = caliber.snapshot_caliber(conn)
    answer = agent.ask(conn, "最新快照有多少条报价")["answer"]
    assert ("报价 %d 条" % c["quotes"]["n"]) in answer
    assert ("可用 %d/%d" % (c["shop"]["usable"], c["shop"]["quotes"])) in answer
    assert ("中性净价中位 %s" % c["price"]["median"]["neutral"]) in answer
    conn.close()


def test_agent_llm_fallback(monkeypatch):
    monkeypatch.setattr(llm, "AGENT_FORCE_LOCAL", True)
    conn = _conn()
    result = agent.ask(conn, "铁观音跨平台净价差多少")
    assert result["engine"] == "local"
    assert result["fallback_reason"]
    assert "引擎：local" in result["answer"]
    conn.close()


def test_agent_numeric_guard():
    ok, extra = llm._guard("中性净价 167.6 元/500g，快照 2026-11-17", "167.6 2026-11-17")
    assert ok and not extra
    blocked, bad = llm._guard("中性净价 168.2 元/500g", "167.6")
    assert not blocked and bad == ["168.2"]


def test_kb_search_and_trace():
    kb = client.get("/api/kb/search", query_string={"q": "推荐权重 店铺覆盖率"}).get_json()
    assert kb["hit_n"] >= 1
    assert "logs" in client.get("/api/agent/trace").get_json()


# ---------------- 月报 ----------------

def test_report_export_endpoint(monkeypatch, tmp_path):
    monkeypatch.setattr(report_svc, "REPORT_DIR", tmp_path)
    resp = client.post("/api/report/export", json={})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ok"] is True and body["bytes"] > 10000
    assert body["caliber"]["quotes"] == 496
    assert body["caliber"]["keep_ratio_median_pct"] == 77.1
    assert body["caliber"]["key_mismatch"] == 0
    assert body["month"] == "2026-11", "月报默认月应为主快照月（报价行数最多的采集日）"
    assert client.get(body["download"]).status_code == 200

    from docx import Document
    text = "\n".join(p.text for p in Document(body["path"]).paragraphs)
    assert "77.1" in text and "1.88" in text and "166.62" in text
    assert "78.3%" not in text and "2.03×" not in text


def test_report_month_validation():
    bad = client.get("/api/report/download", query_string={"month": "../../etc/passwd"})
    assert bad.status_code == 400 and bad.get_json()["param"] == "month"
    assert client.post("/api/report/export", json={"month": "2026-13"}).status_code == 400

def test_estimate_spec_does_not_inflate_gross():
    base = client.get("/api/estimate", query_string={
        "variety": "铁观音", "spec_g": 500, "quantity_jin": 100}).get_json()
    half = client.get("/api/estimate", query_string={
        "variety": "铁观音", "spec_g": 250, "quantity_jin": 100}).get_json()
    small = client.get("/api/estimate", query_string={
        "variety": "铁观音", "spec_g": 100, "quantity_jin": 100}).get_json()
    assert base["income_estimate"]["gross"] == half["income_estimate"]["gross"] == small["income_estimate"]["gross"]
    assert base["income_estimate"]["gross"] == round(
        base["reference_price_per_500g"]["mid"] * 100, 0)
    assert half["income_estimate"]["pack_count"] == 2 * base["income_estimate"]["pack_count"]
    assert small["income_estimate"]["pack_count"] == 5 * base["income_estimate"]["pack_count"]
    assert all(x["income_estimate"]["unit_500g"] == 100.0 for x in (base, half, small))


def test_report_default_month_is_snapshot_month(monkeypatch, tmp_path):
    monkeypatch.setattr(report_svc, "REPORT_DIR", tmp_path)
    body = client.post("/api/report/export", json={}).get_json()
    assert body["month"] == "2026-11"
    assert "月报_2026-11.docx" in body["path"]
    assert "2026-09" not in body["path"]
    assert (tmp_path / "月报_2026-11.docx").exists()


def test_consumer_cold_start_ignores_province():
    """E1：消费者端去地区化，province 传了也不能改变推荐结果。"""
    payload = {"budget": 300, "top_k": 50, "min_spec_g": 100}
    plain = client.post("/api/consumer/recommend", json=payload).get_json()
    with_region = client.post("/api/consumer/recommend",
                              json={**payload, "province": "广东"}).get_json()
    assert plain["meta"]["cold_start"] is True
    assert with_region["meta"]["cold_start"] is True
    assert with_region["meta"]["region"] == ""
    assert with_region["meta"]["region_basis"] == "未传省份，区域分不计入"
    assert all(item["score_breakdown"]["region"] == 0 for item in with_region["items"])
    assert ([item["sku_key"] for item in plain["items"]]
            == [item["sku_key"] for item in with_region["items"]])


def test_brand_cleaning_excludes_variety_names():
    from services.consumer_recommend import clean_brand
    assert clean_brand("安溪铁观音 浓香型 250g") is None
    assert clean_brand("武夷岩茶 大红袍 罐装") is None
    assert clean_brand("八马 铁观音 250g") == "八马"
    for variety in ("tieguanyin", "铁观音"):
        resp = client.get("/api/compare", query_string={"variety": variety, "size": 3})
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["total"] > 0
        assert all(i["variety_code"] == "tieguanyin" for i in body["items"])

# ---------------- 逐行审计回归 ----------------

def test_channels_endpoint_ok():
    resp = client.get("/api/channels")
    assert resp.status_code == 200
    body = resp.get_json()
    profiles = body["profiles"]
    assert profiles
    assert any(p["avg_net"] is not None for p in profiles)


def test_recommend_can_ship_false():
    body = client.post("/api/recommend", json={"variety": "铁观音", "can_ship": False}).get_json()
    assert body["ok"] is True
    by_platform = {i["platform"]: i for i in body["items"]}
    for name in ("淘宝", "京东"):
        assert name in by_platform, by_platform.keys()
        assert any("发货" in n for n in by_platform[name]["needs"])
    baseline = client.post("/api/recommend", json={"variety": "铁观音"}).get_json()
    base = {i["platform"]: i for i in baseline["items"]}
    for name in ("淘宝", "京东"):
        assert by_platform[name]["score_breakdown"]["barrier"] < base[name]["score_breakdown"]["barrier"]


def test_other_tea_filter_works():
    stats = client.get("/api/stats", query_string={"variety": "其他茶"})
    assert stats.status_code == 200 and stats.get_json()["ok"] is True
    compared = client.get("/api/compare", query_string={"variety": "other", "size": 5})
    assert compared.status_code == 200
    payload = compared.get_json()
    assert payload["total"] > 0
    assert all(i["variety_code"] == "other" for i in payload["items"])


def test_init_db_populates_kb_chunks():
    conn = _conn()
    n = conn.execute("SELECT COUNT(*) FROM kb_chunks").fetchone()[0]
    conn.close()
    assert n > 0


def test_agent_spread_median_is_true_median():
    conn = _conn()
    result = agent._tool_net_compare(conn, {"variety": "tieguanyin", "variety_cn": "铁观音"})
    spreads = [float(r[0]) for r in conn.execute(
        "SELECT spread FROM items WHERE variety = 'tieguanyin' "
        "AND spread IS NOT NULL AND spread > 1")]
    conn.close()
    assert spreads
    true_median = round(statistics.median(spreads), 2)
    mean = round(sum(spreads) / len(spreads), 2)
    assert result["spread_median"] == true_median
    if mean != true_median:
        assert result["spread_median"] != mean

def test_agent_extract_params_reads_region_prior_provinces():
    conn = _conn()
    provinces = {r[0] for r in conn.execute(
        "SELECT DISTINCT province FROM region_prior WHERE province IS NOT NULL AND province != ''")}
    assert "湖南" in provinces and "陕西" in provinces
    params = agent.extract_params("浙江铁观音推荐", conn)
    assert params.get("variety") == "tieguanyin"
    assert params.get("province") == "浙江"
    non_default = agent.extract_params("湖南铁观音推荐", conn)
    assert non_default.get("province") == "湖南"
    conn.close()


def test_agent_ask_extracts_non_default_province():
    conn = _conn()
    result = agent.ask(conn, "预算300买铁观音，湖南推荐哪款")
    conn.close()
    assert result["intent"] == "top3"
    assert result["tools"] == ["consumer_top3"]
    assert "湖南" in str(result["steps"]), result["steps"]


# ---------------- 评分标签按平台同步（2026-12-07 更新包） ----------------

def test_rating_coverage_is_per_platform():
    conn = _conn()
    cov = db.shop_rating_coverage(conn)
    conn.close()
    by = {r["platform"]: r for r in cov["by_platform"]}
    assert by["淘宝"]["n"] == 314 and by["淘宝"]["rated"] == 304
    assert by["京东"]["n"] == 106 and by["京东"]["rated"] == 35
    assert by["天猫"]["n"] == 76 and by["天猫"]["rated"] == 74
    assert round(by["淘宝"]["pct"] * 100, 1) == 96.8
    assert round(by["天猫"]["pct"] * 100, 1) == 97.4
    # 有效口径 = 淘宝 + 天猫 + 京东（各平台最新快照）
    assert cov["effective"]["n"] == 496 and cov["effective"]["rated"] == 413
    assert round(cov["effective"]["pct"] * 100, 1) == 83.3
    assert cov["all_platforms"]["n"] == 496
    # 核验表 shops = 京东 106 + 天猫 75
    assert cov["jd_register"]["n"] == 182
    assert cov["jd_register"]["usable"] == 109
    assert round(cov["jd_register"]["pct"] * 100, 1) == 59.9
    assert set(by) == {"淘宝", "天猫", "京东"}


def test_api_exposes_platform_rating_fields():
    shops = client.get("/api/shops").get_json()
    assert shops["coverage_pct"] == 59.9 and shops["coverage_scope"].startswith("店铺评分来源")
    assert shops["coverage_effective_pct"] == 83.3
    assert {r["platform"] for r in shops["coverage_by_platform"]} == {"淘宝", "天猫", "京东"}

    stats = client.get("/api/stats").get_json()
    row = {p["platform"]: p for p in stats["platforms"]}
    assert row["淘宝"]["rated_n"] == 304 and row["淘宝"]["rating_coverage_pct"] == 96.8
    assert row["天猫"]["rated_n"] == 74
    assert stats["rating_coverage"]["effective"]["rated"] == 413

    ch = client.get("/api/channels").get_json()
    assert all("barrier_score" in p for p in ch["profiles"])
    assert all(p["barrier_score"] is not None for p in ch["profiles"])


def test_compare_returns_shop_tier_and_sorts_by_dsr():
    body = client.get("/api/compare", query_string={"size": 30, "sort": "rating"}).get_json()
    assert all("shop_tier" in i for i in body["items"])
    dsr = [i["shop_dsr_mean_10"] for i in body["items"] if i["shop_dsr_mean_10"] is not None]
    assert dsr == sorted(dsr, reverse=True)


def test_alert_types_and_counts_are_consistent():
    body = client.get("/api/alerts", query_string={"limit": 100}).get_json()
    types = set(body["types"])
    for t in body["counts"]:
        if t in ("全部", "费率缺失"):
            continue
        assert t in types, t
    # 评分缺口文案已按平台分列，不应再出现“淘宝映射不到 SKU”的过期说法
    gap = [i for i in body["items"] if i["type"] == "评分缺口"]
    assert gap and "淘宝" in gap[0]["detail"] and "映射不到" not in gap[0]["detail"]


def test_anomaly_calibers_are_consistent():
    """异常的三层粒度必须能互相推导，防止再出现"两套口径各说各话"。

    186 条报价 →（同 SKU 同类别跨平台合并）142 组 →（同 SKU 跨类别再合并）127 个商品
    """
    conn = _conn()
    quotes_n = conn.execute(
        "SELECT COUNT(*) FROM outliers WHERE anomaly_class != '正常'").fetchone()[0]
    pairs_n = conn.execute(
        "SELECT COUNT(*) FROM (SELECT 1 FROM outliers WHERE anomaly_class != '正常' "
        "GROUP BY sku_key, anomaly_class)").fetchone()[0]
    skus_n = conn.execute(
        "SELECT COUNT(DISTINCT sku_key) FROM outliers WHERE anomaly_class != '正常'"
    ).fetchone()[0]
    view_n = conn.execute("SELECT COUNT(*) FROM anomalies").fetchone()[0]
    view_normal = conn.execute(
        "SELECT COUNT(*) FROM anomalies WHERE anomaly_class = '正常'").fetchone()[0]
    conn.close()

    assert quotes_n == 186 and pairs_n == 142 and skus_n == 127
    assert skus_n < pairs_n < quotes_n, "三层粒度必须严格递减"
    # anomalies 视图定位为"异常商品清单"，不能再混入正常行
    assert view_n == pairs_n and view_normal == 0


def test_user_facing_copy_has_no_internal_jargon():
    """Web 面向用户，接口里给页面看的说明不能带内部设计术语。"""
    banned = ["口径", "核验表", "权重", "快照", "v8", "is_latest", "shops 表",
              "B6", "B7", "任务书", "回退", "覆盖率"]
    sources = {
        "/api/summary": lambda b: b.get("data_note", ""),
        "/api/stats": lambda b: b.get("note", ""),
        "/api/alerts": lambda b: b.get("note", "") or "",
    }
    for path, pick in sources.items():
        txt = pick(client.get(path).get_json()) or ""
        for bad in banned:
            assert bad not in txt, "%s 的说明里出现了内部术语「%s」：%s" % (path, bad, txt)


def test_consumer_recommend_reasons_do_not_cite_rating():
    """店铺评分只作标注，不能作为推荐理由出现。"""
    body = client.post("/api/consumer/recommend",
                       json={"budget": 300, "variety": "铁观音"}).get_json()
    assert body["items"]
    for item in body["items"]:
        joined = " ".join(item["reason_tags"])
        assert "DSR" not in joined and "评分" not in joined, joined
        assert "区域先验" not in joined, joined
