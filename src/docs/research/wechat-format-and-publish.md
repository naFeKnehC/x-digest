# 每日精选的微信公众号版：格式、版式与发布链路调研

> 调研范围：在现有 `out/<日期>/<日期>.html` 日报之外，额外生成一篇微信公众号图文。
> 约束：不修改仓库已跟踪文件；本文只给设计与链路建议。
> 证据标注：**【官方】**= 微信官方文档明确写出；**【官方·推断】**= 官方文档有相邻事实，但未用一句话直接说明；**【非官方】**= 行业经验/社区资料；**【未证实】**= 当前没有找到官方明确说明。

---

## 0. 结论先行

1. **不要照搬网页。** 现有日报是单页应用：5 个视图切换、分类筛选、`<details>` 折叠、`<template>`、JS、CSS 变量、暗色模式、网格布局。公众号正文会去掉 JS，且不承诺完整 CSS/class 生效；照搬后交互全部消失，同一内容还会因“多视图”重复出现。
2. **“感兴趣”去掉的是栏目，不是数据。** `relevance` 继续留在 digest 里，作为选稿/排序的内部信号；公众号版不生成“感兴趣”栏目、不显示“感兴趣”标签、不用它过滤。推荐在公众号渲染配置里写 `excluded_views: ["interest"]`，不要给每条内容加 `wechat_interest: false` 这种会误导数据语义的字段。
3. **公众号版应是“静态长文”，不是“网页镜像”。** 推荐结构：标题 → 摘要 → 今日导读（3 条）→ 文字目录 → 2~4 个主题节 → 每条“标题 / 摘要 / 为什么值得读 / 来源” → 名词解释 → 结尾声明。
4. **正文 HTML 用“内联样式 + 简单标签”。** 官方只承诺“支持 HTML、去除 JS、图片必须走上传接口”；没有承诺 class、完整 CSS、代码块、脚注、锚点。稳妥集合是 `section / p / strong / em / span / br / a / img / ul / ol / li / blockquote`，全部内联样式，不依赖 class 和外部样式表。
5. **图片必须重新上传。** 正文图只能来自 `media/uploadimg` 返回的 `mmbiz.qpic.cn` URL，单张 jpg/png、<1MB；封面必须是永久素材 `media_id`。X 头像、帖子配图、外部 CDN 图在正文里会被过滤，默认不要用。
6. **自动化的合理上限是“自动建草稿 + 人工发布”。** 草稿失败成本低、可回滚、不触达粉丝；发布公开且可能被原创/平台审核拦截；群发会主动推送、占用每日/每月次数，风险最高。建议只自动建草稿，发布和群发都保留人工确认。
7. **个人主体账号不要指望自动发布。** 2025-07 起个人主体、企业未认证、不支持认证的账号会被回收发布 API 权限；草稿箱 API 仍可用。个人号现实链路是“自动生成 HTML/草稿 → 人工在后台发布”。

---

## 1. 微信图文格式与接口硬限制

### 1.1 新增草稿接口的字段限制

来源：微信官方《新增草稿》  
<https://developers.weixin.qq.com/doc/service/api/draftbox/draftmanage/api_draft_add.html>  
订阅号同文：<https://developers.weixin.qq.com/doc/subscription/api/draftbox/draftmanage/api_draft_add.html>

| 字段 | 限制 | 证据等级 | 对日报的含义 |
|---|---|---|---|
| `title` | 总长度不超过 **32 个字** | **【官方】** | 标题必须重写，不能直接用网页 H1“2026-12-06 值得看” |
| `author` | 总长度不超过 **16 个字** | **【官方】** | 可填公众号名/栏目名，不要塞多人署名 |
| `digest` | 不超过 **120 个字**；仅单图文有摘要；不填默认抓正文前 54 字 | **【官方】** | 需要单独生成 60~100 字摘要，不能依赖自动抓取 |
| `content` | 支持 HTML；必须 **少于 2 万字符、小于 1MB**；会去除 JS；图片 URL 必须来自“上传图文消息内的图片获取 URL”接口，外部图片 URL 会被过滤 | **【官方】** | 网页整页 HTML 不可直接提交；正文图片必须重建 |
| `content_source_url` | 不超过 **1KB**，即“阅读原文”链接 | **【官方】** | 只能放一个主来源/主页链接，不能放多条外链 |
| `thumb_media_id` | 图文消息必填，必须是**永久素材 MediaID** | **【官方】** | 封面要先走 `material/add_material`，不能用正文图 URL 代替 |
| `article_type` | `news`（图文）或 `newspic`（图片消息），默认 `news` | **【官方】** | 日报用 `news` |
| `need_open_comment` / `only_fans_can_comment` | 0/1 开关 | **【官方】** | 建议默认关闭评论，减少运营负担 |

补充：

- 正文长度**下限**、正文图片**张数上限**、代码块/表格/脚注/锚点是否支持：**未找到官方明确说明**。不要编数字。
- “2 万字符”是字符数，不是汉字数；HTML 标签、样式、空白都算。内联样式写得太啰嗦会显著吃掉额度。
- `newspic` 图片消息“最多 20 张、首张为封面”是官方字段说明，但**不适用于 `news` 图文**，不要混用。

### 1.2 正文图片与封面图片

**正文图：上传发表内容中的图片**

来源：<https://developers.weixin.qq.com/doc/service/api/material/permanent/api_uploadimage.html>

| 项目 | 事实 | 证据等级 |
|---|---|---|
| 接口 | `POST https://api.weixin.qq.com/cgi-bin/media/uploadimg?access_token=...` | **【官方】** |
| 格式 | 仅 **jpg/png** | **【官方】** |
| 大小 | 单张必须 **<1MB** | **【官方】** |
| 返回 | `url`，示例为 `http://mmbiz.qpic.cn/...` | **【官方】** |
| 素材库 | 不占公众号素材库 10 万张图片限额 | **【官方】** |

