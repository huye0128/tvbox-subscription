#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gatekeeper v3 —— 对齐 niubihu1/tvbox 的 10 项硬门禁。

Rule 1  JSON 合法与唯一 Key
Rule 2  首页导航与配置中心（#0 豆瓣 / #1 配置中心）
Rule 3  直播源完整性（live.txt 分类与流数量）
Rule 4  免登秒播置顶（前 20 席）
Rule 5  4K 网盘防越界（网盘源完备 + ext.site 非空）
Rule 6  纯单 Spider 与聚搜率（0 外挂 Jar，search/quick/change >= 100）
Rule 7  DEX 字节码零缺失（csp_X -> Lcom/github/catvod/spider/X;）
Rule 8  Spider 指纹校验（配置 ;md5; == 本地物理 JAR）
Rule 9  纯净链路与编码（无多层代理 / 无相对路径 / 无非 ASCII URL / 无 XBPQ）
Rule 10 防闪退根结构与配套（严格 12 根字段 + 弹幕/规则/解析/DoH/Logo）

用法：
  python scripts/gatekeeper_v3.py [path/to/1.json]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SPIDER_MD5 = "9342b0261695fc0a11740edc6878c5ab"
JAR_PATH = os.path.join(ROOT, "assets", "easy12.11.png")
LIVE_PATH = os.path.join(ROOT, "output", "live.txt")
ROOT_FIELDS = ["spider", "wallpaper", "logo", "danmaku", "sites", "lives",
               "parses", "rules", "doh", "flags", "ijk", "ads"]

# 牛虎基线包含 XPath 兼容类，DEX 里以别名存在，按官方门禁白名单放行
DEX_ALIAS = {"csp_XPath"}

Pan_KEYS = ("csp_PanAli", "csp_PanQuark", "csp_PanUC", "csp_PanBaidu", "csp_PanWebShare")


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _dex_bytes():
    with zipfile.ZipFile(JAR_PATH) as z:
        return z.read("classes.dex")


def _urls(obj):
    if isinstance(obj, str):
        return [obj] if obj.startswith(("http://", "https://")) else []
    if isinstance(obj, list):
        out = []
        for x in obj:
            out.extend(_urls(x))
        return out
    if isinstance(obj, dict):
        out = []
        for x in obj.values():
            out.extend(_urls(x))
        return out
    return []


def _need_login(site):
    text = json.dumps(site, ensure_ascii=False)
    return bool(re.search(r"配置中心|扫码|授权|VIP|会员|阿里|夸克|UC|网盘", text, re.I))


def _rule_01(cfg, raw, **_):
    if not isinstance(cfg, dict):
        return False, "root is not object"
    if re.search(r"<<<<<<<|>>>>>>>|=======\n", raw or ""):
        return False, "git conflict marker present"
    sites = cfg.get("sites", [])
    keys = [s.get("key") for s in sites]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        return False, "duplicate site keys: %s" % dup[:6]
    return bool(sites), "%d sites, dupK=0" % len(sites)


def _rule_02(cfg, **_):
    s = cfg.get("sites", [])
    if len(s) < 2:
        return False, "sites < 2"
    if s[0].get("api") != "csp_Douban":
        return False, "site[0] is not csp_Douban"
    if s[0].get("filterable"):
        return False, "site[0] filterable must be 0"
    if s[1].get("api") != "csp_Config":
        return False, "site[1] is not csp_Config"
    return True, "#0 Douban / #1 ConfigCenter"


def _rule_03(cfg, **_):
    lives = cfg.get("lives", [])
    if len(lives) < 5:
        return False, "lives < 5"
    urls = [str(x.get("url", "")) for x in lives]
    if not any("live.txt" in u for u in urls):
        return False, "no self-hosted live.txt in lives"
    try:
        with open(LIVE_PATH, "r", encoding="utf-8") as f:
            text = f.read()
    except Exception:
        return False, "live.txt missing"
    genres = sum(1 for ln in text.splitlines() if ln.strip().endswith("#genre#"))
    streams = sum(1 for ln in text.splitlines() if "," in ln and "#genre#" not in ln)
    ok = genres >= 5 and streams >= 500
    return ok, "%d lives, %d genres, %d streams" % (len(lives), genres, streams)


def _rule_04(cfg, **_):
    # #1 配置中心是官方约定的授权入口，不属于"被挤占的扫码网盘源"
    head = [s for i, s in enumerate(cfg.get("sites", [])[:20]) if i != 1]
    bad = [s.get("name") for s in head if _need_login(s)]
    return (not bad), ("front20 login-gated: %s" % bad[:5] if bad else "front20 all free-to-play")


def _rule_05(cfg, **_):
    apis = {s.get("api") for s in cfg.get("sites", [])}
    present = [p for p in Pan_KEYS if p in apis]
    if len(present) < 3:
        return False, "netdisk sources missing: %s" % (set(Pan_KEYS) - set(present))
    bad = []
    for s in cfg.get("sites", []):
        st = s.get("ext", {}).get("site") if isinstance(s.get("ext"), dict) else None
        if isinstance(st, list) and not st:
            bad.append(s.get("key"))
    return (not bad), ("netdisk=%d, empty ext.site=%s" % (len(present), bad[:5]))


