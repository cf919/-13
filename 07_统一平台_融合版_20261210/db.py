import sqlite3

from config import DB_PATH, SHOP_COVERAGE_THRESHOLD


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_db() -> None:
    if not DB_PATH.exists():
        from init_db import main as build
        build(force=True)


def latest_snapshot_raw(conn: sqlite3.Connection) -> str | None:
    """库内绝对最新采集日（可能是天猫单日样本 12-05），仅作事实记录。"""
    row = conn.execute("SELECT MAX(snapshot_date) FROM quotes").fetchone()
    return row[0] if row and row[0] else None


def latest_snapshot(conn: sqlite3.Connection) -> str | None:
    """对外展示的「数据快照」= 主快照日（报价行数最多的采集日）。

    淘宝/京东是 11-11~11-17 七日序列，天猫只有 12-05 单日样本；
    直接取 MAX 会把页面上的"数据快照"读成 12-05，与主序列错位。
    """
    return primary_snapshot(conn)


def snapshot_dates(conn: sqlite3.Connection) -> dict[str, str]:
    """各平台自己的最新快照日（淘宝/京东 11-17、天猫 12-05，不能混算）。"""
    return {r[0]: r[1] for r in conn.execute(
        "SELECT platform, MAX(snapshot_date) FROM quotes GROUP BY platform").fetchall()}


def snapshot_month(conn: sqlite3.Connection) -> str:
    latest = latest_snapshot(conn)
    return latest[:7] if latest else "2026-11"


def primary_snapshot(conn: sqlite3.Connection) -> str | None:
    """主快照日 = 报价行数最多的采集日（并列时取较晚者）。

    由于天猫只在 2026-12-05 采集一次、淘宝/京东是 11-11~11-17 七日序列，
    直接取 MAX(snapshot_date) 会把"数据快照"读成 12-05，与七日主序列错位。
    月报月份、页面顶部"数据快照"统一使用主快照日。
    """
    row = conn.execute(
        "SELECT snapshot_date, COUNT(*) n FROM quotes "
        "GROUP BY snapshot_date ORDER BY n DESC, snapshot_date DESC LIMIT 1").fetchone()
    return row[0] if row and row[0] else None


def primary_snapshot_month(conn: sqlite3.Connection) -> str:
    snap = primary_snapshot(conn)
    return snap[:7] if snap else "2026-11"


def latest_month(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT MAX(month_key) FROM monthly_index").fetchone()
    return row[0] if row and row[0] else "2026-09"


def meta_value(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT v FROM meta WHERE k = ?", (key,)).fetchone()
    return row[0] if row else default


def shop_coverage(conn: sqlite3.Connection) -> float:
    """店铺评分核验表（shops：京东 + 天猫）口径的评分可用率，不等于全平台覆盖率。"""
    row = conn.execute("SELECT COUNT(*) n, SUM(usable) u FROM shops").fetchone()
    if not row or not row["n"]:
        return 0.0
    return round((row["u"] or 0) / row["n"], 4)


#: 评分口径里“纳入采集范围”的平台（淘宝 / 天猫 / 京东）
RATING_PLATFORMS = ("淘宝", "天猫", "京东")
RATING_EFFECTIVE_PLATFORMS = ("淘宝", "天猫", "京东")


def shop_rating_coverage(conn: sqlite3.Connection) -> dict:
    """分平台统计店铺评分覆盖率（最新快照）。

    三个平台评分来源与量纲不同（淘宝/天猫 5 分制、京东 10 分制），
    任何单一比例都不能代表全平台，所以这里同时给出：
      - by_platform：逐平台 有评分/总行数
      - effective：淘宝+京东（本轮采集范围）合计
      - all_platforms：三平台合计（各平台最新快照）
      - jd_register：核验表 shops 口径（京东 + 天猫），与 /api/shops 一致
    """
    latest = latest_snapshot(conn)
    by_platform: dict[str, dict] = {}
    if latest:
        for r in conn.execute(
            "SELECT platform, COUNT(*) n, "
            "SUM(CASE WHEN shop_dsr_mean_10 IS NOT NULL THEN 1 ELSE 0 END) rated "
            "FROM quotes WHERE is_latest = 1 GROUP BY platform"
        ).fetchall():
            n = int(r["n"] or 0)
            rated = int(r["rated"] or 0)
            by_platform[r["platform"]] = {
                "platform": r["platform"], "n": n, "rated": rated,
                "pct": round(rated / n, 4) if n else 0.0,
            }

    def _sum(platforms: tuple[str, ...]) -> dict:
        n = sum(by_platform[p]["n"] for p in platforms if p in by_platform)
        rated = sum(by_platform[p]["rated"] for p in platforms if p in by_platform)
        return {"platforms": list(platforms), "n": n, "rated": rated,
                "pct": round(rated / n, 4) if n else 0.0}

    ordered = [by_platform[p] for p in RATING_PLATFORMS if p in by_platform]
    register = conn.execute("SELECT COUNT(*) n, SUM(usable) u FROM shops").fetchone()
    reg_n = int(register["n"] or 0)
    reg_u = int(register["u"] or 0)
    return {
        "snapshot": latest,
        "by_platform": ordered,
        "effective": _sum(RATING_EFFECTIVE_PLATFORMS),
        "all_platforms": _sum(RATING_PLATFORMS),
        "jd_register": {"n": reg_n, "usable": reg_u,
                        "pct": round(reg_u / reg_n, 4) if reg_n else 0.0},
        "threshold": SHOP_COVERAGE_THRESHOLD,
        "scope_note": (
            "评分覆盖率必须分平台看：淘宝 5 分制经 sku_key 精确映射，天猫来自 B6 一一匹配的"
            "商品页 5 分制评分，京东为独立店铺核验表（10 分制）。三平台采集日不同，"
            "分母取各平台最新快照；推荐权重仍按核验表口径保守回退。"
        ),
    }