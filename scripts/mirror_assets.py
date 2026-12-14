#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把配置引用的外链 JS / PY / JSON 规则脚本镜像到本仓库。

牛虎架构的「双轨自托管」要求：规则脚本不依赖外部域名，主 Spider 与脚本
同时落库。CMS 采集 API 不镜像（它们是实时数据接口，不是规则文件）。

用法：
  python scripts/mirror_assets.py            # 下载并生成报告，不改写配置
  python scripts/mirror_assets.py --rewrite  # 下载后把配置中的脚本 URL 改成本地地址
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import aggregator as A  # noqa: E402
import niubihu_builder as N  # noqa: E402

MIRROR_DIR = os.path.join(ROOT, "assets", "mirror")
REPORT = os.path.join(ROOT, "output", "mirror-report.json")
SCRIPT_RE = re.compile(r"\.(js|py|json)$", re.I)
LOCAL_PREFIX = N.asset_url("assets/mirror/")


def collect_script_urls(cfg):
    """只收集规则脚本 URL；直播 / 解析 / 图片 / CMS API 不动。"""
    found = set()
    for site in cfg.get("sites", []):
        values = []
        ext = site.get("ext")
        if isinstance(ext, dict):
            values.extend(ext.values())
        elif isinstance(ext, str) and ext.startswith(("http://", "https://")):
            values.append(ext)
        values += [site.get("searchurl"), site.get("搜索url")]
        for v in values:
            if not isinstance(v, str) or not v.startswith(("http://", "https://")):
                continue
            if v.startswith(LOCAL_PREFIX):
                continue  # 已经镜像过的本地脚本，不再当作外链下载
            path = urllib.parse.urlparse(v).path
            if SCRIPT_RE.search(path):
                found.add(v)
    return sorted(found)


def local_name(url):
    path = urllib.parse.urlparse(url).path
    ext = os.path.splitext(path)[1].lower() or ".json"
    h = hashlib.md5(url.encode("utf-8")).hexdigest()[:12]
    return h + ext


def fetch(url, timeout=12):
    name = local_name(url)
    dest = os.path.join(MIRROR_DIR, name)
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return url, name, "cached", os.path.getsize(dest)
    try:
        status, text, _ms, _err = A.http_get(url, timeout=timeout, limit=2 * 1024 * 1024)
    except Exception as e:
        return url, name, "error:" + type(e).__name__, 0
    if status != 200 or not text:
        return url, name, "http:%s" % status, 0
    with open(dest, "w", encoding="utf-8", errors="replace") as f:
        f.write(text)
    return url, name, "ok", len(text)


def rewrite_urls(obj, mapping):
    if isinstance(obj, str):
        return mapping.get(obj, obj)
    if isinstance(obj, list):
        return [rewrite_urls(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: rewrite_urls(v, mapping) for k, v in obj.items()}
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rewrite", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ns = ap.parse_args()

    cfg_path = os.path.join(ROOT, "output", "1.json")
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)

    urls = collect_script_urls(cfg)
    os.makedirs(MIRROR_DIR, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=ns.workers) as ex:
        results = list(ex.map(fetch, urls))

    ok = {u: n for u, n, st, _ in results if st in ("ok", "cached")}
    report = {
        "total": len(urls),
        "mirrored": len(ok),
        "failed": len(urls) - len(ok),
        "items": [{"url": u, "file": n, "status": st, "bytes": b}
                  for u, n, st, b in results],
    }
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    if ns.rewrite and ok:
        mapping = {u: N.asset_url("assets/mirror/" + n) for u, n in ok.items()}
        cfg = rewrite_urls(cfg, mapping)
        N.write_json(cfg_path, cfg)
        N.write_json(os.path.join(ROOT, "output", "tvbox.json"), cfg)
        N.write_json(os.path.join(ROOT, "output", "tvbox-current.json"), cfg)
        N.write_json(os.path.join(ROOT, "output", "tvbox-compat.json"),
                     N.build_compat(cfg))

    print(json.dumps({"total": report["total"], "mirrored": report["mirrored"],
                      "failed": report["failed"], "rewrite": bool(ns.rewrite)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
