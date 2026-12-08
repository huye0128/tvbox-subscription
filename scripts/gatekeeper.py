#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gatekeeper：订阅产物发布前的自动化硬门禁。

借鉴牛虎 TVBox 的 10 项 Gatekeeper 思路，结合本仓库"配置文本生成器"的定位，
选取可在本项目落地的 10 条规则。任一硬规则失败 -> 产物不发布（阻止写入）。

规则：
  R1 JSON 合法且可解析
  R2 站点 Key 唯一（零重复 Key）
  R3 零相对路径（所有 api 必须是绝对 http(s) URL）
  R4 全 ASCII URL（非 ASCII 必须 Punycode 转义）
  R5 无 Git 冲突标记残留（<<<<<<< / ======= / >>>>>>>）
  R6 根字段完整（spider/sites/lives/parses/flags/version）
  R7 站点数下限（防止探活收紧后产物被清空）
  R8 聚搜率下限（searchable 站点占比）
  R9 成人内容零残留（复用 content_filter）
  R10 首屏排位：前 N 席必须为免登在线源（quality=online）
  R11 快速源是全集子集 / R12 双轨订阅结构合法
  R13 直播源有效：能解析出频道、URL 合法且为 ASCII
  R14 主订阅内置与直播源相同的 lives
  R15 多仓地址 CDN 覆盖率下限（防止选路整体回退 raw）
  R16 quickSearch 数量上限（全开会让输入关键词时并发拉全部源）
  R17 三档订阅包含关系：极速 ⊆ 精选 ⊆ 全量
  R18 默认单仓站点数上限（防止首屏站点数膨胀回全量）
  R19 首屏视觉资源：三档均带 https 壁纸与 Logo
  R20 FongMi 换源字段 changeable 存在且合法
  R21 站点海报样式 style 为 rect + 合法比例
  R22 首页站点（sites[0]）不得为播放实拉判坏源
  R23 禁播隔离：quarantine 中的 bad 源不得出现在任何订阅档位/可用清单

用法：
    from gatekeeper import validate_all
    passed, report = validate_all(tvbox, multi, healthy, status, live, sites)
    if not passed:
        raise SystemExit("gatekeeper failed: " + str(report["failures"]))
