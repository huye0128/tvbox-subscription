#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在局域网内用纯 HTTP 提供订阅配置，绕开老电视盒子的 TLS 握手问题。

用法：
    python scripts/serve_local.py          # 默认 8080 端口
    python scripts/serve_local.py 9000     # 指定端口

启动后控制台会打印可直接填进 TVBox「设置 → 配置地址」的局域网地址。
要求：电脑与电视处于同一 Wi-Fi，且保持本窗口运行。
"""
from __future__ import annotations

import http.server
import os
import socket
import socketserver
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(ROOT, "output")
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080


def lan_ip():
    """探测本机在局域网中的 IP（不会真正发包）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("223.5.5.5", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=OUTPUT_DIR, **kwargs)

    def end_headers(self):
        # 老设备常缓存到半截内容，禁用缓存；允许跨域便于调试
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def log_message(self, fmt, *args):
        print("  %s - %s" % (self.address_string(), fmt % args))


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    if not os.path.isfile(os.path.join(OUTPUT_DIR, "tvbox-compat.json")):
        print("警告：未找到 output/tvbox-compat.json，请先运行一次聚合器。")
    ip = lan_ip()
    print("=" * 64)
    print("TVBox 局域网配置服务（纯 HTTP，无 TLS）")
    print("=" * 64)
    print("\n把下面这条地址填进电视「设置 → 配置地址」：\n")
    print("   http://%s:%d/tvbox-compat.json" % (ip, PORT))
    print("\n备用： http://%s:%d/tvbox-current.json" % (ip, PORT))
    print("\n目录： %s" % OUTPUT_DIR)
    print("要求：电脑与电视同一 Wi-Fi；保持本窗口运行；换地址后清空 App 缓存。")
    print("=" * 64, flush=True)
    with Server(("0.0.0.0", PORT), Handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止。")


if __name__ == "__main__":
    main()