**封面图：上传永久素材**

来源：<https://developers.weixin.qq.com/doc/service/api/material/permanent/api_addmaterial.html>

| 项目 | 事实 | 证据等级 |
|---|---|---|
| 接口 | `POST /cgi-bin/material/add_material?access_token=...&type=image` | **【官方】** |
| 图片格式 | bmp/png/jpeg/jpg/gif | **【官方】** |
| 图片大小 | 10MB | **【官方】** |
| 返回 | `media_id`；图片素材另返回 `url` | **【官方】** |
| URL 使用范围 | 永久图片素材 URL 仅腾讯系域名内可用，腾讯系外会被屏蔽 | **【官方】** |
| 素材上限 | 图文消息素材、图片素材上限 100000；其他类型 1000 | **【官方】** |

**结论：**

- 正文图：先下载/生成到本地，压到 <1MB 的 jpg/png，再 `uploadimg`，用返回 URL 写进 `content`。
- 封面：单独上传永久素材拿 `media_id`，不要拿正文图 URL 当封面。
- X 头像、X 帖子图片、任何外部图床：**不要直接写进正文**，会被过滤成裂图。

### 1.3 发布接口与账号权限

来源：

- 发布能力总览：<https://developers.weixin.qq.com/doc/service/guide/product/publish.html>
- 发布草稿：<https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_submit.html>
- 发布状态查询：<https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_get.html>

| 项目 | 事实 | 证据等级 |
|---|---|---|
| 接口 | `POST /cgi-bin/freepublish/submit`，参数 `media_id` | **【官方】** |
| 返回 | `publish_id`；提交成功只代表任务提交成功 | **【官方】** |
| 异步结果 | 通过 `PUBLISHJOBFINISH` 事件或状态查询获取；可能原创失败、平台审核不通过 | **【官方】** |
| 账号范围 | 服务号可调用；公众号“仅认证”可调用 | **【官方】** |
| 权限回收 | 2025-07 起，个人主体、企业未认证、不支持认证账号被回收发布 API 权限 | **【官方】** |
| 草稿箱 | 草稿箱 API 不受上述发布权限回收影响（公众号/服务号适用范围均为可调用） | **【官方】** |

关键区别：

- **草稿**：只进后台草稿箱，不公开、不推送、不占群发次数。
- **发布**：把草稿发表到公众号，公开可见；官方没有把它描述成群发，也没有说它占群发次数。**【官方·推断】** 发布与群发是两套能力；上线前仍建议用测试号验证“发布是否出现在历史消息/是否推送”。
- **群发**：主动推送给粉丝，占用每日/每月群发次数，原创校验更严格。**【官方】**

### 1.4 access_token、IP 白名单与频率

来源：

- 获取接口调用凭据：<https://developers.weixin.qq.com/doc/service/api/base/api_getaccesstoken.html>
- 稳定版凭据：<https://developers.weixin.qq.com/doc/service/api/base/api_getstableaccesstoken.html>
- token 使用说明：<https://developers.weixin.qq.com/doc/oplatform/developers/dev/AccessToken.html>
- 接口调用额度：<https://developers.weixin.qq.com/doc/service/guide/dev/api/limit.html>

| 项目 | 事实 | 证据等级 |
|---|---|---|
| 有效期 | 7200 秒 | **【官方】** |
| 重复获取 | 会让上一个 token 失效 | **【官方】** |
| 建议 | 中控服务器统一获取/刷新，其他服务只读缓存 | **【官方】** |
| 稳定版 | `POST /cgi-bin/stable_token`，普通模式有效期内重复调用不更新 token | **【官方】** |
| IP 白名单 | 调用 IP 不在白名单返回 `40164 invalid ip not in whitelist` | **【官方】** |
| 新账号限额 | 获取 token 2000/日；新增草稿 1000/日；发布 100/日；发布状态查询 100/日 | **【官方】** |
| 群发限额 | 每分钟 60 次请求；认证公众号每天可成功群发 1 次；服务号每月 4 条 | **【官方】** |

**工程含义：**

- 不要每次构建都 `getAccessToken`；用 `stable_token` 普通模式 + 本地/Redis 缓存 + 过期前刷新。
- 多台机器/多个 CI Runner 共用同一个公众号时，必须只有一个刷新者；否则会互相把 token 刷失效，报 `40001`。
- 动态出口 IP（Serverless、家用宽带、GitHub Actions）会被 `40164` 拦截。需要固定 NAT 网关/固定公网 IP 的服务器。
- 每天一篇日报远低于草稿 1000/日、发布 100/日的限额；真正稀缺的是群发次数。

### 1.5 群发与预览

来源：

- 群发能力说明：<https://developers.weixin.qq.com/doc/subscription/guide/product/message/Batch_Sends.html>
- 按标签群发：<https://developers.weixin.qq.com/doc/subscription/api/notify/message/api_sendall.html>
- 预览消息：<https://developers.weixin.qq.com/doc/service/api/notify/message/api_preview.html>

| 项目 | 事实 | 证据等级 |
|---|---|---|
| 群发内容来源 | 群发/预览的 `mpnews` 应使用“草稿箱/新建草稿”得到的 `media_id` | **【官方】** |
| 原创校验 | 群发前会与原创库比对；命中且禁止转载则不能群发 | **【官方】** |
| 群发保护 | 开启 API 群发保护的账号，群发全部用户需管理员确认；拒绝或 30 分钟无响应则失败 | **【官方】** |
| 预览 | 可发给指定 openid 或微信号，手机端看样式；指定微信号预览每日 100 次 | **【官方】** |
| 群发账号范围 | `mass/sendall` 公众号/服务号均“仅认证” | **【官方】** |

