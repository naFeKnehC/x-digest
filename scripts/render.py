#!/usr/bin/env python3
"""渲染层：src/data/structured + src/data/digest → out/<date>/<date>.html|.md。

卡片只展示：头像、发帖人、时间、中文摘要、中文正文（有翻译时）、为什么值得看。
不再重复展示「中文翻译」标签和英文原文。

用法:
  python3 scripts/render.py --date 2026-11-24
  python3 scripts/render.py --date 2026-11-24 --out 2026-11-24-0800
"""
from __future__ import annotations

import argparse
import html
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import item_rules  # noqa: E402

CATEGORY_ORDER = list(item_rules.USER_CATEGORY_ORDER)
# 历史 digest 里的旧分类：只用于重渲染展示，不参与新计划校验
LEGACY_CATEGORY_ORDER = ["模型与能力", "编码工具与技巧", "AI 工作流与自动化",
                         "产品与行业动态", "研究与方法", "市场观察", "人事与组织",
                         "安全", "基建与平台", "AI 官方速览", "工作流与产品"]
TIER_LABEL = {"must": "必看", "watch": "观察", "maybe": "可能有价值"}
NO_TEXT_LANGS = {"zxx", "art", "qst"}
SHORT_POST_MAX = 90     # 短于这个字数就是「一眼能读完」，不给总结只放原文

HTML_STYLE = """
:root{
  --bg:#f7f7f5; --card:#fff; --text:#1a1a18; --muted:#6b6b66;
  --line:#e6e6e1; --accent:#2f5d50; --down:#b4483c;
  --tab:#e9e9e4;
}
@media (prefers-color-scheme: dark){
  :root{ --bg:#141413; --card:#1e1e1c; --text:#ecece8; --muted:#9a9a94;
         --line:#2e2e2b; --accent:#7fc4ac; --down:#e07b6e;
         --tab:#262624; }
}
*{box-sizing:border-box}
body{
  margin:0; background:var(--bg); color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB",
              "Microsoft YaHei",system-ui,sans-serif;
  line-height:1.65; font-size:15px;
}
.wrap{max-width:720px; margin:0 auto; padding:32px 16px 96px}
header h1{font-size:24px; margin:0 0 10px; letter-spacing:-.01em}
.meta{color:var(--muted); font-size:13px; margin-bottom:18px}
.brief{
  font-size:14.5px; margin:0 0 20px; padding:12px 16px;
  border-left:3px solid var(--accent); background:var(--tab);
  border-radius:0 10px 10px 0; opacity:.95;
}
.brief::before{content:"今日导读"; display:block; font-size:12px; letter-spacing:.04em;
  color:var(--accent); font-weight:600; margin-bottom:6px}
.brief-list{list-style:none; margin:0; padding:0}
.brief-list li{position:relative; padding-left:14px; margin:3px 0}
.brief-list li::before{content:"·"; position:absolute; left:1px; top:-1px;
  color:var(--accent); font-weight:700}
.stats{font-size:12.5px; color:var(--muted); margin-top:28px; padding-top:14px;
  border-top:1px solid var(--line)}
.tabs{display:inline-flex; background:var(--tab); border-radius:10px; padding:3px;
      margin-bottom:22px; flex-wrap:wrap; max-width:100%}
.tabs button{
  border:0; background:transparent; color:var(--muted); font:inherit; font-size:13px;
  padding:6px 14px; border-radius:8px; cursor:pointer;
}
.tabs button.on{background:var(--card); color:var(--text); font-weight:600;
  box-shadow:0 1px 2px rgba(0,0,0,.08)}
section.view{display:none}
section.view.on{display:block}
/* 分类筛选条：全局，叠加在五个视图之上；默认「全部分类」= 不筛 */
[hidden]{display:none !important}
.catbar{display:flex; flex-wrap:wrap; gap:6px; margin:0 0 20px}
.catbar button{
  border:1px solid var(--line); background:var(--card); color:var(--muted);
  font:inherit; font-size:12.5px; padding:4px 11px; border-radius:999px; cursor:pointer;
}
.catbar button:hover{border-color:var(--accent); color:var(--accent)}
.catbar button.on{background:var(--accent); border-color:var(--accent); color:#fff}
.catbar button .n{opacity:.65; margin-left:5px}
.tag.cat{color:var(--text); border-color:var(--line)}
.cat-section[hidden]{display:none}
.cat-empty{color:var(--muted); font-size:13.5px; padding:14px 2px}
/* 已在前面 Tab 展示：横线分区，整块置底 */
.seen-sep{display:flex; align-items:center; gap:12px; margin:30px 0 12px;
  color:var(--muted); font-size:12.5px; letter-spacing:.02em}
.seen-sep::before,.seen-sep::after{content:""; flex:1; height:1px; background:var(--line)}
.seen-sep em{font-style:normal; opacity:.75}
.seen-wrap[hidden]{display:none}
/* 分类导航：移动端为右侧抽屉（点右下/右侧「分类」按钮弹出）；宽屏常驻内容右侧空白 */
.catfab{
  position:fixed; z-index:15; right:0; top:50%; transform:translateY(-50%);
  writing-mode:vertical-rl; letter-spacing:.15em;
  border:1px solid var(--line); border-right:0; border-radius:10px 0 0 10px;
  background:var(--card); color:var(--accent); font:inherit; font-size:13px;
  padding:12px 6px; cursor:pointer; box-shadow:-2px 0 8px rgba(0,0,0,.08);
}
.catmask{
  position:fixed; inset:0; z-index:30; background:rgba(0,0,0,.35);
  opacity:0; pointer-events:none; transition:opacity .2s;
}
.catmask.show{opacity:1; pointer-events:auto}
.catnav{
  position:fixed; z-index:40; top:0; right:0; bottom:0;
  width:min(78vw,260px); display:none; flex-direction:column; align-items:stretch;
  gap:8px; padding:16px 14px; overflow:auto;
  background:var(--card); border-left:1px solid var(--line);
  box-shadow:-8px 0 24px rgba(0,0,0,.12);
  transform:translateX(100%); transition:transform .25s ease;
}
.catnav.on{display:flex}
.catnav.open{transform:none}
.catnav-head{display:flex; align-items:center; justify-content:space-between;
  margin-bottom:4px; color:var(--muted); font-size:13px; font-weight:600}
.catnav-x{border:0; background:transparent; color:var(--muted); font-size:20px;
  line-height:1; cursor:pointer; padding:0 4px}
.catnav button{
  border:1px solid var(--line); background:var(--card); color:var(--muted);
  font:inherit; font-size:13px; padding:8px 12px; border-radius:10px; cursor:pointer;
  text-align:left; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
}
.catnav button:hover{border-color:var(--accent); color:var(--accent)}
.catnav button .n{opacity:.6; margin-left:6px}
body.nav-open{overflow:hidden}
@media (min-width:1080px){
  /* 宽屏：收成内容右侧的常驻目录，左对齐一列 */
  .catfab, .catmask{display:none}
  .catnav{
    top:50%; bottom:auto; right:calc((100vw - 720px)/2 - 168px);
    transform:translateY(-50%);
    width:max-content; max-width:none; padding:0; gap:6px; overflow:visible;
    background:none; border:0; box-shadow:none;
  }
  .catnav.open{transform:translateY(-50%)}
  .catnav-head{display:none}
  .catnav button{
    font-size:12px; padding:3px 10px; border-radius:999px;
    box-shadow:0 1px 3px rgba(0,0,0,.07);
  }
}
h2{font-size:14px; font-weight:600; color:var(--muted);
   letter-spacing:.04em; margin:28px 0 10px; padding-bottom:6px;
   border-bottom:1px solid var(--line); scroll-margin-top:16px}
.card{
  background:var(--card); border:1px solid var(--line); border-radius:12px;
  padding:16px 18px; margin-bottom:10px;
}
.card.excluded{opacity:.72}
.card-head{display:flex; align-items:baseline; gap:8px; margin-bottom:8px; flex-wrap:wrap}
.avatar-wrap{position:relative; width:34px; height:34px; flex:none; align-self:center;
  isolation:isolate}
.avatar-wrap img{
  position:relative; z-index:1; display:block; width:34px; height:34px;
  border-radius:50%; object-fit:cover; background:var(--tab);
}
.avatar-wrap .fallback{
  position:absolute; inset:0; border-radius:50%; background:var(--tab);
  color:var(--muted); display:flex; align-items:center; justify-content:center;
  font-size:14px; font-weight:600;
}
.author{font-weight:600; font-size:14px}
.handle{color:var(--muted); font-size:12.5px}
.time{color:var(--muted); font-size:12.5px; margin-left:auto}
.summary{font-size:15.5px; margin:0 0 8px}
.range{color:var(--muted); font-size:12.5px; margin-left:auto}
/* 同作者同主题合并后的时间线 */
.thread{list-style:none; margin:10px 0 12px; padding:0 0 0 14px; border-left:2px solid var(--line)}
.thread li{position:relative; padding:0 0 10px 12px}
.thread li:last-child{padding-bottom:0}
.thread li::before{content:""; position:absolute; left:-19px; top:7px; width:8px; height:8px;
  border-radius:50%; background:var(--card); border:2px solid var(--accent)}
.thread .t{font-variant-numeric:tabular-nums; color:var(--muted); font-size:12.5px; margin-right:8px}
.thread .line{font-size:14px}
.thread .line.lead{font-weight:600}
.thread .line a.src{margin-left:6px}
.thread details.more{margin:4px 0 0}
.thread details.more summary{font-size:12.5px}
.thread details.more .full{font-size:14px}
.tag.thread{color:var(--accent); border-color:var(--accent); border-style:dashed}
.body{font-size:14.5px; margin:0 0 10px; color:var(--text); opacity:.9; white-space:pre-wrap}
details.more{margin:0 0 10px}
details.more summary{
  cursor:pointer; font-size:13px; color:var(--accent); list-style:none;
  padding:2px 0;
}
details.more summary::-webkit-details-marker{display:none}
details.more summary::after{content:" ▾"; opacity:.6}
details.more[open] summary::after{content:" ▴"}
details.more .full{
  font-size:14.5px; margin:8px 0 0; padding:12px 14px; white-space:pre-wrap;
  background:var(--tab); border-radius:10px; opacity:.92;
}
.why{color:var(--muted); font-size:13.5px; margin:0 0 12px}
.why::before{content:"为什么值得看 · "; color:var(--accent); font-weight:600}
.xreason{color:var(--muted); font-size:13px; margin:0 0 10px}
.xreason::before{content:"排除说明 · "; color:var(--down); font-weight:600}
.tags{display:flex; gap:6px; align-items:center; flex-wrap:wrap}
.tag{font-size:11.5px; padding:2px 8px; border-radius:999px; border:1px solid var(--line); color:var(--muted)}
.tag.tier-must{color:#fff; background:var(--accent); border-color:var(--accent)}
.tag.tier-watch{color:var(--accent); border-color:var(--accent)}
.tag.tier-maybe{color:var(--muted); border-color:var(--muted); border-style:dashed}
.tag.mine{color:var(--accent); border-color:var(--accent); background:transparent; font-weight:600}
.tag.event{color:var(--text); border-style:dashed}
a.src{font-size:12.5px; color:var(--accent); text-decoration:none}
a.src:hover{text-decoration:underline}
/* 聚合块：整体总结 + 名词解释 + 各方观点 */
.esummary{font-size:15px; margin:2px 0 10px; padding:10px 14px; background:var(--tab);
  border-radius:10px}
.esummary::before{content:"整体总结 · "; color:var(--accent); font-weight:600; font-size:13px}
.terms{margin:0 0 12px; padding:8px 12px; border:1px solid var(--line);
  border-radius:10px; font-size:13px; line-height:1.75; color:var(--muted)}
.terms summary{cursor:pointer; color:var(--accent); font-weight:600; font-size:12.5px;
  letter-spacing:.02em; list-style:none}
.terms summary::-webkit-details-marker{display:none}
.terms summary::after{content:" ▾"; opacity:.6}
.terms[open] summary::after{content:" ▴"}
.terms .terms-body{margin-top:6px}
.terms p{margin:0}
.terms b{font-weight:600; color:var(--text)}
.event-card{padding-bottom:14px}
.event-card .card-head .author{font-size:15px}
.eview{border-top:1px solid var(--line); padding:11px 0 0; margin-top:11px}
.eview:first-of-type{border-top:0; padding-top:2px; margin-top:0}
.eview-head{display:flex; align-items:center; gap:7px; margin-bottom:5px; flex-wrap:wrap}
.eview-head .avatar-wrap{width:24px; height:24px}
.eview-head .avatar-wrap img{width:24px; height:24px}
.eview-head .name{font-weight:600; font-size:13.5px}
.eview-head .handle{color:var(--muted); font-size:12px}
.eview-head .range{color:var(--muted); font-size:12px; margin-left:auto}
.eview-head .tag, .thread .tag{font-size:11px; padding:1px 6px}
.eview-line{font-size:14.5px; margin:0 0 4px}
.eview .thread{margin:6px 0 2px}
/* 新结构：内容项卡 + 来源帖子列表 + 主题组卡 */
.content-card .sources{margin:4px 0 10px}
/* 来源帖子默认折叠：每张内容项的来源树/紧凑来源都包在原生 details 里，点开再看 */
details.sources-fold, div.sources-plain{
  border:1px solid var(--line); border-radius:10px; padding:8px 12px;
  background:var(--tab); font-size:13.5px;
}
details.sources-fold summary{
  cursor:pointer; color:var(--accent); font-weight:600; font-size:12.5px;
  letter-spacing:.02em; list-style:none;
}
details.sources-fold summary::-webkit-details-marker{display:none}
details.sources-fold summary::after{content:" ▾"; opacity:.6}
details.sources-fold[open] summary::after{content:" ▴"}
details.sources-fold .sources-fold-body{margin-top:6px}
.source{border-top:1px solid var(--line); padding:9px 0 0; margin-top:9px}
.source:first-child{border-top:0; padding-top:2px; margin-top:0}
.source .eview-head{margin-bottom:4px}
.source .eview-line{font-size:13px; margin:0 0 2px}
.source details.more{margin:4px 0 0}
.source a.src{margin-top:2px; display:inline-block}
/* 来源关系树：多根并列、子帖递进缩进、左侧纵向连接线 + 分叉端点，适配深色与手机宽度 */
.src-tree{margin:0}
.src-tree > .src-node + .src-node{margin-top:6px; padding-top:6px; border-top:1px dashed var(--line)}
.src-node{position:relative}
.src-node-body{position:relative; padding:6px 0}
.src-node-body .eview-head{margin-bottom:4px}
.src-node-body .eview-line{font-size:13px; margin:0 0 2px}
.src-node-body details.more{margin:4px 0 0}
.src-node-body a.src{margin-top:2px; display:inline-block}
.src-kids{margin-left:24px; padding-left:16px}
.src-kids > .src-node::before{
  content:""; position:absolute; left:-16px; top:0; bottom:-1px;
  border-left:2px solid var(--line);
}
.src-kids > .src-node:last-child::before{bottom:auto; height:18px}
.src-kids > .src-node > .src-node-body::before{
  content:""; position:absolute; left:-16px; top:16px; width:16px;
  border-top:2px solid var(--line);
}
.src-kids > .src-node > .src-node-body::after{
  content:""; position:absolute; left:-19px; top:13px; width:8px; height:8px;
  border-radius:50%; background:var(--accent);
}
/* 新结构三层：主题组（事件容器）→ 内容项（实底卡）→ 来源帖子（第三层） */
.content-group{
  background:var(--tab); border:1px solid var(--line);
  border-left:4px solid var(--accent); border-radius:12px;
  padding:14px 14px 12px; margin-bottom:10px;
}
.content-group .group-head{
  display:grid; grid-template-columns:auto minmax(0,1fr) auto; align-items:start;
  column-gap:10px; row-gap:4px; margin-bottom:6px;
}
.content-group .group-head .tag{margin-top:2px}
.content-group .group-title{
  min-width:0; overflow-wrap:anywhere; margin:0;
  font-size:17px; font-weight:700; color:var(--accent);
  letter-spacing:-.01em; line-height:1.35;
}
.content-group .group-meta{
  margin-top:3px; color:var(--muted); font-size:12.5px;
  white-space:nowrap;
}
.group-cards{margin-top:10px}
.group-cards .content-card{background:var(--card); margin-bottom:8px}
.group-cards .content-card:last-child{margin-bottom:0}
.item-title{font-size:16.5px; font-weight:700; margin:0 0 6px; line-height:1.35;
  letter-spacing:-.01em}
@media (max-width:480px){
  .content-group{padding:12px 10px 10px}
  .content-group .group-meta{grid-column:2 / -1; margin-top:0}
  .group-cards .content-card{padding:14px 12px}
  .src-kids{margin-left:14px; padding-left:10px}
  .src-kids > .src-node::before{left:-10px}
  .src-kids > .src-node > .src-node-body::before{left:-10px; width:10px}
  .src-kids > .src-node > .src-node-body::after{left:-13px}
  details.sources-fold, div.sources-plain{padding:6px 8px}
}
.foot{color:var(--muted); font-size:12.5px; margin-top:40px; line-height:1.8}
"""

