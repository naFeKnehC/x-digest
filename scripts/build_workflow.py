#!/usr/bin/env python3
"""把 workflow.mmd 预渲染为浅色 / 深色两版 SVG，并注入 workflow.html。

- 只依赖标准库和 npx（临时调用 @mermaid-js/mermaid-cli）。
- 可用 MMDC_BIN 指定离线 mermaid-cli 入口（src/cli.js 或可执行文件），避免联网安装。
- 生成结果直接内联进 HTML，运行时不加载 mermaid.js 或任何外部资源。
- 注入范围限定在 <!-- FLOW_SVG_START --> / <!-- FLOW_SVG_END --> 之间。

用法：
    python3 scripts/build_workflow.py
    python3 scripts/build_workflow.py --check   # 只校验现有 HTML
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MMD_PATH = ROOT / "src" / "docs" / "workflow.mmd"
HTML_PATH = ROOT / "src" / "docs" / "workflow.html"

START = "<!-- FLOW_SVG_START -->"
END = "<!-- FLOW_SVG_END -->"

MMDC_PACKAGE = "@mermaid-js/mermaid-cli@12.2.0"
MMDC_ENV = "MMDC_BIN"
FONT_FAMILY = "PingFang SC, Microsoft YaHei, sans-serif"

LIGHT_THEME = {
    "fontFamily": FONT_FAMILY,
    "fontSize": "14px",
    "background": "#f6f7f9",
    "primaryColor": "#eef4ff",
    "primaryTextColor": "#1f2937",
    "primaryBorderColor": "#2563eb",
    "lineColor": "#64748b",
    "secondaryColor": "#f1f5f9",
    "tertiaryColor": "#ffffff",
    "clusterBkg": "#ffffff",
    "clusterBorder": "#cbd5e1",
    "titleColor": "#475569",
    "edgeLabelBackground": "#f6f7f9",
}

DARK_THEME = {
    "fontFamily": FONT_FAMILY,
    "fontSize": "14px",
    "background": "#0f1115",
    "primaryColor": "#1c2740",
    "primaryTextColor": "#e6e8ec",
    "primaryBorderColor": "#3b82f6",
    "lineColor": "#94a3b8",
    "secondaryColor": "#1f2530",
    "tertiaryColor": "#171a21",
    "clusterBkg": "#171a21",
    "clusterBorder": "#2a2f3a",
    "titleColor": "#9aa1ab",
    "edgeLabelBackground": "#0f1115",
}

# workflow.mmd 里 classDef 使用的浅色 -> 深色映射
DARK_COLOR_MAP = {
    "#eef4ff": "#1c2740",  # 脚本底
    "#2563eb": "#3b82f6",  # 脚本边
    "#1e3a8a": "#dbeafe",  # 脚本字
    "#f5f3ff": "#241d3f",  # AI 底
    "#6d28d9": "#a78bfa",  # AI 边
    "#4c1d95": "#ede9fe",  # AI 字
    "#f1f5f9": "#1f2530",  # 状态底
    "#475569": "#94a3b8",  # 状态边
    "#334155": "#e2e8f0",  # 状态字
}

FLOWCHART_CONFIG = {
    "curve": "basis",
    "nodeSpacing": 38,
    "rankSpacing": 55,
    "htmlLabels": True,
    "padding": 10,
}

# data-node 需要覆盖的 12 个说明节点（n5a / n5b 复用 n5 的说明）
DETAIL_NODES = [f"n{i}" for i in range(12)]


def die(message: str) -> None:
    sys.exit(f"错误：{message}")


def render_svg(mmd_text: str, theme: dict, tag: str, workdir: Path) -> str:
    mmd_path = workdir / f"{tag}.mmd"
    svg_path = workdir / f"{tag}.svg"
    config_path = workdir / f"{tag}.config.json"

    mmd_path.write_text(mmd_text, encoding="utf-8")
    config_path.write_text(
        json.dumps(
            {
                "theme": "base",
                "themeVariables": theme,
                "flowchart": FLOWCHART_CONFIG,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    mmdc_bin = os.environ.get(MMDC_ENV)
    if mmdc_bin:
        mmdc_bin = os.path.expanduser(mmdc_bin)
        cmd = ["node", mmdc_bin] if mmdc_bin.endswith((".js", ".cjs", ".mjs")) else [mmdc_bin]
    else:
        cmd = ["npx", "--yes", MMDC_PACKAGE]
    cmd += [
        "-i",
        str(mmd_path),
        "-o",
        str(svg_path),
        "-c",
        str(config_path),
        "-b",
        "transparent",
    ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        die(f"mermaid-cli 渲染 {tag} 失败（退出码 {proc.returncode}）")
    if not svg_path.exists():
        die(f"mermaid-cli 未生成 {svg_path}")
    return svg_path.read_text(encoding="utf-8")


def add_data_nodes(svg: str) -> str:
    """给 <g class="node ..."> 加上 data-node="nX"，便于点击绑定。"""
    pattern = re.compile(r'<g class="node\b[^"]*"[^>]*>')

    def repl(match: re.Match[str]) -> str:
        tag = match.group(0)
        id_match = re.search(
            r'(?<![\w-])id="[^"]*flowchart-(n\d+(?:a|b)?)-\d+"', tag
        )
        if not id_match:
            return tag
        return tag[:-1] + f' data-node="{id_match.group(1)}">'

    return pattern.sub(repl, svg)


def scope_ids(svg: str, prefix: str) -> str:
    """给 SVG 内所有 id 加前缀，避免 light / dark 两版内联后 id 冲突。"""
    ids: list[str] = []
    seen: set[str] = set()
    for match in re.finditer(r'(?<![\w-])id="([^"]+)"', svg):
        value = match.group(1)
        if value not in seen:
            seen.add(value)
            ids.append(value)

    svg = re.sub(
        r'(?<![\w-])id="([^"]+)"', lambda m: f'id="{prefix}{m.group(1)}"', svg
    )

    # 长 id 先替换，避免 my-svg 抢先匹配 my-svg-gradient
    for old in sorted(ids, key=len, reverse=True):
        new = prefix + old
        svg = svg.replace(f"url(#{old})", f"url(#{new})")
        svg = svg.replace(f'xlink:href="#{old}"', f'xlink:href="#{new}"')
        svg = svg.replace(f'href="#{old}"', f'href="#{new}"')
        # 样式表中的 #id 选择器
        svg = re.sub(r"#" + re.escape(old) + r"(?=[\s,{:>~+.]|$)", "#" + new, svg)

    def aria_repl(match: re.Match[str]) -> str:
        refs = [
            ref if ref.startswith(prefix) else prefix + ref
            for ref in match.group(2).split()
        ]
        return match.group(1) + " ".join(refs) + '"'

    return re.sub(r'(aria-(?:labelledby|describedby)=")([^"]*)"', aria_repl, svg)


def polish_svg(svg: str, prefix: str) -> str:
    svg = re.sub(r"<\?xml[^>]*\?>\s*", "", svg)
    svg = re.sub(r"<!DOCTYPE[^>]*>\s*", "", svg)
    # 去掉 mermaid 写死的 max-width，让 SVG 跟随容器宽度
    svg = re.sub(r'style="max-width:[^"]*"', 'style="background-color:transparent"', svg)
    svg = add_data_nodes(svg)
    svg = scope_ids(svg, prefix)
    return svg.strip()


def build_block(light_svg: str, dark_svg: str) -> str:
    return (
        '<div class="flow-version flow-version--light" data-flow-theme="light">\n'
        f"{light_svg}\n"
        "</div>\n"
        '<div class="flow-version flow-version--dark" data-flow-theme="dark">\n'
        f"{dark_svg}\n"
        "</div>"
    )


def inject(html: str, block: str) -> str:
    if START not in html or END not in html:
        die(f"workflow.html 缺少 {START} / {END} 标记")
    start = html.index(START) + len(START)
    end = html.index(END)
    if end < start:
        die("FLOW_SVG_START / FLOW_SVG_END 顺序不正确")
    return html[:start] + "\n" + block + "\n" + html[end:]


def extract_block(html: str) -> str:
    if START not in html or END not in html:
        die(f"workflow.html 缺少 {START} / {END} 标记")
    return html[html.index(START) + len(START) : html.index(END)]


def check_legend(html: str) -> None:
    """图例颜色必须与 workflow.mmd 的 classDef 描边色一一对应。

    只允许图中实际存在的分类，杜绝「图例有色、图里没有」。
    """
    mmd = MMD_PATH.read_text(encoding="utf-8")
    class_colors = {
        match.group(1).lower()
        for match in re.finditer(
            r"classDef\s+\w+\s+[^\n]*?stroke:(#[0-9a-fA-F]{6})", mmd
        )
    }
    legend = re.search(r'<div class="legend">(.*?)</div>', html, re.S)
    if not legend:
        die("页面缺少图例")
    swatches = {
        color.lower()
        for color in re.findall(
            r"background:(#[0-9a-fA-F]{6})", legend.group(1)
        )
    }
    if swatches != class_colors:
        die(
            "图例颜色与 classDef 不一致："
            f"图例 {sorted(swatches)}，classDef {sorted(class_colors)}"
        )
    for layer in ("src/data/raw/", "src/data/structured/", "src/data/digest/", "out/"):
        if layer not in legend.group(1):
            die(f"图例缺少数据流说明中的 {layer}")


def check_panel(html: str) -> None:
    """说明必须是固定定位浮层：不推走、不滚动流程图。"""
    if not re.search(r"\.panel\s*\{[^}]*position:\s*fixed", html, re.S):
        die("说明面板必须是 position: fixed 浮层")
    if "scrollIntoView" in html:
        die("说明面板不应再调用 scrollIntoView（会滚动带走流程图）")
    if "max-height: 70vh" not in html or "left: 0" not in html:
        die("缺少移动端全宽底部抽屉样式")


def check_io_contract(mmd: str, html: str) -> None:
    """每个脚本 / AI 节点必须标出读和写；每个说明模板必须有输入和产出。"""
    node_kinds: dict[str, str] = {}
    for match in re.finditer(r"^\s*class\s+([^\n]+?)\s+(script|ai)\s*$", mmd, re.M):
        for node in match.group(1).split(","):
            node_kinds[node.strip()] = match.group(2)

    labels = {
        match.group(1): match.group(2)
        for match in re.finditer(r'^\s*(n\d+(?:a|b)?)\["(.*?)"\]', mmd, re.M)
    }
    missing_nodes = sorted(set(node_kinds) - set(labels))
    if missing_nodes:
        die(f"节点标签缺少读写说明：{', '.join(missing_nodes)}")
    for node, kind in sorted(node_kinds.items()):
        label = labels[node]
        if "读" not in label or "写" not in label:
            die(f"{kind} 节点 {node} 的标签必须同时写出「读」和「写」的文件")

    for node in DETAIL_NODES:
        match = re.search(
            rf'<template id="tpl-{node}">(.*?)</template>', html, re.S
        )
        if not match:
            continue
        body = match.group(1)
        if not ("输入" in body or "读" in body):
            die(f"说明模板 tpl-{node} 缺少「输入」")
        if not ("产出" in body or "写" in body):
            die(f"说明模板 tpl-{node} 缺少「产出」")

    if "--check-plan" not in labels.get("n9", ""):
        die("节点 n9 的标签缺少 --check-plan 说明")
    if "--check-plan" not in re.search(
        r'<template id="tpl-n9">(.*?)</template>', html, re.S
    ).group(1):
        die("说明模板 tpl-n9 缺少 --check-plan 说明")


def check_html(html: str) -> None:
    block = extract_block(html)
    nodes = set(re.findall(r'data-node="(n\d+(?:a|b)?)"', block))
    aliases = {"n5a": "n5", "n5b": "n5"}
    expected_nodes = set(DETAIL_NODES) | set(aliases)
    missing = sorted(expected_nodes - nodes)
    if missing:
        die(f"流程图缺少节点：{', '.join(missing)}")
    extra = sorted(nodes - expected_nodes)
    if extra:
        die(f"流程图出现多余节点：{', '.join(extra)}")

    versions = re.findall(r'data-flow-theme="(light|dark)"', block)
    if sorted(versions) != ["dark", "light"]:
        die(f"需要 light / dark 两版 SVG，实际：{versions}")

    # 点击映射：每个节点都必须能落到一个说明模板（n5a / n5b 复用 n5）
    templates = set(re.findall(r'<template id="tpl-(n\d+)">', html))
    missing_tpl = sorted(set(DETAIL_NODES) - templates)
    if missing_tpl:
        die(f"缺少说明模板：{', '.join(missing_tpl)}")
    extra_tpl = sorted(templates - set(DETAIL_NODES))
    if extra_tpl:
        die(f"存在多余说明模板：{', '.join(extra_tpl)}")
    unmapped = [
        node
        for node in sorted(nodes)
        if node not in templates and aliases.get(node) not in templates
    ]
    if unmapped:
        die(f"节点缺少说明模板：{', '.join(unmapped)}")

    # 循环回边必须真实出现在渲染结果里
    if "重建后重新粗筛" not in block:
        die("流程图中缺少「重建后重新粗筛」循环回边")

    check_legend(html)
    check_panel(html)
    check_io_contract(MMD_PATH.read_text(encoding="utf-8"), html)

    # 只允许 SVG 命名空间等非请求 URL
    allowed = ("http://www.w3.org/",)
    for url in re.findall(r'https?://[^\s"\'<>)]+', block):
        if not url.startswith(allowed):
            die(f"流程图内出现外部资源引用：{url}")

    print(
        f"检查通过：data-node {len(nodes)} 个（n0–n11 + n5a/n5b 全覆盖），"
        f"{len(templates)} 个说明模板，light/dark 两版，循环回边存在，"
        "图例与 classDef 三色一致，说明为固定浮层，无外部资源。"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="生成并注入 x-digest 流程图")
    parser.add_argument("--check", action="store_true", help="只校验 workflow.html，不重新渲染")
    args = parser.parse_args()

    html = HTML_PATH.read_text(encoding="utf-8")

    if args.check:
        check_html(html)
        return

    if not os.environ.get(MMDC_ENV) and shutil.which("npx") is None:
        die(f"未找到 npx，请先安装 Node.js，或用 {MMDC_ENV} 指定离线 mermaid-cli")
    if not MMD_PATH.exists():
        die(f"未找到 {MMD_PATH}")

    mmd_text = MMD_PATH.read_text(encoding="utf-8")
    dark_mmd = re.sub(
        r"#[0-9a-fA-F]{6}",
        lambda m: DARK_COLOR_MAP.get(m.group(0).lower(), m.group(0)),
        mmd_text,
    )

    with tempfile.TemporaryDirectory(prefix="x-digest-workflow-") as tmp:
        workdir = Path(tmp)
        print("渲染浅色 SVG…")
        light_svg = polish_svg(render_svg(mmd_text, LIGHT_THEME, "light", workdir), "light-")
        print("渲染深色 SVG…")
        dark_svg = polish_svg(render_svg(dark_mmd, DARK_THEME, "dark", workdir), "dark-")

    block = build_block(light_svg, dark_svg)
    new_html = inject(html, block)
    HTML_PATH.write_text(new_html, encoding="utf-8")

    check_html(new_html)
    print(f"已写入 {HTML_PATH.relative_to(ROOT)}（内联 SVG，无需运行时 mermaid.js）")


if __name__ == "__main__":
    main()
