# item 层级评价标识的代码侧固化方案

调研范围：只读 `judge.json`、`scripts/assemble_digest.py`、`scripts/validate_digest.py`、
`SOP.md`、`data/README.md`、相关测试与历史 run/digest。未修改任何已跟踪文件，未提交。

## 0. 结论

推荐 **方案 B：新增 `schema/item-labels.json`，Python 与 AI 共用同一份机器可读枚举**。

- 枚举是“协议/契约”，不是“口味”；`judge.json` 继续只放判别提示词，不承载运行时校验依赖。
- `assemble_digest.py` 是唯一读取者，`validate_plan` 继续作为唯一校验实现；新增
  `assemble_digest.py --check-plan` 给 AI 在写 plan 后自检，不新增第八个业务脚本。
- 历史 `工作流与产品` 放进 `legacy_values`，按 `plan.date` 做 cutoff：历史日期只 warning，
  新日期 hard fail；历史 digest 不回改。
- 不引入 pydantic/jsonschema，不改日报模板，不新增“可上手”等标签。

## 1. 现有固化程度

### 1.1 数据流事实

- `structured/<date>.json` 没有评价标识；字段只有 `tweet_id` / `url` / `author` /
  `created_at` / `text` / `text_full` / `truncated` / `lang` / `script` / `type` /
  `target_id` / `in_timeline`（`data/README.md:35-52`）。
- AI 写 `content-plan.json` 的决策字段（`judge.json:25-56`），`assemble_digest.py`
  原样带入 digest（`scripts/assemble_digest.py:382-391`）。
- `validate_digest.py` 对新 digest 的做法是“用同一份 plan 重算，再逐字段比对”
  （`scripts/validate_digest.py:175-185`），不是独立定义一套枚举。

### 1.2 字段级固化表

| 字段 | 合法值 | 校验位置 | 固化程度 | 缺口 |
|---|---|---|---|---|
| `selected` | JSON boolean | `assemble_digest.py:218-221` | 强 | 非 bool 时会 `bool()` 强转后继续，错误信息可能说成 `selected:true` |
| `tier` | `must` / `watch` / `maybe` / 缺省 | `assemble_digest.py:223-242` | 强组合校验 | 与 `selected` 的组合已覆盖；非法值会报错 |
| `category` | 11 个新值 + 历史 `工作流与产品` | `assemble_digest.py:231` | **部分** | **只在 `selected:true` 分支校验**；`selected:false` 时完全不校验，AI 可给 maybe/落选写任意 category |
| `relevance` | `high` / 缺省 | `assemble_digest.py:244-246` | 强 | 显式 `null` 与“缺省”无法区分；`""` 会报错 |
| `reason` | 6 个值 | `assemble_digest.py:237-240` | 强（仅落选） | 只在 `selected:false` 且 `tier is None` 时校验；maybe 带 reason 不校验 |
| `groups[].item_ids` | 至少 2 个不同 plan_id | `assemble_digest.py:331-333` | 强 | 已覆盖少于 2 项、重复、未知引用、跨组重复 |
| `translations[].tweet_id` | 必须属于该 item 的 `post_ids` | `assemble_digest.py:250-272` | 强 | — |
| `terms` | `[{term, explain}]`，两项非空 | `assemble_digest.py:274-286` | 强 | — |
| 未知字段 | 白名单 | `assemble_digest.py:130-132`、`155-157`、`301-303` | 强 | — |

### 1.3 仍只是提示词约定的部分

- `category` 的逐类判别、“最小可操作单元”定界：`judge.json:41-53`，属于“怎么选”，
  不应固化。
- `reason` 的使用场景：`judge.json:54`，属于“怎么选”，应保留在提示词。
- `tier` 的语义（must 3–5 条、watch 进全部、maybe 暂留）：`judge.json:31`，
  其中“3–5 条”只是建议，校验器不强制数量；不要固化，否则历史 must 条数可能超标。
