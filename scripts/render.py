#!/usr/bin/env python3
"""渲染层：data/structured + data/digest → out/<date>.html|.md。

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
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

CATEGORY_ORDER = ["工作流与产品", "模型与能力", "研究与方法", "市场观察",
                  "人事与组织", "安全", "基建与平台", "AI 官方速览", "其他"]
TIER_LABEL = {"must": "必看", "watch": "观察", "maybe": "可能有价值"}
NO_TEXT_LANGS = {"zxx", "art", "qst"}
DOWN_REASONS = ("不感兴趣", "水", "已知道", "广告")
SHORT_POST_MAX = 90     # 短于这个字数就是「一眼能读完」，不给总结只放原文

HTML_STYLE = """
:root{
  --bg:#f7f7f5; --card:#fff; --text:#1a1a18; --muted:#6b6b66;
  --line:#e6e6e1; --accent:#2f5d50; --up:#1f7a4d; --down:#b4483c;
  --tab:#e9e9e4;
}
@media (prefers-color-scheme: dark){
  :root{ --bg:#141413; --card:#1e1e1c; --text:#ecece8; --muted:#9a9a94;
         --line:#2e2e2b; --accent:#7fc4ac; --up:#5ec98d; --down:#e07b6e;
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
header h1{font-size:24px; margin:0 0 6px; letter-spacing:-.01em}
.meta{color:var(--muted); font-size:13px; margin-bottom:18px}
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
.off-head{margin:24px 0 10px; padding-top:16px; border-top:1px solid var(--line)}
.catnav{
  position:sticky; top:0; z-index:5; background:var(--bg);
  display:none; gap:6px; flex-wrap:wrap; padding:8px 0 10px;
  border-bottom:1px solid var(--line); margin-bottom:6px;
}
.catnav.on{display:flex}
.catnav button{
  border:1px solid var(--line); background:transparent; color:var(--muted);
  font:inherit; font-size:12.5px; padding:4px 11px; border-radius:999px; cursor:pointer;
}
.catnav button:hover{border-color:var(--accent); color:var(--accent)}
.catnav button .n{opacity:.6; margin-left:5px}
h2{font-size:14px; font-weight:600; color:var(--muted);
   letter-spacing:.04em; margin:28px 0 10px; padding-bottom:6px;
   border-bottom:1px solid var(--line); scroll-margin-top:56px}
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
.xreason::before{content:"排除原因 · "; color:var(--down); font-weight:600}
.tags{display:flex; gap:6px; align-items:center; flex-wrap:wrap}
.tag{font-size:11.5px; padding:2px 8px; border-radius:999px; border:1px solid var(--line); color:var(--muted)}
.tag.tier-must{color:#fff; background:var(--accent); border-color:var(--accent)}
.tag.tier-watch{color:var(--accent); border-color:var(--accent)}
.tag.tier-maybe{color:var(--muted); border-color:var(--muted); border-style:dashed}
.tag.mine{color:var(--accent); border-color:var(--accent); background:transparent; font-weight:600}
.tag.event{color:var(--text); border-style:dashed}
a.src{font-size:12.5px; color:var(--accent); text-decoration:none}
a.src:hover{text-decoration:underline}
.vote{margin-left:auto; display:flex; gap:4px}
.vote button{
  border:1px solid var(--line); background:transparent; color:var(--muted);
  width:32px; height:28px; border-radius:8px; cursor:pointer; font-size:14px;
  transition:all .12s;
}
.vote button:hover{border-color:var(--accent); color:var(--accent)}
.vote button.on-up{background:var(--up); border-color:var(--up); color:#fff}
.vote button.on-down{background:var(--down); border-color:var(--down); color:#fff}
.vote button.star{border-color:var(--accent); color:var(--accent)}
.vote button.star.on-star{background:var(--accent); border-color:var(--accent); color:#fff}
.reasons{display:none; gap:6px; flex-wrap:wrap; margin-top:10px}
.reasons.show{display:flex}
.reasons::before{content:"为什么踩？"; color:var(--muted); font-size:12px; align-self:center}
.reasons button{
  border:1px solid var(--line); background:transparent; color:var(--muted);
  font:inherit; font-size:12px; padding:2px 10px; border-radius:999px; cursor:pointer;
}
.reasons button.on{background:var(--down); border-color:var(--down); color:#fff}
.bar{
  position:fixed; left:0; right:0; bottom:0; z-index:20; background:var(--card);
  border-top:1px solid var(--line); padding:10px 16px;
  display:flex; gap:10px; align-items:center; justify-content:center;
  font-size:13px; backdrop-filter:blur(8px);
}
.bar .count{color:var(--muted)}
.bar button{
  background:var(--accent); color:#fff; border:none; border-radius:8px;
  padding:7px 14px; font-size:13px; cursor:pointer;
}
.toast{
  position:fixed; bottom:64px; left:50%; transform:translateX(-50%); z-index:30;
  background:var(--text); color:var(--bg); padding:8px 16px; border-radius:8px;
  font-size:13px; opacity:0; transition:opacity .2s; pointer-events:none;
}
.toast.show{opacity:1}
.foot{color:var(--muted); font-size:12.5px; margin-top:40px; line-height:1.8}
"""

HTML_SCRIPT = """
const DATE = document.body.dataset.date;
const KEY = 'xdigest:' + DATE;
const LIVE = location.protocol.startsWith('http');
let state = {}, reasons = {}, interest = {};
try { state = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { state = {}; }
try { reasons = JSON.parse(localStorage.getItem(KEY + ':r') || '{}'); } catch (e) { reasons = {}; }
try { interest = JSON.parse(localStorage.getItem(KEY + ':i') || '{}'); } catch (e) { interest = {}; }

function save(){
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
    localStorage.setItem(KEY + ':r', JSON.stringify(reasons));
    localStorage.setItem(KEY + ':i', JSON.stringify(interest));
  } catch(e){}
}

function paint(){
  document.querySelectorAll('.vote').forEach(v => {
    const ids = idsOf(v), id = ids[0];
    const up = v.querySelector('.up'), down = v.querySelector('.down');
    const star = v.querySelector('.star');
    up.classList.toggle('on-up', state[id] === 1);
    down.classList.toggle('on-down', state[id] === -1);
    if (star) star.classList.toggle('on-star', starOn(id, v));
  });
  // 「感兴趣」里取消兴趣的卡片挪到本视图末尾，不隐藏、也不移出
  reorderMine();
  document.querySelectorAll('.reasons').forEach(box => {
    const id = idsOf(box)[0];
    box.classList.toggle('show', state[id] === -1);
    box.querySelectorAll('button').forEach(b =>
      b.classList.toggle('on', reasons[id] === b.dataset.r));
  });
  const ids = Object.keys(state);
  const upN = ids.filter(k => state[k] === 1).length;
  const downN = ids.filter(k => state[k] === -1).length;
  // 星默认跟随 AI，所以这里只数「用户自己标了不感兴趣」的
  const offN = Object.keys(interest).filter(k => interest[k] === -1).length;
  document.querySelector('.count').textContent = LIVE
    ? '已实时保存 · 赞 ' + upN + ' · 踩 ' + downN + ' · 标不感兴趣 ' + offN
    : '已标记 ' + (upN + downN + Object.keys(interest).length) + ' 条（赞 ' + upN + ' · 踩 ' + downN + ' · 标不感兴趣 ' + offN + '）';
}

// 一张卡可能代表一簇帖子（data-ids），也可能只有一条（data-id）
function idsOf(el){
  const raw = el.dataset.ids || el.dataset.id || '';
  return raw.split(',').filter(Boolean);
}

// 星亮不亮：用户表过态就听用户的，没表态就跟随 AI 的 relevance
function starOn(id, voteEl){
  if (interest[id]) return interest[id] === 1;
  const v = voteEl || document.querySelector('.vote[data-id="' + id + '"]');
  return !!(v && v.dataset.ai === '1');
}

// 「感兴趣」视图重排：感兴趣的在上，取消了的挪到末尾并给个小标题
function reorderMine(){
  const sec = document.querySelector('section.view[data-view="mine"]');
  if (!sec) return;
  const cards = Array.from(sec.querySelectorAll('.card[data-id]'));
  cards.forEach((c, i) => { if (c.dataset.ord === undefined) c.dataset.ord = i; });
  const on = [], off = [];
  cards.forEach(c => {
    const v = c.querySelector('.vote');
    (v && starOn(c.dataset.id, v) ? on : off).push(c);
  });
  const byOrd = (a, b) => Number(a.dataset.ord) - Number(b.dataset.ord);
  on.sort(byOrd); off.sort(byOrd);
  const old = sec.querySelector('.off-head');
  if (old) old.remove();
  on.forEach(c => sec.appendChild(c));
  if (off.length) {
    const h = document.createElement('div');
    h.className = 'foot off-head';
    h.textContent = '你标了不感兴趣的 ' + off.length + ' 条（点 ★ 放回上面）';
    sec.appendChild(h);
    off.forEach(c => sec.appendChild(c));
  }
}

function areaOf(id){
  const v = document.querySelector('.vote[data-id="' + id + '"]');
  return (v && v.dataset.area) || 'all';
}

function push(id){
  if (!LIVE) return;
  fetch('/api/label', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({tweet_id:id, verdict: state[id] || 0, date: DATE,
                          area: areaOf(id), interest: interest[id] || 0,
                          reason: state[id] === -1 ? (reasons[id] || null) : null})
  }).catch(()=>{});
}

function setVote(id, v){
  state[id] = (state[id] === v) ? 0 : v;
  if (state[id] === 0) delete state[id];
  if (state[id] !== -1) delete reasons[id];
  save(); paint(); push(id);
}

// ★ 两态：亮＝感兴趣，暗＝不感兴趣（点一下翻转，AI 猜错了就靠这个纠正）
function setInterest(id){
  interest[id] = starOn(id) ? -1 : 1;
  save(); paint(); push(id);
}

function setReason(id, r){
  reasons[id] = (reasons[id] === r) ? undefined : r;
  if (!reasons[id]) delete reasons[id];
  save(); paint(); push(id);
}

function buildFeedback(){
  const lines = ['#fb ' + DATE];
  Object.keys(state).forEach(id => {
    const mark = areaOf(id) === 'excluded' ? '!' : '';
    if (state[id] === 1) lines.push(mark + '+ ' + id);
    if (state[id] === -1) lines.push(mark + '- ' + id + (reasons[id] ? ' ' + reasons[id] : ''));
  });
  Object.keys(interest).forEach(id => {
    lines.push((interest[id] === 1 ? '*+ ' : '*- ') + id);
  });
  return lines.join('\\n');
}

async function copyFeedback(){
  if (Object.keys(state).length === 0){ toast('还没有标记任何一条'); return; }
  const text = buildFeedback();
  try { await navigator.clipboard.writeText(text); }
  catch (e) {
    const ta = document.createElement('textarea');
    ta.value = text; document.body.appendChild(ta); ta.select();
    document.execCommand('copy'); ta.remove();
  }
  toast('已复制，粘贴到聊天里即可');
}

function toast(msg){
  const el = document.querySelector('.toast');
  el.textContent = msg; el.classList.add('show');
  setTimeout(() => el.classList.remove('show'), 1800);
}

function switchView(name){
  document.querySelectorAll('.tabs button').forEach(b =>
    b.classList.toggle('on', b.dataset.view === name));
  document.querySelectorAll('section.view').forEach(s =>
    s.classList.toggle('on', s.dataset.view === name));
  window.scrollTo({top: 0, behavior: 'smooth'});
}

document.querySelectorAll('.catnav button').forEach(btn => {
  btn.addEventListener('click', () => {
    const el = document.getElementById(btn.dataset.target);
    if (el) el.scrollIntoView({behavior: 'smooth', block: 'start'});
  });
});

document.querySelectorAll('.vote button').forEach(btn => {
  btn.addEventListener('click', () => {
    const id = btn.closest('.vote').dataset.id;
    if (btn.classList.contains('star')) { setInterest(id); return; }
    setVote(id, btn.classList.contains('up') ? 1 : -1);
  });
});
document.querySelectorAll('.reasons button').forEach(btn => {
  btn.addEventListener('click', () => setReason(btn.closest('.reasons').dataset.id, btn.dataset.r));
});
document.querySelectorAll('.tabs button').forEach(btn =>
  btn.addEventListener('click', () => switchView(btn.dataset.view)));

const copyBtn = document.querySelector('.bar .copy');
if (copyBtn) copyBtn.addEventListener('click', copyFeedback);

async function loadRemote(){
  if (!LIVE) return;
  try {
    const r = await fetch('/api/labels?date=' + DATE);
    const j = await r.json();
    (j.labels || []).forEach(l => {
      if (l.verdict) state[l.tweet_id] = l.verdict;
      if (l.reason) reasons[l.tweet_id] = l.reason;
      if (l.interest) interest[l.tweet_id] = l.interest;
    });
    save(); paint();
  } catch (e) {}
}

paint();
loadRemote();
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
        "tier": tier,
        "tier_label": TIER_LABEL.get(tier or "", ""),
        "event": item.get("event") or "",
        "thread": item.get("thread") or "",
        "category": item.get("category") or "其他",
        "summary": summary,
        "body": body_full,
        "short": short,
        "why": item.get("why") or "",
        "exclude_reason": item.get("reason") or "",
        "relevance": item.get("relevance") or "",
        "script": script,
    }


TIER_RANK = {"must": 3, "watch": 2, "maybe": 1}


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
              "url": c["url"]} for c in group]),
        "tier": best.get("tier"),
        "tier_label": best.get("tier_label"),
        "event": lead.get("event") or latest.get("event") or "",
        "category": lead.get("category") or latest.get("category") or "其他",
        "relevance": "high" if any(c.get("relevance") == "high" for c in group) else "",
        "exclude_reason": next(iter(reasons)) if len(reasons) == 1 else "",
    }


def merge_clusters(cards: list[dict]) -> list[dict]:
    """同一作者 + 同一 thread（其次 event）的多条，合成一张卡。

    thread 由判断那一步的 AI 写：同一作者短时间内表达同一论点的几条给同一个值。
    事件名（event）只对入选帖有意义，中间档和被排除的帖子靠 thread 归组。
    """
    buckets: dict[tuple, list] = {}
    order: list = []
    for c in cards:
        key = ((c.get("author") or {}).get("handle") or "",
               c.get("thread") or c.get("event") or "")
        if not key[1]:
            order.append(c)
            continue
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(c)
    out: list[dict] = []
    for o in order:
        if isinstance(o, dict):
            out.append(o)
        else:
            group = buckets[o]
            out.append(merge_group(group) if len(group) > 1 else group[0])
    return out


def build_view(structured: dict, digest: dict) -> dict:
    posts = {p["tweet_id"]: p for p in structured.get("posts") or []}
    items = [i for i in digest.get("items") or [] if i.get("tweet_id") in posts]
    selected = [i for i in items if i.get("selected")]
    maybe = [i for i in items if not i.get("selected") and i.get("tier") == "maybe"]
    excluded = [i for i in items
                if not i.get("selected") and i.get("tier") != "maybe"]
    must = [i for i in selected if i.get("tier") == "must"]
    mine = [i for i in items if i.get("relevance") == "high"]

    groups: dict[str, list] = {}
    for i in selected:
        groups.setdefault(i.get("category") or "其他", []).append(make_card(posts[i["tweet_id"]], i, "all"))
    ordered = [(c, groups.pop(c)) for c in CATEGORY_ORDER if c in groups]
    ordered += sorted(groups.items(), key=lambda kv: -len(kv[1]))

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
            "candidates": s.get("candidates", 0),
            "retweets": s.get("retweets", 0),
            "replies": s.get("replies", 0),
            "selected": len(selected),
            "must": len(must),
            "maybe": len(maybe),
            "mine": len(mine),
            "excluded": len(excluded),
            "need_translation": need_tr,
            "translated": translated,
        },
        "views": {
            "must": merge_clusters([make_card(posts[i["tweet_id"]], i, "must") for i in must]),
            "all": [{"category": c, "items": merge_clusters(cards)} for c, cards in ordered],
            "maybe": merge_clusters([make_card(posts[i["tweet_id"]], i, "maybe") for i in maybe]),
            "mine": merge_clusters([make_card(posts[i["tweet_id"]], i, "mine") for i in mine]),
            "excluded": merge_clusters([make_card(posts[i["tweet_id"]], i, "excluded")
                                        for i in excluded]),
        },
    }