HTML_SCRIPT = """
const DATE = document.body.dataset.date;

// —— 分类筛选：全局状态，叠加在五个视图之上；空串 = 全部分类 ——
let catFilter = '';

// —— 头像：初始只有首字母占位，进入视口才创建图片元素并请求 ——
// 不依赖 loading="lazy"：旧 iOS / X5 内核不支持它时，也不会在打开页面时
// 一次性请求所有外链头像、把 load 事件挂住（页面一直转圈）。
const avatarIO = ('IntersectionObserver' in window)
  ? new IntersectionObserver(entries => {
      entries.forEach(e => {
        if (!e.isIntersecting) return;
        avatarIO.unobserve(e.target);
        loadAvatar(e.target);
      });
    }, {rootMargin: '200px'})
  : null;
let avatarsReady = document.readyState === 'complete';
const pendingAvatarRoots = [];

function loadAvatar(w){
  const url = w.getAttribute('data-avatar');
  if (!url || w.querySelector('img')) return;
  const img = document.createElement('img');
  img.alt = '';
  img.loading = 'lazy';
  img.decoding = 'async';
  img.setAttribute('referrerpolicy', 'no-referrer');
  img.onerror = () => { img.style.display = 'none'; };  // 加载失败露出首字母
  img.src = url;
  w.appendChild(img);
}
function initAvatars(root){
  if (!avatarsReady){ pendingAvatarRoots.push(root || document); return; }
  (root || document).querySelectorAll('.avatar-wrap[data-avatar]').forEach(w => {
    if (w.dataset.avReady) return;
    w.dataset.avReady = '1';
    // 没有 IntersectionObserver 的旧 WebView：不加载头像，保留首字母，正文优先
    if (avatarIO) avatarIO.observe(w);
  });
}
// 头像请求放在 load 之后才开始，保证任何头像都不会拖慢 load 事件
function bootAvatars(){
  avatarsReady = true;
  initAvatars(document);
  pendingAvatarRoots.forEach(r => initAvatars(r));
  pendingAvatarRoots.length = 0;
}
if (avatarsReady) bootAvatars();
else window.addEventListener('load', bootAvatars);

// —— 视图：非首屏视图的卡片放在 <template> 里，第一次切换进来时才克隆成真实 DOM ——
// 视图内容、组卡结构、顺序与统计完全不变，只是把隐藏视图的解析/布局推迟。
function fillView(section){
  if (!section || section.dataset.filled) return;
  section.dataset.filled = '1';
  const tpl = section.querySelector('template.view-tpl');
  if (tpl && tpl.content){
    section.appendChild(tpl.content.cloneNode(true));
  }
  initAvatars(section);
  applyCatFilter();   // 刚克隆出来的卡片也要套用当前分类筛选
}

// —— 分类筛选：只隐藏不匹配的展示块 / 分类段，不动视图归属与档位 ——
function applyCatFilter(){
  document.querySelectorAll('section.view [data-cat]').forEach(el => {
    el.hidden = !!catFilter && el.dataset.cat !== catFilter;
  });
  // 顺延分区里没有匹配卡片时，连横线一起收掉
  document.querySelectorAll('.seen-wrap').forEach(w => {
    w.hidden = !w.querySelector('[data-cat]:not([hidden])');
  });
  document.querySelectorAll('.catbar button[data-cat-filter]').forEach(b =>
    b.classList.toggle('on', (b.dataset.catFilter || '') === catFilter));
  document.querySelectorAll('section.view').forEach(s => {
    const empty = s.querySelector('.cat-empty');
    if (!empty) return;
    const any = Array.from(s.querySelectorAll('[data-cat]')).some(el => !el.hidden);
    empty.hidden = any || !catFilter;
  });
}
function setCatFilter(cat){
  catFilter = cat || '';
  uiState.cat = catFilter;
  saveUI();
  applyCatFilter();
}
document.querySelectorAll('.catbar button[data-cat-filter]').forEach(btn =>
  btn.addEventListener('click', () => setCatFilter(btn.dataset.catFilter || '')));

// —— 界面状态：当前 Tab、分类筛选、每个 Tab 的滚动位置，存浏览器 localStorage ——
// 按日期分 key；跨浏览器 / 跨端口（origin 变化）不共享，属于预期行为。
const UI_KEY = 'xdigest:ui:' + DATE;
const DEFAULT_VIEW = 'mine';
let uiState = {view: DEFAULT_VIEW, cat: '', scroll: {}};
try {
  const saved = JSON.parse(localStorage.getItem(UI_KEY) || 'null');
  if (saved && typeof saved === 'object') {
    uiState.view = saved.view || DEFAULT_VIEW;
    uiState.cat = saved.cat || '';
    uiState.scroll = saved.scroll && typeof saved.scroll === 'object' ? saved.scroll : {};
  }
} catch (e) {}

let saveTimer = null;
function saveUI(){
  if (saveTimer) return;
  saveTimer = setTimeout(() => {
    saveTimer = null;
    try { localStorage.setItem(UI_KEY, JSON.stringify(uiState)); } catch (e) {}
  }, 200);
}

// 只保留最近 7 天的界面状态 key，旧日期的顺手清掉，避免 localStorage 越积越多。
function pruneOldUI(){
  try {
    const keep = new Set();
    for (let i = 0; i < 7; i++){
      const d = new Date(Date.now() - i * 86400000);
      keep.add('xdigest:ui:' + d.toISOString().slice(0, 10));
    }
    const stale = [];
    for (let i = 0; i < localStorage.length; i++){
      const k = localStorage.key(i);
      if (k && k.indexOf('xdigest:ui:') === 0 && !keep.has(k)) stale.push(k);
    }
    stale.forEach(k => localStorage.removeItem(k));
  } catch (e) {}
}

function currentView(){
  const on = document.querySelector('section.view.on');
  return (on && on.dataset.view) || DEFAULT_VIEW;
}

// 切 Tab 时记下离开时的位置；去过的 Tab 再回来就恢复原处，没去过的从顶部开始。
function switchView(name){
  const prev = currentView();
  if (prev !== name) uiState.scroll[prev] = window.scrollY;
  uiState.view = name;
  document.querySelectorAll('.tabs button').forEach(b =>
    b.classList.toggle('on', b.dataset.view === name));
  document.querySelectorAll('section.view').forEach(s => {
    if (s.dataset.view === name) fillView(s);
    s.classList.toggle('on', s.dataset.view === name);
  });
  saveUI();
  const target = Number(uiState.scroll[name] || 0);
  if (target > 0) restoreScroll();
  else window.scrollTo(0, 0);
}

// 移动端分类抽屉：右侧「分类」按钮展开，点遮罩 / × / 选分类后收起；宽屏常驻无需开关
const catnav = document.querySelector('.catnav');
const catmask = document.querySelector('.catmask');
const catfab = document.querySelector('.catfab');
function openNav(){
  if (!catnav) return;
  catnav.classList.add('open');
  if (catmask) catmask.classList.add('show');
  document.body.classList.add('nav-open');
}
function closeNav(){
  if (!catnav) return;
  catnav.classList.remove('open');
  if (catmask) catmask.classList.remove('show');
  document.body.classList.remove('nav-open');
}
if (catfab) catfab.addEventListener('click', openNav);
if (catmask) catmask.addEventListener('click', closeNav);
const catX = document.querySelector('.catnav-x');
if (catX) catX.addEventListener('click', closeNav);
// 切到宽屏常驻时收起抽屉，避免 open 状态残留锁住滚动
const wideNav = window.matchMedia('(min-width:1080px)');
if (wideNav.addEventListener) wideNav.addEventListener('change', e => { if (e.matches) closeNav(); });
document.querySelectorAll('.catnav button[data-target]').forEach(btn => {
  btn.addEventListener('click', () => {
    const el = document.getElementById(btn.dataset.target);
    if (!el) { closeNav(); return; }
    // 目标分类被当前筛选隐藏时先回到「全部分类」，否则滚不过去
    const sec = el.closest('.cat-section');
    if (sec && sec.hidden) setCatFilter('');
    el.scrollIntoView({behavior: 'smooth', block: 'start'});
    closeNav();
  });
});

document.querySelectorAll('.tabs button').forEach(btn =>
  btn.addEventListener('click', () => switchView(btn.dataset.view)));

// 滚动位置：按 Tab 分开记，页面重载（关闭重开、刷新）时回到原处。
// 只在真实浏览器里有效；T3 Code 等宿主的内置预览如果不执行页面脚本，就由宿主自己记。
function restoreScroll(){
  const y = Number(uiState.scroll[currentView()] || 0);
  if (!y) return;
  let tries = 0;
  const jump = () => {
    // 目标视图刚显示时可能还没完成布局，先尝试；同时等图片解码后再校正。
    window.scrollTo(0, Math.min(y, document.documentElement.scrollHeight));
    // 图片懒加载会把页面撑高，滚不到目标位置时再试几次
    if (++tries < 6 && Math.abs(window.scrollY - y) > 4) setTimeout(jump, 250);
  };
  requestAnimationFrame(() => requestAnimationFrame(jump));
}
function saveScroll(){
  uiState.scroll[currentView()] = window.scrollY;
  saveUI();
}
window.addEventListener('scroll', saveScroll, {passive: true});

// 启动时恢复上次的 Tab 和分类；滚动位置在 switchView 里一并恢复。
pruneOldUI();
if (uiState.cat) setCatFilter(uiState.cat);
switchView(uiState.view);
"""


