import json
import sqlite3

from config import MEDIAN_FUND_RATE


def _row_to_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


def _latest(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT snapshot_date FROM quotes GROUP BY snapshot_date "
        "ORDER BY COUNT(*) DESC, snapshot_date DESC LIMIT 1").fetchone()
    return row[0] if row and row[0] else None


def list_net_price_options(conn: sqlite3.Connection, limit: int = 40) -> list[dict]:
    rows = conn.execute(
        "SELECT sku_key, platform, title, pack, unit_price_500g, net_neutral "
        "FROM net_prices WHERE is_latest = 1 AND net_neutral BETWEEN 10 AND 2000 "
        "ORDER BY sku_key, platform LIMIT ?", (limit,)
    ).fetchall()
    return [_row_to_dict(r) for r in rows]


def _breakdown_values(item: dict) -> tuple[float, float, float, float]:
    fee = item.get("commission_cny")
    pack = item.get("pack_cost")
    log = item.get("logistics_cny")
    fund = item.get("capital_cny")
    if None in (fee, pack, log, fund):
        try:
            parsed = json.loads(item.get("cost_breakdown") or "{}")
        except (TypeError, ValueError):
            parsed = {}
        fee = fee if fee is not None else parsed.get("佣金退货", 0.0)
        pack = pack if pack is not None else parsed.get("包装", 0.0)
        log = log if log is not None else parsed.get("物流", 0.0)
        fund = fund if fund is not None else parsed.get("资金", 0.0)
    return float(fee or 0), float(pack or 0), float(log or 0), float(fund or 0)


def get_net_price(
    conn: sqlite3.Connection,
    sku_key: str,
    platform: str,
    fee_rate: float | None = None,
    pay_days: float | None = None,
    logistics_cost: float | None = None,
    pack_cost: float | None = None,
    quantity_jin: float = 1.0,
) -> dict:
    row = conn.execute(
        "SELECT * FROM net_prices WHERE sku_key = ? AND platform = ? "
        "ORDER BY snapshot_date DESC LIMIT 1", (sku_key, platform)
    ).fetchone()
    if row is None:
        return {"ok": False, "error": "未找到该 SKU 与平台的净价记录", "code": "not_found"}

    item = _row_to_dict(row)
    unit = float(item["unit_price_500g"] or 0)
    if unit <= 0:
        return {"ok": False, "error": "该记录挂牌价无效，无法计算净价", "code": "no_price"}

    base_fee, base_pack, base_log, base_fund = _breakdown_values(item)
    base_fee_rate = base_fee / unit if unit else 0.0
    if item.get("pay_days_used") is not None:
        base_pay_days = float(item["pay_days_used"])
    else:
        base_pay_days = round(base_fund / (unit * MEDIAN_FUND_RATE / 365)) if unit else 0

    used_fee_rate = base_fee_rate if fee_rate is None else float(fee_rate)
    used_pay_days = base_pay_days if pay_days is None else float(pay_days)
    used_log = base_log if logistics_cost is None else float(logistics_cost)
    used_pack = base_pack if pack_cost is None else float(pack_cost)

    commission = unit * used_fee_rate
    funding = unit * used_pay_days / 365 * MEDIAN_FUND_RATE
    net = unit - commission - used_pack - used_log - funding

    qty = max(float(quantity_jin or 1.0), 0.0)
    return {
        "ok": True,
        "sku_key": item["sku_key"],
        "platform": item["platform"],
        "title": item["title"],
        "pack": item["pack"],
        "spec_g": item["spec_g"],
        "unit_price_500g": round(unit, 2),
        "net_optimistic": round(float(item["net_optimistic"]), 2) if item["net_optimistic"] is not None else None,
        "net_neutral": round(float(item["net_neutral"]), 2) if item["net_neutral"] is not None else None,
        "net_conservative": round(float(item["net_conservative"]), 2) if item["net_conservative"] is not None else None,
        "net_current": round(net, 2),
        "total_income": round(net * qty, 2),
        "quantity_jin": qty,
        "snapshot_date": item.get("snapshot_date"),
        "params": {
            "fee_rate": round(used_fee_rate, 4),
            "fee_rate_default": round(base_fee_rate, 4),
            "pay_days": used_pay_days,
            "pay_days_default": base_pay_days,
            "logistics_cost": round(used_log, 2),
            "logistics_default": round(base_log, 2),
            "pack_cost": round(used_pack, 2),
            "pack_default": round(base_pack, 2),
            "fund_rate": MEDIAN_FUND_RATE,
        },
        "breakdown": {
            "佣金与退货": round(commission, 2),
            "包装": round(used_pack, 2),
            "物流": round(used_log, 2),
            "资金占用": round(funding, 2),
        },
        "score_breakdown": {
            "gross_margin_cny": round(unit - commission - used_pack - used_log - funding, 2),
            "cost_ratio": round((commission + used_pack + used_log + funding) / unit, 4) if unit else None,
            "fee_is_assumption": True,
            "rounding_tolerance_cny": 0.05,
        },
        "same_as_csv": (item["net_neutral"] is not None
                        and abs(net - float(item["net_neutral"])) <= 0.05),
        "assumption_note": item.get("assumption_note") or "费率/账期/物流为三档情景假设",
    }


def platform_net_summary(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT platform, COUNT(*) n, ROUND(AVG(net_neutral),2) avg_net, "
        "ROUND(AVG(net_optimistic),2) avg_high, ROUND(AVG(net_conservative),2) avg_low "
        "FROM net_prices WHERE snapshot_date = ? GROUP BY platform ORDER BY avg_net DESC",
        (_latest(conn),)
    ).fetchall()
    return [_row_to_dict(r) for r in rows]