def avatar_html(author: dict) -> str:
    url = (author or {}).get("avatar") or ""
    initial = esc(((author or {}).get("name") or (author or {}).get("handle") or "?")[:1].upper())
    img = ""
    if url:
        img = (f'<img src="{esc(url)}" alt="" loading="lazy" referrerpolicy="no-referrer" '
               f'onerror="this.style.display=\'none\'">')
    return f'<span class="avatar-wrap">{img}<span class="fallback">{initial}</span></span>'


def vote_box(card: dict, excluded: bool = False) -> str:
    """★↑↓。簇卡一组按钮同时作用于组内所有帖子，所以带 data-ids。"""
    ids = card.get("tweet_ids") or [card["tweet_id"]]
    ids_attr = (f' data-ids="{esc(",".join(ids))}"' if len(ids) > 1 else "")
    ai_attr = ' data-ai="1"' if card.get("relevance") == "high" else ""
    return (
        f'<div class="vote" data-id="{esc(ids[0])}"{ids_attr}'
        f' data-area="{esc(card.get("area") or "all")}"{ai_attr}>'
        f'<button class="star" title="感兴趣 / 不感兴趣（点一下切换）">★</button>'
        f'<button class="up" title="{"漏选了，应该看" if excluded else "值得看"}">↑</button>'
        f'<button class="down" title="不值得看">↓</button>'
        f'</div>'
    )


