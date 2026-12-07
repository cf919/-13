# -*- coding: utf-8 -*-
"""Apply the shared score labels to the score tables in the D delivery package."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
PACKAGE = REPO / "D交付包"
SOURCE_D = ROOT / "data" / "source" / "d"


def label_5(score_text: str, name: str = "", title: str = "") -> str:
    if not score_text.strip():
        return "官方" if "官方旗舰店" in (name + title) else "杂牌"
    score = float(score_text)
    if score > 4:
        return "高分"
    if score < 4:
        return "低分"
    return "4分"


def label_10(score_text: str, name: str = "", title: str = "") -> str:
    if not score_text.strip():
        return "官方" if "官方旗舰店" in (name + title) else "杂牌"
    score = float(score_text)
    if score > 8:
        return "高分"
    if score < 8:
        return "低分"
    return "4分"


def read_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader), list(reader.fieldnames or [])


def write_csv(path: Path, rows: list[dict[str, str]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def ensure_label(path: Path, label_func, score_field: str, name_fields: tuple[str, ...], title_fields: tuple[str, ...]) -> int:
    rows, fields = read_csv(path)
    if "评分标签" not in fields:
        fields.append("评分标签")
    for row in rows:
        name = " ".join(row.get(field, "") or "" for field in name_fields)
        title = " ".join(row.get(field, "") or "" for field in title_fields)
        row["评分标签"] = label_func(row.get(score_field, "") or "", name, title)
    write_csv(path, rows, fields)
    return len(rows)


def update_manifests() -> None:
    manifest_path = PACKAGE / "MANIFEST.csv"
    index_path = PACKAGE / "03_文件清单.csv"
    old_rows, _ = read_csv(manifest_path)
    by_path = {row["路径"]: row for row in old_rows}
    for path in PACKAGE.rglob("*"):
        if not path.is_file() or path.suffix.lower() == ".zip" or path in (manifest_path, index_path):
            continue
        rel = path.relative_to(PACKAGE).as_posix()
        if rel not in by_path:
            if rel == "data_in/rating/ratings_tb.csv":
                by_path[rel] = {"路径": rel, "说明": "B1/B2 淘宝评分源表，含统一评分标签", "谁用": "B/E",
                                "字节": "", "数据行数": "", "列数": "", "sha256": ""}
            else:
                continue
        row = by_path[rel]
        if rel in (
            "data_in/rating/taobao_tmall_rated_records.csv",
            "data_in/rating/jd_rating_records.csv",
            "data_in/rating/京东关联候选.csv",
            "data_in/rating/ratings_tb.csv",
        ):
            row["说明"] = "评分核验原始记录，附按统一阈值生成的评分标签"
            row["谁用"] = "B/E"
        elif rel == "04_数据/淘宝样本价格表_B7.xlsx":
            row["说明"] = "B7 价格与评分样本及覆盖表，含统一评分标签"
        row["字节"] = str(path.stat().st_size)
        row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        if path.suffix.lower() == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream)
                header = next(reader, [])
                row["数据行数"] = str(sum(1 for _ in reader))
                row["列数"] = str(len(header))

    fields = ["路径", "说明", "谁用", "字节", "数据行数", "列数", "sha256"]
    with manifest_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(by_path.values(), key=lambda row: row["路径"]))

    with index_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["文件", "说明", "谁用", "行数", "大小KB"])
        for row in sorted(by_path.values(), key=lambda item: item["路径"]):
            writer.writerow([row["路径"], row["说明"], row["谁用"], row["数据行数"], round(int(row["字节"]) / 1024, 1)])


def main() -> None:
    results = {}

    # Add a derived label to both B7 CSV tables that carry five-point store ratings.
    b7_specs = (
        (ROOT / "data" / "source" / "b" / "taobao_sample_prices_b7.csv", "商品标题"),
        (ROOT / "data" / "source" / "b" / "taobao_sample_price_coverage_b7.csv", "商品标题"),
    )
    for path, title_field in b7_specs:
        rows, fields = read_csv(path)
        if "评分标签" not in fields:
            fields.append("评分标签")
        for row in rows:
            row["评分标签"] = label_5(row.get("店铺评分_5分制", "") or "", "", row.get(title_field, ""))
        write_csv(path, rows, fields)
        results[path.name] = len(rows)

    taobao = PACKAGE / "data_in" / "rating" / "taobao_tmall_rated_records.csv"
    results["淘宝/天猫截图记录"] = ensure_label(
        taobao, label_5, "店铺评分（5分制）", ("店铺名称",), ("商品标题", "商品名称")
    )

    jd = PACKAGE / "data_in" / "rating" / "jd_rating_records.csv"
    jd_rows, jd_fields = read_csv(jd)
    mean_field = "综合评分（10分制）"
    label_field = "评分标签"
    for field in (mean_field, label_field):
        if field not in jd_fields:
            jd_fields.append(field)
    component_fields = ("物流履约（10分）", "用户评价（10分）", "售后服务（10分）", "客户咨询（10分）")
    for row in jd_rows:
        scores = [float(row[field]) for field in component_fields if (row.get(field) or "").strip()]
        mean = sum(scores) / len(scores) if scores else None
        row[mean_field] = f"{mean:.2f}" if mean is not None else ""
        row[label_field] = label_10(row[mean_field], "", row.get("商品名称", ""))
    write_csv(jd, jd_rows, jd_fields)
    results["京东评分记录"] = len(jd_rows)

    availability_source = SOURCE_D / "店铺评分可用性.csv"
    availability_rows, availability_fields = read_csv(availability_source)
    if "shop_tier" not in availability_fields:
        availability_fields.append("shop_tier")
    availability_labels = {}
    for row in availability_rows:
        row["shop_tier"] = label_10(row.get("dsr_mean_10", "") or "", "", row.get("title", ""))
        availability_labels[row.get("sku_key", "")] = row["shop_tier"]
    write_csv(availability_source, availability_rows, availability_fields)
    results["京东评分可用性"] = len(availability_rows)

    candidates = PACKAGE / "data_in" / "rating" / "京东关联候选.csv"
    candidate_rows, candidate_fields = read_csv(candidates)
    if "评分标签" not in candidate_fields:
        candidate_fields.append("评分标签")
    for row in candidate_rows:
        tier = availability_labels.get(row.get("sku_key", ""))
        if tier is None:
            row["评分标签"] = label_10("", "", row.get("title", ""))
        else:
            row["评分标签"] = tier
    write_csv(candidates, candidate_rows, candidate_fields)
    results["京东关联候选"] = len(candidate_rows)

    for source_name, package_name in (
        ("净价表.csv", "净价表.csv"),
        ("店铺评分可用性.csv", "店铺评分可用性.csv"),
        ("key_numbers.json", "key_numbers.json"),
    ):
        source = SOURCE_D / source_name
        target = PACKAGE / "04_数据" / package_name
        target.write_bytes(source.read_bytes())

    (PACKAGE / "data_in" / "rating" / "ratings_tb.csv").write_bytes(
        (ROOT / "data" / "source" / "b" / "ratings_tb.csv").read_bytes()
    )

    for source_name, package_name in (
        ("taobao_sample_prices_b7.csv", "淘宝样本价格表_B7.csv"),
        ("taobao_sample_price_coverage_b7.csv", "B7价格覆盖清单_288.csv"),
    ):
        source = ROOT / "data" / "source" / "b" / source_name
        target = PACKAGE / "04_数据" / package_name
        target.write_bytes(source.read_bytes())

    workbook_path = PACKAGE / "04_数据" / "淘宝样本价格表_B7.xlsx"
    workbook = load_workbook(workbook_path)
    for sheet in workbook.worksheets:
        headers = [sheet.cell(1, column).value for column in range(1, sheet.max_column + 1)]
        score_column = next((i + 1 for i, value in enumerate(headers) if value == "店铺评分_5分制"), None)
        if not score_column:
            continue
        title_column = next((i + 1 for i, value in enumerate(headers) if value in ("商品标题", "商品名称")), None)
        label_column = next((i + 1 for i, value in enumerate(headers) if value == "评分标签"), sheet.max_column + 1)
        if label_column > sheet.max_column:
            sheet.cell(1, label_column, "评分标签")
        for row_number in range(2, sheet.max_row + 1):
            score = sheet.cell(row_number, score_column).value
            title = sheet.cell(row_number, title_column).value if title_column else ""
            label = label_5(str(score or ""), "", str(title or ""))
            sheet.cell(row_number, label_column, label)
    workbook.save(workbook_path)
    results["B7评分工作簿"] = workbook_path.stat().st_size

    update_manifests()
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
