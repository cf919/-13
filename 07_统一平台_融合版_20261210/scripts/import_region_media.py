#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""产区图片导入：压缩入库 + 写 region_media.csv + 可选重建库。

用途
----
E3 弹窗的图片来自 `data/source/e/region_media.csv`，实体文件放在
`web/assets/img/regions/`。拿到新图（实拍或授权图）后，只需在 manifest 里加一行：

    region_id,src,caption,credit,license,source_url,sort,out
    zhenghe,D:/photos/zhenghe_01.jpg,政和县石屯镇石圳村茶园,王世豪,授权使用,https://example.com/a,1,zhenghe_shizhen_01.jpg

然后执行：

    python scripts/import_region_media.py --manifest 图片清单.csv --rebuild

脚本会：转 RGB、限宽 1200、去 EXIF、JPEG q82 渐进式、写到 web/assets/img/regions/，
并按 region_id 整组替换 region_media.csv（未出现在 manifest 里的产区保持不动）。

规则（见 knowledge/docs/06_已知缺口 与 01_交付说明）
- 必须是该产区的实拍或政府/媒体发布图；不得用通用图库茶园图冒充，除非 caption 明写“示意图”。
- credit 写发布单位或作者，license 写许可/授权状态，source_url 写原始页面，便于追溯。
"""
from __future__ import annotations

import argparse
import csv
import io
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "data" / "source" / "e" / "region_media.csv"
IMG_DIR = ROOT / "web" / "assets" / "img" / "regions"
URL_PREFIX = "/app/assets/img/regions/"
MAX_W = 1200
QUALITY = 82
FIELDS = ["id", "region_id", "path", "caption", "credit", "license", "sort", "source_url"]


def optimize(src: Path, out: Path) -> tuple[int, int, int]:
    """压缩到 MAX_W 宽、去 EXIF、渐进式 JPEG。返回 (宽, 高, 字节数)。"""
    im = Image.open(src)
    im = ImageOps.exif_transpose(im).convert("RGB")
    if im.width > MAX_W:
        im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)
    return im.width, im.height, out.stat().st_size


def read_manifest(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        if not r.get("region_id") or not r.get("src"):
            continue
        rows.append(r)
    return rows


def read_existing() -> list[dict]:
    if not CSV_PATH.exists():
        return []
    text = CSV_PATH.read_text(encoding="utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True, help="图片清单 CSV")
    ap.add_argument("--rebuild", action="store_true", help="写入后运行 init_db.py --force")
    ap.add_argument("--keep-existing", action="store_true",
                    help="保留 CSV 中同产区的旧行（默认整组替换）")
    args = ap.parse_args()

    rows = read_manifest(Path(args.manifest))
    if not rows:
        print("manifest 为空", file=sys.stderr)
        return 1

    touched = sorted({r["region_id"] for r in rows})
    existing = read_existing()
    kept = [r for r in existing if r["region_id"] not in touched or args.keep_existing]

    missing = 0
    new_rows = []
    for r in rows:
        src = Path(r["src"])
        out_name = r.get("out") or f"{r['region_id']}_{r['sort'] or 1}.jpg"
        out = IMG_DIR / out_name
        if not src.exists():
            print(f"  ! 缺文件 {src}", file=sys.stderr)
            missing += 1
            continue
        w, h, size = optimize(src, out)
        new_rows.append({
            "region_id": r["region_id"],
            "path": URL_PREFIX + out_name,
            "caption": r.get("caption", ""),
            "credit": r.get("credit", ""),
            "license": r.get("license", ""),
            "sort": r.get("sort") or "1",
            "source_url": r.get("source_url", ""),
        })
        print(f"  {r['region_id']:9s} {out_name:34s} {w}x{h} {size/1024:.0f}KB")

    # 稳定排序：先按原 CSV 的产区顺序，新区块按 manifest 首次出现顺序
    order = []
    for r in kept + new_rows:
        if r["region_id"] not in order:
            order.append(r["region_id"])
    all_rows = kept + new_rows
    all_rows.sort(key=lambda x: (order.index(x["region_id"]), int(x["sort"] or 1)))
    for i, r in enumerate(all_rows, 1):
        r["id"] = str(i)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    for r in all_rows:
        w.writerow({k: r.get(k, "") for k in FIELDS})
    CSV_PATH.write_text(buf.getvalue(), encoding="utf-8-sig")

    per_region = {}
    for r in all_rows:
        per_region[r["region_id"]] = per_region.get(r["region_id"], 0) + 1
    print("\n写入 region_media.csv：", ", ".join(f"{k}={v}" for k, v in per_region.items()))
    if missing:
        print(f"有 {missing} 条源文件缺失，已跳过", file=sys.stderr)

    if args.rebuild:
        print("\n重建数据库…")
        subprocess.run([sys.executable, "init_db.py", "--force"], cwd=ROOT, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