def reasons_box(ids: list[str]) -> str:
    ids_attr = (f' data-ids="{esc(",".join(ids))}"' if len(ids) > 1 else "")
    return (f'<div class="reasons" data-id="{esc(ids[0])}"{ids_attr}>'
            + "".join(f'<button data-r="{r}">{r}</button>' for r in DOWN_REASONS)
            + "</div>")


def cluster_html(cl: dict, *, excluded: bool = False) -> str:
    """同一作者表达同一个意思的几条：一张卡 + 观点时间线，每条原文可展开。"""
    author = cl.get("author") or {}
    ids = cl["tweet_ids"]
    tier = cl.get("tier")
    tier_html = (f'<span class="tag tier-{esc(tier)}">{esc(cl.get("tier_label"))}</span>'
                 if tier else "")
    event = cl.get("event") or ""
    event_html = f'<span class="tag event">{esc(event)}</span>' if event else ""
    thread_html = ('<span class="tag thread">同一个观点</span>'
                   if cl.get("count", 1) > 1 else "")
    cat = cl.get("category") or ""
    cat_html = (f'<span class="tag">{esc(cat)}</span>'
                if cat and cat != "其他" and not excluded else "")
    mine_html = '<span class="tag mine">★ 命中兴趣</span>' if cl.get("relevance") == "high" else ""
    rows = []
    for i, e in enumerate(cl["entries"]):
        body = (e.get("body") or "").strip()
        text = (e.get("summary") or "").strip() or one_line(body, 120)
        # 最新一条通常是作者最后下的结论，加粗做扫读锚点
        lead_cls = " lead" if i == len(cl["entries"]) - 1 else ""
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
            f'<span class="line{lead_cls}">{esc(text)}</span> {links}'
            f'{more}</li>')
    rows_html = "".join(rows)
    # 已排除：只有整组原因一致时才在组卡上写一次，避免把单条的原因安给整组
    xreason = (f'<p class="xreason">{esc(cl["exclude_reason"])}</p>'
               if excluded and cl.get("exclude_reason") else "")
    return (
        f'<article class="card cluster{" excluded" if excluded else ""}" data-id="{esc(ids[0])}">'
        f'<div class="card-head">'
        f'{avatar_html(author)}'
        f'<span class="author">{esc(author.get("name"))}</span>'
        f'<span class="handle">@{esc(author.get("handle"))}</span>'
        f'<span class="range">{esc(cl["time_range"])} · {cl["count"]} 条</span>'
        f'</div>'
        f'<ul class="thread">{rows_html}</ul>'
        f'{xreason}'
        f'<div class="tags">{tier_html}{mine_html}{thread_html}{event_html}{cat_html}'
        f'{vote_box(cl, excluded)}</div>{reasons_box(ids)}</article>'
    )


