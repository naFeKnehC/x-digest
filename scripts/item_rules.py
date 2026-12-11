#!/usr/bin/env python3
"""item 决策字段的唯一校验源：tier / category / reason / relevance / 译文 / group。

本模块是脚本侧的执行规则，schema/*.json 只是声明。assemble_digest、--check-plan、
validate_digest 共用这里的实现，避免规则分散。
"""
from __future__ import annotations

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABELS_PATH = os.path.join(ROOT, "src", "schema", "item-labels.json")
USER_CATEGORIES_PATH = os.path.join(ROOT, "src", "schema", "user-categories.json")

LABELS_SCHEMA_VERSION = 1
USER_CATEGORIES_SCHEMA_VERSION = 1

TIER_VALUES = ("must", "watch", "maybe")
RELEVANCE_VALUES = ("high",)
TIER_SELECTED = frozenset(("must", "watch"))
TIER_MAYBE = "maybe"
FALLBACK_CATEGORY = "其他"
CATEGORY_MAX_LEN = 20


def _read_json(path: str, label: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise ValueError(f"{label} 读取失败：{e}") from e
    except json.JSONDecodeError as e:
        raise ValueError(f"{label} 不是合法 JSON：{e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{label} 顶层必须是对象")
    return data


def load_labels(path: str = LABELS_PATH) -> dict:
    labels = _read_json(path, "schema/item-labels.json")
    version = labels.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise ValueError(f"schema/item-labels.json schema_version 必须是整数，实际 {version!r}")
    if version != LABELS_SCHEMA_VERSION:
        raise ValueError(
            f"schema/item-labels.json 未知 schema_version {version!r}，"
            f"当前只支持 {LABELS_SCHEMA_VERSION}")
    fields = labels.get("fields")
    if not isinstance(fields, dict):
        raise ValueError("schema/item-labels.json 缺少 fields")
    for name in ("tier", "relevance"):
        spec = fields.get(name)
        values = spec.get("values") if isinstance(spec, dict) else None
        if not isinstance(values, dict) or not values:
            raise ValueError(f"schema/item-labels.json fields.{name}.values 必须是非空对象")
    reason = fields.get("reason")
    reason_values = reason.get("examples") if isinstance(reason, dict) else None
    if not isinstance(reason_values, dict) or not reason_values:
        raise ValueError("schema/item-labels.json fields.reason.examples 必须是非空对象")
    if tuple(fields["tier"]["values"]) != TIER_VALUES:
        raise ValueError(f"tier 枚举必须是 {TIER_VALUES}，实际 {tuple(fields['tier']['values'])}")
    if tuple(fields["relevance"]["values"]) != RELEVANCE_VALUES:
        raise ValueError("relevance 枚举必须是 ('high',)")
    groups = labels.get("groups")
    if not isinstance(groups, dict) or not isinstance(groups.get("min_distinct_items"), int):
        raise ValueError("schema/item-labels.json groups.min_distinct_items 必须是整数")
    return labels


def load_user_categories(path: str = USER_CATEGORIES_PATH) -> dict:
    data = _read_json(path, "schema/user-categories.json")
    version = data.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise ValueError(f"schema/user-categories.json schema_version 必须是整数，实际 {version!r}")
    if version != USER_CATEGORIES_SCHEMA_VERSION:
        raise ValueError(
            f"schema/user-categories.json 未知 schema_version {version!r}，"
            f"当前只支持 {USER_CATEGORIES_SCHEMA_VERSION}")
    cats = data.get("categories")
    if not isinstance(cats, dict) or not cats:
        raise ValueError("schema/user-categories.json categories 必须是非空对象")
    for name, desc in cats.items():
        if not isinstance(name, str) or not valid_category_name(name):
            raise ValueError(f"用户分类名非法：{name!r}")
        if not isinstance(desc, str) or not desc.strip():
            raise ValueError(f"用户分类 {name!r} 缺少说明")
    if not isinstance(data.get("allow_ai_defined"), bool):
        raise ValueError("schema/user-categories.json allow_ai_defined 必须是布尔值")
    fallback = data.get("fallback", FALLBACK_CATEGORY)
    if not isinstance(fallback, str) or not valid_category_name(fallback):
        raise ValueError("schema/user-categories.json fallback 非法")
    return data


def valid_category_name(value) -> bool:
    if not isinstance(value, str):
        return False
    name = value.strip()
    if not name or name != value or len(name) > CATEGORY_MAX_LEN:
        return False
    if any(ch in name for ch in "\r\n\t"):
        return False
    if name in (".", ".."):
        return False
    return not re.search(r"[<>{}\[\]|\\^`]", name)



LABELS = load_labels()
USER_CATEGORIES = load_user_categories()
REASONS = tuple(LABELS["fields"]["reason"]["examples"])
GROUP_MIN_DISTINCT_ITEMS = LABELS["groups"]["min_distinct_items"]
USER_CATEGORY_ORDER = tuple(USER_CATEGORIES["categories"])
ALLOW_AI_DEFINED = USER_CATEGORIES["allow_ai_defined"]
_fallback = USER_CATEGORIES.get("fallback")
FALLBACK_CATEGORY = _fallback if isinstance(_fallback, str) and _fallback.strip() \
    else FALLBACK_CATEGORY


def category_error(category) -> str | None:
    """category 的形状校验；语义分类不在脚本里固定。"""
    if category is None:
        return None
    if not valid_category_name(category):
        return (f"分类必须是 1–{CATEGORY_MAX_LEN} 字的纯文本名，不能含控制字符或 "
                f"<>[]{{}}|\\^` 等符号；合法值：{category_values_text()}")
    if category not in USER_CATEGORY_ORDER and not ALLOW_AI_DEFINED:
        return (f"该分类不在用户指定方向里，且当前配置禁止 AI 自定义；"
                f"合法值：{category_values_text()}")
    return None


def category_values_text() -> str:
    values = " / ".join(USER_CATEGORY_ORDER)
    if ALLOW_AI_DEFINED:
        return f"用户方向 {values}；或 AI 自定义分类名；或 {FALLBACK_CATEGORY}"
    return f"{values} / {FALLBACK_CATEGORY}"


def category_value_for(category) -> str:
    name = (category or "").strip() if isinstance(category, str) else ""
    return name or FALLBACK_CATEGORY


def category_rank(category: str) -> tuple[int, int, str]:
    """渲染顺序：用户方向按配置顺序，其他分类按名称，fallback 最后。"""
    name = category_value_for(category)
    if name in USER_CATEGORY_ORDER:
        return (0, USER_CATEGORY_ORDER.index(name), "")
    if name == FALLBACK_CATEGORY:
        return (2, 0, "")
    return (1, 0, name)


def derive_selected(tier) -> bool:
    return tier in TIER_SELECTED


def normalize_tier(tier) -> str | None:
    return tier if tier in TIER_VALUES else None


def is_reason_required(tier) -> bool:
    return tier is None
