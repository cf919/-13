#!/usr/bin/env python3
"""【已执行 · 历史脚本，勿重跑】把 2026-12-07 评分标签统一更新包的“分平台评分口径”写进现有库的 meta。

2026-12-10 渠道切换后，`init_db.py` 已直接写入淘宝 / 天猫 / 京东三平台的评分口径
（`rating_coverage_tb_pct` / `_tmall_pct` / `_jd_pct` / `_effective_pct`），
本脚本里的 `rating_coverage_pdd_pct`（拼多多未采集）已被天猫口径取代。
保留此文件仅为留痕；如需重算 meta，请直接 `python init_db.py --force`。

背景：20261210 平台的 CSV 与数据库已经和该交付包逐表逐行一致，缺的是 meta 里的
平台口径 —— 原来只有一行 `shop_coverage_pct=33.0`（京东核验表口径），
容易被读成全平台覆盖率。本脚本只改 meta，不重建数据库，因此不会动 agent_logs、
prefs 等运行时表。

用法：
    python scripts/apply_rating_platform_meta.py
    python scripts/apply_rating_platform_meta.py --dry-run
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import DB_PATH  # noqa: E402


def _pct(num: int, den: int) -> str:
    return "%.1f" % (num / den * 100) if den else "0.0"


def build_meta(conn: sqlite3.Connection) -> dict[str, str]:
    latest = conn.execute("SELECT MAX(snapshot_date) FROM quotes").fetchone()[0]
    shop_n, usable = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(usable), 0) FROM shops").fetchone()
    cov: dict[str, tuple[int, int]] = {}
    for plat, n, rated in conn.execute(
        "SELECT platform, COUNT(*), "
        "SUM(CASE WHEN shop_dsr_mean_10 IS NOT NULL THEN 1 ELSE 0 END) "
        "FROM quotes WHERE snapshot_date = ? GROUP BY platform", (latest,)
    ).fetchall():
        cov[plat] = (int(n or 0), int(rated or 0))

    eff = [cov[p] for p in ("淘宝", "京东") if p in cov]
    eff_n = sum(x[0] for x in eff)
    eff_rated = sum(x[1] for x in eff)
    all_n = sum(v[0] for v in cov.values())
    all_rated = sum(v[1] for v in cov.values())

    def pct_of(plat: str) -> str:
        n, rated = cov.get(plat, (0, 0))
        return _pct(rated, n)

    return {
        "data_version": "v7 / 2026-11-17（12-07 评分标签统一；融合自 D 交付包）",
        "package": "07_统一平台_融合版_20261210",
        "rating_note": (
            "京东核验表 %d/%d = %s%%（未达 70%% 门槛，推荐权重保守回退为 0）；"
            "淘宝 %s%%、京东 %s%%、淘宝+京东合计 %s%%，拼多多未采集不参与"
            % (usable, shop_n, _pct(usable, shop_n),
               pct_of("淘宝"), pct_of("京东"), _pct(eff_rated, eff_n))
        ),
        "shop_coverage_pct": _pct(usable, shop_n),
        "rating_coverage_tb_pct": pct_of("淘宝"),
        "rating_coverage_jd_pct": pct_of("京东"),
        "rating_coverage_pdd_pct": pct_of("拼多多"),
        "rating_coverage_effective_pct": _pct(eff_rated, eff_n),
        "rating_coverage_all_pct": _pct(all_rated, all_n),
        "rating_scope_note": (
            "评分覆盖率按平台分别统计；有效平台为淘宝+京东 %d 行；"
            "拼多多 %d 行未采集店铺评分，计入分母会虚低，仅作对照"
            % (eff_n, cov.get("拼多多", (0, 0))[0])
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DB_PATH))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    try:
        meta = build_meta(conn)
        for k, v in meta.items():
            print("%-28s %s" % (k, v))
        if args.dry_run:
            print("\n[dry-run] 未写入")
            return
        conn.executemany(
            "INSERT INTO meta (k, v) VALUES (?, ?) "
            "ON CONFLICT(k) DO UPDATE SET v = excluded.v", list(meta.items()))
        conn.commit()
        print("\n已写入 meta：%d 项" % len(meta))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
