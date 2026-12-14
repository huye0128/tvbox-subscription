#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 niubihu1/tvbox 架构重建订阅产物。

设计目标（对齐牛虎 1.json / tv8.json / 自用仓库.txt / live.txt）：
  * 严格 12 个根字段：spider wallpaper logo danmaku sites lives parses rules doh flags ijk ads
  * 单一 Spider + md5 指纹，0 外挂 Jar；配置中心固定 sites[1]
  * 前 20 席免扫码即点即播，聚搜率 >= 100 站
  * 站源以牛虎已巡检基线为骨架，叠加本仓库双轮实测的高速 CMS 站
  * 外链脚本可镜像到 assets/mirror，消除外部域名单点失效

用法：
  python scripts/niubihu_builder.py                # 生成全部产物（复用 seeds 实测结果）
  python scripts/niubihu_builder.py --probe        # 重新探活 seeds
  python scripts/niubihu_builder.py --dry-run      # 不写盘，只打印统计
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import aggregator as A  # noqa: E402  复用 HTTP / 探活 / 分级能力

REPO = "huye0128/tvbox-subscription"
BRANCH = "main"
RAW = "https://raw.githubusercontent.com/%s/%s/" % (REPO, BRANCH)
GH_PROXY = "https://gh-proxy.org/" + RAW
CDN = "https://cdn.jsdelivr.net/gh/%s@%s/" % (REPO, BRANCH)

SPIDER_MD5 = "9342b0261695fc0a11740edc6878c5ab"
SPIDER_FILE = "easy12.11.png"
SPIDER_ASSET = os.path.join(ROOT, "assets", SPIDER_FILE)

BASE_DIR = os.path.join(ROOT, "config", "baseline")
OUT_DIR = os.path.join(ROOT, "output")

ROOT_FIELDS = ["spider", "wallpaper", "logo", "danmaku", "sites", "lives",
               "parses", "rules", "doh", "flags", "ijk", "ads"]

MIN_TOTAL_SITES = 100
MIN_SEARCHABLE = 100
HEAD_FREE_SLOTS = 20

# 客户端可见文案的品牌替换：上游基线保留原样（致谢来源），只在产物里重命名。
BRAND_FROM = "牛虎"
BRAND_TO = "虎爺"


def brand(text):
    return text.replace(BRAND_FROM, BRAND_TO) if isinstance(text, str) else text


# --------------------------------------------------------------------------- #
# 基础 IO
# --------------------------------------------------------------------------- #
def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, path)