def card_html(card: dict, *, excluded: bool = False) -> str:
    if card.get("kind") == "cluster":
        return cluster_html(card, excluded=excluded)
    author = card.get("author") or {}
    tid = esc(card["tweet_id"])
    tier = card.get("tier")
    tier_html = (f'<span class="tag tier-{esc(tier)}">{esc(card.get("tier_label"))}</span>'
                 if tier else "")
    event_html = (f'<span class="tag event">{esc(card["event"])}</span>'
                  if card.get("event") else "")
    cat = card.get("category") or ""
    cat_html = (f'<span class="tag">{esc(cat)}</span>'
                if cat and cat != "其他" and not excluded else "")
    mine_html = '<span class="tag mine">★ 命中兴趣</span>' if card.get("relevance") == "high" else ""
    reasons_html = reasons_box([card["tweet_id"]])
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
    xreason = f'<p class="xreason">{esc(card["exclude_reason"])}</p>' if excluded else ""
    summary_html = (f'<p class="summary">{esc(card["summary"])}</p>'
                    if card.get("summary") else "")
    return (
        f'<article class="card{" excluded" if excluded else ""}" data-id="{tid}">'
        f'<div class="card-head">'
        f'{avatar_html(author)}'
        f'<span class="author">{esc(author.get("name"))}</span>'
        f'<span class="handle">@{esc(author.get("handle"))}</span>'
        f'<span class="time">{esc(card.get("time_local"))}</span>'
        f'</div>'
        f'{summary_html}{body}{why}{xreason}'
        f'<div class="tags">{tier_html}{mine_html}{event_html}{cat_html}'
        f'<a class="src" href="{esc(card["url"])}" target="_blank" rel="noopener">原帖 ↗</a>'
        f'{vote_box(card, excluded)}</div>{reasons_html}</article>'
    )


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
        f'<div class="meta">扫描 {s["scanned"]} 条 · 候选 {s["candidates"]} 条'
        f' · 入选 {s["selected"]} 条 · 可能有价值 {s["maybe"]} 条{tr_note}'
        + (f' · {window_label(vm["window"])}（北京时间）' if vm.get("window") else "")
        + "</div>",
        "</header>",
        '<div class="tabs">'
        f'<button class="on" data-view="mine">感兴趣 {s["mine"]}</button>'
        f'<button data-view="must">必看 {len(must)}</button>'
        f'<button data-view="all">全部 {s["selected"]}</button>'
        f'<button data-view="maybe">可能有价值 {s["maybe"]}</button>'
        f'<button data-view="excluded">已排除 {len(excluded)}</button>'
        "</div>",
    ]
    parts.append('<section class="view on" data-view="mine">')
    parts.append('<div class="foot">按 `judge.json` 里写的关注方向挑出来的——'
                 '通用价值可能一般，但对你有用，不限入选/中间档。'
                 '不感兴趣的，点卡片上的 ★，这条会挪到列表最下面。</div>')
    if vm["views"]["mine"]:
        parts.extend(card_html(c) for c in vm["views"]["mine"])
    else:
        parts.append('<div class="foot">今天没有命中你方向的帖子。</div>')
    parts.append("</section>")
    parts.append('<section class="view" data-view="must">')
    if must:
        parts.extend(card_html(c) for c in must)
    elif s["selected"]:
        parts.append('<div class="foot">今天没有达到必看阈值的帖子，切到「全部」看。</div>')
    else:
        parts.append('<div class="foot">今天没有入选的帖子。</div>')
    parts.append("</section>")

    parts.append('<section class="view" data-view="all">')
    parts.append('<nav class="catnav on">')
    for i, group in enumerate(groups):
        parts.append(f'<button data-target="cat-{i}">{esc(group["category"])}'
                     f'<span class="n">{len(group["items"])}</span></button>')
    parts.append("</nav>")
    for i, group in enumerate(groups):
        parts.append(f'<h2 id="cat-{i}">{esc(group["category"])}</h2>')
        parts.extend(card_html(c) for c in group["items"])
    parts.append("</section>")

    parts.append('<section class="view" data-view="maybe">')
    parts.append('<div class="foot">判断时拿不准、或者信息有点意思但不够进日报的。'
                 '觉得该升级就点 ↑。</div>')
    if vm["views"]["maybe"]:
        parts.extend(card_html(c) for c in vm["views"]["maybe"])
    else:
        parts.append('<div class="foot">今天没有中间档的条目。</div>')
    parts.append("</section>")

    parts.append('<section class="view" data-view="excluded">')
    parts.append('<div class="foot">没被选中的帖子和排除原因。'
                 '觉得某条应该看，就点 ↑。</div>')
    if excluded:
        parts.extend(card_html(c, excluded=True) for c in excluded)
    else:
        parts.append('<div class="foot">没有需要复查的条目。</div>')
    parts.append("</section>")

    parts.append(
        '<div class="foot">反馈：★ 标我感不感兴趣（用来纠正 AI 的方向判断），'
        '↑ / ↓ 标值不值得看，踩的时候顺手选个原因。不点就是中性。'
        '「已排除」里点 ↑ 表示漏选了。</div></div>'
        '<div class="bar"><span class="count">已标记 0 条</span>'
        '<button class="copy">复制反馈码</button></div><div class="toast"></div>'
        f"<script>{HTML_SCRIPT}</script></body></html>"
    )
    return "".join(parts)


