# -*- coding: utf-8 -*-
"""将人工截图核验的商品页销量下限映射到淘宝报价记录。"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import tempfile
from collections import Counter


ROOT = os.path.dirname(os.path.abspath(__file__))
SALES = os.path.join(ROOT, "data", "source", "b", "sales_tb.csv")
QUOTES = os.path.join(ROOT, "data", "source", "d", "净价表.csv")
AUDIT = os.path.join(ROOT, "data", "source", "b", "sales_tb_mapping_audit.csv")
SUMMARY = os.path.join(ROOT, "data", "source", "b", "sales_tb_mapping_summary.json")


def read_csv(path: str) -> tuple[list[dict[str, str]], list[str]]:
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader), list(reader.fieldnames or [])


def parse_count_lower_bound(display: str) -> str:
    """Parse exact counts and + labels as their numeric lower bound; blanks stay blank."""
    value = (display or "").strip().replace(",", "")
    if not value or value in {"无", "暂无评价", "暂无"}:
        return ""
    match = re.match(r"^(\d+(?:\.\d+)?)\s*(万)?\s*\+?", value)
    if not match:
        return ""
    count = float(match.group(1)) * (10000 if match.group(2) else 1)
    return str(int(count)) if count.is_integer() else str(count)


def write_csv_atomic(path: str, rows: list[dict[str, object]], fields: list[str]) -> None:
    fd, temporary = tempfile.mkstemp(prefix=".sales-", suffix=".csv", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=float, default=0.60, help="最低 SKU 覆盖率，默认 60%%")
    args = parser.parse_args()
    if not 0 < args.target <= 1:
        raise SystemExit("--target 必须在 0 到 1 之间")

    sales_rows, _ = read_csv(SALES)
    quotes, quote_fields = read_csv(QUOTES)
    sales_by_sku: dict[str, dict[str, str]] = {}
    for row in sales_rows:
        sku = row.get("sku_key", "").strip()
        if not sku or sku in sales_by_sku:
            raise ValueError("销量源表存在空或重复 sku_key：" + (sku or "<blank>"))
        sales_by_sku[sku] = row

    taobao_skus = {row.get("sku_key", "").strip() for row in quotes if row.get("platform") == "淘宝"}
    missing = sorted(set(sales_by_sku) - taobao_skus)
    if missing:
        raise ValueError("有 %d 个销量 SKU 未能精确匹配淘宝报价：%s" % (len(missing), ", ".join(missing[:10])))

    quote_rows_by_sku: Counter[str] = Counter()
    title_by_sku: dict[str, str] = {}
    output: list[dict[str, str]] = []
    for quote in quotes:
        row = dict(quote)
        sku = quote.get("sku_key", "").strip()
        source = sales_by_sku.get(sku) if quote.get("platform") == "淘宝" else None
        if source:
            if quote.get("title", "").strip() != source.get("title", "").strip():
                raise ValueError("商品标题校验不一致：" + sku)
            row["sales_n"] = source.get("sales_n", "").strip()
            row["sales_n_display"] = source.get("sales_display", "").strip()
            row["sales_n_basis"] = source.get("sales_n_basis", "").strip()
            row["sales_n_source"] = source.get("sales_source", "").strip()
            row["sales_n_captured_at"] = source.get("captured_at", "").strip()
            row["reviews_n"] = parse_count_lower_bound(source.get("reviews_display", ""))
            row["reviews_n_display"] = source.get("reviews_display", "").strip()
            row["reviews_n_basis"] = "商品页累计评价"
            row["reviews_n_source"] = source.get("sales_source", "").strip()
            row["reviews_n_captured_at"] = source.get("captured_at", "").strip()
            quote_rows_by_sku[sku] += 1
            title_by_sku.setdefault(sku, quote.get("title", ""))
        else:
            for name in ("sales_n", "sales_n_display", "sales_n_basis", "sales_n_source", "sales_n_captured_at",
                         "reviews_n", "reviews_n_display", "reviews_n_basis", "reviews_n_source", "reviews_n_captured_at"):
                row.setdefault(name, "")
        output.append(row)

    unlinked = sorted(sku for sku in sales_by_sku if quote_rows_by_sku[sku] == 0)
    if unlinked:
        raise ValueError("有销量 SKU 未写入报价行：%s" % ", ".join(unlinked[:10]))

    fields = list(quote_fields)
    for name in ("sales_n", "sales_n_display", "sales_n_basis", "sales_n_source", "sales_n_captured_at",
                 "reviews_n", "reviews_n_display", "reviews_n_basis", "reviews_n_source", "reviews_n_captured_at"):
        if name not in fields:
            fields.append(name)
    write_csv_atomic(QUOTES, output, fields)

    audit: list[dict[str, object]] = []
    usable_skus = 0
    usable_quote_rows = 0
    for sku, source in sales_by_sku.items():
        usable = bool(source.get("sales_n", "").strip())
        review_n = parse_count_lower_bound(source.get("reviews_display", ""))
        source["reviews_n"] = review_n
        usable_skus += int(usable)
        matched_rows = quote_rows_by_sku[sku]
        usable_quote_rows += matched_rows if usable else 0
        audit.append({
            "sku_key": sku,
            "title": source.get("title", ""),
            "sales_display": source.get("sales_display", ""),
            "reviews_display": source.get("reviews_display", ""),
            "reviews_n": review_n,
            "sales_n": source.get("sales_n", ""),
            "sales_n_basis": source.get("sales_n_basis", ""),
            "captured_at": source.get("captured_at", ""),
            "matched_taobao_quote_rows": matched_rows,
            "title_exact_match": int(title_by_sku.get(sku, "") == source.get("title", "")),
        })
    write_csv_atomic(AUDIT, audit, [
        "sku_key", "title", "sales_display", "reviews_display", "sales_n", "reviews_n", "sales_n_basis",
        "captured_at", "matched_taobao_quote_rows", "title_exact_match",
    ])

    unique_quote_skus = {row.get("sku_key", "").strip() for row in quotes}
    latest_date = max(row.get("snapshot_date", "") for row in quotes)
    latest_rows = [row for row in output if row.get("snapshot_date") == latest_date]
    latest_usable = sum(bool(row.get("sales_n", "").strip()) for row in latest_rows)
    latest_reviews_usable = sum(bool(row.get("reviews_n", "").strip()) for row in latest_rows)
    # The project scope explicitly excludes Pinduoduo. Measure the 60% target
    # against latest quote rows from the platforms still in scope (Taobao + JD).
    active_platforms = {"淘宝", "京东"}
    active_rows = [row for row in output if row.get("platform") in active_platforms]
    active_latest_rows = [row for row in active_rows if row.get("snapshot_date") == latest_date]
    active_latest_usable = sum(bool(row.get("sales_n", "").strip()) for row in active_latest_rows)
    active_latest_reviews_usable = sum(bool(row.get("reviews_n", "").strip()) for row in active_latest_rows)
    active_latest_coverage = active_latest_usable / len(active_latest_rows) if active_latest_rows else 0
    active_latest_reviews_coverage = active_latest_reviews_usable / len(active_latest_rows) if active_latest_rows else 0
    active_usable_rows = sum(bool(row.get("sales_n", "").strip()) for row in active_rows)
    active_all_coverage = active_usable_rows / len(active_rows) if active_rows else 0
    taobao_total = len(taobao_skus)
    summary = {
        "captured_at": "2026-12-05",
        "source": "manual_screenshot_verification",
        "source_workbook": "B1_B4_淘宝314条截图识别整合结果_2026-12-05.xlsx",
        "match_key": "sku_key exact match; title exact match required",
        "metric": "product page displayed sales and cumulative review count lower bounds; original labels retained; sales is not a 30-day count",
        "source_skus": len(sales_by_sku),
        "matched_taobao_skus": taobao_total,
        "usable_skus": usable_skus,
        "unavailable_skus": len(sales_by_sku) - usable_skus,
        "reviews_usable_skus": sum(bool(parse_count_lower_bound(row.get("reviews_display", ""))) for row in sales_by_sku.values()),
        "reviews_unavailable_skus": sum(not bool(parse_count_lower_bound(row.get("reviews_display", ""))) for row in sales_by_sku.values()),
        "taobao_sku_coverage": round(usable_skus / taobao_total, 4) if taobao_total else 0,
        "all_catalog_sku_coverage": round(usable_skus / len(unique_quote_skus), 4) if unique_quote_skus else 0,
        "coverage_target": args.target,
        "coverage_scope_platforms": ["淘宝", "京东"],
        "excluded_platforms": ["拼多多"],
        "coverage_basis": "latest snapshot quote rows for active platforms (淘宝 + 京东); Pinduoduo excluded per project scope",
        "active_scope_latest_snapshot_quote_rows": len(active_latest_rows),
        "active_scope_latest_snapshot_rows_with_sales": active_latest_usable,
        "active_scope_latest_snapshot_sales_coverage": round(active_latest_coverage, 4),
        "active_scope_latest_snapshot_rows_with_reviews": active_latest_reviews_usable,
        "active_scope_latest_snapshot_reviews_coverage": round(active_latest_reviews_coverage, 4),
        "active_scope_all_snapshot_quote_rows": len(active_rows),
        "active_scope_all_snapshot_rows_with_sales": active_usable_rows,
        "active_scope_all_snapshot_coverage": round(active_all_coverage, 4),
        "coverage_target_met": active_latest_coverage >= args.target and active_latest_reviews_coverage >= args.target,
        "unique_catalog_skus": len(unique_quote_skus),
        "quote_rows": len(output),
        "matched_taobao_quote_rows": sum(quote_rows_by_sku.values()),
        "historical_quote_rows_with_sales": usable_quote_rows,
        "latest_snapshot": latest_date,
        "latest_snapshot_quote_rows": len(latest_rows),
        "latest_snapshot_rows_with_sales": latest_usable,
        "latest_snapshot_rows_with_reviews": latest_reviews_usable,
        "latest_snapshot_quote_row_coverage": round(latest_usable / len(latest_rows), 4) if latest_rows else 0,
        "historical_note": "The 2026-12-05 product-level observations are joined by SKU to quote rows; sales_n_captured_at and reviews_n_captured_at preserve the actual capture date and these values must not be interpreted as historical sales/reviews on the quote date.",
        "quotes_file": os.path.relpath(QUOTES, ROOT).replace(os.sep, "/"),
        "audit_file": os.path.relpath(AUDIT, ROOT).replace(os.sep, "/"),
    }
    with open(SUMMARY, "w", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    if not summary["coverage_target_met"]:
        raise SystemExit("B4 SKU 覆盖率未达目标：" + json.dumps(summary, ensure_ascii=False))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
