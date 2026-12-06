#!/usr/bin/env python3
"""本地预览某天的日报：起一个临时静态服务，方便手机在同一 Wi-Fi 下直接打开。

只管预览，不生成、不改任何数据。默认服务 out/ 下最新日期的目录，
根路径就是该目录，日报地址是 /<date>.html。

只依赖标准库；qrcode 是可选依赖，装了就在终端打印二维码，没装直接跳过。

用法:
  python3 scripts/preview.py                          # 预览 out/ 下最新的日期
  python3 scripts/preview.py --date 2026-12-03        # 指定日期
  python3 scripts/preview.py --open                   # 顺手用本机浏览器打开
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import errno
import functools
import http.server
import os
import re
import socket
import sys
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

DEFAULT_PORT = 8766
DEFAULT_BIND = "0.0.0.0"
PORT_SCAN = 50  # 端口被占用时最多向后找 50 个
LAN_INTERFACES = ("en0", "en1")  # macOS 上一般分别是 Wi-Fi 和有线/第二网卡


def html_path(date: str) -> str:
    return os.path.join(common.OUT_DIR, date, f"{date}.html")


def latest_date() -> str | None:
    """out/ 下最新的、确实有 <date>.html 的日期目录。"""
    try:
        names = os.listdir(common.OUT_DIR)
    except OSError:
        return None
    dates = [
        name
        for name in names
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", name) and os.path.isfile(html_path(name))
    ]
    return max(dates) if dates else None


def _ipv4_via_getifaddrs(names: tuple[str, ...]) -> str | None:
    """用 libc 的 getifaddrs 读指定网卡的 IPv4（macOS / Linux 通用）。"""
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.dylib", use_errno=True)
    except OSError:
        return None

    class IfAddrs(ctypes.Structure):
        pass

    IfAddrs._fields_ = [
        ("ifa_next", ctypes.POINTER(IfAddrs)),
        ("ifa_name", ctypes.c_char_p),
        ("ifa_flags", ctypes.c_uint),
        ("ifa_addr", ctypes.c_void_p),
        ("ifa_netmask", ctypes.c_void_p),
        ("ifa_dstaddr", ctypes.c_void_p),
        ("ifa_data", ctypes.c_void_p),
    ]

    head = ctypes.POINTER(IfAddrs)()
    try:
        if libc.getifaddrs(ctypes.byref(head)) != 0:
            return None
    except AttributeError:
        return None

    # macOS 的 sockaddr 是 sa_len(1) + sa_family(1)，Linux 是 family(2)
    family_offset = 1 if sys.platform == "darwin" else 0

    try:
        found: dict[str, str] = {}
        cur = head
        while cur:
            ifa = cur.contents
            if ifa.ifa_name and ifa.ifa_addr:
                name = ifa.ifa_name.decode("utf-8", "replace")
                if name in names:
                    raw = ctypes.string_at(ifa.ifa_addr, 16)
                    if raw[family_offset] == socket.AF_INET:
                        # sockaddr_in 里 IPv4 地址固定在第 4~7 字节
                        ip = socket.inet_ntoa(raw[4:8])
                        if _is_private_ipv4(ip):
                            found.setdefault(name, ip)
            cur = ifa.ifa_next
    finally:
        libc.freeifaddrs(head)

    for name in names:
        if name in found:
            return found[name]
    return None


def _is_private_ipv4(ip: str) -> bool:
    """只认能和手机直连的私有局域网地址，排除回环、链路本地和 VPN 的 fake-ip。"""
    if ip.startswith(("127.", "169.254.")):
        return False
    if ip.startswith(("10.", "192.168.")):
        return True
    if ip.startswith("172."):
        try:
            return 16 <= int(ip.split(".")[1]) <= 31
        except ValueError:
            return False
    return False


def _ipv4_via_route() -> str | None:
    """兜底：看默认路由出口的源地址。只接受私有地址（VPN 常占默认路由）。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        return ip if _is_private_ipv4(ip) else None
    except OSError:
        return None
    finally:
        sock.close()