**结论：** 预览是发布前最值得自动化的一步；群发不是。

---

## 2. 为什么不能直接照搬网页结构

现有 `scripts/render.py` 的页面不是“文章”，而是“阅读器”：

| 网页能力 | 公众号正文的现实 | 后果 |
|---|---|---|
| 5 个视图 tab（感兴趣/必看/全部/可能有价值/已排除） | 没有 JS，tab 不能切换 | 只有第一个视图可见，其余内容丢失或全部堆叠 |
| 同一内容出现在多个视图 | 公众号没有“视图”概念 | 内容重复，读者困惑 |
| 分类筛选条 | 没有 JS | 筛选按钮变成死按钮 |
| `<details>/<summary>` 折叠 | 公众号编辑器是否保留不确定 **【未证实】** | 可能全部展开、样式错乱，或折叠失效 |
| `<template>` + JS 延迟渲染 | JS 被官方明确去除 | 模板内容不显示 |
| CSS 变量、暗色模式、grid/flex | 官方不承诺完整 CSS/class | 布局塌陷，字号/间距失控 |
| 粘性头部、滚动锚点 | 公众号正文是流式文档 | 锚点跳转不可用 |
| X 头像 `<img src="...">` | 外部图片 URL 会被过滤 **【官方】** | 全部裂图 |
| “已排除”视图 | 公众号不应暴露落选内容 | 合规/观感风险 |

**直接照搬的典型故障：**

1. 打开文章只看到“感兴趣”第一屏，后面的“必看/全部”根本不存在。
2. 头像全部裂图，卡片只剩文字和空白框。
3. 折叠全部展开，25 条内容变成一篇没有层级的超长文。
4. 深色背景/浅色文字在公众号暗色模式下对比度失控。
5. 同一内容在“感兴趣”和“必看”重复，读者以为发了两条。

**正确做法：** 公众号版是**另一次编排**，不是网页的 CSS 降级。网页继续负责浏览/筛选；公众号负责“今天最值得读的 8~12 条”的线性叙事。

---

## 3. 推荐版式

### 3.1 方案 A：完整版“今日精选”（推荐作为默认）

适合：每天一篇、希望建立栏目感；阅读时长 8~12 分钟。

```text
标题（≤32 字）
  12月6日 AI 精选：后量子落地与 Agent 基建

摘要（60~100 字，≤120）
  后量子从传闻进入工程落地；AI 写代码变便宜后，瓶颈转向 agent 基建；
  算力紧缺从 GPU 扩散到互联配套。今天 9 条，建议先读前 3 条。

开头导读（3 条，每条 1 行，总 120~180 字）
  今天先看这三件事：
  01 后量子：联合声明、交易所迁移、agent 自动改代码同一天发生
  02 Agent 基建：快手“柯南”把排障经验沉淀成可调用工具
  03 算力：大块 GPU 在涨、小块在跌，紧缺扩散到光 DSP

目录（纯文字，不做锚点）
  01 后量子：从联合声明到工程迁移
  02 量子恐慌下的治理与定价
  03 算力紧缺从芯片扩散到配套
  04 编码工具与技巧
  05 今日速览

节 1：后量子：从联合声明到工程迁移
  节导语（80~120 字，改写 groups[].summary）

  01  OpenAI 与 Anthropic 罕见联合声明
      摘要（180~260 字，事实优先，保留数字/主体/时间）
      为什么值得读（40~80 字）
      来源：@OpenAI、@AnthropicAI、@dani_avila7

  02  Grok Build 上线后量子迁移工具
      ...

节 2：...

今日速览（6~10 条，每条 1~2 行）
  · 快手“柯南”：根因直接采纳率从约 30% 提到 80% 以上（@xiaogaifun、@dotey）
  · 一个网页控制六款安卓手机（@GCSA_COM、@Pluvio9yte）

名词解释（集中放文末，5~8 个）
  hook：在固定时机自动执行的脚本……

结尾
  本期由 AI 辅助整理，经人工编辑；观点归原作者，不构成投资建议。
  原文链接见“阅读原文”；转载请注明来源。
```

**取舍：**

- 优点：信息完整、栏目感强、适合收藏/转发；与现有 `groups` 结构天然对应。
- 缺点：写作/校对成本高；每天 25 条全写会过长，必须限制在 8~12 条主条目 + 速览。
- 建议：主条目只取 `must` + `watch`，`maybe` 不进正文；每个 group 最多 3 条，超过降为速览。

### 3.2 方案 B：轻量版“5 条必看 + 速览”（备选，适合日更压力大）

```text
标题
  12月6日 AI 精选：今天先读这 5 条

摘要（60~90 字）
  后量子进入工程落地，Agent 基建成为新瓶颈，算力价格继续分化。

今日导读（3 条，每条 1 行）

必看 5 条（每条 120~180 字）
  01 标题
      两句话讲清事实 + 一句“为什么值得读”
      来源：@handle

速览 8~10 条（每条 1 行）

结尾声明
```

**取舍：**

- 优点：写作快、阅读 5 分钟、适合每天群发；审核风险面更小。
- 缺点：信息密度低，长期难形成栏目资产；适合作为“日报”，完整版作为“周精选”。
- 建议：如果账号是服务号（每月只能群发 4 次），用轻量版做每周推送；完整版只“发布”不群发。

### 3.3 标题与摘要写法

**标题（≤32 字）：**

- 结构：`日期 + 领域 + 冒号 + 当天主线`。
- 例：`12月6日 AI 精选：后量子落地与 Agent 基建`（22 字）。
- 不要用网页标题“2026-12-06 值得看”（太泛、没有信息量）。
- 不要堆 3 个以上专有名词；公众号标题在信息流里会被截断。

