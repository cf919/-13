import pathlib
import re
import sqlite3
import statistics

import app as app_module
import db
from config import CONSUMER_WEIGHTS_WITH_SHOP, SHOP_QUALITY_WEIGHTS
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
    assert len(tables) == 22, sorted(tables)
    assert views == {"channel_prices", "net_prices", "features", "anomalies", "monthly_index"}
    expected = {"quotes": 3969, "items": 432, "outliers": 567, "shops": 106, "robust": 36,
                "monthly": 66, "region_prior": 32, "reco": 36, "feasible": 240,
                "pairs": 300, "wide_865": 865, "poi": 1266, "season": 11, "regions": 2}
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
    assert c["quotes"]["n"] == 567 and c["quotes"]["skus"] == 432
    assert c["anomaly_total"] == 287
    assert c["price"]["median"]["neutral"] == 167.6
    assert c["keep_ratio"]["median_pct"] == 74.5
    assert c["shop"]["usable"] == 35 and c["shop"]["coverage_pct"] == 33.0
    assert c["spread_median"] == 2.05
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
    assert counts["cp_n"] == 567 and counts["sku_n"] == 432
    assert counts["an_n"] == 287 and counts["ft_n"] == 865
    assert counts["tea_poi_n"] == 28
    assert body["snapshot"] == "2026-11-17"
    assert "店铺评分可用率" in body["data_note"]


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
    assert any("降级" in w for w in shop["meta"]["warnings"])

    zero = client.post("/api/consumer/recommend", json={
        "budget": 300, "weights": {"price": 0, "taste": 0, "shop": 0, "region": 0},
    }).get_json()
    assert zero["items"], "全 0 权重应回退默认值"
    assert abs(sum(zero["meta"]["normalized_weights"].values()) - 1.0) < 0.01

    regional = client.post("/api/consumer/recommend", json={
        "budget": 300, "region": "福建", "top_k": 2,
    }).get_json()
    assert regional["meta"]["weights"]["region"] > 0
    assert regional["items"][0]["score_breakdown"]["region"] > 0

    too_big = client.post("/api/consumer/recommend", json={"budget": 300, "top_k": 999})
    assert too_big.status_code == 400

    strict = client.post("/api/consumer/recommend", json={
        "budget": 300, "min_spec_g": 100000,
    }).get_json()
    assert strict["items"] == [] and strict["pool_stats"]["candidate_count"] == 0


def test_consumer_shop_quality_target_weights():
    assert CONSUMER_WEIGHTS_WITH_SHOP == {"price": 0.45, "taste": 0.25, "shop": 0.30, "region": 0.00}
    assert SHOP_QUALITY_WEIGHTS == {"rating": 0.45, "sales": 0.35, "fulfillment": 0.20}

    base, info, warns = consumer_recommend.normalize_consumer_weights(None, 0.70, False)
    assert base["shop"] == 0.30
    assert abs(info["weights"]["shop"] - 0.30) < 1e-9
    assert warns == []

    raw = {"price": 0.45, "taste": 0.25, "shop": 0.30}
    fallback, _, fallback_warns = consumer_recommend.normalize_consumer_weights(raw, 0.6999, False)
    assert fallback["shop"] == 0.0
    assert any("降级" in w for w in fallback_warns)


def test_shop_quality_map_uses_rating_percentile():
    conn = _conn()
    quality, sample, missing = consumer_recommend._shop_quality_map(conn)
    conn.close()
    assert sample["rating"] == 35
    assert "销量" in missing and "履约" in missing
    rated = [q for q in quality.values() if q["parts"]["rating"] is not None]
    assert len(rated) == 35
    assert max(q["parts"]["rating"] for q in rated) > 0.9
    assert all(0.0 <= q["quality"] <= 1.0 for q in quality.values())


def test_consumer_meta_exposes_shop_quality_plan():
    body = client.post("/api/consumer/recommend", json={"budget": 300}).get_json()
    meta = body["meta"]
    assert meta["target_weights"]["shop"] == 0.30
    assert meta["shop_quality_weights"] == SHOP_QUALITY_WEIGHTS
    assert meta["shop_weight_enabled"] is False
    assert "33.0%" in meta["shop_fallback_reason"]
    assert meta["shop_missing_factors"] == ["销量", "履约"]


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
    assert body["caliber"]["quotes"] == 567
    assert body["caliber"]["keep_ratio_median_pct"] == 74.5
    assert body["caliber"]["key_mismatch"] == 0
    assert body["month"] == "2026-11", "月报默认月应为最新快照月"
    assert client.get(body["download"]).status_code == 200

    from docx import Document
    text = "\n".join(p.text for p in Document(body["path"]).paragraphs)
    assert "74.5" in text and "2.05" in text and "167.60" in text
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


def test_consumer_cold_start_region_varies_by_variety():
    body = client.post("/api/consumer/recommend", json={
        "budget": 300, "province": "广东", "top_k": 50, "min_spec_g": 100,
    }).get_json()
    assert body["meta"]["cold_start"] is True
    conn = _conn()
    expect = {r["variety"]: round(float(r["pi_score"]) / 100, 4) for r in conn.execute(
        "SELECT variety, pi_score FROM region_prior WHERE province = '广东'")}
    seen = {}
    for item in body["items"]:
        seen.setdefault(item["variety_code"], set()).add(item["score_breakdown"]["region"])
    assert len(seen) >= 2, seen
    for code, values in seen.items():
        assert values == {expect.get(code, 0.5)}, (code, values, expect)
    assert expect["rock_tea"] != expect["tieguanyin"]
    conn.close()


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