- `summary` / `why` 的内容质量、`groups` 的主题语义、`brief` 的写法：提示词约定，
  不属于枚举。
- `category` 在 `selected:false` 时是否必填，提示词没有明确；`SOP.md:127-128`
  的 maybe 示例甚至没有 category，但历史 264 条 maybe 全部填了 category。
  这是当前文档/数据/校验三者之间的模糊点。

### 1.4 现有主要缺口

1. **`selected:false` 时 category 不受枚举约束**（`assemble_digest.py:231` 只在
   `selected is True` 分支）。这是“评价必须落在白名单”目标下最直接的漏洞。
2. 非法 category 的错误只说“应为十一选一”（`:232`），不列合法值；非法 reason
   只说“应为六选一”（`:239-240`），AI 需要另查 `judge.json`。
3. 枚举在 `assemble_digest.py:37-50`、`render.py:23-28`、`SOP.md:172-190`、
   `judge.json:40,54`、`data/README.md` 多处重复，存在漂移风险。
4. `validate_digest.py` 要求 digest 已存在（`:239-242`），不能在 assemble 前做
   plan 自检；AI 目前只能先跑 assemble，从失败信息里看 plan 错误。
5. `selected` 非 bool 被 `bool()` 强转后继续校验（`:218-221`），可能把字符串
   `"false"` 当成 `true`，错误定位不准确。
6. 显式 `relevance:null` 被当成缺省；若要求严格，需要区分“字段缺失”和“显式 null”。

## 2. 三种方案对比

| 维度 | A. 继续硬编码在 `assemble_digest.py` | B. 新增 `schema/item-labels.json` | C. `judge.json` 增加 `enums` 段 |
|---|---|---|---|
| 单一事实源 | 运行时只有一处，但文档、渲染、测试各有一份副本 | schema 一份；`judge.json` 只引用，不复制值 | `judge.json` 一份；AI 只读一个文件 |
| AI 可读性 | 差：AI 不读 Python 常量；即使读也不应依赖实现 | 好：JSON + 中文含义可直接读；需多读一个文件 | 最好：AI 本来就读 `judge.json` |
| 校验器可读性 | 好：直接常量 | 好：加载后暴露为常量 | 中：要解析用户编辑的提示词文件，需容错 |
| 测试改动 | 小：现有测试基本不动 | 中：新增 schema 加载/一致性测试 | 中：新增 judge 结构/加载测试 |
| 历史兼容 | 好：现有 `LEGACY_CATEGORIES` | 好：`legacy_values` 独立段 | 好：`enums.legacy_values` |
| 部署复杂度 | 最低：无新文件 | 低：多一个静态 JSON，纯标准库 | 最低：无新文件 |
| 主要风险 | 文档/代码漂移；AI 不知道枚举来源 | schema 与提示词可能漂移，需要引用句 + 测试 | 用户改口味时误删 enums；脚本开始依赖用户可编辑文件；`judge.json` 无版本号 |
| 结论 | 不推荐 | **推荐** | 备选，不建议作为默认 |

### 为什么推荐 B，而不是 C

- `judge.json` 的定位是“用户改口味的文件”（`README.md:38-41`、`183`；
  `SOP.md:196-206`）。目前 Python 脚本完全不读它；让 `assemble_digest.py`
  在运行时读它，会把“执行层”与“口味层”耦合，用户手滑改坏 JSON 会直接阻断 assemble。
- `judge.json` 没有 `schema_version`，而枚举需要版本化；把契约塞进去要么再加版本字段，
  要么让契约随提示词一起漂移。
- AI 已经会读 `judge.json`，多读一个 `schema/item-labels.json` 成本很低；在
  `prompts.select` 第一行加一句“合法枚举见 schema/item-labels.json”即可。
- B 不引入通用 schema 引擎：Python 只读值域，组合约束仍手写，避免“为了抽象而抽象”。

如果坚持“零新文件”，C 可作为备选，但必须给 `judge.json` 加 `schema_version`，
并让脚本在 `enums` 缺失时 hard fail；**不要**在缺失时回退到硬编码，否则又变成双源。