def esc(s) -> str:
    return html.escape(str(s or ""))


def needs_zh(lang: str | None) -> bool:
    if not lang:
        return True
    return not lang.startswith("zh") and lang not in NO_TEXT_LANGS


def local_dt(iso: str):
    try:
        return datetime.fromisoformat(iso).astimezone(common.CST)
    except (TypeError, ValueError):
        return None


def local_time(iso: str) -> str:
    dt = local_dt(iso)
    return dt.strftime("%H:%M") if dt else ""


def range_label(first_iso: str, last_iso: str) -> str:
    """观点串的时间范围：同一天只写时分，跨天带日期。"""
    a, b = local_dt(first_iso), local_dt(last_iso)
    if not a or not b:
        return ""
    if a == b or (a.strftime("%H:%M") == b.strftime("%H:%M")):
        return f"{a:%H:%M}"
    if a.date() == b.date():
        return f"{a:%H:%M}–{b:%H:%M}"
    return f"{a:%m-%d %H:%M} → {b:%m-%d %H:%M}"


def window_label(window: dict) -> str:
    try:
        a = common.iso_to_dt(window["start"]).astimezone(common.CST).strftime("%m-%d %H:%M")
        b = common.iso_to_dt(window["end"]).astimezone(common.CST).strftime("%m-%d %H:%M")
        return f"{a} → {b}"
    except (TypeError, KeyError, ValueError):
        return ""


def first_sentence(text: str, limit: int = 200) -> str:
    """没有 AI 写的 summary 时兜底：取第一句，再兜底取前 limit 字。"""
    t = (text or "").strip()
    if not t:
        return ""
    for stop in ("。", "！", "？", "\n", ". ", "! ", "? "):
        i = t.find(stop)
        if 0 < i < limit:
            return t[: i + len(stop)].strip()
    return t[:limit] + ("…" if len(t) > limit else "")


def one_line(text: str, limit: int = 120) -> str:
    """压成一行，用于观点串时间线：去换行，按句子截断。"""
    return first_sentence(" ".join((text or "").split()), limit)


def _split_cn_sentences(text: str) -> list[str]:
    """历史单段导读：在中文句末标点后切开，不按英文句号切数字/版本。

    「REVIEW.md」「1.25 万亿」「v2.1.333」里的点都不算句末；只有 。！？ 等中文
    （及半角 !?）收尾、且后面还有内容时才作为一个完整条目切出。
    """
    text = (text or "").strip()
    out: list[str] = []
    buf: list[str] = []
    for i, ch in enumerate(text):
        buf.append(ch)
        if ch in "。！？!?":
            rest = text[i + 1:].strip()
            if rest:
                out.append("".join(buf).strip())
                buf = []
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out or ([text] if text else [])


def brief_items(brief: str) -> list[str]:
    """把导读字符串拆成条目列表。

    新计划约定每行一条（按换行拆）；历史单段导读在中文句末安全拆条。空行跳过，
    已有的项目符号前缀（- * • · 等）剥掉，交给 ul/li 或 MD 列表统一排版。
    """
    raw = (brief or "").strip()
    if not raw:
        return []
    if "\n" in raw:
        parts = [ln.strip() for ln in raw.splitlines()]
    else:
        parts = _split_cn_sentences(raw)
    items: list[str] = []
    for p in parts:
        p = (p or "").strip()
        p = re.sub(r"^\s*(?:[-*•·]\s*)+", "", p)
        if p:
            items.append(p)
    return items


def make_card(post: dict, item: dict, area: str) -> dict:
    selected = bool(item.get("selected"))
    tier = item.get("tier") if selected else ("maybe" if item.get("tier") == "maybe" else None)
    translation = (item.get("translation") or "").strip()
    text = (post.get("text_full") or post.get("text") or "").strip()
    script = post.get("script") or "other"
    # 所有卡片都用中文：有译文用译文，中文原帖直接用原文
    body = translation or text
    short = len(body) <= SHORT_POST_MAX
    # 短帖一眼能读完，直接放原文，不写总结；长帖写一句话总结，原文折叠在下面
    summary = "" if short else ((item.get("summary") or "").strip() or first_sentence(body))
    body_full = body
    if body_full.strip() == summary.strip():
        body_full = ""          # 和总结一模一样就不重复放一遍
    return {
        "kind": "post",
        "tweet_id": post["tweet_id"],
        "url": post["url"],
        "area": area,
        "author": post["author"],
        "created_at": post.get("created_at") or "",
        "time_local": local_time(post["created_at"]),
        "selected": selected,
        "tier": tier,
        "tier_label": TIER_LABEL.get(tier or "", ""),
        "event": item.get("event") or "",
        "topic": item.get("topic") or "",
        "thread": item.get("thread") or "",
        "category": item.get("category") or "其他",
        "summary": summary,
        "body": body_full,
        "short": short,
        "why": item.get("why") or "",
        "exclude_reason": item.get("reason") or "",
        "relevance": item.get("relevance") or "",
        "terms": [t for t in (item.get("terms") or [])
                  if isinstance(t, dict) and (t.get("term") or "").strip()],
        "script": script,
    }


TIER_RANK = {"must": 3, "watch": 2, "maybe": 1}


def category_of(block: dict) -> str:
    """展示块的分类：没有就归「其他」，保证每个块都有可筛选的分类。"""
    return (block.get("category") or "").strip() or "其他"


def order_categories(by_cat: dict[str, list]) -> list[tuple[str, list]]:
    """用户方向在前，历史/AI 自定义分类按名称或数量在后，fallback 最后。"""
    by_cat = dict(by_cat)

    def weight(value) -> int:
        return value if isinstance(value, int) else len(value)

    ordered = [(c, by_cat.pop(c)) for c in CATEGORY_ORDER if c in by_cat]
    ordered += sorted(by_cat.items(),
                      key=lambda kv: (item_rules.category_rank(kv[0]), -weight(kv[1])))
    return ordered


def collect_categories(vm: dict) -> list[tuple[str, int]]:
    """页面筛选条用的分类清单：(分类名, 展示块数)，跨五个视图统计。

    同一个内容项会出现在多个视图里（感兴趣 / 必看 / 全部…），按 content_id（或
    tweet_id）去重后再计数，所以数字是「这一天这个分类下有多少个内容块」。
    顺序跟分组一致：固定枚举在前，历史分类与未知分类在后。
    """
    counts: dict[str, int] = {}
    seen: set[str] = set()
    views = vm.get("views") or {}

    def add(cat: str, block: dict) -> None:
        key = (block.get("content_id") or block.get("group_id")
               or block.get("tweet_id") or id(block))
        if key in seen:
            return
        seen.add(str(key))
        counts[cat] = counts.get(cat, 0) + 1

    for name in ("mine", "must", "all", "maybe", "excluded"):
        groups = views.get(name) or []
        if name == "all":
            for group in groups:
                cat = (group.get("category") or "").strip() or "其他"
                for block in group.get("items") or []:
                    add(cat, block)
        else:
            for block in groups:
                add(category_of(block), block)
    for row in views.get("all_settled") or []:
        if row.get("item"):
            add(category_of(row["item"]), row["item"])
    return [(cat, counts[cat]) for cat, _ in order_categories(counts)]


def norm_name(s: str) -> str:
    """事件 / 观点组名的规范化：去标点空格、统一小写。

    只为容忍「Leopold 基金巨亏」和「Leopold基金巨亏」这类写法差异，
    语义上是不是同一件事由 AI 写同一个名字来决定，脚本不做猜测。
    """
    return re.sub(r"[\s·・\-—_/\\|、,，。.：:;；()（）\[\]【】\"'“”‘’!！?？]+",
                  "", (s or "").lower())


def group_meta(groups: list | None) -> dict:
    """digest.groups → {(kind, 规范化名字): {name, summary, terms}}。"""
    meta: dict[tuple, dict] = {}
    for g in groups or []:
        if not isinstance(g, dict):
            continue
        name = (g.get("name") or "").strip()
        if not name:
            continue
        kind = g.get("kind") or "event"
        meta[(kind, norm_name(name))] = {
            "name": name,
            "summary": (g.get("summary") or "").strip(),
            "terms": [t for t in (g.get("terms") or [])
                      if isinstance(t, dict) and (t.get("term") or "").strip()],
        }
    return meta