def lan_ipv4() -> str | None:
    return _ipv4_via_getifaddrs(LAN_INTERFACES) or _ipv4_via_route()


def port_free(host: str, port: int) -> bool:
    """先探一次，避免 macOS 上 SO_REUSEADDR 让服务悄悄复用到已有端口。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


class PreviewHandler(http.server.SimpleHTTPRequestHandler):
    """禁止缓存（刷新就能看到最新渲染结果），并打印每一条请求。"""

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        print(f"  {self.address_string()} {fmt % args}", flush=True)


def make_server(host: str, port: int, directory: str) -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = functools.partial(PreviewHandler, directory=directory)
    for candidate in range(port, min(port + PORT_SCAN, 65536)):
        if not port_free(host, candidate):
            continue
        try:
            server = http.server.ThreadingHTTPServer((host, candidate), handler)
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                continue
            raise
        return server, candidate
    raise SystemExit(f"端口 {port} 起连续 {PORT_SCAN} 个端口都被占用，换个 --port 再试")


def print_qr(url: str) -> None:
    """可选：装了 qrcode 就在终端打印二维码，方便手机扫。"""
    try:
        import qrcode  # type: ignore
    except ImportError:
        return
    try:
        qr = qrcode.QRCode(border=2)
        qr.add_data(url)
        qr.make(fit=True)
        print()
        qr.print_ascii(invert=True)
    except Exception:  # noqa: BLE001 - 二维码只是锦上添花，失败不影响预览
        print("  （二维码生成失败，直接打开上面的局域网地址即可）")


def main() -> int:
    # 输出重定向到文件时也能立刻看到地址，方便脚本读取
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        pass

    ap = argparse.ArgumentParser(
        description="起一个临时静态服务预览某天日报，手机在同一 Wi-Fi 下可直接打开。"
    )
    ap.add_argument("--date", help="要预览的日期（YYYY-MM-DD），默认取 out/ 下最新日期")
    ap.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help=f"端口，默认 {DEFAULT_PORT}，占用时自动向后找"
    )
    ap.add_argument(
        "--bind", default=DEFAULT_BIND, help=f"监听地址，默认 {DEFAULT_BIND}（局域网可访问）"
    )
    ap.add_argument("--open", action="store_true", help="启动后用本机浏览器打开")
    args = ap.parse_args()

    date = args.date or latest_date()
    if not date:
        print(f"没有可预览的日报：{common.OUT_DIR} 下没有 <date>/<date>.html", file=sys.stderr)
        print("先渲染：python3 scripts/render.py --date <date>", file=sys.stderr)
        return 1

    page = html_path(date)
    if not os.path.isfile(page):
        print(f"没有找到日报：{page}", file=sys.stderr)
        print(f"确认日期或先渲染：python3 scripts/render.py --date {date}", file=sys.stderr)
        return 1

    directory = os.path.dirname(page)
    server, port = make_server(args.bind, args.port, directory)
    if port != args.port:
        print(f"端口 {args.port} 被占用，改用 {port}")

    local_url = f"http://127.0.0.1:{port}/{date}.html"
    lan = None if args.bind in ("127.0.0.1", "localhost") else lan_ipv4()

    print()
    print("日报预览")
    print(f"  日期:    {date}")
    print(f"  目录:    {directory}")
    print(f"  本机:    {local_url}")
    if args.bind in ("127.0.0.1", "localhost"):
        print("  局域网:  当前 --bind 只监听本机，手机访问不到（去掉 --bind 使用默认 0.0.0.0）")
    elif lan:
        print(f"  局域网:  http://{lan}:{port}/{date}.html")
    else:
        print("  局域网:  未探测到 en0/en1 的 IPv4，可手动查看：ipconfig getifaddr en0")
    print()
    if lan:
        print("手机与 Mac 连同一个 Wi-Fi，打开上面的局域网地址（不要用 127.0.0.1）。")
    print("这是临时进程，Ctrl-C 结束预览。")
    if lan and not args.open:
        print_qr(f"http://{lan}:{port}/{date}.html")

    if args.open:
        webbrowser.open(local_url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止预览。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
