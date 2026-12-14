#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面新鲜度自检：确保 index.html 与当前产物一致，且无旧架构残留。

用法：python scripts/check_page.py

被 update.yml / pr-check.yml 调用。检查失败时以非零码退出，阻止发布或合并。
设计目标：以后架构数据或门禁规则变化时，只要页面没跟上，CI 会立刻拦截，
不再出现「页面生成器写死旧数字、每天照常跑却是旧内容」的情况。

检查项：
  1. index.html / output/index.html 存在且一致
  2. 用当前产物独立重渲染，与磁盘页面逐字节对比（页面落后立即发现）
  3. 无旧架构废弃标识（tvbox-fast / tvbox-pan / 32/32 / 18/213 等）
  4. 关键订阅地址齐全（1.json / tv8.json / 自用仓库.txt / live.txt）
  5. 页面数字与产物统计一致（由第 2 项逐字节对比隐含保证）
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_page as B  # noqa: E402

# 旧架构遗留标识：一旦重新出现在页面即视为回退
STALE_MARKERS = [
    "tvbox-fast.json", "tvbox-pan.json", "tvbox-full.json",
    "32 / 32", "18 / 213", "门禁 30 / 30",
    "单仓极速", "网盘增强（配置中心）",
]

# 必须出现的新架构订阅文件（URL 编码与中文两种形式都算）
REQUIRED_ASSETS = [
    "1.json", "tv8.json", "live.txt", "live-good.m3u", "tvbox-compat.json",
    "%E8%87%AA%E7%94%A8%E4%BB%93%E5%BA%93.txt",
]


def check():
    errors = []
    page_path = os.path.join(ROOT, "index.html")
    out_path = os.path.join(ROOT, "output", "index.html")

    for p in (page_path, out_path):
        if not os.path.exists(p):
            errors.append("缺少页面文件: %s" % os.path.relpath(p, ROOT))
    if errors:
        return errors

    with open(page_path, encoding="utf-8") as f:
        disk_root = f.read()
    with open(out_path, encoding="utf-8") as f:
        disk_out = f.read()
    if disk_root != disk_out:
        errors.append("根目录 index.html 与 output/index.html 不一致")

    # 独立重渲染，逐字节对比 —— 产物/生成器变了而页面没重建会在这里失败
    try:
        fresh = B.render_page()
    except Exception as e:
        errors.append("重渲染失败: %s" % e)
        return errors
    if fresh != disk_root:
        errors.append("页面已落后于当前产物：请用 python scripts/build_page.py 重建后再提交")

    # 旧架构标识扫描
    for marker in STALE_MARKERS:
        if marker in disk_root:
            errors.append("页面含旧架构标识: %s" % marker)

    # 必需订阅地址
    for asset in REQUIRED_ASSETS:
        if asset not in disk_root:
            errors.append("页面缺少订阅地址: %s" % asset)

    if "虎爺" not in disk_root:
        errors.append("页面品牌文案缺失（虎爺）")

    return errors


def main():
    errors = check()
    if errors:
        print("[check_page] FAIL:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print("[check_page] OK: 页面与产物一致，无旧架构残留")


if __name__ == "__main__":
    main()
