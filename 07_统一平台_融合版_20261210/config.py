import os
import pathlib

BASE_DIR = pathlib.Path(__file__).resolve().parent


def _load_env() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    except OSError:
        pass


_load_env()
DATA_DIR = BASE_DIR / "data"
SOURCE_D = DATA_DIR / "source" / "d"
SOURCE_E = DATA_DIR / "source" / "e"
DB_PATH = DATA_DIR / "tea_platform.sqlite"
REPORT_DIR = DATA_DIR / "reports"
KB_DIR = BASE_DIR / "knowledge"

MEDIAN_FUND_RATE = 0.045
DEFAULT_FEE_RATE = {"淘宝": 0.13, "天猫": 0.14, "京东": 0.16, "抖音": 0.15}
DEFAULT_LOGISTICS = {"淘宝": 5.0, "天猫": 5.0, "京东": 6.0, "抖音": 5.0}
PLATFORM_BARRIER_SCORE = {"淘宝": 60, "天猫": 70, "京东": 45, "抖音": 70}
PLATFORM_PAY_DAYS = {"淘宝": 15, "天猫": 15, "京东": 30, "抖音": 22}
PLATFORMS = ["淘宝", "天猫", "京东"]

CONSUMER_RULE_VERSION = "consumer-rules v3 (2026-12-01 店铺质量分位版)"
# 2026-12-10 起：店铺评分不再进入推荐打分，只作为商品条目上的参考标注。
# 推荐排序只由「价位匹配 + 口味匹配」决定，避免用覆盖率不足的评分影响用户看到的结果。
CONSUMER_WEIGHTS = {"price": 0.60, "taste": 0.40, "shop": 0.00, "region": 0.00}
CONSUMER_WEIGHTS_WITH_SHOP = dict(CONSUMER_WEIGHTS)  # 兼容旧调用方，数值同上（shop 恒为 0）
SHOP_QUALITY_WEIGHTS = {"rating": 0.45, "sales": 0.35, "fulfillment": 0.20}  # 仅用于展示档位
COLD_START_CATEGORY_WEIGHT = 0.30
SHOP_COVERAGE_THRESHOLD = 0.70
MIN_SPEC_G_DEFAULT = 100.0
MAX_WEIGHT_KEYS = ("price", "taste", "shop", "region")

TIER_RULES = {
    "flagship": {"label": "旗舰", "net_multiplier": 0.0},
    "standard": {"label": "标准", "net_multiplier": 0.0},
}

# 店铺档位（B 侧口径）：官方 / 高分 / 4分 / 低分 / 杂牌。
# 任务书里说的“自营”，在本项目数据里对应“官方”（无评分且标题含官方旗舰店）。
TIER_ORDER = ("官方", "高分", "4分", "低分", "杂牌")
TIER_QUOTA_ENABLED = False
TIER_QUOTAS = {"官方": 2, "高分": 4, "4分": 1, "低分": 1, "杂牌": 1}
TIER_QUOTA_SCENES = {
    "balanced": {"官方": 2, "高分": 4, "4分": 1, "低分": 1, "杂牌": 1},
    "quality_first": {"官方": 2, "高分": 5, "4分": 1, "低分": 0, "杂牌": 0},
    "coverage_first": {"官方": 3, "高分": 3, "4分": 1, "低分": 1, "杂牌": 2},
}

MONTH_RE = r"^\d{4}-(0[1-9]|1[0-2])$"
CORS_ENABLED = os.environ.get("TEA_CORS", "1") != "0"
CORS_ORIGIN = os.environ.get("TEA_CORS_ORIGIN", "*")
JSON_AS_ASCII = False

HOST = os.environ.get("TEA_HOST", "127.0.0.1")
PORT = int(os.environ.get("TEA_PORT", "5000"))

LLM_ENABLED = os.environ.get("TEA_LLM", "1") != "0"
LLM_API_KEY = os.environ.get("TEA_LLM_API_KEY", "").strip()
LLM_BASE_URL = os.environ.get("TEA_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_MODEL = os.environ.get("TEA_LLM_MODEL", "gpt-4o-mini")
LLM_TIMEOUT_S = float(os.environ.get("TEA_LLM_TIMEOUT_S", "4.0"))
AGENT_FORCE_LOCAL = os.environ.get("TEA_AGENT_LOCAL", "0") == "1"


def region_labels() -> dict:
    return {
        "anxi": {"name": "安溪县", "variety": "tieguanyin", "cn": "铁观音"},
        "wuyishan": {"name": "武夷山市", "variety": "rock_tea", "cn": "岩茶"},
    }