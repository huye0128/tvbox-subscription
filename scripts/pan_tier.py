#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""网盘增强档 tvbox-pan.json —— 配置中心 + 网盘扫码授权入口。

与主档（纯 CMS、spider 为空）隔离：本档是 CSP 架构，依赖自托管的 spider.jar，
站点 api 为 csp_* 内部标识而非 URL，因此走独立门禁 validate_pan()，
不混入 gatekeeper v2 的 CMS 规则（G09 要求 API 绝对 URL 会把 csp_ 判失败）。

设计要点：
  - spider.jar 自托管在 assets/，md5 指纹锁定；不依赖第三方图床，避免盒子
    SSL/解析失败（用户已多次遇到该类问题）。jar 更新需同步改 PAN_SPIDER_MD5。
  - 配置中心严格放第 2 位（index=1）：与牛虎 FAQ 一致，打开即见、扫码授权。
  - 第 1 位保留主档首屏（免登在线源），避免开局就是需要授权的页面。
  - 网盘入口覆盖阿里/夸克/UC/百度/迅雷；4K 网盘分享源按需附后。
  - 只授权用户自己的网盘账号，本模块不内置任何他人 token/cookie。
"""
from __future__ import annotations

import hashlib
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
SPIDER_FILE = os.path.join(ASSETS, "spider.jar")

# spider 指纹（实测 assets/spider.jar = 9342b0261695fc0a11740edc6878c5ab）
PAN_SPIDER_MD5 = "9342b0261695fc0a11740edc6878c5ab"

# 配置中心：第 2 位。style 用 rect 与全站一致。
CONFIG_SITE = {
    "key": "panconfig",
    "name": "🦁牛虎 ┃ 配置中心",
    "type": 3,
    "api": "csp_Config",
    "searchable": 0,
    "quickSearch": 0,
    "filterable": 0,
    "changeable": 0,
    "changeSource": 0,
    "indexs": 0,
    "ext": "",
    "group": "配置",
    "style": {"type": "rect", "ratio": 0.75},
    "timeout": 8,
    "hide": 0,
}

# 网盘入口：扫码授权一次后全盘通用。key 用 ascii 短名，type=3 + csp_* api。
PAN_SITES = [
    ("quark", "夸克网盘", "csp_PanQuark"),
    ("uc", "UC网盘", "csp_PanUC"),
    ("ali", "阿里云盘", "csp_PanAli"),
    ("baidu", "百度网盘", "csp_PanBaidu"),
    ("xunlei", "迅雷云盘", "csp_PanXunlei"),
]


def _entry(key, name, api, group="网盘"):
    return {
        "key": key, "name": name, "type": 3, "api": api,
        "searchable": 0, "quickSearch": 0, "filterable": 0,
        "changeable": 0, "changeSource": 0, "ext": "", "group": group,
        "style": {"type": "rect", "ratio": 0.75},
        "timeout": 8, "hide": 0,
    }


def spider_url(slug=None, branch=None):
    """生成自托管 spider 的 CDN 地址（带 md5 指纹，旧客户端可刷新缓存）。"""
    if not slug:
        from repo_info import slug as _slug, branch as _branch
        slug, branch = _slug(), _branch()
    branch = branch or "main"
    if not slug:
        return "assets/spider.jar;md5;" + PAN_SPIDER_MD5  # fork 未推送时的相对回退
    return ("https://cdn.jsdelivr.net/gh/%s@%s/assets/spider.jar;md5;%s" %
            (slug, branch, PAN_SPIDER_MD5))


def build_pan_config(core, stamp=None, slug=None, branch=None):
    """由精选档派生网盘增强档。

    站点顺序：主档首屏第 1 位 -> 配置中心(第 2 位) -> 网盘入口 -> 主档其余站点。
    lives/flags/version/build 沿用主档，保证直播与解析行为一致。
    """
    core_sites = list((core or {}).get("sites", []))
    # 主档站点去掉诊断字段（CSP 客户端不读这些，且减少体积）
    drop = {"latency_ms", "play_state", "grade", "categories", "quality"}
    clean = [{k: v for k, v in s.items() if k not in drop} for s in core_sites]
    head, tail = (clean[:1], clean[1:]) if clean else ([], [])

    sites = head + [dict(CONFIG_SITE)]
    sites += [_entry(k, n, a) for k, n, a in PAN_SITES]
    sites += tail

    out = {
        "spider": spider_url(slug, branch),
        "sites": sites,
        "lives": list((core or {}).get("lives", [])),
        "parses": list((core or {}).get("parses", [])),
        "flags": list((core or {}).get("flags", [])),
        "version": (core or {}).get("version", "1.0"),
        "build": stamp or (core or {}).get("build"),
        "_comment": "网盘增强档：第2位配置中心扫码授权自己的阿里/夸克/UC等网盘；spider 自托管并带 md5 指纹。",
    }
    # 壁纸/Logo 沿用主档（同源 CDN，不额外增加请求）
    for k in ("wallpaper", "logo"):
        if k in (core or {}):
            out[k] = core[k]
    return out


# --------------------------------------------------------------------------- #
# 独立门禁（P01–P07），strict 风格：缺字段/读不到即 FAIL，无空过
# --------------------------------------------------------------------------- #
MD5_RE = re.compile(r";md5;([0-9a-fA-F]{32})$")


def _chk(rules, name, ok, detail=""):
    rules.append({"rule": name, "pass": bool(ok), "detail": detail})
    return bool(ok)


def validate_pan(pan, strict=True):
    rules = []
    pan = pan if isinstance(pan, dict) else {}
    sites = pan.get("sites") if isinstance(pan.get("sites"), list) else []

    required = {"spider", "sites", "lives", "parses", "flags", "version", "build"}
    miss = sorted(required - set(pan))
    _chk(rules, "P01_PAN_ROOT_FIELDS", not miss,
         "缺根字段 %s" % miss if miss else "")

    spider = str(pan.get("spider", "")).strip()
    m = MD5_RE.search(spider)
    _chk(rules, "P02_SPIDER_MD5", bool(m) and m.group(1).lower() == PAN_SPIDER_MD5,
         "spider 缺/错 md5 指纹: %s" % spider[:90]
         if not (m and m.group(1).lower() == PAN_SPIDER_MD5) else "")

    jar_ok = False
    if os.path.exists(SPIDER_FILE):
        with open(SPIDER_FILE, "rb") as fh:
            jar_ok = hashlib.md5(fh.read()).hexdigest() == PAN_SPIDER_MD5
    _chk(rules, "P03_SPIDER_SELFHOSTED", jar_ok,
         "assets/spider.jar 缺失或 md5 与 PAN_SPIDER_MD5 不符" if not jar_ok else "")

    # 第 2 位（index=1）必须是配置中心
    second = sites[1] if len(sites) > 1 else {}
    cfg_ok = (isinstance(second, dict) and second.get("api") == "csp_Config"
              and second.get("type") == 3)
    _chk(rules, "P04_CONFIG_CENTER_SLOT2", cfg_ok,
         "第2位非 csp_Config 配置中心: %s" % (second.get("name") if isinstance(second, dict) else second)
         if not cfg_ok else "")

    apis = {s.get("api") for s in sites if isinstance(s, dict)}
    need = {"csp_Config"} | {a for _, _, a in PAN_SITES}
    lack = sorted(need - apis)
    _chk(rules, "P05_PAN_ENTRIES", not lack,
         "缺网盘入口 %s" % lack if lack else "")

    keys = [s.get("key") for s in sites if isinstance(s, dict)]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    bad_key = [k for k in keys if not re.fullmatch(r"[a-z0-9_-]{1,40}", str(k))]
    _chk(rules, "P06_PAN_SCHEMA", not dup and not bad_key and len(sites) >= 10,
         "重复 key=%s 非法 key=%s 站点数=%d" % (dup[:3], bad_key[:3], len(sites))
         if (dup or bad_key or len(sites) < 10) else "")

    # 网盘档不得引入成人源（名称/api 双重）
    from content_filter import is_adult
    adult = [s.get("name") for s in sites if isinstance(s, dict)
             and is_adult(s.get("name", ""), str(s.get("api", "")))]
    _chk(rules, "P07_PAN_CLEAN", not adult,
         "网盘档含成人源: %s" % adult[:5] if adult else "")

    failures = [r for r in rules if not r["pass"]]
    rep = {"rules": rules, "failures": failures,
           "passed": len(rules) - len(failures), "total": len(rules),
           "version": 2, "strict": strict}
    return not failures, rep


def format_report(report):
    lines = ["PanTier %d/%d 通过%s" %
             (report["passed"], report["total"],
              " (strict)" if report.get("strict") else "")]
    for r in report["rules"]:
        d = (" " + r["detail"]) if (not r["pass"] and r.get("detail")) else ""
        lines.append("  [%s] %s%s" % ("PASS" if r["pass"] else "FAIL", r["rule"], d))
    return "\n".join(lines)


if __name__ == "__main__":
    path = os.path.join(ROOT, "output", "tvbox-pan.json")
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError) as exc:
        print("读取 tvbox-pan.json 失败: %s" % exc)
        raise SystemExit(1)
    ok, rep = validate_pan(cfg)
    print(format_report(rep))
    raise SystemExit(0 if ok else 1)
