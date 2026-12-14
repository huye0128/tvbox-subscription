#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从零重建接口池（一次性维护工具，不接入每日 CI）。

GitHub 搜索有 API 限额，每日流水线只做探活；当上游大面积失效、或需要
彻底换血时手动运行本工具：

    python scripts/rebuild.py                  # 全流程并写回 config
    python scripts/rebuild.py --dry-run        # 只出报告，不写 config
    python scripts/rebuild.py --workers 24 --timeout 8

流程：
  1. GitHub 全站搜索高星 TVBox 配置仓库（多关键词，star 降序）
  2. git/trees 拉取候选仓库文件树，raw/CDN 拉取有效配置（含 // 注释变体）
  3. 提取全部 CMS 接口，按规范化 URL 去重，过滤成人向与自身源
  4. 双轮实测：首轮快速连通，次轮完整播放实拉 + 延迟复核
  5. 只保留「两轮可达 + 播放非 bad + 延迟达标」的接口，写回 config
  6. 输出重建报告 output/rebuild-report.json

准入标准（稳定 + 高速）：
  - 两轮探测都必须返回有效 CMS 数据（单次成功不算稳定）
  - 播放地址实拉不得判 bad
  - 两轮延迟最大值 <= FULL_MAX_MS
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import aggregator as A  # noqa: E402
from content_filter import is_adult  # noqa: E402
import quality as Q  # noqa: E402

CONFIG_DIR = os.path.join(ROOT, "config")
OUTPUT_DIR = os.path.join(ROOT, "output")

UA = {"User-Agent": "tvbox-rebuild", "Accept": "application/vnd.github+json"}
SELF_SLUG = "huye0128/tvbox-subscription"

FAST_MAX_MS, CORE_MAX_MS, FULL_MAX_MS = Q.FAST_MAX_MS, Q.CORE_MAX_MS, Q.FULL_MAX_MS
MIN_SEEDS = Q.MIN_SEEDS
MAX_CONFIGS_PER_REPO = 6
MAX_JSON_FILES_PER_REPO = 8
REPOS_CACHE = "/tmp/tvbox_rebuild_repos.json"

SEARCH_QUERIES = [
    "tvbox in:name,description,readme stars:>200",
    "tvbox 配置 in:name,description,readme stars:>60",
    "影视仓 配置 in:name,description,readme stars:>60",
    "fongmi in:name,description,readme stars:>60",
    "TVBox 接口 in:name,description,readme stars:>40",
    "tvbox json in:name,description,readme stars:>40",
]

TVBOX_HINT = ("tvbox", "fongmi", "影视", "配置", "仓", "采集", "ysc", "catvod",
              "ok影视", "点播", "资源")
SKIP_HINT = ("iptv", "直播源", "apk", "telegram", "节点订阅", "clash", "梯子",
             "armbian", "docker", "alist", "reader")

# 上一轮全站审计已验证「确实能解析出 TVBox 站点」的配置路径。
# GitHub 未认证 core API 只有 60 次/小时，限流时 git/trees 会全部 403；
# 这份清单作为兜底，保证重建不因 API 限流而只拿到零星几个配置。
# 已剔除成人向配置（R18.json / adult.json 等）；接口本身仍会过 is_adult 过滤。
KNOWN_CONFIGS = {
    "qist/tvbox": ("master", ["0821.json", "0825.json", "0826.json", "0827.json",
                              "367.json", "9918.json"]),
    "gaotianliuyun/gao": ("master", ["0707.json", "0821.json", "0825.json",
                                     "0826.json", "0827.json", "XYQ.json"]),
    "noimank/tvbox": ("main", ["tvboxmuti.json"]),
    "tushen6/Tomorrow": ("master", ["caiji.json", "lmw.json", "json/yins.json"]),
    "jinenge/tvbox": ("main", ["tvbox.json"]),
    "xiongjian83/TvBox": ("main", ["19.json", "X.json", "XJ.json", "YZ.json"]),
    "Lightconer/tvbox-ysc-config": ("main", ["output/4k.json", "output/feimao.json",
                                             "output/laoliubei.json", "output/ouge.json"]),
    "katelya77/KatelyaTV": ("main", ["config.json", "config.example.json"]),
    "2hacc/TVBox": ("main", ["oktv.json"]),
    "xyq254245/xyqonlinerule": ("main", ["XYQTVBox.json", "multilinks.json"]),
    "guot55/yg": ("main", ["XYQTVBox.json", "bhdc.json", "bhvip.json",
                           "cs.json", "dc2.json"]),
    "dxawi/0": ("main", ["0.json"]),
    "maoystv/6": ("master", ["0.json", "001.json", "002.json", "111.json"]),
    "rtian001/tvbox": ("main", ["output/4k.json", "output/laoliubei.json"]),
    "qirenzhidao/tvbox18": ("main", ["fongmi.json", "tv.json", "tvbox.json"]),
}


