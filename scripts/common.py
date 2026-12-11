#!/usr/bin/env python3
"""公共层：路径、JSON 读写、时间工具、state。

存储全部是本地 JSON，没有数据库。三层数据：
  src/data/raw/<date>/        1. 源数据（TikHub 原样响应）
  src/data/structured/<date>.json  2. 结构化数据（清洗后的帖子）
  src/data/digest/<date>.json      3. AI 判断结果（含翻译），渲染层的唯一数据源
"""
from __future__ import annotations

import glob
import json
import os
import re
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("XDIGEST_DATA") or os.path.join(ROOT, "src", "data")
RAW_DIR = os.path.join(DATA_DIR, "raw")
STRUCTURED_DIR = os.path.join(DATA_DIR, "structured")
DIGEST_DIR = os.path.join(DATA_DIR, "digest")
OUT_DIR = os.environ.get("XDIGEST_OUT") or os.path.join(ROOT, "out")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
# run 中间产物目录，可用 XDIGEST_WORK 覆盖（测试与试跑隔离）
WORK_DIR = os.environ.get("XDIGEST_WORK") or os.path.join(ROOT, "src", "work")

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


def load_payload(path: str) -> dict:
    """兼容三种落盘形态：{result: str} / 裸响应 / 双层缓存包装。

    raw 下每个文件都是 TikHub 的一次响应，历史版本可能把响应再包一层。
    读取层统一还原成最内层的响应对象，其余模块只面对一种结构。
    """
    raw = load_json(path, {}) or {}
    if isinstance(raw.get("result"), str):
        raw = json.loads(raw["result"])
    inner = raw.get("data")
    if isinstance(inner, dict) and "data" in inner and "code" in inner:
        raw = inner
    return raw


def raw_timeline_ids(date: str) -> set[str]:
    """某天 raw 里所有原始 timeline 条目 id（只读，不含 detail / 内层快照）。

    仅供跨天去重使用：以接口层原始时间线条目为基准，而不是 structured
    （structured 里同一原贴隔天被转发/评论是新内容，不能按它去重）。
    """
    ids: set[str] = set()
    for path in glob.glob(os.path.join(raw_day_dir(date), "page-*.json")):
        body = load_payload(path)
        for item in (body.get("data") or {}).get("timeline") or []:
            if not isinstance(item, dict):
                continue
            tid = str(item.get("tweet_id") or item.get("id") or "").strip()
            if tid:
                ids.add(tid)
    return ids


def prev_raw_day(date: str) -> str | None:
    """严格早于 date、最近一个有 page-*.json 的 raw 日期；没有返回 None。"""
    try:
        names = sorted(os.listdir(RAW_DIR), reverse=True)
    except OSError:
        return None
    for name in names:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", name):
            continue
        if name >= date:
            continue
        if glob.glob(os.path.join(raw_day_dir(name), "page-*.json")):
            return name
    return None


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
    """脚本启发式：正文是否**确定**被 X 折叠（不是 X 字段，也不是 AI 结论）。

    X 折叠后的确定形态是以 `…` 或 `...` 收尾。没有省略号的长文可能是完整长帖，
    也可能被接口硬截断——脚本不靠长度猜，避免把完整长帖误标为截断；这类边界
    由 AI 粗筛读正文语义判断（truncated:false 不代表一定完整）。`lang` 参数保留
    以兼容调用方。
    """
    t = (text or "").rstrip()
    return bool(t) and (t.endswith("…") or t.endswith("..."))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today_cst() -> str:
    return datetime.now(CST).strftime("%Y-%m-%d")


def runs_dir(date: str) -> str:
    """某天所有 run 的父目录：src/work/runs/<date>/。"""
    return os.path.join(WORK_DIR, "runs", date)


def run_dir(date: str, run_id: str) -> str:
    """某次运行的独立中间产物目录：src/work/runs/<date>/<run_id>/。"""
    return os.path.join(runs_dir(date), run_id)


def current_run_path(date: str) -> str:
    """记录某天最新 run_id 的指针文件。"""
    return os.path.join(runs_dir(date), "current")


def set_current_run(date: str, run_id: str) -> None:
    path = current_run_path(date)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(run_id + "\n")


def current_run_id(date: str) -> str | None:
    try:
        with open(current_run_path(date), encoding="utf-8") as f:
            v = f.read().strip()
        return v or None
    except OSError:
        return None


def new_run_id(date: str) -> str:
    """生成 run_id：北京时间 YYYYMMDD-HHMMSS；同秒冲突追加序号。"""
    base = datetime.now(CST).strftime("%Y%m%d-%H%M%S")
    run_id = base
    n = 2
    while os.path.exists(run_dir(date, run_id)):
        run_id = f"{base}-{n}"
        n += 1
    return run_id


def is_content_digest(digest: dict | None) -> bool:
    """digest 是否为新「内容包」结构（item 含 content_id + post_ids/root_post_ids）。

    老结构 item 只有 tweet_id（单帖），新结构 item 是内容项（可多根帖/多来源）。
    渲染层和校验层都用它区分两套处理路径。
    """
    if str((digest or {}).get("schema_version")) == "2":
        return True
    items = (digest or {}).get("items") or []
    return any(isinstance(i, dict) and "content_id" in i
               and ("post_ids" in i or "root_post_ids" in i)
               for i in items)


EMPTY_STATE = {"last_window_end": None}


def read_state() -> dict:
    state = load_json(STATE_PATH, {}) or {}
    # 早期版本用 reported 记录已报 id，现已不再参与去重/判断/渲染，读到就丢弃。
    state.pop("reported", None)
    # 早期版本的页面反馈（赞/踩/★）已整体移除，旧数据读到时直接丢弃。
    state.pop("feedback", None)
    for key, value in EMPTY_STATE.items():
        state.setdefault(key, value)
    return state


def write_state(state: dict) -> None:
    save_json(STATE_PATH, state)
