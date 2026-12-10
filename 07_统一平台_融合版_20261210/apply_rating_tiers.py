# -*- coding: utf-8 -*-
"""把淘宝店铺评分按 SKU 映射到报价，并生成可复现的评分档位。"""
from __future__ import annotations

import csv
import json
import os
import tempfile
from collections import Counter
from datetime import date


ROOT = os.path.dirname(os.path.abspath(__file__))
RATINGS = os.path.join(ROOT, "data", "source", "b", "ratings_tb.csv")
QUOTES = os.path.join(ROOT, "data", "source", "d", "净价表.csv")
AUDIT = os.path.join(ROOT, "data", "source", "b", "ratings_tb_mapping_audit.csv")
SUMMARY = os.path.join(ROOT, "data", "source", "b", "ratings_tb_mapping_summary.json")


def read_csv(path: str) -> tuple[list[dict[str, str]], list[str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader), list(reader.fieldnames or [])


def write_csv_atomic(path: str, rows: list[dict[str, object]], fields: list[str]) -> None:
    directory = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".ratings-", suffix=".csv", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def classify_tier(score_5: float | None, title: str = "") -> str:
    if score_5 is None:
        return "官方" if "官方旗舰店" in title else "杂牌"
    if score_5 > 4:
        return "高分"
    if score_5 < 4:
        return "低分"
    return "4分"


def main() -> None:
    ratings, rating_fields = read_csv(RATINGS)
    if "shop_tier" not in rating_fields:
        rating_fields.append("shop_tier")
    for rating in ratings:
        raw_5 = (rating.get("shop_dsr_5") or "").strip()
        score_5 = float(raw_5) if raw_5 else None
        rating["shop_tier"] = classify_tier(score_5, rating.get("title", ""))
    write_csv_atomic(RATINGS, ratings, rating_fields)
    quotes, quote_fields = read_csv(QUOTES)
    rating_by_sku: dict[str, dict[str, str]] = {}
    for row in ratings:
        sku = row.get("sku_key", "").strip()
        if not sku:
            raise ValueError("评分表存在空 sku_key")
        if sku in rating_by_sku:
            raise ValueError("评分表 sku_key 重复：" + sku)
        rating_by_sku[sku] = row

    taobao_skus = {r.get("sku_key", "").strip() for r in quotes if r.get("platform") == "淘宝"}
    missing = sorted(set(rating_by_sku) - taobao_skus)
    if missing:
        raise ValueError("有 %d 个评分 SKU 未能精确匹配淘宝报价：%s" % (len(missing), ", ".join(missing[:10])))

    quote_count: Counter[str] = Counter()
    titles_by_sku: dict[str, str] = {}
    output: list[dict[str, object]] = []
    for quote in quotes:
        row: dict[str, object] = dict(quote)
        if quote.get("platform") == "淘宝":
            sku = quote.get("sku_key", "").strip()
            rating = rating_by_sku.get(sku)
            if rating:
                score_text = rating.get("shop_dsr_10", "").strip()
                score_10 = float(score_text) if score_text else None
                row["shop_rating_status"] = rating.get("shop_rating_status", "unrated")
                row["shop_dsr_mean_10"] = score_text
                row["shop_tier"] = rating["shop_tier"]
                quote_count[sku] += 1
                titles_by_sku.setdefault(sku, quote.get("title", ""))
        score_10_text = (row.get("shop_dsr_mean_10") or "").strip()
        if score_10_text:
            row["shop_tier"] = classify_tier(float(score_10_text) / 2, quote.get("title", ""))
        else:
            row["shop_tier"] = classify_tier(None, quote.get("title", ""))
        output.append(row)

    not_written = sorted(sku for sku in rating_by_sku if quote_count[sku] == 0)
    if not_written:
        raise ValueError("存在评分已匹配但未写入报价行的 SKU")

    fields = list(quote_fields)
    for name in ("shop_rating_status", "shop_dsr_mean_10", "shop_tier"):
        if name not in fields:
            fields.append(name)
    write_csv_atomic(QUOTES, output, fields)

    audit_rows: list[dict[str, object]] = []
    tier_counts: Counter[str] = Counter()
    usable = 0
    rated_quote_rows = 0
    unrated_quote_rows = 0
    title_mismatch = 0
    for sku, rating in rating_by_sku.items():
        score_text = rating.get("shop_dsr_10", "").strip()
        score = float(score_text) if score_text else None
        tier = rating["shop_tier"]
        tier_counts[tier] += 1
        usable += score is not None
        rated_quote_rows += quote_count[sku] if score is not None else 0
        unrated_quote_rows += quote_count[sku] if score is None else 0
        quote_title = titles_by_sku.get(sku, "")
        source_title = rating.get("title", "")
        same_title = quote_title == source_title
        title_mismatch += not same_title
        audit_rows.append({
            "sku_key": sku,
            "rating_title": source_title,
            "quote_title": quote_title,
            "title_exact_match": int(same_title),
            "shop_dsr_5": rating.get("shop_dsr_5", ""),
            "shop_dsr_10": score_text,
            "shop_rating_status": rating.get("shop_rating_status", ""),
            "shop_tier": tier,
            "matched_quote_rows": quote_count[sku],
        })
    audit_fields = [
        "sku_key", "rating_title", "quote_title", "title_exact_match", "shop_dsr_5",
        "shop_dsr_10", "shop_rating_status", "shop_tier", "matched_quote_rows",
    ]
    write_csv_atomic(AUDIT, audit_rows, audit_fields)

    summary = {
        "run_date": date.today().isoformat(),
        "match_key": "sku_key exact match (chabijia item ID); title retained for cross-check",
        "high_score_min_10": 8,
        "high_score_min_5_equivalent": 4,
        "rating_skus": len(rating_by_sku),
        "matched_taobao_skus": len(quote_count),
        "scored_skus": usable,
        "unrated_skus": len(rating_by_sku) - usable,
        "matched_quote_rows": sum(quote_count.values()),
        "rated_quote_rows": rated_quote_rows,
        "unrated_quote_rows": unrated_quote_rows,
        "title_exact_match_skus": len(rating_by_sku) - title_mismatch,
        "title_mismatch_skus": title_mismatch,
        "tier_counts": dict(tier_counts),
        "tier_rule": "5-point score > 4 => 高分; < 4 => 低分; exactly 4 => 4分; no score => 杂牌, except title containing 官方旗舰店 => 官方",
        "self_operated_or_brand_tier": "Only an unrated row whose product title explicitly contains 官方旗舰店 receives 官方; no shop ownership/type is otherwise inferred.",
        "quotes_file": os.path.relpath(QUOTES, ROOT).replace(os.sep, "/"),
        "audit_file": os.path.relpath(AUDIT, ROOT).replace(os.sep, "/"),
    }
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
