#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
高星 TVBox 仓库自动发现器
==========================

每日按 GitHub star 排名搜索 TVBox 相关高星仓库，读取其配置文件，
经内容有效性校验后返回候选上游，供 aggregator 探活后并入多仓订阅。

设计要点：
  - 只用 GitHub REST API（有 token 时额度充足；无 token 时按未认证限流保守运行）。
  - 多关键词搜索 + star 阈值，只看确实高星的相关仓库。
  - 每个仓库最多取若干个根目录 JSON 配置，避免 API 调用爆炸。
  - 复用 aggregator.valid_config_body 做内容校验，杜绝 HTML/图片/失效页。
  - 过滤成人仓库、明显的客户端/工具仓库（不含有效配置）。
  - 产物合并进 config/upstreams.json，标记 origin=auto 与 stars，去重不覆盖手录项。

用法：
  python scripts/discover.py                       # 写入 config/upstreams.json
  python scripts/discover.py --dry-run             # 只输出候选不写入
  python scripts/discover.py --min-stars 500 --max-added 3
环境变量：
  GITHUB_TOKEN   GitHub token（Actions 里用 secrets.GITHUB_TOKEN 自动注入）
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(ROOT, "config")
OUTPUT_DIR = os.path.join(ROOT, "output")

from content_filter import is_adult  # noqa: E402  (同目录模块，脚本方式运行时可直接导入)
import repo_info  # noqa: E402  (仓库信息统一来源)

UA = "tvbox-subscription-discover"
BLACKLIST_PATH = os.path.join(CONFIG_DIR, "blacklist.json")


def norm_host(host):
    """归一化域名：小写、仅去掉开头的 'www.' 前缀。

    不能用 lstrip("www.")——它按字符集剥离，会把 wwweb.com 误削成 eb.com。
    """
    h = (host or "").strip().lower()
    return h[4:] if h.startswith("www.") else h


def load_blacklist():
    """读取域名黑名单（连续失效被移除的自动上游 + 人工加入）。"""
    try:
        with open(BLACKLIST_PATH, "r", encoding="utf-8") as f:
            return {norm_host(d) for d in json.load(f).get("domains", []) if d.strip()}
    except Exception:
        return set()


def url_host(u):
    try:
        return norm_host(urllib.parse.urlparse(u).netloc)
    except Exception:
        return ""


def self_repos(up_cfg):
    """推导「自己」的仓库 full_name，自动发现时跳过，避免把自己加成上游重复一遍。

    主要来源是 repo_info.slug()（Actions 环境变量或 git remote）；配置里
    origin=self 条目的 upstream 作为补充。注意配置里可能仍是 {slug} 占位符
    （由 aggregator 在运行时展开），这里跳过含占位符的值即可。
    """
    out = set()
    own = repo_info.slug().strip().lower()
    if own:
        out.add(own)
    for s in up_cfg.get("sources", []):
        if s.get("origin") != "self":
            continue
        upstream = s.get("upstream", "")
        if "{" in upstream:  # 占位符未展开，忽略
            continue
        m = re.search(r"github\.com/([^/]+/[^/]+)", upstream)
        if m:
            out.add(m.group(1).lower().rstrip("/"))
    return out


def add_to_blacklist(hosts):
    """把已失效上游的域名加入黑名单；hosts 为域名集合/列表。返回新增域名数。"""
    domains = load_blacklist()
    added = {norm_host(h) for h in hosts
             if h and norm_host(h) and norm_host(h) not in domains}
    if not added:
        return 0
    domains |= added
    payload = {"_comment": "连续失效自动上游域名，自动发现时跳过；人工可增删。",
               "domains": sorted(domains)}
    tmp = BLACKLIST_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, BLACKLIST_PATH)
    print("  黑名单新增 %d 个域名: %s" % (len(added), ", ".join(sorted(added))))
    return len(added)

QUERIES = [
    "tvbox in:name,description",
    "tvbox配置 in:name,description,readme",
    "影视仓 配置 in:name,description,readme",
]
# 明显的客户端/工具仓库，通常不含可直接加载的 CMS 配置
SKIP_REPO = re.compile(r"tvboxosc|freebox|tvapp|android|spider|plugin|launcher| IPTV$", re.I)


def api_get(url, token, timeout=20):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": UA}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r), r.headers.get("X-RateLimit-Remaining")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            print("    [rate-limit] %s" % e.code, file=sys.stderr)
        return None, None
    except Exception as e:
        print("    [api-error] %s" % str(e)[:60], file=sys.stderr)
        return None, None