def _api_json(url, timeout=12):
    try:
        req = urllib.request.Request(url, headers=UA)
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except Exception as e:
        print("  [api] %s -> %s" % (url.split("/")[-1][:60], repr(e)[:70]), flush=True)
        return None


def search_repos(limit=60):
    """GitHub 全站搜索，返回 {full_name: {branch, stars, desc}}，按 star 降序。"""
    out = {}
    for i, q in enumerate(SEARCH_QUERIES):
        url = ("https://api.github.com/search/repositories?q=" +
               urllib.parse.quote(q) + "&sort=stars&order=desc&per_page=50")
        d = _api_json(url)
        if not d:
            continue
        print("[1/6] 搜索 %-52s total=%s" % (q[:52], d.get("total_count")), flush=True)
        for it in d.get("items", []):
            full = it.get("full_name", "")
            desc = (it.get("description") or "")
            blob = (full + " " + desc).lower()
            if full.lower() == SELF_SLUG:
                continue
            if any(k in blob for k in SKIP_HINT) and not any(k in blob for k in ("tvbox", "fongmi")):
                continue
            if not any(k in blob for k in TVBOX_HINT):
                continue
            if is_adult(full, "") or is_adult(desc, ""):
                continue
            out[full.lower()] = {"branch": it.get("default_branch") or "main",
                                 "stars": it.get("stargazers_count", 0),
                                 "desc": desc[:120]}
        if i < len(SEARCH_QUERIES) - 1:
            time.sleep(7)  # 未认证 search 限额 10/min
    print("  -> TVBox 相关候选仓库 %d 个" % len(out), flush=True)
    ranked = dict(sorted(out.items(), key=lambda kv: -kv[1]["stars"])[:limit])
    try:
        with open(REPOS_CACHE, "w", encoding="utf-8") as fh:
            json.dump(ranked, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass
    return ranked


def _repo_files(full, branch):
    """一次 git/trees 拿到仓库全部 json 路径；失败则回退常见文件名。"""
    d = _api_json("https://api.github.com/repos/%s/git/trees/%s?recursive=1" %
                  (full, urllib.parse.quote(branch)))
    paths = []
    if isinstance(d, dict) and isinstance(d.get("tree"), list):
        for f in d["tree"]:
            if f.get("type") != "blob":
                continue
            p = f.get("path", "")
            if not p.lower().endswith(".json"):
                continue
            sz = f.get("size") or 0
            if sz and not (200 <= sz <= 2_000_000):
                continue
            if is_adult(p, ""):
                continue
            paths.append(p)
    if not paths:
        paths = ["tvbox.json", "config.json", "0.json", "X.json", "fongmi.json",
                 "0821.json", "0827.json", "XYQTVBox.json"]
    # 优先根目录 + 常见配置名，避免把 schema/测试 json 全拉一遍
    paths.sort(key=lambda p: (p.count("/"), len(p)))
    return paths[:MAX_JSON_FILES_PER_REPO]


def _fetch_config(full, branch, path):
    """raw 优先，失败回退 jsDelivr 镜像。"""
    q = urllib.parse.quote(path)
    # 国内网络下 jsDelivr 明显比 raw.githubusercontent.com 稳定，优先走 CDN。
    urls = [
        "https://cdn.jsdelivr.net/gh/%s@%s/%s" % (full, branch, q),
        "https://raw.githubusercontent.com/%s/%s/%s" % (full, branch, q),
    ]
    # 单次请求、无重试、短超时：候选配置量大，重试/长超时会把整体耗时放大数倍。
    for u in urls:
        st, text, ms, err = A._http_get_once(u, 4, 2 * 1024 * 1024)
        if st == 200 and text and A.valid_config_body(text):
            return path, text
    return None


def collect_apis(repos, workers=16):
    """拉取候选仓库有效配置，提取全部 CMS 接口并去重。"""
    # 文件树 API 并发拉取，串行会把整体耗时拉到十几分钟
    tree_map = {}
    with cf.ThreadPoolExecutor(min(workers, 10)) as ex:
        futs = {ex.submit(_repo_files, full, meta["branch"]): full
                for full, meta in repos.items() if full not in KNOWN_CONFIGS}
        for f in cf.as_completed(futs):
            tree_map[futs[f]] = f.result()
    tasks = []
    for full, meta in repos.items():
        known = KNOWN_CONFIGS.get(full, (None, []))[1]
        # 已验证路径优先，API 文件树结果补在后面，最后按上限截断
        paths = list(known) + [p for p in tree_map.get(full, []) if p not in known]
        for p in paths[:MAX_JSON_FILES_PER_REPO]:
            tasks.append((full, meta["branch"], p))
    print("[2/6] 待拉取配置 %d 个（来自 %d 仓库，含已验证兜底路径）" %
          (len(tasks), len(repos)), flush=True)

    apis, seen, good_repos, per_repo = [], set(), {}, {}
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(_fetch_config, full, br, p): (full, br, p)
                for full, br, p in tasks}
        for f in cf.as_completed(futs):
            full, br, p = futs[f]
            if per_repo.get(full, 0) >= MAX_CONFIGS_PER_REPO:
                continue
            r = f.result()
            if not r:
                continue
            _, text = r
            try:
                # max_depth=0：只提取本配置内的 sites，禁止跟随 urls 递归拉取。
                # 多仓配置常带数十个 urls，递归会串行发起大量带重试的请求，
                # 把重建拖到十几分钟；KNOWN_CONFIGS 已覆盖主要单仓配置。
                found = A.extract_cms_apis(text, full.split("/")[-1] + "/" + p,
                                           max_depth=0)
            except Exception:
                found = []
            hit = 0
            for a in found:
                api = (a.get("api") or "").strip()
                if not api or is_adult(a.get("name", ""), api):
                    continue
                key = A.norm_api_key(api)
                if key in seen:
                    continue
                seen.add(key)
                apis.append({"name": a.get("name") or "未命名", "api": api,
                             "group": a.get("group") or "综合", "source": full + "/" + p})
                hit += 1
            # 只要配置有效且含接口就记为有效上游；若仅统计「新增接口」，
            # 先被提取过的仓库会被漏掉，导致多仓清单无谓缩水。
            if found:
                per_repo[full] = per_repo.get(full, 0) + 1
                good_repos.setdefault(full, {"branch": br, "path": p,
                                            "stars": repos[full]["stars"]})
    print("  -> 有效配置 %d 个仓库 / 去重后候选接口 %d 个" %
          (len(good_repos), len(apis)), flush=True)
    return apis, good_repos