"""

from collections import Counter
import json
import os
import re
import sys

# Windows 路径不含 "/"，用 os.path 才能正确定位同目录模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from content_filter import is_adult  # noqa: E402

MIN_SITES = 10
MIN_SEARCH_RATIO = 0.3
TOP_ONLINE_SLOTS = 5
QUICK_SEARCH_MAX = 12   # quickSearch 全开会拖垮聚搜，只允许前 N 个源开启
CORE_SITES_MAX = 40     # 默认单仓配置规模上限，防止首屏站点数膨胀
ROOT_FIELDS = {"spider", "sites", "lives", "parses", "flags", "version"}
# Git 冲突标记不要求行首（JSON 字符串里可能嵌在值中间）
CONFLICT_RE = re.compile(r"<<<<<<<|>>>>>>>")
NON_ASCII_RE = re.compile(r"[^\x00-\x7f]")


def _check(rules, name, ok, detail=""):
    rules.append({"rule": name, "pass": bool(ok), "detail": detail})
    return bool(ok)


def validate_tvbox(tvbox, rules, sites=None):
    """校验单仓配置（R1/R2/R3/R4/R5/R6/R7/R8/R9/R10 中适用于 tvbox 的部分）。"""
    if not isinstance(tvbox, dict):
        _check(rules, "R1_JSON_VALID", False, "tvbox 不是 JSON 对象")
        return
    _check(rules, "R1_JSON_VALID", True)

    site_list = tvbox.get("sites", [])
    keys = [s.get("key") for s in site_list if isinstance(s, dict)]
    # 用 Counter 一次计数，避免 list.count 在循环里造成 O(n^2)
    dup = sorted((k for k, c in Counter(keys).items() if c > 1), key=str)
    _check(rules, "R2_UNIQUE_KEY", not dup, "重复 Key: %s" % dup if dup else "")

    apis = [s.get("api", "") for s in site_list if isinstance(s, dict)]
    rel = [a for a in apis if not str(a).startswith(("http://", "https://"))]
    _check(rules, "R3_NO_RELATIVE_PATH", not rel, "相对路径: %s" % rel[:3] if rel else "")

    nonasc = [a for a in apis if NON_ASCII_RE.search(str(a))]
    _check(rules, "R4_ASCII_URL", not nonasc,
           "非 ASCII URL: %s" % nonasc[:3] if nonasc else "")

    raw = json.dumps(tvbox, ensure_ascii=False)
    conflict = bool(CONFLICT_RE.search(raw))
    _check(rules, "R5_NO_CONFLICT_MARKER", not conflict)

    missing = ROOT_FIELDS - set(tvbox.keys())
    _check(rules, "R6_ROOT_FIELDS", not missing, "缺失字段: %s" % sorted(missing) if missing else "")

    _check(rules, "R7_MIN_SITES", len(site_list) >= MIN_SITES,
           "站点数 %d < %d" % (len(site_list), MIN_SITES))

    searchable = sum(1 for s in site_list if s.get("searchable"))
    ratio = searchable / len(site_list) if site_list else 0
    _check(rules, "R8_SEARCH_RATIO", ratio >= MIN_SEARCH_RATIO,
           "聚搜率 %.1f%% < %.0f%%" % (ratio * 100, MIN_SEARCH_RATIO * 100))

    quick = sum(1 for s in site_list if s.get("quickSearch"))
    _check(rules, "R16_QUICK_CAP", quick <= QUICK_SEARCH_MAX,
           "快搜源 %d > %d（输入时会并发请求全部源）" % (quick, QUICK_SEARCH_MAX))
    _check(rules, "R18_CORE_CAP", len(site_list) <= CORE_SITES_MAX,
           "默认单仓站点 %d > %d（首屏会并发请求全部站点）" %
           (len(site_list), CORE_SITES_MAX))

    # 首页站点由 FongMi 默认选中，播放地址实拉判 bad 的源不能占首屏。
    # 仅在调用方提供了带 play_state 的内存站点时检查，兼容单测/旧调用方。
    if sites:
        first_play = (sites[0].get("probe") or {}).get("play_state")
        if first_play:
            _check(rules, "R22_HOME_PLAYABLE", first_play != "bad",
                   "首页站点 %s 播放地址全失效" % sites[0].get("name")
                   if first_play == "bad" else "")

    adult = [s.get("name") for s in site_list if is_adult(s.get("name", ""), s.get("api", ""))]
    _check(rules, "R9_NO_ADULT", not adult, "成人源残留: %s" % adult[:3] if adult else "")

    # 优先用内存中的 sites，其次从 tvbox 产物自身读取（独立运行时用）
    top_sites = sites if sites is not None else site_list
    top = top_sites[:TOP_ONLINE_SLOTS]
    unlabeled = [s.get("name") for s in top if not s.get("quality")]
    if unlabeled:
        _check(rules, "R10_TOP_ONLINE", False,
               "前 %d 席缺少 quality 标记（需由新版 aggregator 生成）" % TOP_ONLINE_SLOTS)
    else:
        not_online = [s.get("name") for s in top if s.get("quality") != "online"]
        _check(rules, "R10_TOP_ONLINE", not not_online,
               "前 %d 席非免登源: %s" % (TOP_ONLINE_SLOTS, not_online[:3]) if not_online else "")


def validate_extras(tvbox, tvbox_fast, multi, multi_manual, rules, tvbox_full=None):
    """校验新增的双轨/快速订阅：R11 快速源是全集子集，R12 双轨结构合法，R17 三档包含。"""
    if tvbox_fast is None and multi_manual is None and tvbox_full is None:
        return  # 旧调用方（含独立运行）未传入，跳过
    if tvbox_fast is not None:
        all_names = {s.get("name") for s in (tvbox or {}).get("sites", [])}
        fast_sites = (tvbox_fast or {}).get("sites", [])
        extra = [s.get("name") for s in fast_sites if s.get("name") not in all_names]
        bad = [s.get("api", "") for s in fast_sites
               if not str(s.get("api", "")).startswith(("http://", "https://"))]
        _check(rules, "R11_FAST_SUBSET", not extra and not bad,
               "快速源越界: %s / 非绝对URL: %s" % (extra[:3], bad[:3]) if (extra or bad) else "")
    if multi_manual is not None:
        urls = [u.get("url", "") for u in (multi_manual or {}).get("urls", [])]
        bad = [u for u in urls if not str(u).startswith(("http://", "https://"))]
        full_urls = [u.get("url", "") for u in (multi or {}).get("urls", [])]
        # 全量非空时精选不得为空；全量本身为空（单测/异常场景）不重复报错
        ok = (not bad) and (bool(urls) or not full_urls)
        _check(rules, "R12_MANUAL_SUBSET", ok,
               "精选订阅为空或非绝对URL: %s" % bad[:3] if not ok else "")
    if tvbox_full is not None:
        core_names = {s.get("name") for s in (tvbox or {}).get("sites", [])}
        full_names = {s.get("name") for s in (tvbox_full or {}).get("sites", [])}
        fast_names = {s.get("name") for s in (tvbox_fast or {}).get("sites", [])}
        missing_core = sorted(core_names - full_names)
        missing_fast = sorted(fast_names - core_names)
        ok = bool(full_names) and len(full_names) >= len(core_names) \
            and not missing_core and not missing_fast
        _check(rules, "R17_TIER_SUBSET", ok,
               "三档包含关系错误: 精选越界=%s 极速越界=%s 全量=%d 精选=%d" %
               (missing_core[:3], missing_fast[:3], len(full_names), len(core_names))
               if not ok else "")

        # 首屏视觉与交互字段：三档必须一致，换档后不应出现壁纸丢失或海报变形。
        tiers = [(label, cfg) for label, cfg in
                 (("core", tvbox), ("full", tvbox_full), ("fast", tvbox_fast))
                 if isinstance(cfg, dict)]
        bad_asset = []
        for label, cfg in tiers:
            wall = str(cfg.get("wallpaper", ""))
            logo = str(cfg.get("logo", ""))
            if not (wall.startswith("https://") and wall.endswith("/assets/wallpaper.jpg")) \
                    or not (logo.startswith("https://") and logo.endswith("/assets/logo.png")):
                bad_asset.append(label)
        _check(rules, "R19_WALLPAPER", not bad_asset,
               "缺少首屏壁纸/Logo: %s" % bad_asset if bad_asset else "")

        bad_change = []
        bad_style = []
        for label, cfg in tiers:
            for s in cfg.get("sites", []):
                tag = "%s:%s" % (label, s.get("name"))
                if s.get("changeable") not in (0, 1):
                    bad_change.append(tag)
                st = s.get("style")
                ratio = st.get("ratio") if isinstance(st, dict) else None
                if not (isinstance(st, dict) and st.get("type") == "rect"
                        and isinstance(ratio, (int, float)) and 0 < ratio <= 4):
                    bad_style.append(tag)
        _check(rules, "R20_CHANGEABLE", not bad_change,
               "换源字段缺失: %s" % bad_change[:3] if bad_change else "")
        _check(rules, "R21_STYLE", not bad_style,
               "海报样式异常: %s" % bad_style[:3] if bad_style else "")


def validate_live(tvbox, live, status, rules):
    """R13/R14：直播频道非空且主订阅内置同一份直播列表。

    仅当 status 带 live_status 时启用，兼容尚未探活的旧调用方与单测。
    """
    live_status = (status or {}).get("live_status")
    if not isinstance(live_status, dict) or not live_status:
        return
    lives = (live or {}).get("lives", [])
    bad = [l.get("url", "") for l in lives
           if not str(l.get("url", "")).startswith(("http://", "https://"))]
    nonasc = [l.get("url", "") for l in lives
              if NON_ASCII_RE.search(str(l.get("url", "")))]
    ok_sources = [v for v in live_status.values() if v.get("state") == "ok"]
    no_channels = [n for n, v in live_status.items()
                   if v.get("state") == "ok" and v.get("channels", 0) <= 0]
    good = bool(lives) and bool(ok_sources) and not bad and not nonasc and not no_channels
    _check(rules, "R13_LIVE_CHANNELS", good,
           "直播源为空/URL非法/频道数为0: bad=%s nonasc=%s nochan=%s" %
           (bad[:2], nonasc[:2], no_channels[:2]) if not good else "")

    tv_lives = (tvbox or {}).get("lives", [])
    u_live = {l.get("url") for l in lives}
    u_tv = {l.get("url") for l in tv_lives}
    same = bool(tv_lives) and u_live == u_tv
    _check(rules, "R14_TVBOX_LIVES", same,
           "主订阅未内置相同直播源: live=%d tvbox=%d" % (len(u_live), len(u_tv))
           if not same else "")


def validate_mirrors(multi, status, rules):
    """R15：多仓订阅地址的 CDN 覆盖率下限，防止选路整体回退 raw。

    仅当 status 带 mirror_stats 时启用，兼容旧调用方与单测。
    """
    stats = (status or {}).get("mirror_stats")
    if not isinstance(stats, dict) or not stats or not stats.get("with_mirrors"):
        return  # 无镜像可配的场景（单测/异常）不适用
    urls = [str(u.get("url", "")) for u in (multi or {}).get("urls", [])]
    # 只统计 GitHub 托管地址：第三方 CMS/自建域名本来就没有 CDN 镜像可配
    gh_hints = ("raw.githubusercontent.com", "jsdelivr", "fastly", "gh-proxy",
                "gitmirror", "jsdmirror", "github.com")
    gh = [u for u in urls if any(k in u for k in gh_hints)]
    if not gh:
        return
    cdn_hints = ("jsdelivr", "fastly", "gh-proxy", "gitmirror", "jsdmirror")
    cdn = sum(1 for u in gh if any(k in u for k in cdn_hints))
    ratio = cdn / len(gh)
    bad = ratio < 0.5
    _check(rules, "R15_MIRROR_COVERAGE", not bad,
           "GitHub 上游 CDN 覆盖率 %.0f%% < 50%%（可能全部回退 raw）" % (ratio * 100)
           if bad else "")


def validate_other(multi, healthy, status, live, rules):
    """校验多仓、健康报告、状态报告与直播配置的兼容性。"""
    if isinstance(multi, dict):
        urls = [u.get("url", "") for u in multi.get("urls", [])]
        bad = [u for u in urls if not str(u).startswith(("http://", "https://"))]
        _check(rules, "R3b_MULTI_URLS", not bad, "多仓相对路径: %s" % bad[:3] if bad else "")
        dup = sorted(k for k, c in Counter(urls).items() if c > 1)
        _check(rules, "R2b_MULTI_NO_DUP", not dup, "多仓重复地址: %s" % dup[:3] if dup else "")
    if isinstance(live, dict):
        urls = [l.get("url", "") for l in live.get("lives", [])]
        bad = [u for u in urls if not str(u).startswith(("http://", "https://"))]
        _check(rules, "R3c_LIVE_URLS", not bad, "直播相对路径: %s" % bad[:3] if bad else "")
    if isinstance(healthy, dict):
        adult = [s.get("name") for s in healthy.get("sites", [])
                 if is_adult(s.get("name", ""), s.get("api", ""))]
        _check(rules, "R9b_HEALTHY_NO_ADULT", not adult,
               "健康报告成人源: %s" % adult[:3] if adult else "")
    if not isinstance(status, dict) or "summary" not in status:
        _check(rules, "R6b_STATUS_STRUCTURE", False, "status.json 缺少 summary")
    else:
        _check(rules, "R6b_STATUS_STRUCTURE", True)


def validate_quarantine(tvbox, tvbox_fast, tvbox_full, healthy, quarantine, rules):
    """R23：被隔离的禁播源不得泄漏到任何订阅档位或可用清单。"""
    if not quarantine:
        _check(rules, "R23_BAD_ISOLATED", True)
        return
    bad = {s.get("api") for s in quarantine.get("sites", []) if s.get("api")}
    leaked = []
    for label, cfg in (("tvbox", tvbox), ("tvbox-fast", tvbox_fast),
                       ("tvbox-full", tvbox_full), ("healthy", healthy)):
        if not cfg:
            continue
        hit = bad & {s.get("api") for s in cfg.get("sites", [])}
        if hit:
            leaked.extend("%s:%s" % (label, u) for u in sorted(hit)[:2])
    _check(rules, "R23_BAD_ISOLATED", not leaked,
           "禁播源泄漏: %s" % leaked[:4] if leaked else "")


def validate_all(tvbox, multi, healthy, status, live, sites=None,
                 tvbox_fast=None, multi_manual=None, tvbox_full=None,
                 quarantine=None):
    """返回 (passed, report)。report 包含逐条规则与失败列表。"""
    rules = []
    validate_tvbox(tvbox, rules, sites=sites)
    validate_other(multi, healthy, status, live, rules)
    validate_extras(tvbox, tvbox_fast, multi, multi_manual, rules,
                    tvbox_full=tvbox_full)
    validate_live(tvbox, live, status, rules)
    validate_mirrors(multi, status, rules)
    validate_quarantine(tvbox, tvbox_fast, tvbox_full, healthy, quarantine, rules)
    failures = [r for r in rules if not r["pass"]]
    return not failures, {"rules": rules, "failures": failures,
                          "passed": len(rules) - len(failures), "total": len(rules)}


def format_report(report):
    lines = ["Gatekeeper %d/%d 通过" % (report["passed"], report["total"])]
    for r in report["rules"]:
        # detail 是失败原因说明，通过时不显示，避免 "站点数 24 < 10" 这类误导
        detail = (" " + r["detail"]) if (not r["pass"] and r.get("detail")) else ""
        lines.append("  [%s] %s%s" % ("PASS" if r["pass"] else "FAIL",
                                      r["rule"], detail))
    return "\n".join(lines)


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else "."
    import os

    def _load(name, default):
        f = os.path.join(p, "output", name)
        return json.load(open(f, encoding="utf-8")) if os.path.exists(f) else default

    passed, rep = validate_all(
        _load("tvbox.json", {}), _load("multi.json", {}),
        _load("healthy.json", {}), _load("status.json", {}), _load("live.json", {}),
        tvbox_fast=_load("tvbox-fast.json", None),
        tvbox_full=_load("tvbox-full.json", None),
        multi_manual=_load("multi-manual.json", None),
        quarantine=_load("quarantine.json", None))
    print(format_report(rep))
    sys.exit(0 if passed else 1)