def collect_terms(cards: list[dict], extra: list[dict] | None = None) -> list[dict]:
    """组级名词解释优先，再补条目自带的；按术语名去重。"""
    seen: set[str] = set()
    out: list[dict] = []
    for t in (extra or []) + [t for c in cards for t in (c.get("terms") or [])]:
        key = norm_name(t.get("term"))
        if key and key not in seen:
            seen.add(key)
            out.append({"term": t.get("term"), "explain": (t.get("explain") or "").strip()})
    return out


def auto_overview(cards: list[dict]) -> str:
    """AI 没给组总结时的兜底：取前两条一句话拼起来，明确不是人工总结。"""
    lines: list[str] = []
    for c in cards:
        t = (c.get("summary") or "").strip() or one_line(c.get("body") or "", 90)
        if t and t not in lines:
            lines.append(t)
        if len(lines) >= 2:
            break
    return "；".join(lines)



def dedupe_entries(entries: list[dict]) -> list[dict]:
    """时间线里完全重复（或一句包含另一句）的相邻表达折成一行。

    这里只做排版去重，不改变判断：作者同一句话连发两遍时，没必要占两行。
    """
    out: list[dict] = []
    for e in entries:
        if out:
            prev = out[-1]
            a = (prev.get("summary") or "").strip()
            b = (e.get("summary") or "").strip()
            same = a and b and (a == b or
                                (len(a) > 20 and len(b) > 20 and (a in b or b in a)))
            if same:
                keep, drop = (e, prev) if len(b) > len(a) else (prev, e)
                merged = dict(keep)
                if prev["time"] != e["time"]:
                    merged["time"] = f'{prev["time"]}–{e["time"]}'
                merged["tweet_ids"] = (prev.get("tweet_ids") or [prev["tweet_id"]]) + \
                                      (e.get("tweet_ids") or [e["tweet_id"]])
                merged["urls"] = (prev.get("urls") or [prev["url"]]) + \
                                 (e.get("urls") or [e["url"]])
                out[-1] = merged
                continue
        out.append(dict(e))
    return out


def merge_group(group: list[dict]) -> dict:
    """把同一作者、同一论点的几条合成一张观点串卡：主论点 + 观点时间线。

    同一件事被作者拆成几条短帖连着发时（先论证、再结论、中间夹一条提问），
    分开渲染就是同一句话重复两遍。合成一张卡，每条原文仍可展开。
    """
    group = sorted(group, key=lambda c: c.get("created_at") or "")
    first, latest = group[0], group[-1]
    best = max(group, key=lambda c: TIER_RANK.get(c.get("tier") or "", 0))

    def line(c: dict) -> str:
        return (c.get("summary") or "").strip() or one_line(c.get("body") or "", 120)

    # 主论点：优先用写了 summary 的那条（AI 的判断），同等条件下取最新的
    lead = max(group, key=lambda c: (bool((c.get("summary") or "").strip()),
                                    TIER_RANK.get(c.get("tier") or "", 0),
                                    c.get("created_at") or ""))
    dts = [d for d in (local_dt(c.get("created_at") or "") for c in group) if d]
    multi_day = len({d.date() for d in dts}) > 1

    def entry_time(c: dict) -> str:
        dt = local_dt(c.get("created_at") or "")
        if not dt:
            return c.get("time_local") or ""
        return dt.strftime("%m-%d %H:%M" if multi_day else "%H:%M")

    reasons = {(c.get("exclude_reason") or "").strip() for c in group}
    mixed = len({(bool(c.get("selected")), c.get("tier")) for c in group}) > 1
    return {
        "kind": "cluster",
        "tweet_ids": [c["tweet_id"] for c in group],
        "area": latest["area"],
        "author": latest["author"],
        "created_at": latest.get("created_at") or "",
        "time_range": range_label(first.get("created_at") or "", latest.get("created_at") or ""),
        "count": len(group),
        "summary": line(lead),
        "entries": dedupe_entries(
            [{"tweet_id": c["tweet_id"], "time": entry_time(c),
              "summary": line(c), "body": c.get("body") or "",
              "url": c["url"], "selected": c.get("selected"),
              "tier": c.get("tier"), "tier_label": c.get("tier_label")} for c in group]),
        "selected": any(c.get("selected") for c in group),
        "mixed_tiers": mixed,
        "tier": best.get("tier"),
        "tier_label": best.get("tier_label"),
        "event": lead.get("event") or latest.get("event") or "",
        "topic": lead.get("topic") or latest.get("topic") or "",
        "thread": lead.get("thread") or latest.get("thread") or "",
        "category": lead.get("category") or latest.get("category") or "其他",
        "relevance": "high" if any(c.get("relevance") == "high" for c in group) else "",
        "why": next((c.get("why") for c in group if c.get("why")), ""),
        "exclude_reason": next(iter(reasons)) if len(reasons) == 1 else "",
        "terms": collect_terms(group),
    }


def merge_author_group(group: list[dict]) -> dict:
    """同一观点组内同一作者的多条：合成一张观点串；只有一条就原样返回。"""
    return merge_group(group) if len(group) > 1 else group[0]


def group_meta_of(meta: dict, kind: str, name: str) -> dict:
    """按组名找 groups 里的总结；kind 写错也能找到（优先同 kind）。"""
    key = norm_name(name)
    for k in (kind, "topic", "event", "thread"):
        m = meta.get((k, key))
        if m:
            return m
    return {}


def build_group_block(kind: str, name: str, cards: list[dict], meta: dict) -> dict:
    """一个观点组：一张卡，先整体总结，再按作者列各方观点。

    组内同一作者发了多条时，先合成观点串，再作为该作者的一行。
    只剩一个作者时退化成观点串卡，不硬套「观点组」外壳。
    """
    by_author: dict[str, list] = {}
    order: list[str] = []
    for c in cards:
        h = (c.get("author") or {}).get("handle") or ""
        if h not in by_author:
            by_author[h] = []
            order.append(h)
        by_author[h].append(c)
    views = [merge_author_group(by_author[h]) for h in order]
    views.sort(key=lambda v: v.get("created_at") or "")

    m = group_meta_of(meta, kind, name)
    terms = collect_terms(cards, m.get("terms"))
    overview = m.get("summary") or auto_overview(cards)
    ids: list[str] = []
    for c in cards:
        ids.extend(c.get("tweet_ids") or [c["tweet_id"]])
    best = max(cards, key=lambda c: (TIER_RANK.get(c.get("tier") or "", 0),
                                     bool((c.get("summary") or "").strip()),
                                     c.get("created_at") or ""))

    if len(views) == 1:
        cl = dict(views[0])
        cl["kind"] = "cluster" if len(cards) > 1 else "post"
        cl["overview"] = overview
        cl["terms"] = terms
        cl["tweet_ids"] = ids
        cl["count"] = len(ids)
        return cl

    first, latest = cards[0], cards[-1]
    dts = [d for d in (local_dt(c.get("created_at") or "") for c in cards) if d]
    multi_day = len({d.date() for d in dts}) > 1

    def stamp(iso: str) -> str:
        dt = local_dt(iso or "")
        return dt.strftime("%m-%d %H:%M" if multi_day else "%H:%M") if dt else ""

    reasons = {(c.get("exclude_reason") or "").strip() for c in cards}
    return {
        "kind": "group",
        "group_kind": kind,
        "title": m.get("name") or name,
        "overview": overview,
        "terms": terms,
        "views": views,
        "tweet_ids": ids,
        "count": len(ids),
        "n_authors": len(views),
        "tier": best.get("tier"),
        "tier_label": best.get("tier_label"),
        "category": best.get("category") or "其他",
        "relevance": "high" if any(c.get("relevance") == "high" for c in cards) else "",
        "why": next((c.get("why") for c in cards if c.get("why")), ""),
        "exclude_reason": next(iter(reasons)) if len(reasons) == 1 else "",
        "area": best.get("area") or "all",
        "created_at": latest.get("created_at") or "",
        "time_range": range_label(first.get("created_at") or "", latest.get("created_at") or ""),
        "time_local": stamp(latest.get("created_at") or ""),
    }


def card_group_key(c: dict) -> tuple:
    """一张卡落在哪个展示组：topic 优先，其次 event，再按同作者 thread，最后单条。"""
    topic = norm_name(c.get("topic"))
    ev = norm_name(c.get("event"))
    thr = norm_name(c.get("thread"))
    if topic:
        return ("topic", topic)
    if ev:
        return ("event", ev)
    if thr:
        return ("thread", (c.get("author") or {}).get("handle") or "", thr)
    return ("single", c["tweet_id"])


def group_blocks(cards: list[dict], meta: dict) -> list[dict]:
    """把一批卡聚合成展示块。

    层级是「观点 → 作者 → 帖子」：先按观点组（topic / 兼容 event）归组，
    组内再按作者聚合；没有观点组时，才按「同作者 + 同 thread」合成观点串。

    是否同一件事由判断那一步写同一个 topic 名决定，脚本不猜语义。
    没有 topic 也没有 thread 的帖子各自成卡，不会被合并。
    """
    buckets: dict[tuple, list] = {}
    order: list = []
    for c in cards:
        key = card_group_key(c)
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(c)

    out: list[dict] = []
    for key in order:
        group = buckets[key]
        if key[0] in ("topic", "event"):
            name = group[0].get("topic") or group[0].get("event") or ""
            out.append(build_group_block(key[0], name, group, meta))
        elif key[0] == "thread":
            block = merge_author_group(group)
            if block.get("kind") == "cluster":
                m = group_meta_of(meta, "thread", block.get("thread") or "")
                block = dict(block)
                block["overview"] = m.get("summary") or auto_overview(group)
                block["terms"] = collect_terms(group, m.get("terms"))
            out.append(block)
        else:
            out.append(group[0])
    return out


def block_posts(block: dict) -> int:
    """一个展示块代表几条帖子。"""
    return len(block.get("tweet_ids") or ([block["tweet_id"]] if block.get("tweet_id") else []))


def make_source_entry(post: dict, translation: str, is_root: bool) -> dict:
    """内容项里的一条来源帖子（根帖或关联帖）的展示信息。"""
    text = (post.get("text_full") or post.get("text") or "").strip()
    body = translation.strip() or text
    return {
        "tweet_id": post["tweet_id"],
        "url": post.get("url") or "",
        "author": post.get("author") or {},
        "created_at": post.get("created_at") or "",
        "time_local": local_time(post.get("created_at")),
        "text": text,
        "body": body,
        "is_root": is_root,
        "type": post.get("type") or "original",
        "target_id": post.get("target_id") or "",
        "script": post.get("script") or "other",
    }


def build_source_tree(item: dict, posts: dict) -> dict:
    """从 target_id 重建一个内容项的来源树（多根森林）。

    纯数据结构，不做渲染。返回：
      {"roots": [根 tweet_id...], "children": {父 id: [子 id...]}, "order": {id: 序号}}
    - 顶层节点 = root_post_ids（保持声明顺序）优先，其余「无同项父帖」的帖子按 post_ids 顺序补齐。
    - 父子关系完全由每帖 target_id 决定（target_id 指向同一内容项内另一帖时为父子），
      不按输入顺序装饰、不把关联帖堆在同一层。
    - 鲁棒性：每帖最多一个父；target_id 缺失 / 指向项外目标时该帖成为可见根（分支节点）；
      环按「环内最小 id」锚定并断环，绝不无限递归；异常帖一律可见、不丢。
    - 兄弟顺序：先按 created_at 升序，再按 post_ids 顺序作稳定 tie-breaker。
    """
    root_ids = [r for r in (item.get("root_post_ids") or []) if r in posts]
    post_ids = [p for p in (item.get("post_ids") or []) if p in posts]
    id_set = set(post_ids)
    order = {pid: i for i, pid in enumerate(post_ids)}

    def target_of(pid: str) -> str | None:
        t = (posts[pid].get("target_id") or "")
        return t if (t in id_set and t != pid) else None

    parent = {pid: target_of(pid) for pid in post_ids}

    # 断环：沿 target_id 链走，环内最小 id 为锚，去掉指向锚的入边。
    visited: set[str] = set()
    anchors: set[str] = set()
    for start in post_ids:
        if start in visited:
            continue
        path: list[str] = []
        pos: dict[str, int] = {}
        cur = start
        while True:
            if cur in visited:
                break
            if cur in pos:
                anchors.add(min(path[pos[cur]:]))
                break
            p = parent.get(cur)
            if p is None:
                break
            pos[cur] = len(path)
            path.append(cur)
            cur = p
        visited.update(path)
    for a in anchors:
        parent[a] = None

    children: dict[str, list[str]] = {}
    for pid in post_ids:
        p = parent.get(pid)
        if p is not None:
            children.setdefault(p, []).append(pid)

    def sort_key(pid: str):
        return ((posts[pid].get("created_at") or ""), order.get(pid, 0))

    for p in children:
        children[p].sort(key=sort_key)

    declared = [r for r in root_ids if parent.get(r) is None]
    declared_set = set(declared)
    extra = [n for n in post_ids if parent.get(n) is None and n not in declared_set]
    return {"roots": declared + extra, "children": children, "order": order}