def write_text(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def asset_url(rel):
    return GH_PROXY + rel.lstrip("/")


def spider_value():
    return "%s;md5;%s" % (asset_url("assets/" + SPIDER_FILE), SPIDER_MD5)


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_spider():
    """本地 Spider 与配置指纹必须一致，否则拒绝构建。"""
    if not os.path.exists(SPIDER_ASSET):
        return False, "missing:" + SPIDER_ASSET
    got = md5_of(SPIDER_ASSET)
    return (got == SPIDER_MD5), got


# --------------------------------------------------------------------------- #
# 站点组装
# --------------------------------------------------------------------------- #
def seed_sites(seeds, probe=False, workers=12, timeout=7):
    """把 config/api_seeds.json 的实测接口转成牛虎风格 CMS 站点。"""
    sources = seeds.get("sources", []) if isinstance(seeds, dict) else seeds
    items = [dict(s) for s in sources if s.get("api")]

    if probe:
        def one(s):
            r = A.probe_api(s["api"], timeout=timeout, check_playback=True)
            s["_probe"] = r
            s["_ms"] = int(r.get("ms") or 0)
            s["_grade"] = __import__("quality").classify(s["_ms"], r.get("play_state"))
            return s

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            items = list(ex.map(one, items))
    else:
        for s in items:
            s["_ms"] = int(s.get("latency_ms") or 0)
            s["_grade"] = s.get("grade") or "full"

    import quality as Q
    kept = []
    for s in items:
        g = s.get("_grade") or Q.classify(s.get("_ms", 0), s.get("play_state"))
        if not g:
            continue
        api = s["api"].strip()
        h = hashlib.md5(api.encode("utf-8")).hexdigest()[:8]
        name = re.sub(r"\s*\(\d+\)$", "", s.get("name") or "采集源")
        kept.append({
            "key": "cms-" + h,
            "name": "[%dms|%s] %s" % (s.get("_ms", 0), g, name),
            "type": 1,
            "api": api,
            "searchable": 1,
            "quickSearch": 1 if g in ("fast", "core") else 0,
            "changeable": 1,
            "changeSource": 1,
            "filterable": 0,
            "ext": "",
            "group": s.get("group") or "采集专区",
            "style": {"type": "rect", "ratio": 0.75},
            "_grade": g,
            "_ms": s.get("_ms", 0),
        })

    kept.sort(key=lambda x: (Q.GRADE_ORDER.get(x["_grade"], 9), x["_ms"]))
    return kept


def _head_is_free(site):
    """前 20 席不得出现需要扫码/授权/网盘的源。"""
    text = "%s %s %s" % (site.get("name", ""), site.get("api", ""),
                         json.dumps(site.get("ext", ""), ensure_ascii=False))
    return not re.search(r"配置中心|扫码|授权|VIP|会员|阿里|夸克|UC|网盘", text, re.I)


def merge_sites(baseline_sites, cms_sites):
    """牛虎骨架 + 实测 CMS 站，保持首屏契约与免登前置。"""
    base = copy.deepcopy(baseline_sites)
    for s in base:
        if "name" in s:
            s["name"] = brand(s["name"])
    if not base or base[0].get("api") != "csp_Douban":
        raise ValueError("baseline sites[0] must be csp_Douban")
    if len(base) < 2 or base[1].get("api") != "csp_Config":
        raise ValueError("baseline sites[1] must be csp_Config")
    base[0]["filterable"] = 0
    base[1]["filterable"] = 0

    # 剔除基线中的无效重复 key
    seen = set()
    clean = []
    for s in base:
        k = s.get("key")
        if not k or k in seen:
            continue
        seen.add(k)
        clean.append(s)

    # 头部 20 席：#0 豆瓣 / #1 配置中心为契约位，不受免登过滤影响
    pinned = clean[:2]
    rest = clean[2:]
    head, tail = list(pinned), []
    for s in rest:
        (head if len(head) < HEAD_FREE_SLOTS and _head_is_free(s) else tail).append(s)
    # 若前 20 没凑满（基线本身不足），用剩余免登源补齐
    for s in list(tail):
        if len(head) >= HEAD_FREE_SLOTS:
            break
        if _head_is_free(s):
            tail.remove(s)
            head.append(s)

    fast = [s for s in cms_sites if s["_grade"] in ("fast", "core")]
    slow = [s for s in cms_sites if s["_grade"] not in ("fast", "core")]
    for s in cms_sites:
        s.pop("_grade", None)
        s.pop("_ms", None)

    merged = head[:HEAD_FREE_SLOTS]
    # 免登档之后立刻插入实测高速采集站：兼顾首屏体验与冷门剧命中率
    merged += fast
    merged += tail
    merged += slow

    # key 去重兜底（CMS key 可能撞上基线 key）
    final, keys = [], set()
    for s in merged:
        if s["key"] in keys:
            s["key"] = s["key"] + "-x"
        keys.add(s["key"])
        final.append(s)
    return final


def build_lives(baseline_lives):
    lives = copy.deepcopy(baseline_lives)
    for s in lives:
        if "name" in s:
            s["name"] = brand(s["name"])
    if lives:
        # 首位改用高可用档（仅 m3u8），降低「点开不播」；原名保留，避免重复
        lives[0]["url"] = asset_url("output/live-good.m3u")
        # 第 2 位补一条全量 live.txt：既是后备线路，也满足门禁 R03 的自托管校验
        backup = copy.deepcopy(lives[0])
        backup["name"] = brand("🐯虎爺 ┃ 全量直播(备用)")
        backup["url"] = asset_url("output/live.txt")
        lives.insert(1, backup)
    return lives


# --------------------------------------------------------------------------- #
# 四件套产物
# --------------------------------------------------------------------------- #
def build_1_json(baseline, sites):
    cfg = {
        "spider": spider_value(),
        "wallpaper": asset_url("assets/wallpaper.jpg"),
        "logo": asset_url("assets/logo.png"),
        "danmaku": "http://127.0.0.1:9978/proxy?do=danmaku&name={name}&episode={episode}",
        "sites": sites,
        "lives": build_lives(baseline.get("lives", [])),
        "parses": copy.deepcopy(baseline.get("parses", [])),
        "rules": copy.deepcopy(baseline.get("rules", [])),
        "doh": copy.deepcopy(baseline.get("doh", [])),
        "flags": copy.deepcopy(baseline.get("flags", [])),
        "ijk": copy.deepcopy(baseline.get("ijk", [])),
        "ads": copy.deepcopy(baseline.get("ads", [])),
    }
    # 严格字段顺序：牛虎 12 根字段
    return {k: cfg[k] for k in ROOT_FIELDS}


def build_tv8_json(baseline_tv8):
    t = copy.deepcopy(baseline_tv8)
    mine = {"sourceName": "🐯虎爺(自建主线)🍭", "sourceUrl": asset_url("output/%E8%87%AA%E7%94%A8%E4%BB%93%E5%BA%93.txt")}
    for bucket in ("storeHouse", "urls"):
        arr = t.get(bucket, [])
        arr = [x for x in arr if "niubihu1/tvbox" not in str(x)]
        key = "sourceUrl" if bucket == "storeHouse" else "url"
        entry = dict(mine)
        if bucket == "urls":
            entry = {"name": mine["sourceName"], "url": mine["sourceUrl"]}
        arr.insert(0, entry)
        t[bucket] = arr
    for bucket in ("storeHouse", "urls"):
        for x in t.get(bucket, []):
            for k in ("name", "sourceName"):
                if k in x:
                    x[k] = brand(x[k])
    return t


def build_repos_txt(baseline_txt, stamp):
    head = ("// 此多仓接口列表由 GitHub Actions 自动化保活巡检引擎生成 "
            "[虎爺架构 · %s]\n" % stamp)
    data = {"urls": []}
    try:
        raw = baseline_txt.split("{", 1)[1].rsplit("}", 1)[0]
        src = json.loads("{" + raw + "}")
        data["urls"] = src.get("urls", [])
    except Exception:
        pass
    own = {"name": "🐯虎爺 ┃ 自建主线 [在线]", "url": asset_url("output/1.json")}
    data["urls"] = [own] + [x for x in data["urls"]
                            if "niubihu1/tvbox" not in str(x.get("url", ""))]
    for x in data["urls"]:
        if "name" in x:
            x["name"] = brand(x["name"])
    return head + json.dumps(data, ensure_ascii=False, indent=4) + "\n"


def build_compat(cfg):
    """老盒子兼容档：去掉 IJK/弹幕等新字段，保留核心根字段。"""
    c = copy.deepcopy(cfg)
    for k in ("ijk", "danmaku", "rules", "ads"):
        c.pop(k, None)
    c["sites"] = [s for s in c["sites"] if s.get("type") in (1, 3)][:180]
    return c


def build_report(baseline, sites, cms, stamp, probe):
    return {
        "generator": "niubihu_builder",
        "architecture": "niubihu1/tvbox",
        "build": stamp,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "spider_md5": SPIDER_MD5,
        "baseline_sites": len(baseline.get("sites", [])),
        "total_sites": len(sites),
        "cms_sites": len(cms),
        "searchable": sum(1 for s in sites if s.get("searchable")),
        "quick_search": sum(1 for s in sites if s.get("quickSearch")),
        "changeable": sum(1 for s in sites if s.get("changeable")),
        "type3": sum(1 for s in sites if s.get("type") == 3),
        "type1": sum(1 for s in sites if s.get("type") == 1),
        "probed": bool(probe),
        "sources": ["niubihu1/tvbox (baseline)", "25175/tvyuan (reference)",
                    "qist/tvbox (reference)", "self-hosted measured seeds"],
    }


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #
def run(dry_run=False, probe=False, workers=12, timeout=7):
    ok, info = verify_spider()
    if not ok:
        raise SystemExit("Spider md5 mismatch: %s (expect %s)" % (info, SPIDER_MD5))

    baseline = load_json(os.path.join(BASE_DIR, "niubihu-1.json"))
    tv8 = load_json(os.path.join(BASE_DIR, "niubihu-tv8.json"))
    repos = ""
    with open(os.path.join(BASE_DIR, "niubihu-repos.txt"), "r", encoding="utf-8") as f:
        repos = f.read()
    live = ""
    with open(os.path.join(BASE_DIR, "niubihu-live.txt"), "r", encoding="utf-8") as f:
        live = f.read()
    seeds = load_json(os.path.join(ROOT, "config", "api_seeds.json"), {})

    cms = seed_sites(seeds, probe=probe, workers=workers, timeout=timeout)
    sites = merge_sites(baseline["sites"], cms)
    cfg = build_1_json(baseline, sites)
    stamp = time.strftime("%Y%m%d")

    report = build_report(baseline, sites, cms, stamp, probe)

    if not dry_run:
        os.makedirs(OUT_DIR, exist_ok=True)
        write_json(os.path.join(OUT_DIR, "1.json"), cfg)
        # 兼容旧订阅与顽固 CDN 缓存
        write_json(os.path.join(OUT_DIR, "tvbox.json"), cfg)
        write_json(os.path.join(OUT_DIR, "tvbox-current.json"), cfg)
        write_json(os.path.join(OUT_DIR, "tvbox-compat.json"), build_compat(cfg))
        write_json(os.path.join(OUT_DIR, "tv8.json"), build_tv8_json(tv8))
        write_text(os.path.join(OUT_DIR, "自用仓库.txt"), build_repos_txt(repos, stamp))
        write_text(os.path.join(OUT_DIR, "live.txt"), live)
        # 高可用直播档：仅 m3u8、每频道≤3条、剔除 IPv6，兼容性最好
        good = A.build_live_good(live, per_channel=3)
        if good and A.count_live_channels(good) >= 100:
            write_text(os.path.join(OUT_DIR, "live-good.txt"), good)
            write_text(os.path.join(OUT_DIR, "live-good.m3u"), A.build_live_m3u(good))
            print("[live] 高可用档: %d 频道" % A.count_live_channels(good))
        write_json(os.path.join(OUT_DIR, "build-report.json"), report)

    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--probe", action="store_true", help="重新探活 seeds")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--timeout", type=float, default=7)
    ns = ap.parse_args()
    r = run(dry_run=ns.dry_run, probe=ns.probe, workers=ns.workers, timeout=ns.timeout)
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