## 3. 建议的 schema 设计

### 3.1 文件与目录

- 路径：`schema/item-labels.json`（根目录下新建 `schema/`，与 `data/`、`scripts/` 平级）。
- 命名理由：只描述 item 的评价标识枚举，不试图描述整个 digest 结构；避免被误解为
  通用 JSON Schema。

### 3.2 JSON 结构

```json
{
  "schema_version": 1,
  "updated_at": "2026-12-07",
  "note": "content-plan / digest item 评价字段的机器可读枚举。判别规则（怎么选）在 judge.json prompts.select；本文件只定义合法值与组合约束。",
  "fields": {
    "selected": {
      "type": "boolean",
      "required": true
    },
    "tier": {
      "type": "string",
      "required": false,
      "nullable": true,
      "values": {
        "must": "必看：当天最值得看，错过会后悔；selected 必须为 true",
        "watch": "观察：值得看，进「全部」；selected 必须为 true",
        "maybe": "可能有价值：暂留不进日报；selected 必须为 false，需 summary"
      }
    },
    "category": {
      "type": "string",
      "required_when": "selected == true",
      "values": {
        "模型与能力": "模型发布/上线、规格参数、能力评测与榜单",
        "编码工具与技巧": "编码/agent 工具的新命令、插件、配置、用法与作品",
        "AI 工作流与自动化": "工作流搭建、agent 编排、定时自动化、提示词与权限围栏",
        "产品与行业动态": "非模型/非编码工具的第三方产品、公司与行业动态",
        "研究与方法": "论文、评测与对齐方法论、学习方法",
        "市场观察": "估值、营收、股价、销量、融资、监管对市场的影响",
        "人事与组织": "人事变动、团队与组织文化",
        "安全": "漏洞、攻击链、加密/后量子、安全工具与评测",
        "基建与平台": "云、运行时、数据库、芯片、网络等底层工程",
        "AI 官方速览": "AI 厂商官方渠道的自家产品/政策/活动公告",
        "其他": "以上都不沾，或内容太碎无法归类"
      },
      "legacy_values": {
        "工作流与产品": {
          "meaning": "2026-12-04 前的旧分类；仅历史 run 重算兼容，新计划禁止",
          "until": "2026-12-03"
        }
      }
    },
    "relevance": {
      "type": "string",
      "required": false,
      "nullable": true,
      "values": {
        "high": "命中关注方向，进「感兴趣」视图"
      }
    },
    "reason": {
      "type": "string",
      "required_when": "selected == false && tier == null",
      "values": {
        "纯情绪或玩梗，没有可用信息": "只有情绪/梗/表情，没有事实或观点",
        "同一事件的重复表达，已由代表帖覆盖": "同一事件已有代表帖，这条重复",
        "推广、引流或促销内容": "广告、返佣、折扣、邀请码、引流",
        "个股交易细节，对非持仓者没有普适价值": "仓位或买卖点，对普通读者无用",
        "闲聊或生活日常": "日常闲聊，不构成信息",
        "片段或纯链接，信息量不足以单独成条": "碎片或纯链接，补全文也不值"
      }
    }
  },
  "constraints": [
    "selected:true → tier ∈ {must, watch}，且 summary/why/category 非空",
    "selected:false + tier:maybe → summary 非空",
    "selected:false + tier 缺省 → reason 为合法值",
    "relevance 只能为 high 或缺省",
    "group.item_ids 至少包含 2 个不同 plan_id",
    "selected 必须是 JSON boolean，不要写 \"true\"/\"false\" 字符串"
  ],
  "groups": {
    "min_distinct_items": 2
  }
}
```

说明：

- `values` 的 key 是 AI 必须原样写入的字符串；value 是一句话中文含义。
- `constraints` 是给人/AI 读的声明式说明，**不是通用规则引擎**；真正的组合校验仍在
  `assemble_digest.py` 手写，测试保证两者一致。