**摘要（≤120 字，建议 60~100）：**

- 只写“今天有什么 + 为什么值得看”，不写目录。
- 保留 1~2 个数字，增强可信度。
- 不要用“震惊/必看/炸裂”等诱导词，降低审核与观感风险。

**开头导读：**

- 直接复用 `digest.brief` 的 3 条，但每条压缩到 1 行（≤60 字）。
- 不要复制网页的 3 段长句；公众号首屏空间更贵。

---

## 4. 微信编辑器对 HTML 的兼容策略

### 4.1 官方确定的部分

- 草稿 `content` **支持 HTML**，会**去除 JS**，正文图片 URL 必须来自 `uploadimg` 接口，外部图片 URL 会被过滤。**【官方】**
- 平台提供“MP 编辑器 JSAPI”，其中 `mp_editor_set_content` 接收富文本 HTML，`mp_editor_insert_html` 插入 HTML。说明编辑器接受富文本 HTML，但**不等于**承诺任意 CSS/class/JS 可用。**【官方】**
  来源：<https://developers.weixin.qq.com/doc/service/guide/product/mp_editor_jsapi.html>
- 旧版“上传图文消息素材”文档曾写：“具备微信支付权限的公众号，可以使用 a 标签，其他公众号不能使用。”这是旧接口文档，可能已过时，但说明**正文 a 标签存在账号差异**。**【官方（历史文档）】**
  来源：<https://developers.weixin.qq.com/doc/service/api/notify/message/api_uploadnewsmsg.html>

### 4.2 官方没有明确说明的部分

以下均**未找到官方明确说明**，不要写成确定能力：

- 正文支持的 HTML 标签白名单；
- `class` 是否保留、`<style>` 是否生效；
- `flex/grid/position/sticky` 等 CSS 的兼容范围；
- `<pre><code>` 代码块、表格、脚注、页内锚点；
- 正文字数下限、正文图片张数上限；
- 外链是否可点击、是否所有账号都能用 `<a>`。

### 4.3 推荐的安全子集

**标签：**

```text
section  p  strong  em  span  br  a  img  ul  ol  li  blockquote
```

**不要用：**

```text
script  iframe  video  audio  canvas  svg  form  input  button
style   link   template  details  summary
```

**样式原则：**

- 全部**内联 style**，不写 class，不依赖 `<style>`。
- 宽度用 `100%`，不用固定 px 宽；不用 `vw/vh`。
- 字号：正文 15~17px；行高 1.75~1.9；标题 20~24px。
- 颜色：正文 `#333`/`#3f3f3f`，次要 `#666`/`#888`；强调色只保留 1 个。
- 不要用纯黑背景 + 纯白文字；公众号暗色模式可能二次反色。
- 不要用 `position: fixed/sticky`；不要用负 margin 做视觉偏移。
- 段落间距用 `margin: 0 0 14px`，不要依赖 `gap`。

**推荐片段：**

```html
<section style="font-size:16px;line-height:1.8;color:#333;letter-spacing:.02em;">
  <p style="margin:0 0 10px;font-size:20px;font-weight:700;color:#111;">
    01 OpenAI 与 Anthropic 罕见联合声明
  </p>
  <p style="margin:0 0 12px;">
    OpenAI 和 Anthropic 在同一分钟发布联合声明，称在密码学上取得“近期进展”，
    但正文只有链接、没有技术细节。
  </p>
  <p style="margin:0 0 12px;padding:10px 12px;background:#f6f6f4;border-left:3px solid #c96442;color:#444;">
    <strong>为什么值得读：</strong>这是传闻之后唯一的一手官方表态；
    注意它没有确认任何具体攻击。
  </p>
  <p style="margin:0;font-size:13px;color:#888;">
    来源：@OpenAI、@AnthropicAI、@dani_avila7
  </p>
</section>
```

### 4.4 图片、外链、代码块、脚注、锚点的具体建议

| 元素 | 建议 | 依据 |
|---|---|---|
| 正文图 | 默认不放；要放就下载到本地、压到 <1MB jpg/png、`uploadimg` 后使用返回 URL | **【官方】** |
| 封面 | 单独上传永久素材拿 `media_id`；不要用正文图 URL | **【官方】** |
| X 头像 | 不要用；改为文字 `@handle` | 外部图片会被过滤 **【官方】**；版权风险 |
| 帖子配图 | 默认不用；确需使用先确认授权，并重新上传 | 外部图片过滤 **【官方】**；版权 |
| 正文外链 | 不依赖可点击；来源用纯文本 `@handle`，主链接放“阅读原文” | a 标签存在账号差异 **【官方（历史）】**；外链可点击性**未证实** |
| “阅读原文” | 只放 1 个主来源/公众号主页/当日网页日报 | `content_source_url` 单值、≤1KB **【官方】** |
| 其他公众号文章 | 可插入已群发文章链接 | **【官方】** |
| 代码块 | 不建议用 `<pre><code>`；短代码用行内 `code` 样式，长代码改截图或链接 | 官方未说明 **【未证实】** |
| 表格 | 不建议用复杂表格；改用“标签：值”列表 | 官方未说明，手机窄屏易溢出 **【未证实】** |
| 引用 | 用带左边框的 `section` 模拟，不用 `<blockquote>` 赌兼容 | 官方未说明 **【未证实】** |
| 脚注 | 不用脚注语法；改为文末“注释/来源”列表 | 官方未说明 **【未证实】** |
| 锚点目录 | 不做页内跳转；目录只做文字索引 | 官方未说明 **【未证实】** |

---

## 5. 自动发布链路

