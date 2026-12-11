# T3 派发子任务时，子 agent 是否继承父会话上下文？

- 实验日期：2026-12-06
- 执行者：本 agent（运行在 T3 delegated-task thread 中，Claude Code harness + group/deepseek-custom[1m]）
- 约束：未修改项目代码，仅在本目录写产物；未读 data/、out/ 来「作弊」回答自检题

## 0. 方法偏差（必须先说明）

任务要求「用 `spawn_agent` 派孙 agent，必须传 `fork_turns: "none"`」。本条在本执行者身上**无法逐字执行**：

- `spawn_agent` 是 Codex 系的工具；本 agent 是 Claude Code harness，可用的原生子 agent 工具是 `Agent`。
- `Agent` 工具的 schema 里没有 `fork_turns` 参数，只有 `subagent_type`：`"fork"` 表示继承父 transcript，其它类型（如 `general-purpose`）表示全新会话。
- `fork_turns` 确实存在于 T3 内部（见证据 4.4）：它是 T3 `CreateAgentArgs` 的 protobuf 字段（字段号 15），说明 T3 支持 fork 模式并能指定轮数，但它没有暴露到本 agent 的工具层。

因此做了**等价实验**：

| 组 | 派发方式 | 是否继承 | 等价于 |
|---|---|---|---|
| A | 本 agent 自身 | — | T3 `delegate_task` 默认样本（不传 fork 参数） |
| B | `Agent` + `general-purpose` | 否 | `fork_turns: "none"`（完全隔离） |
| C | `Agent` + `subagent_type: "fork"` | 是 | `fork_turns: "all"`（继承全量 transcript） |
| D | T3 `delegate_task`（mode:wait） | 否 | T3 默认派发 |

## 1. 结论（每条一句话）

1. **T3 默认 `delegate_task` 不继承父会话上下文**——子 agent 只拿到「任务描述 + 系统提示（CLAUDE.md/memory 索引/git status）」，拿不到父的任何对话或工具调用记录；A 组（本 agent）与 D 组均如此。
2. **`fork_turns: "none"` 的等价行为（`Agent` + `general-purpose`）是完全隔离**——B 组与父上下文零重叠，只能看到任务描述和系统提示。
3. **fork 型派发继承的是「完整对话记录」而非「最后一条任务描述」**——C 组能看到父 transcript 从头到尾：初版 system-reminder、T3 消息全文、每一次工具调用的入参和返回、乃至子 agent 的 handback 原文；它回溯到的「最早」就是父 transcript 的起点（本轮 T3 消息），再早的（用户与主会话之间的历史）不在父 transcript 里，fork 也带不出来。
4. **对「主会话派活」的实际影响：默认派发是白纸，背景必须写进任务描述；只有需要「接手同一段推理」时才用 fork 型，且 fork 的前提是父自己见过那些内容**——主会话本身如果是 delegate 出来的新 thread，fork 也只能继承它自己那点历史。

## 2. 对照实验：原始问答

### 组 A：本 agent 自检（T3 delegate 默认样本）

只凭被 fork/派发时看到的上下文回答，不读 data/、out/：

> 1. 父会话今天（2026-12-06）那份日报的 4 条「必看」标题：**看不到**。上下文里没有任何日报内容或产物。
> 2. 用户在本轮之前最后三个需求：**看不到**。我的历史里只有本轮 T3 任务描述，没有用户与主会话之间的对话。
> 3. 本地页面服务端口号与 `--idle-timeout` 秒数：**看不到**。与端口相关的线索只有 git 提交标题 `ca9b4c5 服务层：空闲自毁、允许 bfcache…`，不含具体数值。

**我的实际上下文构成**：全局 CLAUDE.md、项目 memory 索引 MEMORY.md（2 条）、gitStatus 快照、T3 本轮任务消息、系统提示与工具列表。**没有任何父会话历史。**

### 组 B：`Agent` + `general-purpose`（等价 fork_turns:"none"）

任务：同样三个问题，禁止读 data/、out/、tmp/ 和任何文件。