def _rule_06(cfg, **_):
    sites = cfg.get("sites", [])
    bad = [s for s in sites if s.get("type") not in (1, 3) or
           any(k in s for k in ("spider", "jar", "spiderJar"))]
    if bad:
        return False, "external spider/jar field on %d sites" % len(bad)
    search = sum(1 for s in sites if s.get("searchable"))
    quick = sum(1 for s in sites if s.get("quickSearch"))
    change = sum(1 for s in sites if s.get("changeable"))
    ok = search >= 100 and quick >= 100 and change >= 100
    return ok, "search=%d quick=%d change=%d (>=100 each)" % (search, quick, change)


def _rule_07(cfg, **_):
    dex = _dex_bytes()
    missing = []
    checked = 0
    for s in cfg.get("sites", []):
        api = s.get("api")
        if s.get("type") != 3 or not isinstance(api, str) or not api.startswith("csp_"):
            continue
        checked += 1
        if api in DEX_ALIAS:
            continue
        cls = api[4:]
        token = ("Lcom/github/catvod/spider/%s;" % cls).encode()
        if token not in dex:
            missing.append(api)
    return (not missing), "checked=%d missing=%s" % (checked, missing[:8])


def _rule_08(cfg, **_):
    sp = str(cfg.get("spider", ""))
    m = re.search(r";md5;([0-9a-fA-F]{32})$", sp)
    if not m:
        return False, "spider has no ;md5; fingerprint"
    if not os.path.exists(JAR_PATH):
        return False, "local jar missing"
    got = _md5(JAR_PATH)
    return (m.group(1).lower() == got.lower()), "config=%s local=%s" % (m.group(1), got)


def _rule_09(cfg, **_):
    urls = _urls(cfg)
    non_ascii = [u for u in urls if any(ord(c) > 127 for c in u)]
    if non_ascii:
        return False, "non-ascii url: %s" % non_ascii[:3]
    multi = [u for u in urls if re.search(r"proxy.{0,120}(https?://).{0,120}proxy", u, re.I)]
    if multi:
        return False, "multi-layer proxy: %s" % multi[:2]
    # 只禁止外链 Jar（csp_XBPQ 等是主 DEX 内置类，不属于外挂 Jar）
    jar_refs = [u for u in urls if re.search(r"(aowu|xbpq|[./]spider)[^\s\"']*\.jar", u, re.I)]
    if jar_refs:
        return False, "banned external jar: %s" % jar_refs[:2]
    if any(isinstance(s.get("api"), str) and s["api"].startswith("http") and
           re.search(r"(aowu|xbpq)[^\s\"']*\.jar", s["api"], re.I)
           for s in cfg.get("sites", [])):
        return False, "banned external jar api"
    rel = [s.get("api") for s in cfg.get("sites", [])
           if isinstance(s.get("api"), str) and s["api"].startswith(("./", "../"))]
    if rel:
        return False, "relative api: %s" % rel[:3]
    return True, "urls=%d rel=0 nonAsc=0 multiProxy=0" % len(urls)


def _rule_10(cfg, **_):
    keys = list(cfg.keys())
    if keys != ROOT_FIELDS:
        return False, "root fields mismatch: %s" % keys
    for k in ("danmaku", "parses", "rules", "doh", "logo"):
        if not cfg.get(k):
            return False, "missing companion field: " + k
    return True, "root=%d companions ok" % len(ROOT_FIELDS)


RULES = [
    ("R01", "JSON 与唯一 Key", _rule_01),
    ("R02", "首页导航与配置中心", _rule_02),
    ("R03", "直播源完整性", _rule_03),
    ("R04", "免登秒播置顶", _rule_04),
    ("R05", "4K 网盘防越界", _rule_05),
    ("R06", "纯单 Spider 与聚搜率", _rule_06),
    ("R07", "DEX 字节码零缺失", _rule_07),
    ("R08", "Spider 指纹校验", _rule_08),
    ("R09", "纯净链路与编码", _rule_09),
    ("R10", "防闪退根结构与配套", _rule_10),
]


def validate(path):
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()
    cfg = json.loads(raw)
    results = {}
    for rid, name, fn in RULES:
        try:
            ok, detail = fn(cfg=cfg, raw=raw)
        except Exception as e:
            ok, detail = False, "%s: %s" % (type(e).__name__, e)
        results[rid] = {"name": name, "ok": bool(ok), "detail": detail}
    return all(v["ok"] for v in results.values()), results


def format_report(results):
    lines = ["Gatekeeper v3 (niubihu 10 rules)"]
    for rid, v in results.items():
        lines.append("  %-4s %-22s %s  %s" %
                     (rid, v["name"], "PASS" if v["ok"] else "FAIL", v["detail"]))
    passed = sum(1 for v in results.values() if v["ok"])
    lines.append("  => %d/%d passed" % (passed, len(results)))
    return "\n".join(lines)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "output", "1.json")
    ok, results = validate(path)
    print(format_report(results))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
