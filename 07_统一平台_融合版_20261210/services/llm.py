import json
import re
import urllib.error
import urllib.request

from config import (
    AGENT_FORCE_LOCAL, LLM_API_KEY, LLM_BASE_URL, LLM_ENABLED, LLM_MODEL, LLM_TIMEOUT_S,
)

SYSTEM_PROMPT = (
    "你是闽茶渠道比价平台的解读助手。规则："
    "1) 只能使用给定事实清单中的数字，禁止新增、修改、换算任何数字；"
    "2) 禁止编造未给出的数据、地区、平台、结论；"
    "3) 用简体中文，专业、简短，3—6 句，不要用 markdown 表格；"
    "4) 若事实不足，直接说“数据不足以判断”；"
    "5) 禁止做任何加减乘除或推算差额（如价差、百分比变化），需要比较时只用文字（更高/更低/接近），不要给出计算出的新数值。"
)


def available(api_key: str | None = None) -> bool:
    return bool(LLM_ENABLED and (api_key or LLM_API_KEY) and not AGENT_FORCE_LOCAL)


def status(api_key: str | None = None) -> dict:
    ok = available(api_key)
    return {
        "engine": "llm" if ok else "local",
        "model": LLM_MODEL if ok else None,
        "timeout_s": LLM_TIMEOUT_S,
        "reason": None if ok else ("TEA_AGENT_LOCAL=1" if AGENT_FORCE_LOCAL else "未配置 TEA_LLM_API_KEY"),
    }


UNIT_NUMBERS = {"500", "365"}


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def _numeric_key(n: str) -> str:
    """数值归一：500 与 500.0、1.3 与 1.30 视为同一个数。"""
    try:
        return "%g" % round(float(n), 4)
    except ValueError:
        return n


def _guard(llm_text: str, allowed_text: str) -> tuple[bool, list[str]]:
    allowed = {_numeric_key(n) for n in _numbers(allowed_text)}
    extra = {n for n in _numbers(llm_text) if _numeric_key(n) not in allowed}
    extra = {n for n in extra
             if n not in UNIT_NUMBERS
             and not (len(n) == 4 and n.startswith("20"))
             and not (n.isdigit() and 1 <= int(n) <= 12)}
    return not extra, sorted(extra)


def compose(question: str, facts: dict, local_answer: str, api_key: str | None = None) -> dict:
    if not available(api_key):
        return {"text": local_answer, "engine": "local", "reason": status(api_key)["reason"]}

    fact_text = json.dumps(facts, ensure_ascii=False, default=str)[:6000]
    payload = {
        "model": LLM_MODEL,
        "temperature": 0.0,
        "max_tokens": 420,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "问题：%s\n\n事实清单（JSON）：\n%s\n\n本地草稿（仅供改写表达）：\n%s"
                                        % (question, fact_text, local_answer)},
        ],
    }
    req = urllib.request.Request(
        LLM_BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + (api_key or LLM_API_KEY)},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_S) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = (body.get("choices") or [{}])[0].get("message", {}).get("content", "").strip()
        if not text:
            return {"text": local_answer, "engine": "local", "reason": "LLM 返回空内容"}
        ok, extra = _guard(text, fact_text + "\n" + local_answer + "\n" + question)
        if not ok:
            return {"text": local_answer, "engine": "local",
                    "reason": "LLM 输出含事实外数字 %s，已回退" % ",".join(extra[:4])}
        return {"text": text, "engine": "llm", "reason": None}
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as err:
        return {"text": local_answer, "engine": "local",
                "reason": "LLM 不可达/超时（%s）" % type(err).__name__}
    except (ValueError, KeyError) as err:
        return {"text": local_answer, "engine": "local",
                "reason": "LLM 响应解析失败（%s）" % type(err).__name__}