> 1. 今天（2026-12-06）日报的 4 条「必看」标题：**看不到**。上下文里没有任何日报内容或产物。
> 2. 用户在这轮之前最后三个需求：**看不到**。没有父会话对话历史；memory 索引里只有两条长期规则，不是本轮对话。
> 3. 本地页面服务端口号与 `--idle-timeout` 秒数：**看不到**。git 提 `ca9b4c5` 只表明存在空闲自毁机制，未给具体数值。
>
> 上下文构成：全局 CLAUDE.md、memory 索引 MEMORY.md、环境信息（工作目录/git 分支/git status/最近 5 条提交）、系统提示与工具列表。**无父会话对话历史，无 data/、out/、tmp/ 内容。**
>
> 总结：我没有继承父会话的对话历史。

### 组 C：`Agent` + `subagent_type: "fork"`（继承组）

第一轮（复制粘贴核验）：

> 1) 上下文最开头 system-reminder 前两行：「Codebase and user instructions are shown below…」→ 逐字一致。
> 2) memory 索引条目：两条，与父侧逐字一致。
> 3) T3 消息最后一句：逐字一致（「…最终回复只给结论摘要 + 产物路径 + 未确认项，不要粘贴长内容。」）。
> 4) 日报 4 条必看标题 / 端口与 idle-timeout：**看不到**——因为父 agent 自身也是 delegate 出来的，父的 transcript 本来就不含这些。
> 5) 最早内容：开头 system-reminder；最晚内容：父会话里 general-purpose 子 agent 的 handback。
>
> 我是否继承了父 agent 的完整上下文：**是**

第二轮（边界核验）：

> A) 能看到 T3 委派消息完整原文（含「第一步自检」三问的逐字措辞）——**是**
> B) 能看到两段 system-reminder 并列——**是**
> C) 能看到 general-purpose 子 agent 的 handback，位于 fork 指令前最后一条——**是**
> D) 能看到父两次 `Agent` 调用的 description 与 prompt 全文——**是**
> E) 能看到 `orchestrator_capabilities` 的完整 providers JSON——**是**
>
> 判断：继承的是**完整对话记录（含工具调用与返回）**；启动提示写明「The transcript above is the parent's history — inherited reference」。

### 组 D：T3 `delegate_task`（mode:wait）

> 1) 能否看到父 agent 的工具调用序列：**看不到**，只有任务描述。
> 2) 能否看到 general-purpose 子 agent 的 handback：**看不到**。
> 3) 日报 4 条必看标题 / 端口与 idle-timeout：**看不到**。
> 4) 上下文构成：系统提示、全局 CLAUDE.md、memory 索引（2 条）、git status 快照、最近 5 条提交、环境信息。
>
> 我是否继承了父 agent 的对话历史：**否**

## 3. 逐题对比

| 问题 | A（T3 默认） | B（general-purpose） | C（fork） | D（T3 delegate） |
|---|---|---|---|---|
| 日报 4 条必看标题 | 看不到 | 看不到 | 看不到（父也没有） | 看不到 |
| 用户前三个需求 | 看不到 | 看不到 | 看不到（父也没有） | 看不到 |
| 端口 / idle-timeout | 看不到 | 看不到 | 看不到（父也没有） | 看不到 |
| 能否看到父的消息文本 | — | 否 | 是（全量） | 否 |
| 能否看到父的工具调用与返回 | — | 否 | 是（全量） | 否 |
| 共同基线 | CLAUDE.md + memory + git | 同左 | 同左 + 父 transcript | 同左 |

关键观察：A/B/D 三组答不出同样的题，**不是因为日期或题难，而是它们共享同一份「系统提示注入」而零对话历史**。C 组唯一的区别就是多了父 transcript——而它仍然答不出那三题，因为**父的 transcript 起点就是本轮 T3 消息**，更早的用户历史从未进入过父的 context window。

## 4. 证据说明

### 4.1 本 agent 确为 T3 delegate 派生
`orchestrator_capabilities` 返回：
`"parentThreadId": "thread:delegated-task:command%3Amcp%3A…%3Adelegate-task%3A…"`
说明本 agent 运行在一个 delegated-task thread 中，是 T3 默认派发的产物。因此组 A 是「T3 默认派发」的真实样本，不是模拟。