def translations_by_id(item: dict) -> dict:
    return {entry["tweet_id"]: entry["text"] for entry in item.get("translations", [])}


def make_content_card(item: dict, posts: dict, area: str) -> dict | None:
    """新结构：一个内容项 → 一张内容卡，卡片下挂全部来源帖子。"""
    selected = bool(item.get("selected"))
    tier = item.get("tier") if selected else ("maybe" if item.get("tier") == "maybe" else None)
    post_ids = [p for p in (item.get("post_ids") or []) if p in posts]
    if not post_ids:
        return None
    root_ids = set(item.get("root_post_ids") or [])
    translations = translations_by_id(item)
    sources = []
    for pid in post_ids:
        sources.append(make_source_entry(posts[pid], (translations.get(pid) or ""),
                                         pid in root_ids))
    first = sources[0]
    return {
        "kind": "content",
        "content_id": item.get("content_id") or "",
        "tweet_id": first["tweet_id"],
        "tweet_ids": [s["tweet_id"] for s in sources],
        "area": area,
        "author": first["author"],
        "created_at": first["created_at"],
        "selected": selected,
        "tier": tier,
        "tier_label": TIER_LABEL.get(tier or "", ""),
        "category": item.get("category") or "其他",
        "title": (item.get("title") or item.get("topic") or "").strip(),
        "summary": (item.get("summary") or "").strip(),
        "why": item.get("why") or "",
        "exclude_reason": item.get("reason") or "",
        "relevance": item.get("relevance") or "",
        "terms": [t for t in (item.get("terms") or [])
                  if isinstance(t, dict) and (t.get("term") or "").strip()],
        "sources": sources,
        "source_by_id": {s["tweet_id"]: s for s in sources},
        "source_tree": build_source_tree(item, posts),
    }


def content_groups(digest: dict) -> tuple[dict[str, str], dict[str, dict]]:
    """新结构 groups：返回 (content_id → group_id, group_id → group 信息)。"""
    item_to_group: dict[str, str] = {}
    group_by_id: dict[str, dict] = {}
    for g in digest.get("groups") or []:
        if not isinstance(g, dict):
            continue
        gid = (g.get("group_id") or "").strip()
        if not gid:
            continue
        group_by_id[gid] = g
        for cid in (g.get("item_ids") or []):
            cid = (cid or "").strip()
            if cid and cid not in item_to_group:
                item_to_group[cid] = gid
    return item_to_group, group_by_id


def build_content_group_block(group: dict, cards: list[dict]) -> dict:
    """新结构：一个主题组 → 一张组卡，内含组总结 + 组内内容卡。"""
    best = max(cards, key=lambda c: (TIER_RANK.get(c.get("tier") or "", 0),
                                     bool((c.get("summary") or "").strip()),
                                     c.get("created_at") or ""))
    ids = [tid for c in cards for tid in (c.get("tweet_ids") or [])]
    return {
        "kind": "content_group",
        "group_id": group.get("group_id") or "",
        "title": (group.get("name") or "").strip(),
        "overview": (group.get("summary") or "").strip(),
        "terms": [t for t in (group.get("terms") or [])
                  if isinstance(t, dict) and (t.get("term") or "").strip()],
        "cards": cards,
        "tweet_ids": ids,
        "count": len(cards),
        "tier": best.get("tier"),
        "tier_label": best.get("tier_label"),
        "category": best.get("category") or "其他",
        "relevance": "high" if any(c.get("relevance") == "high" for c in cards) else "",
        "area": best.get("area") or "all",
        "created_at": best.get("created_at") or "",
    }


def _ckey(c: dict) -> str:
    """内容卡唯一键：content_id 优先，tweet_id 兜底。"""
    return c.get("content_id") or c.get("tweet_id") or ""


def build_view_content(structured: dict, digest: dict) -> dict:
    """新「内容包」结构的视图构建：一个内容项一张卡，组内聚合，兼容旧视图语义。

    可见性规则：只要主题组值得展示，组内内容都不因筛选档位被隐藏——正向视图
    （感兴趣/必看/全部/可能有价值）命中某组时整组进入，组内每个内容项保留自己的档位，
    不为显示而升档；组内落选项用紧凑「已排除」+ 原因呈现。「已排除」视图保持原口径，
    只展示落选成员，不把已入选内容混进来。
    """
    posts = {p["tweet_id"]: p for p in structured.get("posts") or []}
    items = [i for i in (digest.get("items") or []) if isinstance(i, dict)]
    cards = []
    for it in items:
        c = make_content_card(it, posts, "all")
        if c:
            cards.append(c)

    item_to_group, group_by_id = content_groups(digest)

    def is_sel(c): return bool(c.get("selected"))
    def is_maybe(c): return not c.get("selected") and c.get("tier") == "maybe"
    def is_must(c): return bool(c.get("selected")) and c.get("tier") == "must"
    def is_mine(c): return c.get("relevance") == "high"
    def is_excluded(c): return not c.get("selected") and c.get("tier") != "maybe"

    selected = [c for c in cards if is_sel(c)]
    maybe = [c for c in cards if is_maybe(c)]
    excluded = [c for c in cards if is_excluded(c)]
    must = [c for c in selected if is_must(c)]
    mine = [c for c in cards if is_mine(c)]

    # 预分桶：组（有 group 归属）与单卡（无组），供整组展开复用
    buckets: dict[tuple, list] = {}
    order: list = []
    for c in cards:
        gid = item_to_group.get(_ckey(c))
        key = ("group", gid) if (gid and gid in group_by_id) else ("single", _ckey(c))
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(c)

    def make_blocks(cards_: list[dict]) -> list[dict]:
        grouped: dict[str, list] = {}
        singles: list[dict] = []
        for c in cards_:
            gid = item_to_group.get(_ckey(c))
            if gid and gid in group_by_id:
                grouped.setdefault(gid, []).append(c)
            else:
                singles.append(c)
        blocks = [build_content_group_block(group_by_id[gid], gcards)
                  for gid, gcards in grouped.items()]
        blocks.extend(singles)
        return blocks

    def expand(hit) -> list[dict]:
        """正向视图整组展开：组内任一成员命中，整组（含 mixed 档位成员）一起进该视图；
        无组的单卡按自身命中。"""
        keep: set[str] = set()
        for key in order:
            members = buckets[key]
            if key[0] == "group":
                if any(hit(c) for c in members):
                    keep.update(_ckey(c) for c in members)
            else:
                keep.update(_ckey(c) for c in members if hit(c))
        return [c for c in cards if _ckey(c) in keep]

    all_blocks = make_blocks(expand(is_sel))
    groups_by_cat: dict[str, list] = {}
    for b in all_blocks:
        groups_by_cat.setdefault(category_of(b), []).append(b)
    ordered = order_categories(groups_by_cat)

    # 静态「已在前面的 Tab 展示」分区。
    # 规则只看内容集合是否被更窄的 Tab 完整包含，不跟随滚动或切换实时变化：
    #   必看 ⊂ 全部；感兴趣 ⊂ 全部；感兴趣 ⊂ 可能有价值。
    # 命中的块从上方列表移到底部，用一条横线隔开，并注明来自哪个 Tab。
    must_ids = {_ckey(c) for c in expand(is_must)}
    mine_ids = {_ckey(c) for c in expand(is_mine)}

    def ids_of(block: dict) -> set[str]:
        if block.get("kind") == "content_group":
            return {_ckey(c) for c in block.get("cards") or []}
        return {_ckey(block)}

    def showed_in(block: dict) -> str:
        ids = ids_of(block)
        if not ids:
            return ""
        if ids <= must_ids:
            return "必看"
        if ids <= mine_ids:
            return "感兴趣"
        return ""

    all_groups: list[dict] = []
    all_settled: list[dict] = []
    for cat, blocks in ordered:
        head = [b for b in blocks if not showed_in(b)]
        tail = [{"item": b, "from": showed_in(b)} for b in blocks if showed_in(b)]
        if head:
            all_groups.append({"category": cat, "items": head})
        all_settled.extend(tail)

    maybe_blocks = make_blocks(expand(is_maybe))
    maybe_settled = [{"item": b, "from": "感兴趣"} for b in maybe_blocks
                     if ids_of(b) <= mine_ids]
    maybe_head = [b for b in maybe_blocks if not ids_of(b) <= mine_ids]

    # 翻译统计：按内容项来源帖子算（非中文的才计「需要翻译」）
    need_tr = 0
    translated = 0
    for it in items:
        if not it.get("selected"):
            continue
        tr = translations_by_id(it)
        for pid in (it.get("post_ids") or []):
            post = posts.get(pid)
            if not post or post.get("script") == "zh-hans" or post.get("type") == "retweet":
                continue
            need_tr += 1
            if (tr.get(pid) or "").strip():
                translated += 1

    s = structured.get("stats") or {}
    return {
        "date": structured["date"],
        "window": structured.get("window") or {},
        "generated_at": common.now_iso(),
        "mode": "content",
        "stats": {
            "scanned": s.get("unique", 0),
            "content_items": len(cards),
            "selected": len(selected),
            "must": len(must),
            "maybe": len(maybe),
            "mine": len(mine),
            "excluded": len(excluded),
            "need_translation": need_tr,
            "translated": translated,
        },
        "views": {
            "must": make_blocks(expand(is_must)),
            "all": all_groups,
            "all_settled": all_settled,
            "maybe": maybe_head,
            "maybe_settled": maybe_settled,
            "mine": make_blocks(expand(is_mine)),
            # 已排除保持原口径：只展示组内的 excluded 成员，不把已入选内容混进来
            "excluded": make_blocks(excluded),
        },
        "brief": (digest.get("brief") or "").strip(),
    }