### 5.1 能力边界

| 能力 | 接口 | 能自动做什么 | 不能/不该自动做什么 | 证据 |
|---|---|---|---|---|
| 正文图 | `POST /cgi-bin/media/uploadimg` | 上传 jpg/png、拿 `mmbiz.qpic.cn` URL | 传 gif/大图；用外部图 URL | **【官方】** |
| 封面 | `POST /cgi-bin/material/add_material?type=image` | 上传永久素材、拿 `media_id` | 用临时素材/正文图 URL 当封面 | **【官方】** |
| 草稿 | `POST /cgi-bin/draft/add` | 建草稿、拿到 `media_id` | 保证排版最终效果；保证审核通过 | **【官方】** |
| 草稿管理 | `draft/get`、`draft/batchget`、`draft/update`、`draft/delete` | 查询/更新/删除草稿 | 用草稿 API 直接推送粉丝 | **【官方】** |
| 发布 | `POST /cgi-bin/freepublish/submit` | 提交发布任务、拿 `publish_id` | 保证发布完成；绕过原创/平台审核 | **【官方】** |
| 发布结果 | `freepublish/get`、`PUBLISHJOBFINISH` 事件 | 查询状态、拿 `article_url` | 同步返回最终结果 | **【官方】** |
| 群发 | `mass/sendall` / `mass/send` | 认证账号群发/按标签群发 | 个人号/未认证号；无限次推送 | **【官方】** |
| 预览 | `mass/preview` | 发给指定 openid/微信号看样式 | 替代真实发布 | **【官方】** |

### 5.2 推荐链路（最小可行）

```text
digest.json
  → 生成公众号内容模型（标题/摘要/导读/分节/条目）
  → 渲染公众号专用 HTML（内联样式，无 JS/class）
  → 本地校验：标题≤32、摘要≤120、正文<2万字符/<1MB
  → 上传正文图（如有）→ 得到 mmbiz URL
  → 上传封面 → 得到永久 media_id
  → draft/add 或 draft/update
  → 通知人工（飞书/企微/邮件）：草稿已就绪，附后台链接
  → 人工在公众号后台/手机预览
  → 人工点“发布”（可选：人工点“群发”）
```

**关键设计：**

- **幂等**：草稿没有天然幂等键。本地保存 `date -> draft_media_id`；同一天重跑用 `draft/update`，不要反复 `draft/add`。
- **状态机**：`generated → uploaded → draft_created → reviewed → published → mass_sent`；每一步落盘，失败可重试。
- **失败隔离**：图片上传失败不要阻止草稿生成；可以先建无图草稿，人工补图。
- **人工闸门**：`publish` 和 `mass_send` 必须是独立命令，默认不执行；需要显式 `--yes`/人工按钮。
- **预览优先**：发布前至少一次手机预览；公众号排版问题在电脑后台看不出来。

### 5.3 自动建草稿 vs 自动发布 vs 自动群发

| 维度 | 自动建草稿 | 自动发布 | 自动群发 |
|---|---|---|---|
| 是否触达粉丝 | 否 | 公开可见，通常不主动推送 **【官方·推断】** | 主动推送 |
| 是否占用群发次数 | 否 | 官方未说占用 **【官方·推断】** | 是，严格限额 |
| 可回滚性 | 高，可改/删草稿 | 低，公开后影响已产生 | 最低，通知无法收回 |
| 审核风险 | 低（草稿不审） | 中，原创/平台审核可能失败 | 高，原创校验 + 群发保护 + 内容审核 |
| 失败成本 | 低 | 中 | 高 |
| 建议 | **自动** | **人工确认后自动** | **永远人工** |

### 5.4 常见失败与排查

| 现象/错误码 | 原因 | 处理 | 证据 |
|---|---|---|---|
| `40164 invalid ip not in whitelist` | 出口 IP 不在白名单 | 在公众平台配置固定出口 IP | **【官方】** |
| `40001 invalid credential` | token 被其他进程刷新失效 | 单点刷新 + 缓存；不要并发 get | **【官方】** |
| `42001 access_token expired` | token 过期 | 提前刷新，失败重取一次 | **【官方】** |
| `45009 api freq out of limit` | 日限额 | 查后台配额；减少无效重试 | **【官方】** |
| `45011` 分钟级限频 | 调用太频繁 | 退避重试 | **【官方】** |
| `48001 api unauthorized` | 账号未获接口权限 | 确认认证/权限集 | **【官方】** |
| `53503` 草稿未通过发布检查 | 草稿字段/内容不完整 | 检查标题/封面/正文 | **【官方】** |
| `53504` 需前往官网使用草稿 | 草稿状态特殊 | 人工去后台处理 | **【官方】** |
| `53505` 请手动保存后再发表 | 草稿需人工保存 | 人工打开草稿保存 | **【官方】** |
| `40005 invalid file type` | 正文图格式不对 | 只传 jpg/png | **【官方】** |
| `40009 invalid image size` | 正文图过大 | 压到 <1MB | **【官方】** |
| 正文图片裂图 | 用了外部 URL | 全部走 `uploadimg` | **【官方】** |
| 封面报错 | `thumb_media_id` 不是永久素材 | 先 `add_material` | **【官方】** |
| 发布后原创失败 | 命中原创库/声明原创不通过 | 改转载/去掉原创声明/联系作者 | **【官方】** |
| 群发失败 `err(20001)` 等 | 内容审核（政治/社会/欺诈等） | 人工复核内容 | **【官方】** |

### 5.5 账号矩阵与可行性