def render_markdown(vm: dict) -> str:
    s = vm["stats"]
    lines = [f'# {vm["date"]} 值得看', "",
             f'扫描 {s["scanned"]} 条 · 候选 {s["candidates"]} 条 · 入选 {s["selected"]} 条', ""]
    for group in vm["views"]["all"]:
        lines.append(f'## {group["category"]}')
        for c in group["items"]:
            tag = f'【{c["tier_label"]}】' if c.get("tier_label") else ""
            if c.get("kind") == "cluster":
                lines.append(f'- {tag}{c["summary"]}')
                for e in c["entries"]:
                    lines.append(f'  - {e["time"]} {e["summary"]} {e["url"]}')
                if c.get("event"):
                    lines.append(f'  事件：{c["event"]}')
                lines.append(f'  {c["author"]["name"]} @{c["author"]["handle"]}'
                             f' · 同一观点 {c["count"]} 条')
                lines.append("")
                continue
            text = c.get("summary") or (c.get("body") or "")[:80]
            lines.append(f'- {tag}{text}')
            if c.get("event"):
                lines.append(f'  事件：{c["event"]}')
            if c.get("why"):
                lines.append(f'  为什么：{c["why"]}')
            lines.append(f'  {c["author"]["name"]} @{c["author"]["handle"]} · {c["url"]}')
        lines.append("")
    return "\n".join(lines)