def build_view(structured: dict, digest: dict) -> dict:
    if common.is_content_digest(digest):
        return build_view_content(structured, digest)
    posts = {p["tweet_id"]: p for p in structured.get("posts") or []}
    items = [i for i in digest.get("items") or [] if i.get("tweet_id") in posts]
    selected = [i for i in items if i.get("selected")]
    maybe = [i for i in items if not i.get("selected") and i.get("tier") == "maybe"]
    excluded = [i for i in items
                if not i.get("selected") and i.get("tier") != "maybe"]
    must = [i for i in selected if i.get("tier") == "must"]
    mine = [i for i in items if i.get("relevance") == "high"]

    meta = group_meta(digest.get("groups"))
    base_cards = [make_card(posts[i["tweet_id"]], i, "all") for i in items]

    def expand(hit) -> list[dict]:
        """视图归属：topic/event 组内任意一条命中，整组一起进该视图。

        这样同一观点在「必看」「感兴趣」里都是完整的一组，不会被各视图自己的
        成员子集拆散；组内不属于本视图的成员仍保留自己的 tier 标记。
        thread / 单条不是跨观点的组，只放命中该视图的成员。
        """
        buckets: dict[tuple, list] = {}
        order: list = []
        for c in base_cards:
            key = card_group_key(c)
            if key not in buckets:
                buckets[key] = []
                order.append(key)
            buckets[key].append(c)
        keep: set[str] = set()
        for key in order:
            group = buckets[key]
            if key[0] in ("topic", "event"):
                if any(hit(c) for c in group):
                    keep.update(c["tweet_id"] for c in group)
            else:
                keep.update(c["tweet_id"] for c in group if hit(c))
        return [i for i in items if i["tweet_id"] in keep]

    def blocks(items_: list[dict], area: str) -> list[dict]:
        return group_blocks(
            [make_card(posts[i["tweet_id"]], i, area) for i in items_], meta)

    # 先跨分类聚合，再按块所属分类分组：同一事件只出现一次，归到信息量最大的那条的分类
    groups: dict[str, list] = {}
    for b in blocks(expand(lambda c: c.get("selected")), "all"):
        groups.setdefault(category_of(b), []).append(b)
    ordered = order_categories(groups)

    translated = sum(1 for i in items if (i.get("translation") or "").strip())
    need_tr = sum(1 for i in selected if needs_zh(posts[i["tweet_id"]].get("lang")))
    s = structured.get("stats") or {}
    return {
        "date": structured["date"],
        "window": structured.get("window") or {},
        "generated_at": common.now_iso(),
        "stats": {
            "scanned": s.get("unique", 0),
            "raw_entries": s.get("raw_entries", 0),
            "candidates": s.get("candidates"),
            "retweets": s.get("retweets"),
            "replies": s.get("replies"),
            "selected": len(selected),
            "must": len(must),
            "maybe": len(maybe),
            "mine": len(mine),
            "excluded": len(excluded),
            "need_translation": need_tr,
            "translated": translated,
        },
        "views": {
            "must": blocks(expand(lambda c: c.get("selected") and c.get("tier") == "must"), "must"),
            "all": [{"category": c, "items": bl} for c, bl in ordered],
            "maybe": blocks(expand(lambda c: not c.get("selected") and c.get("tier") == "maybe"),
                            "maybe"),
            "mine": blocks(expand(lambda c: c.get("relevance") == "high"), "mine"),
            # 已排除保持原口径：只展示组内的 excluded 成员，不把已入选内容混进来
            "excluded": blocks(excluded, "excluded"),
        },
        # 当天导读：AI 在 digest 顶层写 brief；没有时页面回退显示统计
        "brief": (digest.get("brief") or "").strip(),
    }


def avatar_html(author: dict) -> str:
    url = (author or {}).get("avatar") or ""
    initial = esc(((author or {}).get("name") or (author or {}).get("handle") or "?")[:1].upper())
    if not url:
        return f'<span class="avatar-wrap"><span class="fallback">{initial}</span></span>'
    # 初始 HTML 不放 <img>：头像地址先挂在 data-avatar 上，由脚本在进入视口时
    # 才创建图片并请求。这样即使旧 WebView 不支持 loading="lazy"，也不会在
    # 打开页面时一次性请求所有外链头像、把 load 事件挂住（表现为一直转圈）。
    return (f'<span class="avatar-wrap" data-avatar="{esc(url)}">'
            f'<span class="fallback">{initial}</span></span>')


def terms_html(terms: list[dict] | None) -> str:
    """名词解释：默认折叠，点开才展开，避免一长串占满屏幕。"""
    items = [t for t in (terms or []) if t.get("term")]
    if not items:
        return ""
    rows = "".join(
        f'<p><b>{esc(t.get("term"))}</b> {esc(t.get("explain"))}</p>' for t in items)
    return (f'<details class="terms"><summary>名词解释 · {len(items)} 个</summary>'
            f'<div class="terms-body">{rows}</div></details>')


def cat_tag(block: dict) -> str:
    """分类标签：每张卡片都显示（包括「其他」与已排除），配合 data-cat 做筛选。"""
    return f'<span class="tag cat">{esc(category_of(block))}</span>'


def member_tag(v: dict) -> str:
    """组内成员自己的状态：保留各自的 tier 徽标；没入选的标「未入选」。

    视图只决定整组是否出现，组内每个成员仍显示它自己的判断，
    避免「必看」视图里的观察/可能有价值成员看起来像本视图的入选条目。
    """
    if v.get("tier"):
        return (f'<span class="tag tier-{esc(v["tier"])}">'
                f'{esc(v.get("tier_label"))}</span>')
    if v.get("selected") is False:
        return '<span class="tag">未入选</span>'
    return ""


def thread_rows_html(cl: dict) -> str:
    """观点串的时间线行：时间 + 一句话 + 原帖 + 可展开原文。"""
    mixed = bool(cl.get("mixed_tiers"))
    rows = []
    for i, e in enumerate(cl["entries"]):
        body = (e.get("body") or "").strip()
        text = (e.get("summary") or "").strip() or one_line(body, 120)
        # 最新一条通常是作者最后下的结论，加粗做扫读锚点
        lead_cls = " lead" if i == len(cl["entries"]) - 1 else ""
        badge = (member_tag(e) + " ") if mixed else ""
        more = ""
        if body and body != text:
            more = (f'<details class="more"><summary>原文 · {len(body)} 字</summary>'
                    f'<div class="full">{esc(body)}</div></details>')
        urls = e.get("urls") or ([e["url"]] if e.get("url") else [])
        links = " ".join(
            f'<a class="src" href="{esc(u)}" target="_blank" rel="noopener">'
            f'原帖{"" if j == 0 else j + 1} ↗</a>'
            for j, u in enumerate(urls))
        rows.append(
            f'<li><span class="t">{esc(e["time"])}</span>'
            f'<span class="line{lead_cls}">{esc(text)}</span> {badge}{links}'
            f'{more}</li>')
    return "".join(rows)


def cluster_html(cl: dict, *, excluded: bool = False, show_event: bool = True) -> str:
    """同一观点下、同一作者的几条：整体总结 + 观点时间线，每条原文可展开。

    有观点组名时，组名是卡片标题（观点在最上层），作者降为下一行；
    没有组名时退回作者标题。
    """
    author = cl.get("author") or {}
    ids = cl["tweet_ids"]
    tier = cl.get("tier")
    tier_html = (f'<span class="tag tier-{esc(tier)}">{esc(cl.get("tier_label"))}</span>'
                 if tier else "")
    topic = cl.get("topic") or cl.get("event") or ""
    cat_html = cat_tag(cl)
    mine_html = '<span class="tag mine">★ 命中兴趣</span>' if cl.get("relevance") == "high" else ""
    overview = (f'<p class="esummary">{esc(cl["overview"])}</p>'
                if cl.get("overview") else "")
    why = f'<p class="why">{esc(cl["why"])}</p>' if cl.get("why") else ""
    # 已排除：只有整组原因一致时才在组卡上写一次，避免把单条的原因安给整组
    xreason = (f'<p class="xreason">{esc(cl.get("exclude_reason") or "未说明原因")}</p>'
               if excluded else "")
    if topic and show_event:
        head = (f'<div class="card-head">'
                f'<span class="tag event">同一个观点</span>'
                f'<span class="author">{esc(topic)}</span>'
                f'<span class="range">{esc(cl["time_range"])} · {cl["count"]} 条</span>'
                f'</div>'
                f'<div class="eview-head">{avatar_html(author)}'
                f'<span class="name">{esc(author.get("name"))}</span>'
                f'<span class="handle">@{esc(author.get("handle"))}</span></div>')
        extra_tag = ""
    else:
        head = (f'<div class="card-head">'
                f'{avatar_html(author)}'
                f'<span class="author">{esc(author.get("name"))}</span>'
                f'<span class="handle">@{esc(author.get("handle"))}</span>'
                f'<span class="range">{esc(cl["time_range"])} · {cl["count"]} 条</span>'
                f'</div>')
        extra_tag = ('<span class="tag thread">同一个观点</span>'
                     if cl.get("count", 1) > 1 else "")
    return (
        f'<article class="card cluster{" excluded" if excluded else ""}" '
        f'data-id="{esc(ids[0])}" data-cat="{esc(category_of(cl))}">'
        f'{head}'
        f'{overview}{terms_html(cl.get("terms"))}'
        f'<ul class="thread">{thread_rows_html(cl)}</ul>'
        f'{why}{xreason}'
        f'<div class="tags">{tier_html}{mine_html}{extra_tag}{cat_html}'
        f'</div></article>'
    )


def eview_html(v: dict) -> str:
    """观点组里一位作者的说法：单条就一行，多条就是观点串时间线。"""
    author = v.get("author") or {}
    if v.get("kind") == "cluster":
        meta = f'{v.get("time_range") or ""} · {v.get("count")} 条'
        inner = f'<ul class="thread">{thread_rows_html(v)}</ul>'
    else:
        meta = v.get("time_local") or ""
        text = (v.get("summary") or "").strip()
        body = (v.get("body") or "").strip()
        inner = ""
        if text or body:
            inner += f'<p class="eview-line">{esc(text or body)}</p>'
        if text and body and body != text:
            inner += (f'<details class="more"><summary>展开原文 · {len(body)} 字</summary>'
                      f'<div class="full">{esc(body)}</div></details>')
        if v.get("url"):
            inner += (f'<a class="src" href="{esc(v["url"])}" target="_blank" '
                      f'rel="noopener">原帖 ↗</a>')
    return (f'<div class="eview"><div class="eview-head">{avatar_html(author)}'
            f'<span class="name">{esc(author.get("name"))}</span>'
            f'<span class="handle">@{esc(author.get("handle"))}</span>'
            f'{member_tag(v)}'
            f'<span class="range">{esc(meta)}</span></div>{inner}</div>')


def group_html(block: dict, *, excluded: bool = False) -> str:
    """一个观点组、多位作者：一张卡。先整体总结，再按作者列各方观点。"""
    ids = block["tweet_ids"]
    tier = block.get("tier")
    tier_html = (f'<span class="tag tier-{esc(tier)}">{esc(block.get("tier_label"))}</span>'
                 if tier else "")
    cat_html = cat_tag(block)
    mine_html = '<span class="tag mine">★ 命中兴趣</span>' if block.get("relevance") == "high" else ""
    views = "".join(eview_html(v) for v in block["views"])
    why = f'<p class="why">{esc(block["why"])}</p>' if block.get("why") else ""
    xreason = f'<p class="xreason">{esc(block.get("exclude_reason") or "未说明原因")}</p>' if excluded else ""
    return (
        f'<article class="card event-card{" excluded" if excluded else ""}" '
        f'data-id="{esc(ids[0])}" data-cat="{esc(category_of(block))}">'
        f'<div class="card-head">'
        f'<span class="tag event">同一个观点</span>'
        f'<span class="author">{esc(block["title"])}</span>'
        f'<span class="range">{block["n_authors"]} 位作者 · {block["count"]} 条</span>'
        f'</div>'
        f'<p class="esummary">{esc(block["overview"])}</p>'
        f'{terms_html(block.get("terms"))}'
        f'{views}{why}{xreason}'
        f'<div class="tags">{tier_html}{mine_html}{cat_html}'
        f'</div></article>'
    )


def source_label(s: dict, depth: int) -> str:
    """来源帖标签：顶层是根帖；下层按 type 分「引用 / 转推 / 关联」。"""
    if depth == 0:
        return "根帖"
    t = s.get("type") or ""
    if t == "quote":
        return "引用"
    if t == "retweet":
        return "转推"
    return "关联"