| 账号类型 | 草稿 API | 发布 API | 群发 API | 现实建议 |
|---|---|---|---|---|
| 个人主体订阅号 | 可用 **【官方】** | 2025-07 起被回收 **【官方】** | 仅认证，个人号通常不可用 **【官方】** | 自动生成 HTML/草稿，人工后台发布 |
| 企业未认证订阅号 | 可用 **【官方】** | 被回收 **【官方】** | 不可用 **【官方】** | 同上 |
| 企业认证订阅号 | 可用 **【官方】** | 可用 **【官方】** | 可用，每天 1 次 **【官方】** | 自动草稿 + 人工发布；群发人工 |
| 认证服务号 | 可用 **【官方】** | 可用 **【官方】** | 可用，每月 4 条 **【官方】** | 自动草稿 + 人工发布；群发按周/月 |

---

## 6. 合规与内容风险

> 以下是内容产品层面的风险提示，不构成法律意见。平台规则会变，上线前以公众号后台最新规则为准。

### 6.1 转载/引用 X 内容

- X 的用户内容版权归原作者；X 服务条款允许平台展示/分发，但不等于授权第三方全文转载。**【非官方·一般版权原则】**
  参考：<https://x.com/en/tos>
- 建议：**短引用 + 署名 + 原文链接**；不整段翻译、不整篇搬运、不把他人内容声明为原创。
- 大段翻译属于演绎作品，风险高于短引用；如果需要长译，先取得作者授权。**【非官方·一般版权原则】**
- 公众号群发有原创校验；即使你只是“整理”，也可能被判为转载。**【官方】**

### 6.2 头像与图片版权

- X 头像、帖子配图归原作者/权利人；不要默认“公开可见=可商用”。**【非官方·一般版权原则】**
- 公众号正文外部图片会被过滤，技术上也不适合直接用。**【官方】**
- 建议：默认**不用头像、不用帖子配图**；用文字 `@handle` 替代。要用图，使用自有素材、明确授权素材或 CC0，并在图注保留来源。
- 封面如果使用他人图片，同样有版权风险；建议用自有品牌模板/纯色排版。

### 6.3 外部链接

- 正文外链的可点击性没有官方统一承诺；旧文档还提到 a 标签与微信支付权限有关。**【官方（历史文档）】**
- “阅读原文”只能放一个 URL（`content_source_url` 单值、≤1KB）。**【官方】**
- 建议：正文只放纯文本来源；主来源放“阅读原文”；不要用短链跳转/中间页绕过外链限制。**【非官方·平台运营经验】**

### 6.4 时政、金融、加密内容

- 公众号群发/发布有平台审核；群发失败原因包括“涉嫌政治”“涉嫌欺诈”“涉嫌互推”等。**【官方】**
- 金融/加密内容容易触及荐股、投资建议、诱导交易等高风险区；没有相应资质不要做个股/币种推荐。**【非官方·监管常识】**
- 建议在模板固定：
  - “本文仅整理公开信息，不构成投资建议。”
  - “市场有风险，决策请独立判断。”
  - 避免“必涨/抄底/财富自由/稳赚”等诱导性表述。
- 时政类条目：只引用官方信源，不做推测性解读；无法确认的传闻不进入公众号版。

### 6.5 原创声明

- 群发接口会做原创校验；发布也可能因原创声明失败。**【官方】**
- 聚合、翻译、编译内容通常不满足“原创”条件；不要为了流量强行声明原创。**【非官方·平台规则经验】**
- 建议：不声明原创，或只对“自有分析文字”声明；文末注明“整理/编译自 X”。

### 6.6 AI 生成内容标识

- 法规依据：国家网信办等四部门《人工智能生成合成内容标识办法》，2025-09-01 施行，要求对 AI 生成合成内容进行显式标识。**【官方·法规】**
  参考：<https://www.cac.gov.cn/>（具体文件页未在当前网络核验 URL）
- 公众号平台是否有专门的“AI 生成”勾选项/字段：**未找到官方明确说明**。**【未证实】**
- 建议模板固定：
  - 文首或文末显著位置：“本文由 AI 辅助整理，经人工编辑。”
  - 结尾：“观点归原作者；AI 可能存在误读，请以原文为准。”
  - 如果平台后台出现“AI 生成”声明选项，按平台要求勾选。

### 6.7 建议固定写进模板的提示

```text
本文由 AI 辅助整理，经人工编辑；观点归原作者，不构成投资建议。
市场有风险，决策请独立判断。
原文链接见“阅读原文”；转载请注明来源。
```

---

## 7. 公众号版内容模型

### 7.1 总体结构

```jsonc
{
  "schema_version": "1",
  "channel": "wechat",
  "date": "2026-12-06",
  "meta": {
    "title": "12月6日 AI 精选：后量子落地与 Agent 基建", // ≤32 字，新生成
    "digest": "……",                                    // ≤120 字，新生成
    "author": "AI 精选",                                // ≤16 字
    "cover_media_id": "PERMANENT_MEDIA_ID",
    "source_url": "https://……",                        // 阅读原文，≤1KB
    "ai_disclosure": "本文由 AI 辅助整理，经人工编辑。"
  },
  "intro": {
    "lead": "今天最值得关注的两条线：……",              // 新生成，≤80 字
    "briefs": ["……", "……", "……"],                    // 来自 digest.brief，压缩为 3 行
    "toc": [
      { "no": "01", "name": "后量子：从联合声明到工程迁移" }
    ]
  },
  "sections": [
    {
      "kind": "group",                                  // group | category | roundup
      "name": "后量子：从联合声明到工程迁移",
      "summary": "……",                                  // 来自 groups[].summary，压缩
      "items": [
        {
          "no": "01",
          "title": "OpenAI 与 Anthropic 罕见联合声明",
          "summary": "……",                              // 180~260 字，新生成/压缩
          "why": "……",                                  // 40~80 字
          "tier_label": "必看",                         // must→必看，watch→观察
          "source_line": "@OpenAI、@AnthropicAI、@dani_avila7",
          "primary_url": "https://x.com/...",
          "terms": [
            { "term": "后量子", "explain": "……" }
          ]
        }
      ]
    }
  ],
  "terms": [
    { "term": "hook", "explain": "……" }
  ],
  "footer": {
    "disclaimer": "本文由 AI 辅助整理，经人工编辑；观点归原作者，不构成投资建议。",
    "copyright": "来源：X，版权归原作者。"
  }
}
```

