# -*- coding: utf-8 -*-
"""后端自检：临时起一个服务，逐个接口断言字段与数值，不需要外部依赖。

运行：python test_api.py
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import server  # noqa: E402

PORT = 8188
BASE = "http://127.0.0.1:%d" % PORT

CASES = []


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def check(name, cond, detail=""):
    CASES.append((name, bool(cond), detail))


def main():
    server.API = server.Api()
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), server.Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    time.sleep(0.6)

    try:
        h = get("/api/health")["data"]
        check("health.items == 432", h["items"] == 432, h)

        m = get("/api/meta")["data"]
        check("meta 有 7 个采集日", len(m["dates"]) == 7, m["dates"])
        check("meta 声明挂牌价非成交价", "成交价" in m["price_basis"])
        check("meta 声明费用为假设", "假设" in m["fee_basis"])

        it = get("/api/items?limit=3")["data"]
        check("items 总数 432", it["total"] == 432, it["total"])
        check("items 返回 3 条", len(it["items"]) == 3)
        first = it["items"][0]
        check("item 有 prices/net_prices", "prices" in first and "net_prices" in first)
        check("item 的 platform_n 与 prices 一致",
              first["platform_n"] == sum(1 for v in first["prices"].values() if v))

        one = get("/api/items/chabijia:309")["data"]
        check("单条 items 可取", one and one["sku_key"] == "chabijia:309")
        check("单条 spread = 3.0", abs(one["spread"] - 3.0) < 0.01, one["spread"])
        check("单条净价 118.5", abs(one["net_neutral"] - 118.5) < 0.01, one["net_neutral"])

        st = get("/api/stats?variety=tieguanyin")["data"]
        check("stats 三平台", len(st["platforms"]) == 3, [p["platform"] for p in st["platforms"]])
        check("stats 净价中位接近 190", 150 < st["platforms"][0]["median_net"] < 260)
        check("stats 价差中位 > 1", st["spread_median"] > 1)

        hi = get("/api/history?months=24")["data"]
        check("history 24 个月", hi["months"] == 24, hi["months"])
        check("history 月份递增", hi["series"][0]["month"] < hi["series"][-1]["month"])

        wx = get("/api/weather?region=wuyishan&days=7")["data"]
        check("weather 7 天", wx["days"] == 7, wx["days"])
        check("weather 有气温", wx["series"][-1]["temp_min"] is not None)
        check("weather 标了实况非预报", "不是预报" in wx["note"])

        rg = get("/api/regions?variety=rock_tea")["data"]
        check("regions 岩茶 16 省", len(rg["rows"]) == 16, len(rg["rows"]))
        check("regions 首位福建", rg["rows"][0]["province"] == "福建")
        check("regions 标注先验", "先验" in rg["note"])

        rc = get("/api/recommend?profile=P1_%E5%B0%8F%E6%88%B7%E8%8C%B6%E5%86%9C&variety=tieguanyin")["data"]
        check("recommend 有结果", len(rc["rows"]) >= 3, len(rc["rows"]))
        check("recommend 不含京东（小户排除）",
              all(r["platform"] != "京东" for r in rc["rows"]))

        es = get("/api/estimate?variety=tieguanyin&grade=%E7%89%B9%E7%BA%A7&season=spring")["data"]
        ref = es["reference_price_per_500g"]
        check("estimate 区间有序", ref["low"] < ref["mid"] < ref["high"], ref)
        check("estimate 有平台建议", len(es["platforms"]) == 3)
        check("estimate 说明是参考价", "不构成交易承诺" in es["disclaimer"])

        pr = get("/api/pairs/summary")["data"]
        check("pairs 300 组", pr["pairs"] == 300)
        check("pairs 全通过", pr["passed"] == 300)
        check("pairs 7 日覆盖 57", pr["in_7day"] == 57, pr["in_7day"])

        cp = get("/api/consumers/profile")["data"]
        check("consumer 无数据时说明清楚", cp["n"] == 0 and "演示" in cp["note"])

        # ---- v6：稳健统计 / 异常分类 / 店铺评分 ----
        rs = get("/api/robust-stats")["data"]
        check("robust 默认中位3倍", rs["rule"] == "median3x", rs["rule"])
        check("robust 有效 567、剔除 94", rs["n_valid"] == 567 and rs["n_excluded"] == 94,
              (rs["n_valid"], rs["n_excluded"]))
        check("robust 中位 178.36", abs(rs["median"] - 178.36) < 0.01, rs["median"])
        check("robust 阈值 675", abs(rs["thresholds"]["median3x"] - 675) < 0.01)

        rm = get("/api/robust-stats?rule=mad")["data"]
        check("robust MAD 剔除 57", rm["n_excluded"] == 57, rm["n_excluded"])
        check("robust MAD 中位 196.55", abs(rm["median"] - 196.55) < 0.01, rm["median"])
        rp = get("/api/robust-stats?platform=%E4%BA%AC%E4%B8%9C&rule=median3x")["data"]
        check("robust 分平台京东 106 条", rp["n_valid"] == 106, rp["n_valid"])

        ol = get("/api/outliers?limit=3")["data"]
        check("outliers 默认只返回异常（287）", ol["total"] == 287, ol["total"])
        check("outliers 三类可选", set(ol["classes"]) == {"价格扰动", "极端报价", "规格存疑"})
        check("outliers 首条是极端报价",
              get("/api/outliers?anomaly_class=%E6%9E%81%E7%AB%AF%E6%8A%A5%E4%BB%B7&limit=1")
              ["data"]["rows"][0]["anomaly_class"] == "极端报价")

        sh = get("/api/shops")["data"]
        check("shops 106 条京东报价", sh["n"] == 106, sh["n"])
        check("shops 评分可用 35 条", sh["usable"] == 35, sh["usable"])
        check("shops 覆盖 33%", abs(sh["coverage_pct"] - 33.0) < 0.2, sh["coverage_pct"])
        check("shops 声明未达 70%", "不进入推荐权重" in sh["note"])

        rw = get("/api/reco/weights")["data"]
        check("reco 权重含 price/taste/shop",
              set(rw["recommended"]["weights"]) == {"price", "taste", "shop"})
        check("reco 品类硬过滤", rw["recommended"]["hard_filter_variety"] is True)
        check("reco 店铺权重为 0（覆盖不足）", rw["recommended"]["weights"]["shop"] == 0)
        check("reco 给出价位命中指标", 0 < rw["metrics"]["price_hit6"] <= 1)
    finally:
        srv.shutdown()
        srv.server_close()

    ok = sum(1 for _, p, _ in CASES if p)
    print("=" * 60)
    for name, p, detail in CASES:
        print(("  PASS  " if p else "  FAIL  ") + name + ("" if p else "   -> %s" % (detail,)))
    print("=" * 60)
    print("%d/%d 通过" % (ok, len(CASES)))
    return 0 if ok == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