def valid_body(text):
    """与 aggregator.valid_config_body 同逻辑（独立实现避免循环依赖）。"""
    t = (text or "").lstrip("\ufeff").strip()
    if not t or t[0] in "<\ufffd" or t[:4].lower() in ("<htm", "<!do", "\xff\xd8\xff\xe0"):
        return False
    if t[0] in "{[":
        parsed = None
        try:
            parsed = json.loads(t)
        except Exception:
            stripped = re.sub(r"(?<!:)\s*//[^\n]*$", "", re.sub(r"^\s*//.*$", "", t, flags=re.M), flags=re.M)
            try:
                parsed = json.loads(stripped)
            except Exception:
                parsed = None
        if parsed is not None:
            if isinstance(parsed, dict):
                return any(k in parsed for k in ("sites", "urls", "api_site", "lives", "spider", "adblock"))
            if isinstance(parsed, list):
                return len(parsed) > 0
            return False
        return bool(re.search(r'"(sites|urls|api_site|lives|spider|adblock)"\s*:', t))
    lines = [ln.strip() for ln in t.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    return any(("http" in ln and ("|" in ln or "," in ln or "/api" in ln)) for ln in lines[:50])


def search_repos(token, min_stars, per_query, seen):
    found = []
    for q in QUERIES:
        url = ("https://api.github.com/search/repositories?q=%s&sort=stars&order=desc&per_page=%d"
               % (urllib.parse.quote(q), per_query))
        data, _ = api_get(url, token)
        if not data or "items" not in data:
            continue
        for it in data["items"]:
            full = it.get("full_name", "")
            stars = it.get("stargazers_count", 0)
            if stars < min_stars or full in seen:
                continue
            if is_adult(full) or SKIP_REPO.search(full):
                continue
            seen.add(full)
            found.append({
                "full_name": full,
                "stars": stars,
                "default_branch": it.get("default_branch", "main"),
                "url": it.get("html_url", ""),
            })
    found.sort(key=lambda x: -x["stars"])
    return found


def repo_candidates(repo, token, max_files, timeout=10):
    """列出仓库根目录 JSON 文件，返回 (raw_url, name) 候选。"""
    full = repo["full_name"]
    branch = repo["default_branch"]
    data, _ = api_get("https://api.github.com/repos/%s/contents/" % full, token)
    if not isinstance(data, list):
        return []
    cands = []
    for f in data:
        if not f.get("name", "").lower().endswith(".json"):
            continue
        size = f.get("size", 0)
        if size < 200 or size > 2_000_000:  # 太小/太大都跳过
            continue
        # 优先配置类文件名
        name = f["name"]
        priority = 0 if re.search(r"tvbox|config|api|oty|ok|json|box|fan|fty|js|xyq", name, re.I) else 1
        cands.append((priority, "https://raw.githubusercontent.com/%s/%s/%s" % (
            full, branch, name), name))
    cands.sort()
    return [(u, n) for _, u, n in cands[:max_files]]


def cdn_mirror(raw_url, full_name, branch):
    """把 GitHub raw 地址转成 jsdelivr 地址，用于 raw 不可达时回退发现。"""
    m = re.search(r"raw\.githubusercontent\.com/[^/]+/[^/]+/[^/]+/(.+)", raw_url)
    if not m:
        return ""
    return "https://cdn.jsdelivr.net/gh/%s@%s/%s" % (
        full_name, branch or "main", m.group(1).split("?")[0])


def fetch_text(url, timeout=10):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(3_000_000).decode("utf-8-sig", "replace")
    except Exception:
        return ""


def prune_stale(up_cfg, status_path=None, max_misses=3, removed_hosts=None):
    """清理连续探活失效的自动发现上游，避免清单只增不减。

    规则：
      - 只处理 origin=auto 且当前 enabled 的条目；手录/手动禁用项永不触碰。
      - 依据上一次 output/status.json 的逐源状态累计 misses；state=ok 时清零。
      - 连续 max_misses 次 dead 才移除；无状态记录时不计数（首次加入/文件缺失）。
    返回被移除的名称列表。
    """
    status_path = status_path or os.path.join(OUTPUT_DIR, "status.json")
    if not os.path.exists(status_path):
        return []
    try:
        with open(status_path, "r", encoding="utf-8") as f:
            status = json.load(f).get("upstreams", {})
    except Exception:
        return []
    kept, removed = [], []
    for s in up_cfg.get("sources", []):
        if s.get("origin") != "auto" or s.get("enabled") is False:
            kept.append(s)
            continue
        st = status.get(s.get("name", ""), {})
        state = st.get("state")
        if state in ("ok", "cached"):
            s.pop("misses", None)
            kept.append(s)
        elif state == "dead":
            misses = int(s.get("misses", 0)) + 1
            if misses >= max_misses:
                removed.append(s.get("name", ""))
                if removed_hosts is not None:
                    host = url_host(s.get("url", ""))
                    if host:
                        removed_hosts.add(host)
                continue
            s["misses"] = misses
            kept.append(s)
        else:
            kept.append(s)
    up_cfg["sources"] = kept
    for name in removed:
        print("  - 移除失效自动上游: %s (连续 %d 次失效)" % (name, max_misses))
    return removed


def run(min_stars=500, per_query=20, max_added=3, max_files=2, dry_run=False, max_misses=3):
    """供 aggregator 直接调用的接口；返回新增候选数。"""
    class Args:
        pass
    args = Args()
    args.min_stars = min_stars
    args.per_query = per_query
    args.max_added = max_added
    args.max_files = max_files
    args.dry_run = dry_run
    args.max_misses = max_misses
    return _run(args)


def main():
    ap = argparse.ArgumentParser(description="高星 TVBox 仓库自动发现")
    ap.add_argument("--min-stars", type=int, default=500, help="最低 star 阈值")
    ap.add_argument("--per-query", type=int, default=20, help="每个关键词取前 N 个仓库")
    ap.add_argument("--max-added", type=int, default=3, help="每次最多新增上游数")
    ap.add_argument("--max-files", type=int, default=2, help="每个仓库最多检查几个 JSON")
    ap.add_argument("--max-misses", type=int, default=3, help="自动上游连续失效几次后移除")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    _run(args)
    return 0


def _run(args):

    token = os.environ.get("GITHUB_TOKEN", "") or os.environ.get("GH_TOKEN", "")
    print("=" * 60)
    print("高星 TVBox 仓库自动发现  %s" % dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("  token: %s" % ("已提供" if token else "未提供(未认证限流)"))
    print("=" * 60)

    up_path = os.path.join(CONFIG_DIR, "upstreams.json")
    up_cfg = json.load(open(up_path, encoding="utf-8"))

    # 先清理连续失效的自动上游，再基于清理后的清单去重
    removed_hosts = set()
    removed = prune_stale(up_cfg, max_misses=getattr(args, "max_misses", 3),
                          removed_hosts=removed_hosts)
    if not args.dry_run and removed_hosts:
        add_to_blacklist(removed_hosts)
    blacklist = load_blacklist()

    def url_key(u):
        """归一化到 (owner/repo, 文件名)，兼容 raw / jsdelivr / blob 各种格式。"""
        m = re.search(r"raw\.githubusercontent\.com/([^/]+/[^/]+)/[^/]+/(.+)", u)
        if not m:
            m = re.search(r"jsdelivr\.net/gh/([^/]+/[^/]+)@[^/]+/(.+)", u)
        if not m:
            m = re.search(r"github\.com/([^/]+/[^/]+)/blob/[^/]+/(.+)", u)
        if m:
            return (m.group(1).lower(), m.group(2).lower().split("?")[0].rstrip("/"))
        return (u.lower(), "")

    existing = set()
    for s in up_cfg.get("sources", []):
        for u in [s.get("url", "")] + list(s.get("mirrors") or []):
            if u:
                existing.add(url_key(u))

    own_repos = self_repos(up_cfg)
    print("[1/3] 搜索高星仓库 (star >= %d)..." % args.min_stars)
    repos = search_repos(token, args.min_stars, args.per_query, set())
    repos = [r for r in repos if r["full_name"].lower() not in own_repos]
    print("  找到 %d 个候选仓库 (已排除自身仓库 %d 个)" % (len(repos), len(own_repos)))

    print("[2/3] 检查仓库配置文件...")
    candidates = []
    for repo in repos[:25]:  # 限制总检查量
        cands = repo_candidates(repo, token, args.max_files)
        hit = None
        for raw, name in cands:
            if is_adult(name, raw):
                continue
            if url_host(raw) in blacklist:
                continue
            text = fetch_text(raw)
            if not (text and valid_body(text)):
                # raw 在国内网络常超时，回退到同仓库的 CDN 镜像再试一次
                alt = cdn_mirror(raw, repo["full_name"], repo["default_branch"])
                if alt:
                    text = fetch_text(alt)
            if text and valid_body(text):
                hit = (raw, name)
                break
        if hit:
            raw, name = hit
            key = url_key(raw)
            if key not in existing:
                candidates.append({
                    "name": "[自动]%s-%s" % (repo["full_name"].split("/")[-1], name.replace(".json", "")),
                    "url": raw,
                    "mirrors": ["https://cdn.jsdelivr.net/gh/%s@%s/%s" % (
                        repo["full_name"], repo["default_branch"], name)],
                    "upstream": repo["url"],
                    "stars": repo["stars"],
                    "origin": "auto",
                    "enabled": True,
                    "discovered": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
                })
                existing.add(key)
                print("  + %s (%d stars) -> %s" % (repo["full_name"], repo["stars"], name))
        if len(candidates) >= args.max_added:
            break

    print("[3/3] 合并候选 (%d 个), 清理失效 %d 个..." % (len(candidates), len(removed)))
    if not candidates and not removed:
        print("  本次无新增/清理（清单已满或无新配置）")
        return 0

    new_sources = up_cfg.get("sources", []) + candidates
    # 按 stars 排序：自动发现的排前面，手录的保持原顺序在后
    auto = [s for s in new_sources if s.get("origin") == "auto"]
    manual = [s for s in new_sources if s.get("origin") != "auto"]
    auto.sort(key=lambda s: -s.get("stars", 0))
    up_cfg["sources"] = auto + manual
    up_cfg["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    if args.dry_run:
        print("  [dry-run] 不写入文件")
    else:
        tmp = up_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(up_cfg, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, up_path)
        print("  已写入 config/upstreams.json")
    return len(candidates)


if __name__ == "__main__":
    sys.exit(main())
