#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gatekeeper v2 —— 订阅产物发布前的硬门禁（全部推翻重写）。

设计原则：
  1) 生产路径（aggregator / 独立运行 / CI）一律 strict=True，规则无空过：
     产物缺失、字段缺失、无法执行的规则一律记 FAIL，杜绝「假绿」。
  2) 与聚合器共用 quality.py 阈值，规则不漂移。
  3) validate 与 build 走同一条路径：独立运行读产物后执行同一套校验。
  4) 任一规则 FAIL -> 调用方中止发布。

规则分组（G01–G30）：
  A 产物与结构   G01 产物齐全 · G02 三档非空 · G03 根字段 · G04 冲突标记
                 G05 flags 官方白名单 · G06 spider 指纹
  B 站点 Schema  G07 Key 唯一 · G08 Key 合法 · G09 API 绝对 URL
                 G10 API 全 ASCII · G11 type 合法 · G12 style rect
                 G13 changeable 一致
  C 内容与排序   G14 站点数下限 · G15 聚搜率 · G16 快搜上限
                 G17 首屏免登 · G18 成人零残留
  D 档位与隔离   G19 三档包含 · G20 双轨结构 · G21 CDN 覆盖
                 G22 禁播零泄漏 · G23 直播内置
  E 速度/稳定    G24 分档速度 · G25 分档播放 · G26 healthy 无慢源回流
                 G27 无连续失败 · G28 隔离统计一致 · G29 构建标识
                 G30 healthy 结构

用法：
    passed, report = validate_all(tvbox, multi, healthy, status, live,
                                  sites=sites, tvbox_fast=..., tvbox_full=...,
                                  quarantine=..., strict=True)