def write(vm: dict, name: str) -> dict:
    os.makedirs(common.OUT_DIR, exist_ok=True)
    html_path = os.path.join(common.OUT_DIR, f"{name}.html")
    md_path = os.path.join(common.OUT_DIR, f"{name}.md")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(render_html(vm))
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(vm))
    return {"html": html_path, "md": md_path}


def mark_reported(date: str, digest: dict) -> int:
    state = common.read_state()
    reported = state.setdefault("reported", {})
    n = 0
    for item in digest.get("items") or []:
        if item.get("selected"):
            reported[item["tweet_id"]] = date
            n += 1
    common.write_state(state)
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--out", default=None, help="输出文件名（不含扩展名），默认 <date>")
    ap.add_argument("--no-mark-reported", action="store_true",
                    help="不把入选帖子记入 state.reported（测试用）")
    args = ap.parse_args()

    structured = common.load_json(common.structured_path(args.date))
    digest = common.load_json(common.digest_path(args.date))
    if not structured:
        print(f"没有结构化数据：{common.structured_path(args.date)}，先跑 build.py", file=sys.stderr)
        return 1
    if not digest:
        print(f"没有判断结果：{common.digest_path(args.date)}，先让 AI 生成", file=sys.stderr)
        return 1

    vm = build_view(structured, digest)
    if not vm["stats"]["selected"]:
        print("没有入选条目", file=sys.stderr)
        return 1

    paths = write(vm, args.out or args.date)
    if not args.no_mark_reported:
        n = mark_reported(args.date, digest)
        print(f"已记入已报：{n} 条")
    s = vm["stats"]
    print(f'扫描 {s["scanned"]} · 候选 {s["candidates"]} · 入选 {s["selected"]}（必看 {s["must"]}）')
    print(f'HTML: {paths["html"]}\nMD:   {paths["md"]}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
