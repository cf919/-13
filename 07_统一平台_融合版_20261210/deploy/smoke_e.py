#!/usr/bin/env python3
"""E1–E4 本地冒烟：接口 + 浏览器页面 + 截图。

先启动平台（python app.py），再运行：
    python deploy/smoke_e.py
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5000"
ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "screenshots"
SHOTS.mkdir(exist_ok=True)


def get_json(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def post_json(path: str, payload: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def api_checks() -> dict:
    health = get_json("/api/health")
    assert health["ok"] is True

    weather = get_json("/api/weather?region=anxi")
    assert weather["n"] == 7, weather["n"]
    assert len(weather["series"]) == 7
    assert weather["data_date"], weather

    tree = get_json("/api/regions/tree")
    assert tree["n"] == 8, tree["n"]
    ids = {r["id"] for c in tree["cities"] for r in c["regions"]}
    assert ids == {"wuyishan", "jianyang", "zhenghe", "songxi",
                   "anxi", "yongchun", "nanan", "huian"}, ids

    detail = get_json("/api/regions/anxi")
    assert detail["region"]["name"] == "安溪县"
    assert detail["price"]["median"] is not None
    assert detail["weather"] is not None

    rules = get_json("/api/consumer/rules")
    assert rules["tier_enabled"] is True
    assert rules["tier_quotas"]["官方"] == 2

    rec = post_json("/api/consumer/recommend",
                    {"budget": 300, "province": "广东", "top_k": 6})
    assert rec["meta"]["region"] == "", rec["meta"]["region"]
    assert rec["meta"]["weights"]["region"] == 0
    assert rec["items"], "预算 300 应有候选"
    assert all(item.get("shop_tier") for item in rec["items"])
    return {"weather_days": weather["n"], "regions": tree["n"],
            "tier_quotas": rules["tier_quotas"], "rec_items": len(rec["items"]),
            "rec_tiers": [i["shop_tier"] for i in rec["items"]]}


def page_checks() -> dict:
    errors = []
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(BASE + "/app/#/f/market", wait_until="networkidle")
        page.wait_for_timeout(1500)
        result["weather_days"] = page.locator(".wday").count()
        assert result["weather_days"] == 14, result["weather_days"]
        result["market_weather_text"] = page.locator(".weather").first.inner_text()[:80]
        page.screenshot(path=str(SHOTS / "e_market_weather.png"), full_page=True)

        page.goto(BASE + "/app/#/c/recommend", wait_until="networkidle")
        page.wait_for_timeout(800)
        assert page.locator("#r-run").count() == 1
        assert page.locator("#r-region").count() == 0, "推荐页仍有省份输入"
        assert page.locator("#w-region").count() == 0, "推荐页仍有区域权重"
        assert "分层规则" in page.inner_text("body")
        page.locator("#r-run").click()
        page.wait_for_selector(".pcard", timeout=8000)
        page.wait_for_timeout(400)
        result["rec_cards"] = page.locator(".pcard").count()
        result["tier_badges"] = page.locator(".pcard .badge").all_inner_texts()[:12]
        assert result["rec_cards"] > 0
        page.screenshot(path=str(SHOTS / "e_recommend_tiers.png"), full_page=True)

        page.goto(BASE + "/app/#/c/setup", wait_until="networkidle")
        page.wait_for_timeout(500)
        assert page.locator("#p-region").count() == 0, "偏好页仍有地区选择"
        result["setup_region_input"] = page.locator("#p-region").count()

        page.goto(BASE + "/app/#/tools/map", wait_until="networkidle")
        page.wait_for_timeout(2000)
        result["region_buttons"] = page.locator("[data-region]").count()
        assert result["region_buttons"] == 8, result["region_buttons"]
        page.locator("[data-region]").first.click()
        page.wait_for_timeout(800)
        drawer = page.locator("#drawer-body").inner_text()
        result["drawer_head"] = drawer[:120]
        assert "产区简介" in drawer
        assert "当季均价" in drawer
        page.screenshot(path=str(SHOTS / "e_region_drawer.png"), full_page=False)
        browser.close()

    result["console_errors"] = errors
    return result


if __name__ == "__main__":
    summary = {"api": api_checks(), "page": page_checks()}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("SMOKE_OK")