- `legacy_values` 只用于历史兼容，不参与新计划的合法值集合；`until` 是 cutoff 日期。
- 不在 schema 里放大段提示词；`category` 判别、`reason` 使用场景仍只放在
  `judge.json:41-54`。

### 3.3 谁读它

| 读者 | 用法 |
|---|---|
| `scripts/assemble_digest.py` | 模块加载时读一次，派生 `CATEGORIES` / `LEGACY_CATEGORIES` / `REASONS` / `TIER_VALUES`；失败 hard fail |
| `scripts/validate_digest.py` | 不直接读，复用 `assemble_digest.validate_plan` |
| `tests/test_item_labels.py` | 直接读 JSON，断言与 Python 常量、`render.CATEGORY_ORDER` 一致 |
| AI | 写 `content-plan.json` 前读 `fields.*.values`，按值原样填写；判别逻辑仍读 `judge.json` |
| 文档 | `SOP.md` / `data/README.md` 引用路径，不复制完整值表 |

### 3.4 版本化

- `schema_version` 用整数 `1`，与 digest 的 `"2"` 独立；`updated_at` 用 ISO 日期。
- 新增枚举值：不改 `schema_version`，只更新 `updated_at` 并补测试（向后兼容）。
- 删除/重命名/改变语义：`schema_version` +1，旧值移入 `legacy_values`，同步
  `SOP.md` / `data/README.md` / 测试。
- 校验器启动时要求 `schema_version` 为已知整数；未知版本 hard fail，提示升级脚本。
- 不新增历史数据迁移脚本；历史 plan/digest 不回改，靠 `legacy_values` 重算。

### 3.5 历史兼容策略

- `工作流与产品` 只在 `legacy_values` 出现；`legacy_categories()` 从该段读 key。
- 对 `plan.date <= legacy.until` 的历史 run：legacy category 只 warning，不阻断。
- 对 `plan.date > legacy.until` 的新 run：legacy category hard fail，要求 AI 改用新值。
  这样既保证历史重算，又真正关闭“新计划继续写旧分类”的口子。
- 历史 digest 不回改；`render.py:23-28` 的 `LEGACY_CATEGORY_ORDER` 保留，保证旧 digest
  仍能显示。

## 4. 校验放在哪一步

| 位置 | 作用 | 建议 |
|---|---|---|
| content-plan 写入后 | AI 自检，最早发现字段错误 | **新增 `assemble_digest.py --check-plan`** |
| assemble 前 / 内 | 写 digest 的唯一闸门 | 保留现状：`validate_plan` 在 `assemble()` 内调用（`:370-372`） |
| validate_digest | 最终一致性校验 | 保留现状：`check_plan` + `check_content_digest`（`:151-161`、`:175-185`） |

### 为什么需要 `--check-plan`

- 当前 `validate_digest.py` 先要求 digest 存在（`:239-242`），不能在 assemble 前跑；
  直接跑 assemble 又会把 plan 错误与 run 输入/digest 重算错误混在一起。
- `assemble_digest.py` 的 main 已经加载了 structured、prepare、decisions、expanded、plan
  （`:454-481`），加一个“只校验、不写盘”的分支改动最小。
- 不建议新增 `scripts/validate_plan.py`：`scripts/README.md:3` 明确“七个业务脚本”，
  新增第八个会增加维护面；`--check-plan` 复用同一入口和同一实现。

建议行为：

```bash
python3 scripts/assemble_digest.py --date <date> --check-plan
# 退出码 0：content-plan 校验通过，未写 digest
# 退出码 1：有字段/组合/归属错误，逐条打印
# 退出码 2：缺 structured / run 输入
```

实现要点：

- 复用 `validate_run_inputs`（`:69-107`）和 `validate_plan`（`:122-200`），不复制规则。
- 不写 `data/digest/<date>.json`，不改 `content-plan.json`。
- 错误按 item 顺序、字段固定顺序输出，保证同一 plan 的错误信息稳定，便于 AI 对比修复。

