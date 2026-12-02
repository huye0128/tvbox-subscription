#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""运行历史与质量辅助：连续失败计数、每日快照、失败域名建议、广告落地页降权。

借鉴活跃同类仓库（juhe-subhub 的 last-good-wins / lhw828 的广告降权 /
maccms-source-checker 与 looomix 的历史快照 + 连续失败次数 /
yuanzl77 的失败域名建议）的工程做法，全部用标准库实现。

对外接口：
  load_last_history(output_dir) -> dict     读取上一期快照
  build_fail_streaks(sites, last) -> dict   按接口 key 累计连续失败次数
  write_history(output_dir, report, sites)  写当期快照并保留最近 KEEP 期
  failure_domain_suggestions(sites) -> list 频繁失败域名 TOP N
  is_ad_gated(name, api) -> bool            广告/落地页源判定
"""

import json
import os
import re
import urllib.parse

KEEP = 8
HISTORY_DIR = "history"
SUGGEST_TOP = 10
SUGGEST_MIN_FAILS = 2

# 广告落地页/分发域名特征：这些域名本身是「导航/落地页」而非直连 CMS 接口，
# 延迟可能很低但播放前会跳广告页，活跃仓库 lhw828 的做法是整体后置且不进快速源。
_AD_GATED_RE = re.compile(
    r"(?:^|[./@])(?:影视仓|分发|landing|goto|jump|redirect|ad[.-]?url|"
    r"url\.cn|dwz\.cn|t\.cn|suo\.im|wz\.ac|x\.nu|bit\.ly|tinyurl)(?:\.|/|$)|"
    r"//(?:t\.cn|url\.cn|dwz\.cn|suo\.im|wz\.ac)(?:/|$)|"
    r"/(?:go|jump|redirect|ad|landing)(?:\?|/|$)",
    re.I,
)


def _history_dir(output_dir):
    return os.path.join(output_dir, HISTORY_DIR)


def load_last_history(output_dir):
    """读取最近一期历史；返回 {"date":..., "fails": {key: streak}, ...}，无则 {}。"""
    d = _history_dir(output_dir)
    if not os.path.isdir(d):
        return {}
    files = sorted(f for f in os.listdir(d) if re.match(r"^\d{4}-\d{2}-\d{2}\.json$", f))
    if not files:
        return {}
    try:
        with open(os.path.join(d, files[-1]), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def site_key(site):
    """与 aggregator.norm_api_key 一致的稳定键（此处独立实现，避免循环依赖）。"""
    api = (site.get("api") or "").strip()
    try:
        u = urllib.parse.urlparse(api)
        path = re.sub(r"/+$", "", u.path)
        return "%s://%s%s" % (u.scheme.lower(), u.netloc.lower(), path)
    except Exception:
        return api


def build_fail_streaks(sites, last_history):
    """为每个站点计算连续失败次数（consecutive_failures）。

    - 本期 ok -> 0
    - 本期失败且上期同 key 也失败 -> 上期次数 +1
    - 本期失败但上期 ok/不存在 -> 1
    连接层失败（unreachable/timeout/dns 等）沿用 last-good-wins，不额外加倍。
    """
    prev = (last_history or {}).get("fails", {}) or {}
    out = {}
    for s in sites:
        key = site_key(s)
        state = (s.get("probe") or {}).get("state", "unknown")
        if state == "ok":
            streak = 0
        else:
            streak = int(prev.get(key, 0)) + 1
        s["consecutive_failures"] = streak
        out[key] = streak
    return out


def write_history(output_dir, report, sites):
    """写当日快照并保留最近 KEEP 期。返回写入路径。"""
    import datetime as dt

    d = _history_dir(output_dir)
    os.makedirs(d, exist_ok=True)
    date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    fails = {site_key(s): int(s.get("consecutive_failures", 0)) for s in sites}
    summary = (report or {}).get("summary", {})
    snap = {
        "date": date,
        "updated": (report or {}).get("updated", ""),
        "summary": summary,
        "status_counts": (report or {}).get("status_counts", {}),
        "fails": fails,
        "sites": [{"name": s.get("name", ""), "api": s.get("api", ""),
                   "state": (s.get("probe") or {}).get("state", "unknown"),
                   "consecutive_failures": int(s.get("consecutive_failures", 0))}
                  for s in sites],
    }
    path = os.path.join(d, date + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    # 只保留最近 KEEP 期
    files = sorted(f for f in os.listdir(d) if re.match(r"^\d{4}-\d{2}-\d{2}\.json$", f))
    for old in files[:-KEEP]:
        try:
            os.remove(os.path.join(d, old))
        except OSError:
            pass
    return path


def failure_domain_suggestions(sites):
    """返回频繁失败域名 [(host, count), ...]，供人工加入黑名单参考。"""
    counter = {}
    for s in sites:
        if (s.get("probe") or {}).get("state") == "ok":
            continue
        try:
            host = urllib.parse.urlparse(s.get("api", "")).netloc.lower()
            host = host[4:] if host.startswith("www.") else host
        except Exception:
            continue
        if host:
            counter[host] = counter.get(host, 0) + 1
    ranked = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(h, c) for h, c in ranked if c >= SUGGEST_MIN_FAILS][:SUGGEST_TOP]


def is_ad_gated(name, api):
    """广告/落地页源判定。命中则质量降为 adgated（排在 online/cms 之后）。"""
    return bool(_AD_GATED_RE.search("%s %s" % (name or "", api or "")))