def existing_apis():
    """把现有种子与健康清单也纳入候选池：全部接口重新检验，避免限流丢好源。"""
    out = []
    for rel, key in (("config/api_seeds.json", "sources"),
                     ("output/healthy.json", "sites")):
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        for s in data.get(key, []):
            api = (s.get("api") or "").strip()
            if not api or is_adult(s.get("name", ""), api):
                continue
            out.append({"name": s.get("name") or "未命名", "api": api,
                        "group": s.get("group") or "综合", "source": "existing"})
    return out


def merge_apis(*groups):
    """按规范化 URL 去重合并多组候选接口。"""
    seen, out = set(), []
    for group in groups:
        for a in group:
            key = A.norm_api_key(a["api"])
            if key in seen:
                continue
            seen.add(key)
            out.append(a)
    return out


def _probe_one(api, timeout, playback):
    try:
        return A.probe_api(api, timeout=timeout, check_playback=playback)
    except Exception as e:
        return {"state": "limited", "reason": "probe_error:" + str(e)[:40],
                "ms": 0, "vods": 0, "play_state": "unknown"}


def probe_round(items, timeout, playback, workers, label):
    print("[%s] 探测 %d 个接口 (playback=%s)..." % (label, len(items), playback), flush=True)
    res = {}
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(_probe_one, it["api"], timeout, playback): it for it in items}
        for f in cf.as_completed(futs):
            it = futs[f]
            res[it["api"]] = f.result()
    ok = sum(1 for r in res.values() if r.get("state") == "ok")
    print("  -> 可达 %d / %d" % (ok, len(items)), flush=True)
    return res