## 5. 错误信息与 AI 重评闭环

### 5.1 错误信息应包含

每条错误至少包含：

1. `plan_id`（如 `p3`）；
2. 字段路径（如 `items[p3].category`）；
3. 非法值（`repr`，保留原始类型）；
4. 合法值列表（从 schema 读，不要只写“十一选一”）；
5. 组合约束（如果错误来自 selected/tier 组合）；
6. 修复提示（改哪个字段、改成什么范围、参考哪段提示词）；
7. 参考位置（`judge.json prompts.select` / `schema/item-labels.json`）。

示例：

```text
[p3] items[p3].category 非法：'AI工具'
     合法值：模型与能力 / 编码工具与技巧 / AI 工作流与自动化 / 产品与行业动态 /
             研究与方法 / 市场观察 / 人事与组织 / 安全 / 基建与平台 /
             AI 官方速览 / 其他
     修复：按 judge.json prompts.select 的 category 判别重新选择；不要自造新值。

[p2] items[p2] 组合非法：selected=false 且 tier='must'
     合法组合：selected=true → must/watch；selected=false → maybe/缺省
     修复：若只是暂留，改 selected=false + tier=maybe 并补 summary；
           若落选，删除 tier 并写合法 reason。
```

### 5.2 hard fail / warning 清单

| 情况 | 处理 |
|---|---|
| 非法 tier、selected/tier 组合非法 | hard fail |
| `selected:true` 缺 summary / why / category | hard fail |
| `selected:false + maybe` 缺 summary | hard fail |
| 落选缺 reason / reason 非法 | hard fail |
| `selected:true` 带 reason、`maybe` 带 reason | 建议 hard fail（历史无此情况，安全） |
| category 非法（非 legacy），包括 maybe/落选里出现的 category | hard fail（本次要补的漏洞） |
| relevance 非 `high` 且非缺省（含 `medium` / `true` / `""`） | hard fail |
| 显式 `relevance:null` | 建议 hard fail 或至少 warning；不要当成缺省 |
| group 少于 2 个不同 item、重复 item、未知引用、跨组重复 | hard fail |
| 未知字段、ID 归属错误、译文不属于 post_ids | hard fail |
| 历史日期（`date <= legacy.until`）的 `工作流与产品` | warning，不阻断 |
| 新日期（`date > legacy.until`）的 `工作流与产品` | hard fail |
| 历史数据里的 `maybe + why`、落选 + category | warning / info，不阻断历史重算 |
| `maybe` 缺 category | 建议 warning（不强制）；若产品要求必须，再升为 hard fail |

校验层不做任何“猜一个值”的兜底：不把非法 category 改成“其他”，不把非法 tier
改成 watch，不自动删 reason。失败时 `assemble()` 返回 `None`（`:370-372`），
main 打印错误并退出 1（`:481-486`），不落盘。

### 5.3 避免无限重试

- `--check-plan` 只读、无副作用，可安全重复；脚本不调用 AI、不自动改 plan。
- SOP/agent 提示写清：同一 plan 最多自检 3 轮；每轮只修错误列出的字段；
  连续 2 轮同一错误未变化，停止并报告原始错误，交给人处理。
- 错误信息稳定排序，AI 能看出“哪些已修、哪些没修”。
- 历史 warning 不计入失败轮次；只有 hard fail 需要重评。
- 超过 3 轮仍失败：退出 1，不生成 digest；不要放宽枚举或 fallback。

## 6. 测试清单

### 6.1 新增 `tests/test_item_labels.py`

