#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gatekeeper：订阅产物发布前的硬门禁（重新编译版）。

设计原则（本次重写重点）：
  1) 生产路径（aggregator / 独立运行 / CI）一律 strict=True：
     必需产物缺失、字段缺失，都记 FAIL，不再「没传参数就跳过」造成假绿。
  2) 单元调用默认 strict=False，用于隔离单条规则；此时只校验已提供的产物。
  3) 阈值统一来自 quality.py，与重建工具、聚合器共用，避免规则漂移。
  4) 任一规则 FAIL -> 调用方必须中止发布（aggregator 抛 RuntimeError）。

规则分组：
  A 结构完整性
    R1  JSON 合法且可解析          R2  站点 Key 唯一
    R3  零相对路径                  R4  全 ASCII URL
    R5  无 Git 冲突标记            R6  根字段完整
    R7  站点数下限                  R8  聚搜率下限
    R9  成人内容零残留
    R2b 多仓地址不重复 / R3b 多仓绝对 URL / R3c 直播绝对 URL
    R6b status 结构 / R9b healthy 无成人源
    R24 必需产物齐全（strict，终结一切空过）
  B 首屏与交互
    R10 前 N 席免登在线源          R16 quickSearch 数量上限
    R18 默认单仓站点数上限         R19 三档壁纸/Logo
    R20 changeable 合法            R21 style 为 rect + 合法比例
    R22 首页站点播放实拉非 bad
  C 多档与隔离
    R11 极速档是精选子集          R12 双轨订阅结构合法
    R17 极速 ⊆ 精选 ⊆ 全量        R23 禁播源零泄漏
  D 直播与镜像
    R13 直播频道有效              R14 主订阅内置同一份 lives
    R15 多仓 CDN 覆盖率下限
  E 稳定 / 高速（strict）
    R25 精选档 <= CORE_MAX_MS、极速档 <= FAST_MAX_MS
    R26 精选/极速档站点 play_state 全为 ok
    R27 healthy 无连续失败源，且 status.quarantined 与隔离清单一致

用法：
    passed, report = validate_all(tvbox, multi, healthy, status, live,
                                  sites=sites, tvbox_fast=..., tvbox_full=...,
                                  quarantine=..., strict=True)
    if not passed:
        raise SystemExit("gatekeeper failed: " + str(report["failures"]))