def rebuild(apis, timeout, workers):
    r1 = probe_round(apis, timeout, False, workers, "3/6 首轮连通")
    alive = [a for a in apis if r1.get(a["api"], {}).get("state") == "ok"]
    time.sleep(1.5)  # 两轮之间留出间隔，避免瞬时缓存造成「假稳」
    r2 = probe_round(alive, timeout, True, workers, "4/6 次轮复核+播放实拉")

    kept, dropped = [], {"unstable": 0, "slow": 0, "bad_play": 0,
                         "adult_name": 0, "adult_category": 0}
    for a in apis:
        one, two = r1.get(a["api"], {}), r2.get(a["api"], {})
        # 成人源双重判定：名称/域名 + 分类内容（后者识别「百花/番茄」这类伪装源）
        if one.get("adult_cat") or two.get("adult_cat"):
            dropped["adult_category"] += 1
            continue
        if is_adult(a.get("name", ""), a.get("api", "")):
            dropped["adult_name"] += 1
            continue
        if one.get("state") != "ok" or two.get("state") != "ok":
            dropped["unstable"] += 1
            continue
        play = two.get("play_state", "unknown")
        ms_max = max(one.get("ms", 0), two.get("ms", 0))
        g = Q.classify(ms_max, play)
        if g is None:
            if play == "bad":
                dropped["bad_play"] += 1
            else:
                dropped["slow"] += 1
            continue
        kept.append({"name": a["name"], "api": a["api"], "group": a["group"],
                     "grade": g, "latency_ms": ms_max,
                     "play_state": play, "source": a["source"]})
    kept.sort(key=lambda x: (Q.GRADE_ORDER[x["grade"]], x["latency_ms"], x["name"]))
    print("[5/6] 准入 %d 个：fast=%d core=%d full=%d | 淘汰 %s" %
          (len(kept),
           sum(1 for x in kept if x["grade"] == "fast"),
           sum(1 for x in kept if x["grade"] == "core"),
           sum(1 for x in kept if x["grade"] == "full"),
           json.dumps(dropped, ensure_ascii=False)), flush=True)
    return kept, dropped