| 类 / 用例 | 覆盖点 |
|---|---|
| `SchemaContractTest.test_schema_has_required_sections` | `schema_version` / `fields` / `constraints` / `groups` 存在 |
| `SchemaContractTest.test_schema_categories_match_assemble_constants` | schema 的 category values 与 `assemble_digest.CATEGORIES` 一致 |
| `SchemaContractTest.test_schema_reasons_match_assemble_constants` | schema 的 reason values 与 `assemble_digest.REASONS` 一致 |
| `SchemaContractTest.test_legacy_category_only_in_legacy_values` | `工作流与产品` 不在 `values`，只在 `legacy_values` |
| `SchemaContractTest.test_schema_version_supported` | 未知 `schema_version` 报清晰错误 |
| `ItemEnumTest.test_invalid_tier_for_selected_true` | `tier="bad"` + selected true |
| `ItemEnumTest.test_selected_false_with_must_rejected` | selected false + tier must |
| `ItemEnumTest.test_selected_false_with_watch_rejected` | selected false + tier watch |
| `ItemEnumTest.test_maybe_requires_summary` | selected false + maybe 缺 summary |
| `ItemEnumTest.test_dropped_requires_reason` | selected false + 无 tier + 缺 reason |
| `ItemEnumTest.test_invalid_reason_rejected` | reason 不在六选一 |
| `ItemEnumTest.test_invalid_category_for_selected_true` | selected true + 自造 category |
| `ItemEnumTest.test_invalid_category_for_maybe_rejected` | **新漏洞**：selected false + maybe + 自造 category |
| `ItemEnumTest.test_invalid_category_for_dropped_rejected_when_present` | 落选带 category 且非法 |
| `ItemEnumTest.test_legacy_category_warns_for_historical_date` | date 在 cutoff 前，legacy 不阻断 |
| `ItemEnumTest.test_legacy_category_rejected_for_current_date` | date 在 cutoff 后，legacy hard fail |
| `ItemEnumTest.test_invalid_relevance_rejected` | `medium` / `true` / `""` |
| `ItemEnumTest.test_relevance_high_accepted` | high 正常通过 |
| `ItemEnumTest.test_selected_true_with_reason_rejected` | 语义矛盾（若采纳该规则） |
| `ItemEnumTest.test_selected_non_bool_rejected_without_coercion` | 字符串 `"false"` 不被当成 true |
| `GroupTest.test_group_requires_two_distinct_items` | 单 item group |
| `GroupTest.test_group_duplicate_item_ids_rejected` | 重复 plan_id |
| `GroupTest.test_group_unknown_plan_id_rejected` | 引用不存在 |
| `GroupTest.test_group_item_in_multiple_groups_rejected` | 跨组重复 |
| `ErrorMessageTest.test_error_contains_plan_id_field_value_allowed` | 错误含 plan_id、字段、非法值、合法值、修复提示 |
| `CheckPlanCommandTest.test_check_plan_does_not_write_digest` | `--check-plan` 后 digest 不存在/未变 |
| `CheckPlanCommandTest.test_check_plan_exit_code_and_output` | 0 / 1 退出码与输出格式 |

测试数据建议用 `tests/test_digest_flow.py` 的 `mk_post` / `mk_structured` / `mk_plan` 风格，
但新文件自己定义最小 helper，避免跨测试文件 import。`--check-plan` 写盘测试用
`tempfile` + `XDIGEST_DATA` / `XDIGEST_OUT`（`scripts/common.py:18,22` 已支持），
不要碰真实 `data/`。

### 6.2 现有测试调整

- `tests/test_digest_flow.py:271-284`（reason 六选一）保留。
- `tests/test_digest_flow.py:286-294`（maybe 缺 summary）保留。
- `tests/test_digest_flow.py:604-622`（group 少于 2 项）保留。
- `tests/test_category.py:60-92`（新分类/旧分类）保留；可加
  `test_schema_category_set_matches_render_order`，断言 schema 的 category 集合与
  `render.CATEGORY_ORDER` 一致，防止渲染层漏类。
- `tests/test_category.py:78-81`（未知 category 拒绝）保留。

## 7. 改动清单

### 必须改

