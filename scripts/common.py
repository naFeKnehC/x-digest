#!/usr/bin/env python3
"""公共层：路径、JSON 读写、时间工具、state。

存储全部是本地 JSON，没有数据库。三层数据：
  data/raw/<date>/        1. 源数据（TikHub 原样响应）
  data/structured/<date>.json  2. 结构化数据（清洗后的帖子）
  data/digest/<date>.json      3. AI 判断结果（含翻译），渲染层的唯一数据源
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("XDIGEST_DATA") or os.path.join(ROOT, "data")
RAW_DIR = os.path.join(DATA_DIR, "raw")
STRUCTURED_DIR = os.path.join(DATA_DIR, "structured")
DIGEST_DIR = os.path.join(DATA_DIR, "digest")
OUT_DIR = os.environ.get("XDIGEST_OUT") or os.path.join(ROOT, "out")
STATE_PATH = os.path.join(DATA_DIR, "state.json")

LIST_ID = "2103886083142660364"
TIKHUB_API = "https://api.tikhub.io"
USER_AGENT = "x-digest/0.3"
CST = timezone(timedelta(hours=8))


def load_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def dotenv_values(path: str = os.path.join(ROOT, ".env")) -> dict[str, str]:
    """读项目根的 .env：KEY=VALUE，# 注释，值可带引号；不写回 os.environ。"""
    out: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return out
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            out[key] = value
    return out


def save_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def raw_day_dir(date: str) -> str:
    return os.path.join(RAW_DIR, date)


def structured_path(date: str) -> str:
    return os.path.join(STRUCTURED_DIR, f"{date}.json")


def digest_path(date: str) -> str:
    return os.path.join(DIGEST_DIR, f"{date}.json")


def parse_twitter_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%a %b %d %H:%M:%S %z %Y").astimezone(timezone.utc)
    except ValueError:
        return None


def iso_to_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def to_int(value):
    if value is None:
        return None
    try:
        return int(str(value).replace(",", ""))
    except ValueError:
        return None


# 句末标点：以这些收尾的帖子基本是完整的
SENTENCE_END = "。！？!?」’\"')）…."
# 高频繁体字，用来判断「是中文但不是简体」
TRAD_HINT = set("這那個們來說時會對於後發現麼樣東西開關學習國際產業資訊網路應還機點業"
                "務實體與為從沒裡邊臺灣灣據導讓給黃勳漲據稱麼")


def script_of(text: str, lang: str = "") -> str:
    """zh-hans / zh-hant / other。判断译文时以此为准，不看 lang 字段。"""
    if not (lang or "").lower().startswith("zh"):
        return "other"
    hits = sum(1 for ch in text or "" if ch in TRAD_HINT)
    return "zh-hant" if hits >= 3 else "zh-hans"


def looks_truncated(text: str, lang: str = "") -> bool:
    """X 时间线接口只给摘要文本，超出部分被折叠。三种典型截断形态：

    1. 中文被截在句中，以省略号收尾
    2. 英文被截断，以 t.co 链接收尾，且链接前不是句末标点
    3. 整条只有半句话，没有任何终止标点
    """
    t = (text or "").rstrip()
    if not t:
        return False
    if t.endswith("…") or t.endswith("..."):
        return True
    if t.endswith("https://t.co/" + t.rsplit("https://t.co/", 1)[-1]):
        head = t[: t.rfind("https://t.co/")].rstrip()
        if not head:
            return False          # 纯链接帖，不算截断
        return head[-1] not in SENTENCE_END
    # 没有句末标点、又已经很长，多半被折了
    limit = 120 if (lang or "").startswith("zh") else 240
    return len(t) >= limit and t[-1] not in SENTENCE_END


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today_cst() -> str:
    return datetime.now(CST).strftime("%Y-%m-%d")


EMPTY_STATE = {"last_window_end": None, "reported": {}, "feedback": {}}


def read_state() -> dict:
    state = load_json(STATE_PATH, {}) or {}
    for key, value in EMPTY_STATE.items():
        state.setdefault(key, value)
    # 兼容早期版本把 reported 写成列表
    if isinstance(state.get("reported"), list):
        state["reported"] = {tid: "" for tid in state["reported"] if tid}
    return state


def write_state(state: dict) -> None:
    save_json(STATE_PATH, state)