### 7.2 digest 字段映射

| digest 字段 | 公众号版字段 | 用法 | 是否新生成 |
|---|---|---|---|
| `date` | `meta.date` | 标题、页脚 | 否 |
| `brief` | `intro.briefs` | 3 条导读；每条压缩到 ≤60 字 | 压缩/改写 |
| `groups[].name` | `sections[].name` | 主题节标题 | 可微调 |
| `groups[].summary` | `sections[].summary` | 节导语；压缩到 80~120 字 | 压缩 |
| `groups[].item_ids` | `sections[].items` | 决定分节与顺序 | 否 |
| `items[].title` | `items[].title` | 条目标题 | 可改写 |
| `items[].summary` | `items[].summary` | 条目正文；压到 180~260 字 | 压缩/改写 |
| `items[].why` | `items[].why` | “为什么值得读”；≤80 字 | 压缩 |
| `items[].tier` | `items[].tier_label` | `must→必看`、`watch→观察`；`maybe` 不进正文 | 映射 |
| `items[].category` | `sections[].kind=category` 或速览分组 | 无 group 的条目按分类归节 | 否 |
| `items[].relevance` | **不输出** | 仅内部选稿/排序信号；不生成“感兴趣”栏目 | 否 |
| `items[].translations` | `items[].summary` 的素材 | 用于生成中文摘要；不全文贴译文 | 压缩 |
| `items[].terms` | `terms` / `items[].terms` | 集中放文末，减少打断 | 否 |
| `items[].post_ids` | `source_line` | 只列作者 handle，不列全部帖子 | 聚合 |
| `items[].selected` | 是否进入正文 | `false` 不进；`true` 进 | 否 |
| `items[].root_post_ids` | `primary_url` | 选第一个根帖作为“阅读原文”主链接 | 否 |

### 7.3 哪些字段用、哪些不用

**用：**

- `brief`：导读素材。
- `groups`：分节骨架。
- `items.title/summary/why/tier/category/terms`：正文主体。
- `translations`：中文摘要的素材。
- `root_post_ids[0].url`：主来源链接。

**不用/降级：**

- `relevance`：不输出为栏目/标签；保留在 digest。
- `post_ids` 全量：不逐条列 URL，只列作者。
- `translations` 全文：不整段贴，避免版权和长度问题。
- `selected=false` / `maybe`：不进正文；可选择性放“今日速览”一行，默认不放。
- 网页的 `views`、`tabs`、`category filter`、`excluded`：不进入公众号模型。

**需要新生成：**

- `meta.title`（≤32 字）
- `meta.digest`（≤120 字，建议 60~100）
- `intro.lead`（≤80 字）
- `sections[].summary` 的压缩版（如果原 group summary 太长）
- `items[].summary` 的公众号压缩版（180~260 字）
- `items[].why` 的压缩版（≤80 字）
- `source_line`（作者 handle 聚合）
- `footer` 固定声明

### 7.4 如何标记“不进入感兴趣栏目”

**推荐：在渲染配置层标记，不在 item 上标记。**

```jsonc
{
  "wechat": {
    "enabled": true,
    "excluded_views": ["interest"],   // 公众号不生成“感兴趣”栏目
    "sections": "groups_then_category",
    "include_tiers": ["must", "watch"],
    "max_main_items": 12,
    "max_items_per_group": 3,
    "include_maybe": false
  }
}
```

理由：

- `relevance: "high"` 是**内容属性**，不是**版式栏目**。一条内容仍然可以是高相关，只是公众号不设“感兴趣”这个栏目。
- 如果给 item 加 `wechat_interest: false`，会让人误以为这条内容“不相关”，后续复用时容易丢数据。
- 渲染器不读 `relevance` 即可；网页端如果产品要求去掉 tab，也只删 `views.mine` 和 tab 按钮，**不要删除 digest 里的 `relevance` 字段**。

如果必须在数据层留痕，建议加在文章级：

```jsonc
{
  "wechat": {
    "omit_sections": ["interest"],
    "reason": "公众号版不设该栏目；relevance 仍保留用于选稿"
  }
}
```

不要逐条标记。

### 7.5 分节规则

1. 先按 `groups` 分节；每个 group 最多 3 条主条目。
2. 没有 group 的入选条目，按 `category` 合并为节；每节最多 4 条。
3. 主条目总数控制在 8~12 条；超出部分进“今日速览”，每条 1~2 行。
4. `tier=must` 优先；`watch` 次之；`maybe` 默认不进。
5. 同一 group 内如果观点相反，保留双方，但条目标题要标出“支持/反对”或“看多/看空”，避免读者误读。
6. 加密/市场类内容单独成节，方便加风险提示；不要和纯技术内容混在一节。

---

## 8. 落地建议

### 8.1 分阶段

**阶段 1：只生成，不发布（1~2 天）**

- 新增 `wechat` 渲染器：读 digest，输出公众号专用 HTML + 内容模型 JSON。
- 本地校验：标题≤32、摘要≤120、正文<2 万字符/<1MB、无外部图片、无 `<script>/<style>`。
- 人工复制 HTML 到公众号后台，预览、发布。
- 价值：先验证版式和内容质量，不碰 API 权限。