"""
from __future__ import annotations

from collections import Counter
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from content_filter import is_adult, is_adult_categories  # noqa: E402
import quality as Q  # noqa: E402

# ---- 常量（集中在此，不再散落） ----
MIN_SITES = 10
MIN_SEARCH_RATIO = 0.3
TOP_ONLINE_SLOTS = 5
QUICK_SEARCH_MAX = 12
CORE_SITES_MAX = 40
ROOT_FIELDS = {"spider", "sites", "lives", "parses", "flags", "version"}
# 借鉴 jiusanzhou/tvbox：非官方 flag 会触发客户端 error_play_parse
OFFICIAL_FLAGS = {"youku", "qq", "iqiyi", "qiyi", "letv", "sohu",
                  "tudou", "pptv", "mgtv", "wasu", "bilibili", "renrenmi"}
REQUIRED_ARTIFACTS = ("tvbox", "tvbox-fast", "tvbox-full", "healthy",
                      "status", "live", "quarantine")
CONFLICT_RE = re.compile(r"<<<<<<<|>>>>>>>|^=======$", re.M)
NON_ASCII_RE = re.compile(r"[^\x00-\x7f]")
MD5_FINGERPRINT_RE = re.compile(r";md5;[0-9a-fA-F]{32}$")
VALID_TYPES = (0, 1, 3, 4)
GH_HINTS = ("raw.githubusercontent.com", "jsdelivr", "fastly", "gh-proxy",
            "gitmirror", "jsdmirror", "github.com")
CDN_HINTS = ("jsdelivr", "fastly", "gh-proxy", "gitmirror", "jsdmirror")


def _check(rules, name, ok, detail=""):
    rules.append({"rule": name, "pass": bool(ok), "detail": detail})
    return bool(ok)


def _missing(rules, names, why):
    for n in names:
        _check(rules, n, False, why)


# --------------------------------------------------------------------------- #
# A 组：产物与结构
# --------------------------------------------------------------------------- #
def validate_structure(artifacts, rules, strict=False):
    missing = [n for n in REQUIRED_ARTIFACTS
               if n not in artifacts or not isinstance(artifacts[n], dict)]
    empty = [n for n in ("tvbox", "tvbox-fast", "tvbox-full")
             if isinstance(artifacts.get(n), dict) and not artifacts[n].get("sites")]
    _check(rules, "G01_ARTIFACTS_COMPLETE", not missing and not empty,
           "缺失=%s 空档=%s" % (missing, empty) if (missing or empty) else "")

    core = artifacts.get("tvbox") or {}
    fast = artifacts.get("tvbox-fast") or {}
    full = artifacts.get("tvbox-full") or {}
    sizes = {"core": len(core.get("sites", [])),
             "fast": len(fast.get("sites", [])),
             "full": len(full.get("sites", []))}
    _check(rules, "G02_TIERS_NONEMPTY",
           all(v > 0 for v in sizes.values())
           and sizes["fast"] <= sizes["core"] <= sizes["full"],
           "三档站点数 %s" % sizes)

    root_missing = ROOT_FIELDS - set(core.keys()) if isinstance(core, dict) else ROOT_FIELDS
    _check(rules, "G03_ROOT_FIELDS", not root_missing,
           "缺失根字段: %s" % sorted(root_missing) if root_missing else "")

    serialized = json.dumps(core, ensure_ascii=False)
    has_conflict = bool(CONFLICT_RE.search(serialized))
    _check(rules, "G04_NO_CONFLICT", not has_conflict,
           "存在 Git 冲突标记" if has_conflict else "")

    bad_flags = sorted(set(core.get("flags", [])) - OFFICIAL_FLAGS) \
        if isinstance(core, dict) else []
    _check(rules, "G05_FLAGS_OFFICIAL", not bad_flags,
           "非官方 flag(触发 error_play_parse): %s" % bad_flags if bad_flags else "")

    spider = str(core.get("spider", "")).strip()
    # 借鉴 niubihu1：非空 spider 必须带 ;md5; 指纹，否则旧客户端缓存不刷新。
    # 本项目为纯 CMS 架构（spider 为空），空值合法。
    spider_ok = (not spider) or bool(MD5_FINGERPRINT_RE.search(spider))
    _check(rules, "G06_SPIDER_FINGERPRINT", spider_ok,
           "spider 非空但缺 ;md5;32位指纹: %s" % spider[:70] if not spider_ok else "")


# --------------------------------------------------------------------------- #
# B 组：站点 Schema
# --------------------------------------------------------------------------- #
def validate_site_schema(tiers, rules):
    all_sites = [(label, s) for label, cfg in tiers.items()
                 if isinstance(cfg, dict) for s in cfg.get("sites", [])
                 if isinstance(s, dict)]
    if not all_sites:
        for name in ("G07_UNIQUE_KEY", "G08_KEY_FORMAT", "G09_API_ABSOLUTE",
                     "G10_API_ASCII", "G11_TYPE_VALID", "G12_STYLE_RECT",
                     "G13_CHANGEABLE"):
            _check(rules, name, False, "无站点可校验")
        return

    core_sites = tiers.get("tvbox", {}).get("sites", []) \
        if isinstance(tiers.get("tvbox"), dict) else []
    keys = [s.get("key") for s in core_sites]
    dup = sorted({k for k, c in Counter(keys).items() if c > 1}, key=str)
    _check(rules, "G07_UNIQUE_KEY", not dup,
           "重复 Key: %s" % dup[:5] if dup else "")

    bad_key = [s.get("key") for _, s in all_sites
               if not re.fullmatch(r"[a-z0-9_-]{1,40}", str(s.get("key", "")))]
    _check(rules, "G08_KEY_FORMAT", not bad_key,
           "非法 Key: %s" % bad_key[:5] if bad_key else "")

    rel = [s.get("api") for _, s in all_sites
           if not str(s.get("api", "")).startswith(("http://", "https://"))]
    _check(rules, "G09_API_ABSOLUTE", not rel,
           "相对路径: %s" % rel[:3] if rel else "")

    nonasc = [s.get("api") for _, s in all_sites
              if NON_ASCII_RE.search(str(s.get("api", "")))]
    _check(rules, "G10_API_ASCII", not nonasc,
           "非 ASCII URL(需 Punycode): %s" % nonasc[:3] if nonasc else "")

    bad_type = [s.get("key") for _, s in all_sites if s.get("type") not in VALID_TYPES]
    _check(rules, "G11_TYPE_VALID", not bad_type,
           "非法 type: %s" % bad_type[:5] if bad_type else "")

    bad_style = []
    for _, s in all_sites:
        st = s.get("style")
        ratio = st.get("ratio") if isinstance(st, dict) else None
        if not (isinstance(st, dict) and st.get("type") == "rect"
                and isinstance(ratio, (int, float)) and 0 < ratio <= 4):
            bad_style.append(s.get("key"))
    _check(rules, "G12_STYLE_RECT", not bad_style,
           "海报样式异常: %s" % bad_style[:5] if bad_style else "")

    bad_change = [s.get("key") for _, s in all_sites
                  if s.get("changeable") not in (0, 1)
                  or s.get("changeSource") != s.get("changeable")]
    _check(rules, "G13_CHANGEABLE", not bad_change,
           "换源字段非法/不一致: %s" % bad_change[:5] if bad_change else "")


# --------------------------------------------------------------------------- #
# C 组：内容与排序
# --------------------------------------------------------------------------- #
def validate_content(tiers, sites, rules):
    core = tiers.get("tvbox") or {}
    site_list = core.get("sites", []) if isinstance(core, dict) else []

    _check(rules, "G14_MIN_SITES", len(site_list) >= MIN_SITES,
           "站点数 %d < %d" % (len(site_list), MIN_SITES))

    searchable = sum(1 for s in site_list if s.get("searchable"))
    ratio = searchable / len(site_list) if site_list else 0
    _check(rules, "G15_SEARCH_RATIO", ratio >= MIN_SEARCH_RATIO,
           "聚搜率 %.0f%% < %.0f%%" % (ratio * 100, MIN_SEARCH_RATIO * 100))

    quick = sum(1 for s in site_list if s.get("quickSearch"))
    _check(rules, "G16_QUICK_CAP", quick <= QUICK_SEARCH_MAX
           and len(site_list) <= CORE_SITES_MAX,
           "快搜 %d > %d 或站点 %d > %d" %
           (quick, QUICK_SEARCH_MAX, len(site_list), CORE_SITES_MAX))

    top = (sites if sites is not None else site_list)[:TOP_ONLINE_SLOTS]
    unlabeled = [s.get("name") for s in top if not s.get("quality")]
    not_online = [s.get("name") for s in top if s.get("quality") != "online"]
    ok = bool(top) and not unlabeled and not not_online
    _check(rules, "G17_TOP_ONLINE", ok,
           "前 %d 席缺 quality / 非免登: %s %s" %
           (TOP_ONLINE_SLOTS, unlabeled[:3], not_online[:3]) if not ok else "")

    adult = []
    for label, cfg in tiers.items():
        if not isinstance(cfg, dict):
            continue
        for s in cfg.get("sites", []):
            # 三重判定：站点名 + 域名/路径 + 分类内容快照。
            # 第三项识别「名称正常但分类全是色情」的伪装源（G18 历史盲区）。
            if (is_adult(s.get("name", ""), s.get("api", ""))
                    or is_adult_categories(s.get("categories") or [])):
                adult.append("%s:%s" % (label, s.get("name")))
    _check(rules, "G18_NO_ADULT", not adult,
           "成人源残留(含分类伪装): %s" % adult[:5] if adult else "")


# --------------------------------------------------------------------------- #
# D 组：档位与隔离
# --------------------------------------------------------------------------- #
def validate_tiers(tiers, multi, multi_manual, quarantine, rules, strict=False):
    core = tiers.get("tvbox") or {}
    fast = tiers.get("tvbox-fast") or {}
    full = tiers.get("tvbox-full") or {}
    names = []
    for label, cfg in (("core", core), ("fast", fast), ("full", full)):
        if not isinstance(cfg, dict) or not cfg:
            if strict:
                _missing(rules, ("G19_TIER_SUBSET", "G20_DUAL_TRACK"),
                         "strict: %s 档产物缺失" % label)
            return
        names.append({s.get("name") for s in cfg.get("sites", [])})
    core_names, fast_names, full_names = names
    ok = bool(full_names) and len(full_names) >= len(core_names) >= len(fast_names) \
        and not (fast_names - core_names) and not (core_names - full_names)
    _check(rules, "G19_TIER_SUBSET", ok,
           "三档包含异常 fast=%d core=%d full=%d 越界=%s" %
           (len(fast_names), len(core_names), len(full_names),
            sorted((fast_names - core_names) | (core_names - full_names))[:3])
           if not ok else "")

    # G20 双轨：从产物自身校验（不依赖 status 里塞 multi）
    multi_urls = [u.get("url", "") for u in (multi or {}).get("urls", [])]
    manual_urls = [u.get("url", "") for u in (multi_manual or {}).get("urls", [])]
    bad = [u for u in manual_urls if not str(u).startswith(("http://", "https://"))]
    ok = not bad and bool(manual_urls) and set(manual_urls) <= set(multi_urls)
    _check(rules, "G20_DUAL_TRACK", ok,
           "双轨订阅为空/非绝对URL/非多仓子集: bad=%s manual=%d multi=%d" %
           (bad[:3], len(manual_urls), len(multi_urls)) if not ok else "")

    # 镜像覆盖率：只校验真实多仓产物
    gh = [u for u in multi_urls if any(k in u for k in GH_HINTS)]
    if gh:
        ratio = sum(1 for u in gh if any(k in u for k in CDN_HINTS)) / len(gh)
        _check(rules, "G21_MIRROR_COVERAGE", ratio >= 0.5,
               "GitHub 上游 CDN 覆盖率 %.0f%% < 50%%" % (ratio * 100)
               if ratio < 0.5 else "")
    else:
        _check(rules, "G21_MIRROR_COVERAGE", True, "无 GitHub 上游，跳过不适用")

    blocked = {s.get("api") for s in (quarantine or {}).get("sites", []) if s.get("api")}
    leaked = []
    for label, cfg in tiers.items():
        if not isinstance(cfg, dict):
            continue
        for s in cfg.get("sites", []):
            api = s.get("api")
            play = s.get("play_state") or (s.get("probe") or {}).get("play_state")
            if api and ((api in blocked) or play == "bad"):
                leaked.append("%s:%s" % (label, s.get("name") or api))
    _check(rules, "G22_BAD_ISOLATED", not leaked,
           "禁播/失效源泄漏: %s" % leaked[:5] if leaked else "")


def validate_live(tiers, live, status, rules, strict=False):
    live_status = (status or {}).get("live_status")
    lives = (live or {}).get("lives", [])
    if not isinstance(live_status, dict) or not live_status:
        if strict:
            _check(rules, "G23_LIVE_EMBEDDED", False,
                   "strict: status.live_status 缺失，直播规则无法执行")
        else:
            _check(rules, "G23_LIVE_EMBEDDED", True, "未提供 live_status，非 strict 跳过")
        return
    bad = [l.get("url") for l in lives
           if not str(l.get("url", "")).startswith(("http://", "https://"))]
    nonasc = [l.get("url") for l in lives
              if NON_ASCII_RE.search(str(l.get("url", "")))]
    ok_sources = [v for v in live_status.values() if v.get("state") == "ok"]
    no_channels = [n for n, v in live_status.items()
                   if v.get("state") == "ok" and v.get("channels", 0) <= 0]
    core = tiers.get("tvbox") or {}
    tv_lives = core.get("lives", []) if isinstance(core, dict) else []
    same = bool(tv_lives) and {l.get("url") for l in lives} == {l.get("url") for l in tv_lives}
    good = bool(lives) and bool(ok_sources) and not bad and not nonasc \
        and not no_channels and same
    _check(rules, "G23_LIVE_EMBEDDED", good,
           "直播源为空/URL非法/频道数0/主订阅未内置: bad=%s nonasc=%s nochan=%s same=%s" %
           (bad[:2], nonasc[:2], no_channels[:2], same) if not good else "")


# --------------------------------------------------------------------------- #
# E 组：速度 / 稳定 / 一致性（strict）
# --------------------------------------------------------------------------- #
def validate_quality(tiers, healthy, status, quarantine, rules):
    core = (tiers.get("tvbox") or {}).get("sites", [])
    fast = (tiers.get("tvbox-fast") or {}).get("sites", [])

    slow_core = [s.get("name") for s in core
                 if isinstance(s.get("latency_ms"), (int, float))
                 and s["latency_ms"] > Q.CORE_MAX_MS]
    slow_fast = [s.get("name") for s in fast
                 if isinstance(s.get("latency_ms"), (int, float))
                 and s["latency_ms"] > Q.FAST_MAX_MS]
    no_ms = [s.get("name") for s in core + fast
             if not isinstance(s.get("latency_ms"), (int, float))]
    ok = not slow_core and not slow_fast and not no_ms
    _check(rules, "G24_TIER_SPEED", ok,
           "精选>%dms=%s 极速>%dms=%s 缺延迟=%s" %
           (Q.CORE_MAX_MS, slow_core[:3], Q.FAST_MAX_MS, slow_fast[:3], no_ms[:3])
           if not ok else "")

    not_ok = [s.get("name") for s in core + fast if s.get("play_state") != "ok"]
    _check(rules, "G25_TIER_PLAYABLE", not not_ok,
           "精选/极速存在非 ok 播放源: %s" % not_ok[:3] if not_ok else "")

    # 核心修复：healthy（可用清单）不得混入 grade=reject 的慢源，
    # 否则下一次刷新会把它们重新当候选，造成慢源回流。
    h_sites = (healthy or {}).get("sites", [])
    slow_healthy = [s.get("name") for s in h_sites
                    if isinstance(s.get("latency_ms"), (int, float))
                    and s["latency_ms"] > Q.FULL_MAX_MS]
    _check(rules, "G26_NO_SLOW_REBOUND", not slow_healthy,
           "healthy 含超过 %dms 的慢源(会回流): %s" %
           (Q.FULL_MAX_MS, slow_healthy[:5]) if slow_healthy else "")

    stale = [s.get("name") for s in h_sites
             if (s.get("consecutive_failures") or 0) > 2]
    _check(rules, "G27_NO_STALE", not stale,
           "连续失败>2期: %s" % stale[:5] if stale else "")

    q_total = len((quarantine or {}).get("sites", []))
    declared = ((status or {}).get("summary") or {}).get("quarantined")
    mismatch = declared is not None and declared != q_total
    _check(rules, "G28_QUARANTINE_STATS", not mismatch,
           "隔离统计不一致 status=%s quarantine=%d" % (declared, q_total)
           if mismatch else "")

    bad_h = [s.get("name") for s in h_sites
             if (is_adult(s.get("name", ""), s.get("api", ""))
                 or is_adult_categories(s.get("categories") or []))]
    _check(rules, "G30_HEALTHY_CLEAN", not bad_h,
           "healthy 含成人源(含分类伪装): %s" % bad_h[:5] if bad_h else "")

    build = (tiers.get("tvbox") or {}).get("build")
    stamp = (status or {}).get("updated")
    ok = bool(build) and bool(stamp) and build == stamp
    _check(rules, "G29_BUILD_STAMP", ok,
           "构建标识不一致 tvbox.build=%s status.updated=%s" % (build, stamp)
           if not ok else "")


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #
def validate_all(tvbox, multi, healthy, status, live, sites=None,
                 tvbox_fast=None, multi_manual=None, tvbox_full=None,
                 quarantine=None, strict=False):
    rules = []
    tiers = {"tvbox": tvbox, "tvbox-fast": tvbox_fast, "tvbox-full": tvbox_full}
    artifacts = dict(tiers)
    artifacts.update({"healthy": healthy, "status": status,
                      "live": live, "quarantine": quarantine})

    effective_sites = sites if sites is not None else (
        tvbox.get("sites") if strict and isinstance(tvbox, dict) else None)

    validate_structure(artifacts, rules, strict=strict)
    validate_site_schema(tiers, rules)
    validate_content(tiers, effective_sites, rules)
    validate_tiers(tiers, multi, multi_manual, quarantine, rules, strict=strict)
    validate_live(tiers, live, status, rules, strict=strict)
    if strict:
        validate_quality(tiers, healthy, status, quarantine, rules)

    failures = [r for r in rules if not r["pass"]]
    return not failures, {"rules": rules, "failures": failures,
                          "passed": len(rules) - len(failures),
                          "total": len(rules), "strict": strict,
                          "version": 2}


def format_report(report):
    lines = ["Gatekeeper v2 %d/%d 通过%s" %
             (report["passed"], report["total"],
              " (strict)" if report.get("strict") else "")]
    for r in report["rules"]:
        detail = (" " + r["detail"]) if (not r["pass"] and r.get("detail")) else ""
        lines.append("  [%s] %s%s" % ("PASS" if r["pass"] else "FAIL",
                                      r["rule"], detail))
    return "\n".join(lines)


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else "."

    def _load(name, default=None):
        try:
            with open(os.path.join(p, "output", name), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return default

    passed, rep = validate_all(
        _load("tvbox.json", {}), _load("multi.json", {}),
        _load("healthy.json", {}), _load("status.json", {}),
        _load("live.json", {}),
        tvbox_fast=_load("tvbox-fast.json"),
        tvbox_full=_load("tvbox-full.json"),
        multi_manual=_load("multi-manual.json"),
        quarantine=_load("quarantine.json"),
        strict=True)
    print(format_report(rep))
    sys.exit(0 if passed else 1)