| 文件 | 改动 | 预计量 |
|---|---|---|
| `schema/item-labels.json` | 新增 schema（结构见第 3 节） | +90~120 行 |
| `scripts/assemble_digest.py` | 加载 schema；派生常量；补 `selected:false` 的 category 校验；错误信息带合法值；`--check-plan`；legacy cutoff | +45 / -25 行 |
| `judge.json` | `prompts.select` 的 category/reason 两行改为引用 schema；加一句“写 plan 前读 schema/item-labels.json” | 改 2 行 + 加 1 行 |
| `SOP.md` | 流程加 `--check-plan`；分类表注明机器可读版本；第 4 节说明枚举来源 | +8~12 行 |
| `README.md` | 流程第 9/10 步之间加自检；说明枚举在 schema | +3~5 行 |
| `data/README.md` | digest 字段约束注明 schema 路径；说明 legacy 只兼容历史 | +2~4 行 |
| `scripts/README.md` | assemble 用法加 `--check-plan` | +1~2 行 |
| `tests/test_item_labels.py` | 新增测试（第 6.1 节） | +180~220 行 |

### 可选改

| 文件 | 改动 | 说明 |
|---|---|---|
| `tests/test_category.py` | 加 schema 与 render 顺序一致性断言 | +10 行；防止第三份副本漂移 |
| `scripts/render.py` | 从 schema 读 `CATEGORY_ORDER` | 不推荐；分类顺序是展示配置，保留硬编码 + 测试断言更稳 |
| `judge.json` | 增加 `enums_ref: "schema/item-labels.json"` | 仅帮助机器发现，非必需 |
| `tmp/research/label-contract.md` | 更新为引用 schema | 研究文档，不影响运行 |

### 不改

- `scripts/validate_digest.py` 的 `check_plan` / `check_content_digest` 逻辑：继续复用
  `assemble_digest.validate_plan`，不复制规则。
- `scripts/render.py` 的模板、CSS、视图分支；`out/` 输出。
- `data/digest/*` 历史文件、`data/structured/*`、`content-plan.json` 历史 run。
- digest 的 `schema_version`（仍为 `"2"`；字段结构未变）。
- `judge.json` 的大段判别提示词（category 逐类判别、reason 场景、tier 语义）。
- `must` 3–5 条的提示词建议：不升级为硬校验，避免历史/运营口味冲突。
- 不给 item 新增“可上手”“实践”等标签。

## 8. 明确不做什么

1. 不引入 `pydantic` / `jsonschema` 或任何第三方依赖；标准库 `json` + 手写校验足够。
2. 不做通用规则引擎/DSL；`constraints` 只是声明式文档，组合校验仍手写。
3. 不改日报模板、`render.py` 样式、`out/` 输出。
4. 不给 item 新增“可上手”等标签；未来要加轴，必须走 schema + 校验 + 测试的正式变更。
5. 不让脚本猜值或兜底：非法 category 不改“其他”，非法 tier 不改 watch，不自动删 reason。
6. 不回改历史 digest/plan；历史兼容只通过 `legacy_values` + cutoff。
7. 不把 `judge.json` 的大段提示词搬进 schema；schema 只放机器可校验的枚举与简短含义。
8. 不强制 `must` 3–5 条、不强制 group 必须存在、不强制所有 item 都有 category。

## 9. 待确认

1. 是否接受新增 `schema/item-labels.json`？还是坚持零新文件、选方案 C？
2. 历史 `工作流与产品` 是否按 `plan.date` cutoff（建议 `2026-12-03` 前 warning，
   之后 hard fail）？还是永远只 warning？
3. `maybe` 是否必须填 category？建议不强制；若必须，`SOP.md:127-128` 示例和历史
   41 条无 category 的落选项需要重新定义。
4. 是否采纳“`selected:true` 带 reason / maybe 带 reason 直接 hard fail”？
   历史数据没有这种情况，收紧是安全的。
5. `--check-plan` 放在 `assemble_digest.py` 还是新增 `scripts/validate_plan.py`？
   建议前者，避免新增业务脚本。
6. `render.py` 是否要从 schema 读分类顺序？建议不改，用测试断言集合一致。