"""
from __future__ import annotations

from collections import Counter
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from content_filter import is_adult  # noqa: E402
import quality as Q  # noqa: E402

MIN_SITES = 10
MIN_SEARCH_RATIO = 0.3
TOP_ONLINE_SLOTS = 5
QUICK_SEARCH_MAX = 12
CORE_SITES_MAX = 40
ROOT_FIELDS = {"spider", "sites", "lives", "parses", "flags", "version"}
CONFLICT_RE = re.compile(r"<<<<<<<|>>>>>>>")
NON_ASCII_RE = re.compile(r"[^\x00-\x7f]")

# strict 模式下必须齐全的产物（缺失即 FAIL，不允许静默跳过）
REQUIRED_ARTIFACTS = ("tvbox", "tvbox-fast", "tvbox-full", "healthy",
                      "status", "live", "quarantine")


def _check(rules, name, ok, detail=""):
    rules.append({"rule": name, "pass": bool(ok), "detail": detail})
    return bool(ok)


def _fail_missing(rules, names, reason):
    """strict 模式下为因产物缺失而无法执行的规则记 FAIL。"""
    for n in names:
        _check(rules, n, False, reason)


def validate_tvbox(tvbox, rules, sites=None):
    """A/B 组：单仓配置的结构、内容、首屏交互约束。"""
    if not isinstance(tvbox, dict):
        _check(rules, "R1_JSON_VALID", False, "tvbox 不是 JSON 对象")
        return
    _check(rules, "R1_JSON_VALID", True)

    site_list = tvbox.get("sites", [])
    keys = [s.get("key") for s in site_list if isinstance(s, dict)]
    dup = sorted((k for k, c in Counter(keys).items() if c > 1), key=str)
    _check(rules, "R2_UNIQUE_KEY", not dup, "重复 Key: %s" % dup if dup else "")

    apis = [s.get("api", "") for s in site_list if isinstance(s, dict)]
    rel = [a for a in apis if not str(a).startswith(("http://", "https://"))]
    _check(rules, "R3_NO_RELATIVE_PATH", not rel, "相对路径: %s" % rel[:3] if rel else "")

    nonasc = [a for a in apis if NON_ASCII_RE.search(str(a))]
    _check(rules, "R4_ASCII_URL", not nonasc,
           "非 ASCII URL: %s" % nonasc[:3] if nonasc else "")

    conflict = bool(CONFLICT_RE.search(json.dumps(tvbox, ensure_ascii=False)))
    _check(rules, "R5_NO_CONFLICT_MARKER", not conflict)

    missing = ROOT_FIELDS - set(tvbox.keys())
    _check(rules, "R6_ROOT_FIELDS", not missing,
           "缺失字段: %s" % sorted(missing) if missing else "")

    _check(rules, "R7_MIN_SITES", len(site_list) >= MIN_SITES,
           "站点数 %d < %d" % (len(site_list), MIN_SITES))

    searchable = sum(1 for s in site_list if s.get("searchable"))
    ratio = searchable / len(site_list) if site_list else 0
    _check(rules, "R8_SEARCH_RATIO", ratio >= MIN_SEARCH_RATIO,
           "聚搜率 %.1f%% < %.0f%%" % (ratio * 100, MIN_SEARCH_RATIO * 100))

    quick = sum(1 for s in site_list if s.get("quickSearch"))
    _check(rules, "R16_QUICK_CAP", quick <= QUICK_SEARCH_MAX,
           "快搜源 %d > %d" % (quick, QUICK_SEARCH_MAX))
    _check(rules, "R18_CORE_CAP", len(site_list) <= CORE_SITES_MAX,
           "默认单仓站点 %d > %d" % (len(site_list), CORE_SITES_MAX))

    if sites:
        first_play = (sites[0].get("probe") or {}).get("play_state") \
            or sites[0].get("play_state")
        if first_play:
            _check(rules, "R22_HOME_PLAYABLE", first_play != "bad",
                   "首页站点 %s 播放地址全失效" % sites[0].get("name")
                   if first_play == "bad" else "")

    adult = [s.get("name") for s in site_list
             if is_adult(s.get("name", ""), s.get("api", ""))]
    _check(rules, "R9_NO_ADULT", not adult, "成人源残留: %s" % adult[:3] if adult else "")

    top_sites = sites if sites is not None else site_list
    top = top_sites[:TOP_ONLINE_SLOTS]
    unlabeled = [s.get("name") for s in top if not s.get("quality")]
    if unlabeled:
        _check(rules, "R10_TOP_ONLINE", False,
               "前 %d 席缺少 quality 标记" % TOP_ONLINE_SLOTS)
    else:
        not_online = [s.get("name") for s in top if s.get("quality") != "online"]
        _check(rules, "R10_TOP_ONLINE", not not_online,
               "前 %d 席非免登源: %s" % (TOP_ONLINE_SLOTS, not_online[:3])
               if not_online else "")


def validate_extras(tvbox, tvbox_fast, multi, multi_manual, rules,
                    tvbox_full=None, strict=False):
    """C/B 组：双轨、快速订阅、三档包含与首屏视觉字段。"""
    if tvbox_fast is None and multi_manual is None and tvbox_full is None:
        if strict:
            _fail_missing(rules, ("R11_FAST_SUBSET", "R12_MANUAL_SUBSET",
                                  "R17_TIER_SUBSET", "R19_WALLPAPER",
                                  "R20_CHANGEABLE", "R21_STYLE"),
                          "strict: 三档/双轨产物未提供，规则无法执行")
        return
    if tvbox_fast is not None:
        all_names = {s.get("name") for s in (tvbox or {}).get("sites", [])}
        fast_sites = (tvbox_fast or {}).get("sites", [])
        extra = [s.get("name") for s in fast_sites if s.get("name") not in all_names]
        bad = [s.get("api", "") for s in fast_sites
               if not str(s.get("api", "")).startswith(("http://", "https://"))]
        _check(rules, "R11_FAST_SUBSET", not extra and not bad,
               "快速源越界: %s / 非绝对URL: %s" % (extra[:3], bad[:3])
               if (extra or bad) else "")
    elif strict:
        _check(rules, "R11_FAST_SUBSET", False, "strict: tvbox-fast.json 缺失")

    if multi_manual is not None:
        urls = [u.get("url", "") for u in (multi_manual or {}).get("urls", [])]
        bad = [u for u in urls if not str(u).startswith(("http://", "https://"))]
        full_urls = [u.get("url", "") for u in (multi or {}).get("urls", [])]
        ok = (not bad) and (bool(urls) or not full_urls)
        _check(rules, "R12_MANUAL_SUBSET", ok,
               "精选订阅为空或非绝对URL: %s" % bad[:3] if not ok else "")
    elif strict:
        _check(rules, "R12_MANUAL_SUBSET", False, "strict: multi-manual.json 缺失")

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

        bad_change, bad_style = [], []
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
    elif strict:
        _check(rules, "R17_TIER_SUBSET", False, "strict: tvbox-full.json 缺失")


def validate_live(tvbox, live, status, rules, strict=False):
    """D 组：直播频道有效且主订阅内置同一份 lives。"""
    live_status = (status or {}).get("live_status")
    if not isinstance(live_status, dict) or not live_status:
        if strict:
            _fail_missing(rules, ("R13_LIVE_CHANNELS", "R14_TVBOX_LIVES"),
                          "strict: status.live_status 缺失，直播规则无法执行")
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


def validate_mirrors(multi, status, rules, strict=False):
    """D 组：多仓地址 CDN 覆盖率下限。"""
    stats = (status or {}).get("mirror_stats")
    if not isinstance(stats, dict) or not stats or not stats.get("with_mirrors"):
        if strict:
            _check(rules, "R15_MIRROR_COVERAGE", False,
                   "strict: status.mirror_stats 缺失，镜像规则无法执行")
        return
    urls = [str(u.get("url", "")) for u in (multi or {}).get("urls", [])]
    gh_hints = ("raw.githubusercontent.com", "jsdelivr", "fastly", "gh-proxy",
                "gitmirror", "jsdmirror", "github.com")
    gh = [u for u in urls if any(k in u for k in gh_hints)]
    if not gh:
        return
    cdn_hints = ("jsdelivr", "fastly", "gh-proxy", "gitmirror", "jsdmirror")
    ratio = sum(1 for u in gh if any(k in u for k in cdn_hints)) / len(gh)
    _check(rules, "R15_MIRROR_COVERAGE", ratio >= 0.5,
           "GitHub 上游 CDN 覆盖率 %.0f%% < 50%%" % (ratio * 100) if ratio < 0.5 else "")


def validate_other(multi, healthy, status, live, rules):
    """A 组：多仓、健康报告、状态报告、直播配置的辅助结构校验。"""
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
    ok = isinstance(status, dict) and "summary" in status
    _check(rules, "R6b_STATUS_STRUCTURE", ok,
           "status.json 缺少 summary" if not ok else "")


def validate_quarantine(tvbox, tvbox_fast, tvbox_full, healthy, quarantine, rules,
                        strict=False):
    """C 组 R23：禁播源零泄漏。

    重写要点：不再因 quarantine 为空就无条件 PASS —— 直接扫描所有产物里
    play_state=bad 的站点；strict 下隔离清单本身缺失也记 FAIL。
    """
    if quarantine is None and strict:
        _check(rules, "R23_BAD_ISOLATED", False, "strict: quarantine.json 缺失")
        return
    blocked = {s.get("api") for s in (quarantine or {}).get("sites", []) if s.get("api")}
    leaked = []
    for label, cfg in (("tvbox", tvbox), ("tvbox-fast", tvbox_fast),
                       ("tvbox-full", tvbox_full), ("healthy", healthy)):
        if not isinstance(cfg, dict):
            continue
        for s in cfg.get("sites", []):
            api = s.get("api")
            if not api:
                continue
            play = s.get("play_state") or (s.get("probe") or {}).get("play_state")
            if (api in blocked) or play == "bad":
                leaked.append("%s:%s" % (label, s.get("name") or api))
    _check(rules, "R23_BAD_ISOLATED", not leaked,
           "禁播/播放失效源泄漏: %s" % leaked[:4] if leaked else "")


def validate_completeness(artifacts, rules):
    """A 组 R24（strict）：必需产物齐全且三档站点非空，终结一切静默跳过。"""
    # live/quarantine 允许空 dict，但必须是 dict 类型
    missing = [n for n in REQUIRED_ARTIFACTS
               if n not in artifacts or not isinstance(artifacts[n], dict)]
    empty_tiers = [n for n in ("tvbox", "tvbox-fast", "tvbox-full")
                   if isinstance(artifacts.get(n), dict)
                   and not artifacts[n].get("sites")]
    ok = not missing and not empty_tiers
    _check(rules, "R24_ARTIFACTS_COMPLETE", ok,
           "缺失产物=%s 空档位=%s" % (missing, empty_tiers) if not ok else "")


def validate_quality(tvbox, tvbox_fast, healthy, status, quarantine, rules):
    """E 组（strict）：稳定 / 高速硬指标，阈值来自 quality.py。"""
    core = (tvbox or {}).get("sites", [])
    fast = (tvbox_fast or {}).get("sites", [])

    slow_core = [s.get("name") for s in core
                 if isinstance(s.get("latency_ms"), (int, float))
                 and s["latency_ms"] > Q.CORE_MAX_MS]
    slow_fast = [s.get("name") for s in fast
                 if isinstance(s.get("latency_ms"), (int, float))
                 and s["latency_ms"] > Q.FAST_MAX_MS]
    no_field = [s.get("name") for s in core + fast
                if not isinstance(s.get("latency_ms"), (int, float))]
    ok = not slow_core and not slow_fast and not no_field
    _check(rules, "R25_TIER_SPEED", ok,
           "精选超 %dms=%s 极速超 %dms=%s 缺延迟字段=%s" %
           (Q.CORE_MAX_MS, slow_core[:3], Q.FAST_MAX_MS, slow_fast[:3], no_field[:3])
           if not ok else "")

    not_ok = [s.get("name") for s in core + fast if s.get("play_state") != "ok"]
    _check(rules, "R26_TIER_PLAYABLE", not not_ok,
           "精选/极速档存在非 ok 播放源: %s" % not_ok[:3] if not_ok else "")

    # 1~2 次历史失败属于正常抖动；连续 3 期以上失败才算不稳定源
    stale = [s.get("name") for s in (healthy or {}).get("sites", [])
             if (s.get("consecutive_failures") or 0) > 2]
    q_total = len((quarantine or {}).get("sites", []))
    declared = (status or {}).get("summary", {}).get("quarantined")
    mismatch = declared is not None and declared != q_total
    ok = not stale and not mismatch
    _check(rules, "R27_HEALTHY_STABLE", ok,
           "连续失败源=%s 隔离统计不一致(status=%s quarantine=%d)" %
           (stale[:3], declared, q_total) if not ok else "")


def validate_all(tvbox, multi, healthy, status, live, sites=None,
                 tvbox_fast=None, multi_manual=None, tvbox_full=None,
                 quarantine=None, strict=False):
    """返回 (passed, report)。

    strict=True：生产路径（aggregator / 独立运行 / CI），执行 R24–R27，
                 且任何因产物缺失而无法执行的规则都记 FAIL，杜绝假绿。
    strict=False：单元调用，用于隔离验证单条规则，保持向后兼容。
    """
    rules = []
    # strict 下即使调用方没传内存站点，也用产物自身补齐 R10/R22 的校验依据
    effective_sites = sites if sites is not None else (
        tvbox.get("sites") if strict and isinstance(tvbox, dict) else None)
    validate_tvbox(tvbox, rules, sites=effective_sites)
    validate_other(multi, healthy, status, live, rules)
    validate_extras(tvbox, tvbox_fast, multi, multi_manual, rules,
                    tvbox_full=tvbox_full, strict=strict)
    validate_live(tvbox, live, status, rules, strict=strict)
    validate_mirrors(multi, status, rules, strict=strict)
    validate_quarantine(tvbox, tvbox_fast, tvbox_full, healthy, quarantine, rules,
                        strict=strict)
    if strict:
        validate_completeness({"tvbox": tvbox, "tvbox-fast": tvbox_fast,
                               "tvbox-full": tvbox_full, "healthy": healthy,
                               "status": status, "live": live,
                               "quarantine": quarantine}, rules)
        validate_quality(tvbox, tvbox_fast, healthy, status, quarantine, rules)
    failures = [r for r in rules if not r["pass"]]
    return not failures, {"rules": rules, "failures": failures,
                          "passed": len(rules) - len(failures), "total": len(rules),
                          "strict": strict}


def format_report(report):
    lines = ["Gatekeeper %d/%d 通过%s" %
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
        f = os.path.join(p, "output", name)
        try:
            with open(f, encoding="utf-8") as fh:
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