**阶段 2：自动建草稿（1 周）**

- 加 `uploadimg`、`add_material`、`draft/add`。
- 固定出口 IP；`stable_token` 缓存；草稿幂等（同日 update）。
- 建完草稿发通知，人工预览后发布。
- 价值：省去复制粘贴，仍保留人工闸门。

**阶段 3：人工确认后自动发布（可选）**

- 加 `freepublish/submit` + `freepublish/get`/事件。
- 只在人工点击“确认发布”后调用；失败自动告警。
- 群发仍然人工。

### 8.2 不建议做的事

- 不要自动群发。群发不可撤回、占次数、触发原创校验和群发保护。
- 不要用个人主体账号做自动发布。发布 API 已被回收。
- 不要直接把网页 HTML 提交草稿。标签/样式/图片都会出问题。
- 不要用 X 头像和帖子配图做正文图。会裂图，也有版权风险。
- 不要为了“完整”把 25 条全塞进公众号。公众号是精选，不是全量归档。
- 不要在正文里堆外链。主链接放“阅读原文”，正文只留 `@handle`。

### 8.3 建议的验收标准

- 标题 ≤32 字；摘要 ≤120 字；正文 <2 万字符且 <1MB。
- 正文无 `<script>`、无 `<style>`、无 class 依赖、无外部图片 URL。
- 手机预览：首屏能看到标题 + 摘要 + 第一条导读；没有横向滚动。
- 每条主条目都有：标题、2~4 句摘要、“为什么值得读”、来源。
- 文末有 AI 标识、版权说明、投资风险提示（如含市场内容）。
- 草稿 media_id 落盘；同一天重跑不新增重复草稿。

---

## 9. 仍需用户确认

1. **账号类型**：订阅号还是服务号？个人主体还是企业主体？是否已认证？
   - 个人/未认证：只能自动建草稿，发布需人工。
   - 认证订阅号：可自动发布，每天 1 次群发。
   - 服务号：每月 4 次群发，适合周更推送。
2. **目标是“发布”还是“群发”**？
   - 发布：不主动推送，适合日更。
   - 群发：主动推送，占次数，建议每周 1~2 次。
3. **日更还是周更**？
   - 日更建议轻量版 + 自动草稿；周更建议完整版 + 人工群发。
4. **是否接受“正文无图、只有封面”**？
   - 这是版权和稳定性最稳的方案；如果要正文图，需要建立图片来源/授权流程。
5. **是否保留“必看/观察”标签**？
   - 建议保留文字标签，但不做颜色过多的徽章。
6. **市场/加密内容是否进入公众号版**？
   - 这是合规风险最高的部分；建议单独成节 + 固定风险提示，或只放“今日速览”一句话。
7. **AI 标识文案**：是否统一用“本文由 AI 辅助整理，经人工编辑”？平台后台如有 AI 声明选项，是否勾选？

---

## 10. 来源清单与证据等级

### 官方

| 主题 | 链接 |
|---|---|
| 新增草稿（服务号） | <https://developers.weixin.qq.com/doc/service/api/draftbox/draftmanage/api_draft_add.html> |
| 新增草稿（订阅号） | <https://developers.weixin.qq.com/doc/subscription/api/draftbox/draftmanage/api_draft_add.html> |
| 草稿箱总览 | <https://developers.weixin.qq.com/doc/service/guide/product/draft.html> |
| 上传正文图片 | <https://developers.weixin.qq.com/doc/service/api/material/permanent/api_uploadimage.html> |
| 上传永久素材 | <https://developers.weixin.qq.com/doc/service/api/material/permanent/api_addmaterial.html> |
| 素材管理总览 | <https://developers.weixin.qq.com/doc/service/guide/product/asset.html> |
| 发布能力总览 | <https://developers.weixin.qq.com/doc/service/guide/product/publish.html> |
| 发布草稿 | <https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_submit.html> |
| 发布状态查询 | <https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_get.html> |
| 获取 access_token | <https://developers.weixin.qq.com/doc/service/api/base/api_getaccesstoken.html> |
| 稳定版 access_token | <https://developers.weixin.qq.com/doc/service/api/base/api_getstableaccesstoken.html> |
| token 使用说明 | <https://developers.weixin.qq.com/doc/oplatform/developers/dev/AccessToken.html> |
| 接口调用额度 | <https://developers.weixin.qq.com/doc/service/guide/dev/api/limit.html> |
| 群发能力说明 | <https://developers.weixin.qq.com/doc/subscription/guide/product/message/Batch_Sends.html> |
| 按标签群发 | <https://developers.weixin.qq.com/doc/subscription/api/notify/message/api_sendall.html> |
| 预览消息 | <https://developers.weixin.qq.com/doc/service/api/notify/message/api_preview.html> |
| MP 编辑器 JSAPI | <https://developers.weixin.qq.com/doc/service/guide/product/mp_editor_jsapi.html> |
| 旧版上传图文素材（a 标签历史说明） | <https://developers.weixin.qq.com/doc/service/api/notify/message/api_uploadnewsmsg.html> |

### 非官方/法规

| 主题 | 链接 | 说明 |
|---|---|---|
| X 服务条款 | <https://x.com/en/tos> | 平台条款，不是转载授权 |
| AI 生成合成内容标识办法 | <https://www.cac.gov.cn/> | 2025-09-01 施行；具体文件页未在当前网络核验 URL |

### 明确“未找到官方说明”的点

- 正文字数下限；
- 正文图片张数上限（`news` 图文）；
- 代码块 `<pre><code>` 支持；
- 表格、脚注、页内锚点支持；
- class/完整 CSS 的保留规则；
- 正文外链是否所有账号可点击；
- 公众号平台是否有 AI 生成内容专门勾选项。