def write_configs(kept, good_repos, today):
    seeds = {"_comment": "从零重建：GitHub 全站搜索 + 双轮实测，仅保留两轮可达、播放实拉非 bad、延迟达标的稳定高速接口。grade=fast/core/full 由实测延迟分级。",
             "updated": today, "count": len(kept),
             "thresholds": {"fast_ms": FAST_MAX_MS, "core_ms": CORE_MAX_MS,
                            "full_ms": FULL_MAX_MS, "rounds": 2},
             "sources": [{"name": x["name"], "api": x["api"], "group": x["group"],
                          "grade": x["grade"], "latency_ms": x["latency_ms"]}
                         for x in kept]}

    # 接口池（seeds）严格从零重建；上游配置地址清单则以本次实测结果为主，
    # 并保留原有仍启用的稳定源作为多仓兜底，避免 GitHub API 限流时把固定
    # 多仓地址一并清空。self 条目原样保留（防自引用闭环）。
    old = json.load(open(os.path.join(CONFIG_DIR, "upstreams.json"), encoding="utf-8"))
    self_src = [s for s in old["sources"] if s.get("origin") == "self"]
    sources = list(self_src)
    seen_urls = {s.get("url") for s in sources}
    for full, meta in sorted(good_repos.items(), key=lambda kv: -kv[1]["stars"]):
        br, path = meta["branch"], meta["path"]
        q = urllib.parse.quote(path)
        url = "https://raw.githubusercontent.com/%s/%s/%s" % (full, br, q)
        if url in seen_urls:
            continue
        seen_urls.add(url)
        sources.append({
            "name": "[重建]%s/%s" % (full.split("/")[0], os.path.basename(path)),
            "url": url,
            "mirrors": ["https://cdn.jsdelivr.net/gh/%s@%s/%s" % (full, br, q)],
            "upstream": "https://github.com/" + full,
            "stars": meta["stars"], "origin": "rebuild",
            "enabled": True, "discovered": today,
        })
    for s in old["sources"]:
        if s.get("origin") == "self" or not s.get("enabled", True):
            continue
        if s.get("url") in seen_urls:
            continue
        seen_urls.add(s.get("url"))
        sources.append(s)
    ups = {"_comment": "从零重建的上游清单：以本次全站实测的有效配置仓库为主，保留原有仍启用的稳定源作为多仓兜底；origin=self 为自建订阅体检，不回灌接口、不写进对外多仓。",
           "updated": today, "sources": sources}
    return seeds, ups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=48)
    ap.add_argument("--timeout", type=int, default=6)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--repo-limit", type=int, default=40)
    ap.add_argument("--reuse-repos", action="store_true",
                    help="复用上次全站搜索结果，跳过 GitHub 搜索阶段")
    ap.add_argument("--verified-only", action="store_true",
                    help="仅使用已验证配置路径（API 限流或网络差时更快更稳）")
    args = ap.parse_args()

    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    if args.verified_only:
        repos = {full: {"branch": br, "stars": 0, "desc": "verified"}
                 for full, (br, _p) in KNOWN_CONFIGS.items()}
        print("[1/6] 已验证配置模式：%d 个仓库" % len(repos), flush=True)
    elif args.reuse_repos and os.path.exists(REPOS_CACHE):
        with open(REPOS_CACHE, encoding="utf-8") as fh:
            repos = json.load(fh)
        print("[1/6] 复用上次搜索结果 %d 个仓库" % len(repos), flush=True)
    else:
        repos = search_repos(args.repo_limit)
    # 已验证仓库并入候选集，确保限流时仍有稳定的配置来源
    for full, (br, _paths) in KNOWN_CONFIGS.items():
        repos.setdefault(full, {"branch": br, "stars": 0, "desc": "verified"})
    if not repos:
        print("搜索无结果，放弃重建（保留现有配置）")
        return 2
    apis, good_repos = collect_apis(repos, workers=args.workers)
    prior = existing_apis()
    apis = merge_apis(apis, prior)
    print("  -> 合并现有接口 %d 个，候选池合计 %d 个" % (len(prior), len(apis)), flush=True)
    if len(apis) < MIN_SEEDS:
        print("候选接口 %d < %d，放弃重建" % (len(apis), MIN_SEEDS))
        return 2
    kept, dropped = rebuild(apis, args.timeout, args.workers)
    if len(kept) < MIN_SEEDS:
        print("达标接口 %d < %d，拒绝写回（避免把订阅清空）" % (len(kept), MIN_SEEDS))
        return 3
    seeds, ups = write_configs(kept, good_repos, today)

    report = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
              "candidate_repos": len(repos), "effective_repos": len(good_repos),
              "candidate_apis": len(apis), "kept": len(kept), "dropped": dropped,
              "thresholds": {"fast_ms": FAST_MAX_MS, "core_ms": CORE_MAX_MS,
                             "full_ms": FULL_MAX_MS, "rounds": 2},
              "grades": {g: sum(1 for x in kept if x["grade"] == g)
                         for g in ("fast", "core", "full")},
              "sources": kept}
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    A.atomic_write_json(os.path.join(OUTPUT_DIR, "rebuild-report.json"), report)
    print("[6/6] 达标接口示例（前 12）:")
    for x in kept[:12]:
        print("  %-6s %5dms %-5s %-22s %s" %
              (x["grade"], x["latency_ms"], x["play_state"],
               x["name"][:20], x["api"][:60]))

    if args.dry_run:
        print("[dry-run] 未写回 config")
        return 0
    A.atomic_write_json(os.path.join(CONFIG_DIR, "api_seeds.json"), seeds)
    A.atomic_write_json(os.path.join(CONFIG_DIR, "upstreams.json"), ups)
    print("已写回 config/api_seeds.json (%d) 与 config/upstreams.json (%d 上游)" %
          (len(seeds["sources"]), len(ups["sources"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