def source_body_html(s: dict, depth: int) -> str:
    """一条来源帖子的正文块：作者 + 时间 + 标签 + 原文/译文 + 链接（树与扁平共用）。"""
    author = s.get("author") or {}
    body = (s.get("body") or "").strip()
    if len(body) <= SHORT_POST_MAX:
        inner = f'<p class="eview-line">{esc(body)}</p>'
    else:
        inner = (f'<details class="more"><summary>原文 · {len(body)} 字</summary>'
                 f'<div class="full">{esc(body)}</div></details>')
    link = (f'<a class="src" href="{esc(s["url"])}" target="_blank" rel="noopener">查看帖子 ↗</a>'
            if s.get("url") else "")
    return (
        f'<div class="eview-head">{avatar_html(author)}'
        f'<span class="name">{esc(author.get("name"))}</span>'
        f'<span class="handle">@{esc(author.get("handle"))}</span>'
        f'<span class="tag">{esc(source_label(s, depth))}</span>'
        f'<span class="range">{esc(s.get("time_local"))}</span></div>'
        f'{inner}{link}'
    )


def source_tree_html(card: dict) -> str:
    """把内容项的全部来源帖子渲染成 Reddit 风格关系树：多根并列、子帖递进缩进。"""
    by_id = card.get("source_by_id") or {}
    tree = card.get("source_tree") or {}
    children = tree.get("children") or {}

    def render_node(pid: str, depth: int) -> str:
        s = by_id.get(pid)
        if s is None:
            return ""
        body = f'<div class="src-node-body">{source_body_html(s, depth)}</div>'
        kids = children.get(pid) or []
        if kids:
            inner = "".join(render_node(c, depth + 1) for c in kids)
            return f'<div class="src-node">{body}<div class="src-kids">{inner}</div></div>'
        return f'<div class="src-node">{body}</div>'

    return (f'<div class="src-tree">'
            + "".join(render_node(r, 0) for r in (tree.get("roots") or []))
            + "</div>")


def compact_sources_html(sources: list[dict]) -> str:
    """紧凑来源：落选内容项作为组内上下文 / 排除视图展示时不铺正文，只给作者 + 标签 + 链接。"""
    rows = []
    for s in sources:
        a = s.get("author") or {}
        tag = ('<span class="tag">根帖</span>' if s.get("is_root")
               else '<span class="tag">关联</span>')
        link = (f'<a class="src" href="{esc(s["url"])}" target="_blank" rel="noopener">原帖 ↗</a>'
                if s.get("url") else "")
        rows.append(
            f'<div class="source compact"><span class="name">{esc(a.get("name"))}</span>'
            f'<span class="handle">@{esc(a.get("handle"))}</span>{tag}{link}</div>')
    return "".join(rows)


def sources_html(card: dict, *, excluded: bool = False) -> str:
    """内容项的来源区：单条直接平铺，多条默认收起，summary 显示「来源帖子 · N 条」。

    原生 <details> 可以嵌套（来源正文里的「原文」仍是内部 details.more，合法且互不干扰）。
    入选/暂留铺关系树，落选（已排除）沿用紧凑策略，只包一层同样的折叠外壳。
    """
    n = len(card.get("tweet_ids") or [])
    inner = (compact_sources_html(card.get("sources") or [])
             if excluded else source_tree_html(card))
    if n <= 1:
        # 只有一条来源时折叠没有意义，直接展开显示
        if not inner:
            return ""
        return f'<div class="sources sources-plain">{inner}</div>'
    return (f'<details class="sources sources-fold"><summary>来源帖子 · {n} 条</summary>'
            f'<div class="sources-fold-body">{inner}</div></details>')


def content_html(card: dict, *, excluded: bool = False) -> str:
    """新结构的内容卡：一个内容项 + 它归纳的全部来源帖子。"""
    tier = card.get("tier")
    tier_html = (f'<span class="tag tier-{esc(tier)}">{esc(card.get("tier_label"))}</span>'
                 if tier else "")
    cat_html = cat_tag(card)
    mine_html = '<span class="tag mine">★ 命中兴趣</span>' if card.get("relevance") == "high" else ""
    title = card.get("title") or ""
    title_block = f'<h3 class="item-title">{esc(title)}</h3>' if title else ""
    author = card.get("author") or {}
    n = len(card.get("tweet_ids") or [])
    summary = f'<p class="summary">{esc(card["summary"])}</p>' if card.get("summary") else ""
    why = f'<p class="why">{esc(card["why"])}</p>' if card.get("why") else ""
    xreason = (f'<p class="xreason">{esc(card.get("exclude_reason") or "未说明原因")}</p>'
               if excluded else "")
    sources = sources_html(card, excluded=excluded)
    head = (
        f'<div class="card-head">'
        f'<span class="tag event">内容项</span>'
        f'{avatar_html(author)}'
        f'<span class="author">{esc(author.get("name"))}</span>'
        f'<span class="handle">@{esc(author.get("handle"))}</span>'
        f'<span class="range">{n} 条来源</span>'
        f'</div>')
    return (
        f'<article class="card content-card{" excluded" if excluded else ""}" '
        f'data-id="{esc(card["tweet_id"])}" data-cat="{esc(category_of(card))}">'
        f'{title_block}{head}{summary}{why}'
        f'{sources}'
        f'{terms_html(card.get("terms"))}{xreason}'
        f'<div class="tags">{tier_html}{mine_html}{cat_html}'
        f'</div></article>'
    )


def content_group_html(block: dict, *, excluded: bool = False) -> str:
    """新结构的主题组卡：组总结 + 组内多个内容项。

    组是「主题/事件」的聚合容器，不是判断单元，所以档位判断都留给组内内容项，
    组卡本身不重复放档位。组内每个内容项按自己的档位渲染：入选/暂留铺全文，
    落选项用紧凑「已排除」+ 原因表示，不为显示而升档。
    """
    overview = (f'<p class="esummary">{esc(block["overview"])}</p>'
                if block.get("overview") else "")
    cards_html = "".join(
        content_html(c, excluded=(not c.get("selected") and c.get("tier") != "maybe"))
        for c in block["cards"])
    cat_html = cat_tag(block)
    return (
        f'<article class="card event-card content-group{" excluded" if excluded else ""}" '
        f'data-id="{esc(block["tweet_ids"][0])}" data-cat="{esc(category_of(block))}">'
        f'<div class="group-head">'
        f'<span class="tag event">主题</span>'
        f'<h3 class="group-title">{esc(block["title"])}</h3>'
        f'<span class="group-meta">{block["count"]} 个内容项 · {len(block["tweet_ids"])} 条帖子</span>'
        f'</div>'
        f'{overview}{terms_html(block.get("terms"))}'
        f'<div class="group-cards">{cards_html}</div>'
        f'<div class="tags">{cat_html}</div>'
        f'</article>'
    )


def settled_html(rows: list[dict]) -> str:
    """「已在前面的 Tab 展示」分区：一条横线 + 注明来源，全部置底。"""
    rows = [r for r in rows or [] if r.get("item")]
    if not rows:
        return ""
    labels: list[str] = []
    for r in rows:
        label = (r.get("from") or "").strip()
        if label and label not in labels:
            labels.append(label)
    if len(labels) == 1:
        title = f'已在「{labels[0]}」中展示'
    elif labels:
        title = "已在前面 Tab 展示（" + " / ".join(labels) + "）"
    else:
        title = "已在前面的 Tab 展示"
    n = sum(block_posts(r["item"]) for r in rows)
    cards = "".join(card_html(r["item"]) for r in rows)
    return (f'<div class="seen-wrap">'
            f'<div class="seen-sep"><span>{esc(title)}</span><em>{n} 条</em></div>'
            f'{cards}</div>')


def card_html(card: dict, *, excluded: bool = False, show_event: bool = True) -> str:
    if card.get("kind") == "group":
        return group_html(card, excluded=excluded)
    if card.get("kind") == "cluster":
        return cluster_html(card, excluded=excluded, show_event=show_event)
    if card.get("kind") == "content_group":
        return content_group_html(card, excluded=excluded)
    if card.get("kind") == "content":
        return content_html(card, excluded=excluded)
    author = card.get("author") or {}
    tid = esc(card["tweet_id"])
    tier = card.get("tier")
    tier_html = (f'<span class="tag tier-{esc(tier)}">{esc(card.get("tier_label"))}</span>'
                 if tier else "")
    topic = card.get("topic") or card.get("event") or ""
    event_tag = (f'<span class="tag event">{esc(topic)}</span>'
                 if topic and show_event else "")
    cat_html = cat_tag(card)
    mine_html = '<span class="tag mine">★ 命中兴趣</span>' if card.get("relevance") == "high" else ""
    # 正文：有总结就折叠在总结下面；短帖没总结，直接铺开
    body_text = (card.get("body") or "").strip()
    body = ""
    if body_text:
        if card.get("summary"):
            body = (f'<details class="more"><summary>展开原文 · {len(body_text)} 字</summary>'
                    f'<div class="full">{esc(body_text)}</div></details>')
        else:
            body = f'<p class="body">{esc(body_text)}</p>'
    why = f'<p class="why">{esc(card["why"])}</p>' if card.get("why") else ""
    xreason = f'<p class="xreason">{esc(card.get("exclude_reason") or "未说明原因")}</p>' if excluded else ""
    summary_html = (f'<p class="summary">{esc(card["summary"])}</p>'
                    if card.get("summary") else "")
    return (
        f'<article class="card{" excluded" if excluded else ""}" data-id="{tid}" '
        f'data-cat="{esc(category_of(card))}">'
        f'<div class="card-head">'
        f'{avatar_html(author)}'
        f'<span class="author">{esc(author.get("name"))}</span>'
        f'<span class="handle">@{esc(author.get("handle"))}</span>'
        f'<span class="time">{esc(card.get("time_local"))}</span>'
        f'</div>'
        f'{summary_html}{body}{terms_html(card.get("terms"))}{why}{xreason}'
        f'<div class="tags">{tier_html}{mine_html}{event_tag}{cat_html}'
        f'<a class="src" href="{esc(card["url"])}" target="_blank" rel="noopener">原帖 ↗</a>'
        f'</div></article>'
    )


def brief_html(brief: str) -> str:
    """导读条目 → 语义 ul/li；空导读返回空串。"""
    items = brief_items(brief)
    if not items:
        return ""
    lis = "".join(f"<li>{esc(it)}</li>" for it in items)
    return f'<div class="brief"><ul class="brief-list">{lis}</ul></div>'