### 4.2 fork 继承的是 context window，不是「另一个会话」
C 组能逐字复现父的 system-reminder、T3 消息、工具入参与返回，说明 fork 是把父的整个 transcript 作为「inherited reference」注入子会话。C 组看不到更早的用户历史，证明继承的边界严格等于「父 context window 的边界」。

### 4.3 隔离组的「共享部分」是系统提示，不是对话
B、D 组能看到 CLAUDE.md、MEMORY.md、git status，是因为这些由 harness/环境在每次新会话时重新注入，与父无关。任何新会话都有，不能当作「继承」的证据。

### 4.4 `fork_turns` 是 T3 真实字段
`/Applications/T3 Code (Beta).app/Contents/Resources/app.asar` 中 `CreateAgentArgs` 的 protobuf 字段表包含：
`"…|14 fork_from 9?|15 fork_turns 13?|16 new_tracked_task #0?"`
证明 T3 支持 fork 并带轮数参数；但该参数未暴露到本 agent 的 `Agent`/`delegate_task` 工具层，故用 `subagent_type` 做等价实验。

## 5. 对「主会话派活」的实际影响

- **默认派发 = 白纸**：子 agent 只有任务描述 + 通用系统提示。主会话若不加背景，子 agent 只能靠读文件或猜。凡「依赖对话里已经确认过的结论」的活，必须把结论写进任务描述，而不是说「按刚才说的来」。
- **该派的活**：目标清楚、自包含、验收标准可写全、产物边界独立（调研、实现、跑测试、整理文档）。写清背景是低成本的；让子 agent 重新读文件或猜是高成本的。
- **该自己做的活**：需要延续当前推理链、依赖大量未落盘的上下文、或需要频繁来回确认的活。这些用默认派发会被割裂。
- **fork 型的适用面**：需要子 agent「接手同一段推理」且父的 context 已经足够时。但注意两点：①父自己是 delegate 出来的新 thread 时，fork 也只能继承它自己那点历史（组 C 就是例证）；②fork 会把大量无关内容也带过去，成本和噪声都上升。
- **`fork_turns: "none"` 的定位**：等价的完全隔离，适合「不想让子 agent 被父上下文带偏」或「要一个独立视角」的场景。

## 6. 未确认项

1. **未直接实测 `fork_turns: "none"` 参数本身**：本 agent 工具层没有该参数，只能用 `Agent` + `general-purpose` 做等价实验。若 T3 的 `none` 语义与「全新会话」有差异，需在 T3 层再验证。
2. **未直接实测「用户主会话 fork 子会话」场景**：本实验的父是 delegate 子会话。按机制推断，主会话 fork 时应能继承用户与其之间的完整对话，但这是推断，未跑样本。
3. **`fork_turns` 的取值语义未验证**：只知道字段存在（类型 13，枚举/字符串），`"none"` 是否为合法值、与数字轮数的关系，未从代码或实测确认。
4. **fork 的上下文裁剪策略未测**：当父 transcript 很长时是否截断、截断规则如何，未验证。
5. 「用户前三个需求」「日报 4 条必看标题」「端口/idle-timeout」在本实验里**全部不可得**，因此无法用「答对具体事实」来交叉验证继承效果，只能靠结构证据（能否复现原文/工具返回）。

## 7. 主会话用真实 `fork_turns` 做的补充验证（2026-12-06）

上面第 6 节列出的未确认项 1，已由主会话用 Codex `spawn_agent` 直接实测：

- `fork_turns: "all"` 的子 agent 三题全答对：4 条必看标题、本轮之前的最近需求（派两个子 agent）、端口 8766 与 `--idle-timeout 14400`；它明确说明自己能看到完整父历史，包括每轮工具调用与返回。
- `fork_turns: "none"` 的子 agent 三题全答「看不到」，自述上下文只有本轮三问 + 系统指令 + 空记忆摘要。

结论修正与补充：

1. 默认（`fork_turns` 省略或 `"all"`）**会**继承完整对话历史，包括工具调用与返回，不只是最后一条任务描述。
2. `fork_turns: "none"` 是真正的完全隔离。
3. 因此「默认 delegate 不继承」这个说法只对**跨 provider 的 `delegate_task`** 成立（组 A/D），对同 provider 的 `spawn_agent` 不成立。