def render_html(vm: dict) -> str:
    date = vm["date"]
    s = vm["stats"]
    must = vm["views"]["must"]
    groups = vm["views"]["all"]
    excluded = vm["views"]["excluded"]
    tr_note = ""
    if s["need_translation"]:
        tr_note = (f' · 非中文 {s["need_translation"]} 条'
                   f'（已译 {s["translated"]}）')
    parts = [
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>{date} 值得看</title>",
        f"<style>{HTML_STYLE}</style></head>",
        f'<body data-date="{date}"><div class="wrap">',
        "<header>",
        f"<h1>{date} 值得看</h1>",
    ]
    if vm.get("brief"):
        parts.append(brief_html(vm["brief"]))
    parts += [
        "</header>",
        '<div class="tabs">'
        f'<button class="on" data-view="mine">感兴趣 {s["mine"]}</button>'
        f'<button data-view="must">必看 {s["must"]}</button>'
        f'<button data-view="all">全部 {s["selected"]}</button>'
        f'<button data-view="maybe">可能有价值 {s["maybe"]}</button>'
        f'<button data-view="excluded">已排除 {s["excluded"]}</button>'
        "</div>",
    ]
    # 分类筛选条：全局生效（叠加在五个视图之上），默认「全部分类」= 不筛
    cats = collect_categories(vm)
    if cats:
        chips = ['<button class="cat-chip on" type="button" data-cat-filter="">'
                 '全部分类</button>']
        for cat, n in cats:
            chips.append(f'<button class="cat-chip" type="button" '
                         f'data-cat-filter="{esc(cat)}">{esc(cat)}'
                         f'<span class="n">{n}</span></button>')
        parts.append('<div class="catbar" role="group" aria-label="按分类筛选">'
                     + "".join(chips) + '</div>')
    CAT_EMPTY = '<div class="cat-empty" hidden>这个分类下没有内容。</div>'
    # 首屏「感兴趣」直接渲染真实 DOM；其余视图的卡片先放进 <template>，
    # 第一次切过去时由脚本克隆。页面一打开就显示的视图（不依赖脚本）保持不变。
    parts.append('<section class="view on" data-view="mine">')
    if vm["views"]["mine"]:
        parts.extend(card_html(c) for c in vm["views"]["mine"])
    else:
        parts.append('<div class="foot">今天没有命中你方向的帖子。</div>')
    parts.append(CAT_EMPTY + "</section>")

    must_body = []
    if must:
        must_body.extend(card_html(c) for c in must)
    elif s["selected"]:
        must_body.append('<div class="foot">今天没有达到必看阈值的帖子，切到「全部」看。</div>')
    else:
        must_body.append('<div class="foot">今天没有入选的帖子。</div>')
    parts.append('<section class="view" data-view="must">'
                 '<template class="view-tpl">' + "".join(must_body) + '</template>'
                 + CAT_EMPTY + '</section>')

    # 「全部」视图：分类抽屉常驻（脚本加载时就要能找到它），分类标题和卡片进模板
    parts.append('<section class="view" data-view="all">')
    parts.append('<button class="catfab" type="button" aria-label="分类导航">分类</button>')
    parts.append('<div class="catmask" aria-hidden="true"></div>')
    settled_by_cat: dict[str, int] = {}
    for row in vm["views"].get("all_settled") or []:
        cat = category_of(row["item"])
        settled_by_cat[cat] = settled_by_cat.get(cat, 0) + block_posts(row["item"])
    parts.append('<nav class="catnav on">'
                 '<div class="catnav-head"><span>分类导航</span>'
                 '<button class="catnav-x" type="button" aria-label="关闭">×</button></div>')
    for i, group in enumerate(groups):
        n = (sum(block_posts(b) for b in group["items"])
             + settled_by_cat.get(group["category"], 0))
        parts.append(f'<button class="cat-jump" data-target="cat-{i}">'
                     f'{esc(group["category"])}<span class="n">{n}</span></button>')
    parts.append("</nav>")
    all_body = []
    for i, group in enumerate(groups):
        cat = group["category"]
        cards = "".join(card_html(c) for c in group["items"])
        all_body.append(f'<div class="cat-section" data-cat="{esc(cat)}">'
                        f'<h2 class="cat-title" id="cat-{i}">{esc(cat)}</h2>'
                        f'{cards}</div>')
    parts.append('<template class="view-tpl">' + "".join(all_body)
                 + settled_html(vm["views"].get("all_settled")) + '</template>')
    parts.append(CAT_EMPTY + "</section>")

    maybe_body = ['<div class="foot">判断时拿不准、或者信息有点意思但不够进日报的。</div>']
    if vm["views"]["maybe"]:
        maybe_body.extend(card_html(c) for c in vm["views"]["maybe"])
    else:
        maybe_body.append('<div class="foot">今天没有中间档的条目。</div>')
    maybe_body.append(settled_html(vm["views"].get("maybe_settled")))
    parts.append('<section class="view" data-view="maybe">'
                 '<template class="view-tpl">' + "".join(maybe_body) + '</template>'
                 + CAT_EMPTY + '</section>')

    excluded_body = ['<div class="foot">没被选中的帖子；写了原因的会显示，没写就是未说明原因。</div>']
    if excluded:
        excluded_body.extend(card_html(c, excluded=True) for c in excluded)
    else:
        excluded_body.append('<div class="foot">没有需要复查的条目。</div>')
    parts.append('<section class="view" data-view="excluded">'
                 '<template class="view-tpl">' + "".join(excluded_body) + '</template>'
                 + CAT_EMPTY + '</section>')

    if vm.get("mode") == "content":
        stats_line = (f'扫描 {s["scanned"]} 条 · 内容项 {s.get("content_items", 0)} 个'
                      f' · 入选 {s["selected"]} 条 · 可能有价值 {s["maybe"]} 条{tr_note}'
                      + (f' · {window_label(vm["window"])}（北京时间）' if vm.get("window") else ""))
    else:
        head = f'扫描 {s["scanned"]} 条'
        if s.get("candidates") is not None:
            head += f' · 候选 {s["candidates"]} 条'
        stats_line = (head + f' · 入选 {s["selected"]} 条 · 可能有价值 {s["maybe"]} 条{tr_note}'
                      + (f' · {window_label(vm["window"])}（北京时间）' if vm.get("window") else ""))
    parts.append(
        f'<div class="foot stats">{esc(stats_line)}</div></div>'
        f"<script>{HTML_SCRIPT}</script></body></html>"
    )
    return "".join(parts)


def _md_card(c: dict, indent: str = "", show_event: bool = True,
             show_why: bool = True) -> list[str]:
    """Markdown 版卡片；事件块递归展开，每条保留各自的作者。"""
    if c.get("kind") == "group":
        out = [f'{indent}**同一个观点 · {c["title"]}**'
               f'（{c["n_authors"]} 位作者 · {c["count"]} 条）']
        if c.get("overview"):
            out.append(f'{indent}> 整体总结：{c["overview"]}')
        for t in c.get("terms") or []:
            out.append(f'{indent}> {t["term"]}：{t["explain"]}')
        for inner in c["views"]:
            out += _md_card(inner, indent + "  ", show_event=False, show_why=False)
        if c.get("why"):
            out.append(f'{indent}为什么：{c["why"]}')
        out.append("")
        return out
    if c.get("kind") == "content_group":
        out = [f'{indent}**主题 · {c["title"]}**（{c["count"]} 个内容项）']
        if c.get("overview"):
            out.append(f'{indent}> 整体总结：{c["overview"]}')
        for t in c.get("terms") or []:
            out.append(f'{indent}> {t["term"]}：{t["explain"]}')
        for inner in c["cards"]:
            out += _md_card(inner, indent + "  ", show_event=False)
        out.append("")
        return out
    if c.get("kind") == "content":
        ctag = f'【{c["tier_label"]}】' if c.get("tier_label") else ""
        title = c.get("title") or ""
        head = f'**{title}** · ' if title else ""
        out = [f'{indent}- {ctag}{head}{c.get("summary") or ""}']
        for t in c.get("terms") or []:
            out.append(f'{indent}  > {t["term"]}：{t["explain"]}')
        for s in c.get("sources") or []:
            mark = "根帖" if s.get("is_root") else "关联"
            a = s.get("author") or {}
            body = one_line(s.get("body") or "", 100)
            out.append(f'{indent}  - [{mark}] {a.get("name")} @{a.get("handle")}'
                       f' · {body} {s.get("url")}')
        if c.get("why") and show_why:
            out.append(f'{indent}  为什么：{c["why"]}')
        out.append("")
        return out
    tag = f'【{c["tier_label"]}】' if c.get("tier_label") else ""
    if c.get("kind") == "cluster":
        topic = c.get("topic") or c.get("event") or ""
        head = f'**{topic}** · ' if topic and show_event else ""
        out = [f'{indent}- {tag}{head}{c.get("overview") or c["summary"]}']
        for t in c.get("terms") or []:
            out.append(f'{indent}  > {t["term"]}：{t["explain"]}')
        for e in c["entries"]:
            out.append(f'{indent}  - {e["time"]} {e["summary"]} {e["url"]}')
        out.append(f'{indent}  {c["author"]["name"]} @{c["author"]["handle"]}'
                   f' · 同一观点 {c["count"]} 条')
        out.append("")
        return out
    text = c.get("summary") or (c.get("body") or "")[:80]
    out = [f'{indent}- {tag}{text}']
    for t in c.get("terms") or []:
        out.append(f'{indent}  > {t["term"]}：{t["explain"]}')
    topic = c.get("topic") or c.get("event") or ""
    if topic and show_event:
        out.append(f'{indent}  观点：{topic}')
    if c.get("why") and show_why:
        out.append(f'{indent}  为什么：{c["why"]}')
    out.append(f'{indent}  {c["author"]["name"]} @{c["author"]["handle"]} · {c["url"]}')
    return out


def render_markdown(vm: dict) -> str:
    s = vm["stats"]
    lines = [f'# {vm["date"]} 值得看', ""]
    if vm.get("brief"):
        lines += [f'- {it}' for it in brief_items(vm["brief"])]
        lines.append("")
    if vm.get("mode") == "content":
        lines += [f'扫描 {s["scanned"]} 条 · 内容项 {s.get("content_items", 0)} 个 · 入选 {s["selected"]} 条', ""]
    else:
        head = f'扫描 {s["scanned"]} 条'
        if s.get("candidates") is not None:
            head += f' · 候选 {s["candidates"]} 条'
        lines += [head + f' · 入选 {s["selected"]} 条', ""]
    for group in vm["views"]["all"]:
        lines.append(f'## {group["category"]}')
        for c in group["items"]:
            lines += _md_card(c)
        lines.append("")
    settled = vm["views"].get("all_settled") or []
    if settled:
        lines.append("## 已在前面的 Tab 展示")
        for row in settled:
            lines += _md_card(row["item"])
        lines.append("")
    return "\n".join(lines)


def write(vm: dict, name: str) -> dict:
    # 按日期分目录：out/<date>/<name>.html|md
    day_dir = os.path.join(common.OUT_DIR, vm["date"])
    os.makedirs(day_dir, exist_ok=True)
    html_path = os.path.join(day_dir, f"{name}.html")
    md_path = os.path.join(day_dir, f"{name}.md")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(render_html(vm))
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(vm))
    return {"html": html_path, "md": md_path}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--digest", default=None,
                    help="指定 digest 文件（默认 src/data/digest/<date>.json；测试可指向 renders）")
    ap.add_argument("--out", default=None, help="输出文件名（不含扩展名），默认 <date>")
    args = ap.parse_args()

    structured = common.load_json(common.structured_path(args.date))
    digest_file = os.path.abspath(args.digest) if args.digest \
        else common.digest_path(args.date)
    digest = common.load_json(digest_file)
    if not structured:
        print(f"没有结构化数据：{common.structured_path(args.date)}，先跑 build.py", file=sys.stderr)
        return 1
    if not digest:
        print(f"没有判断结果：{digest_file}，先让 AI 生成", file=sys.stderr)
        return 1

    vm = build_view(structured, digest)
    if not vm["stats"]["selected"]:
        print("没有入选条目", file=sys.stderr)
        return 1

    paths = write(vm, args.out or args.date)
    s = vm["stats"]
    if vm.get("mode") == "content":
        summary = (f'扫描 {s["scanned"]} · 内容项 {s.get("content_items", 0)}'
                   f' · 入选 {s["selected"]}（必看 {s["must"]}）')
    elif s.get("candidates") is not None:
        summary = f'扫描 {s["scanned"]} · 候选 {s["candidates"]} · 入选 {s["selected"]}（必看 {s["must"]}）'
    else:
        summary = f'扫描 {s["scanned"]} · 入选 {s["selected"]}（必看 {s["must"]}）'
    print(summary)
    print(f'HTML: {paths["html"]}\nMD:   {paths["md"]}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
