#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TVBox 订阅聚合器 (tvbox-aggregator)
====================================

采集 GitHub 上 star 排名靠前的 TVBox 相关项目公开配置与接口清单，
按真实 CMS 返回逐条探活，规范化去重，输出 TVBox / 影视仓 / FongMi 可直接
导入的订阅，并提供多仓聚合配置与健康状态报告。

两层数据源：
  1) config/upstreams.json  高星项目「配置地址」-> 探活可达性 -> multi.json 多仓聚合
  2) config/api_seeds.json  真实 CMS API 清单 -> 逐条探活去重 -> tvbox.json 单仓 sites
     + 从上游配置内容里递归提取的 CMS API 也并入探活池

设计要点：
  - 仅用 Python 标准库，无第三方依赖，方便放进 CI / 定时任务。
  - 探活保守：网络层失败(DNS/TLS/超时)不判死，只判"未验证"；
    只有明确 404/410 或持续 5xx 才算失效，避免探测机与用户网络不一致误杀。
  - 去重键为规范化 API 地址(scheme+host+path，去探测参数)。
  - 输出原子写入，避免半成品订阅。

用法：
  python scripts/aggregator.py                     # 完整跑
  python scripts/aggregator.py --skip-probe        # 跳过探活，仅解析+生成
  python scripts/aggregator.py --workers 16 --timeout 6
  python scripts/aggregator.py --dry-run           # 只统计不写文件
"""

import argparse
import concurrent.futures
from collections import OrderedDict
import datetime as dt
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(ROOT, "config")
OUTPUT_DIR = os.path.join(ROOT, "output")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
SEARCH_KEYWORDS = ["庆余年"]
ADULT_PATTERNS = re.compile(r"成人|nsfw|番号|色情|\bav\b|porn|\.xxx|\bgav\b|麻豆|玉兔", re.I)

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE


# --------------------------------------------------------------------------- #
# 网络工具
# --------------------------------------------------------------------------- #
def http_get(url, timeout=8, limit=4 * 1024 * 1024):
    """返回 (status, text, elapsed_ms, error)。异常不抛出。"""
    start = time.time()
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "application/json, text/plain, application/xml, text/xml, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
        })
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
            raw = resp.read(limit)
            status = resp.status
        ms = int((time.time() - start) * 1000)
        return status, raw.decode("utf-8-sig", errors="replace"), max(ms, 1), ""
    except urllib.error.HTTPError as e:
        return e.code, "", int((time.time() - start) * 1000), "http_%d" % e.code
    except Exception as e:
        return 0, "", 0, classify_net_error(e)


def classify_net_error(err):
    s = str(err).lower()
    if "timed out" in s or "timeout" in s or "deadline" in s:
        return "timeout"
    if "name or service not known" in s or "nodename nor servname" in s or "getaddrinfo" in s:
        return "dns"
    if "certificate" in s or "ssl" in s or "x509" in s:
        return "tls"
    return "conn"


def normalize_feed_url(raw):
    raw = raw.strip()
    u = urllib.parse.urlparse(raw)
    if "github.com" not in u.netloc.lower():
        return raw
    segs = [s for s in u.path.strip("/").split("/") if s]
    if len(segs) >= 5 and segs[2] in ("blob", "raw"):
        return "https://raw.githubusercontent.com/%s/%s/%s/%s" % (
            segs[0], segs[1], segs[3], "/".join(segs[4:]))
    return raw


# --------------------------------------------------------------------------- #
# 探活
# --------------------------------------------------------------------------- #
def strip_probe_params(api):
    api = api.strip()
    try:
        u = urllib.parse.urlparse(api)
        q = urllib.parse.parse_qsl(u.query, keep_blank_values=True)
        q = [(k, v) for k, v in q if k.lower() not in ("wd", "ac", "pg", "pagesize", "at")]
        return urllib.parse.urlunparse((u.scheme, u.netloc, u.path, "",
                                        urllib.parse.urlencode(q), u.fragment))
    except Exception:
        return api


def join_query(base, query):
    return base + ("&" if "?" in base else "?") + query


def candidate_urls(api):
    api = api.strip()
    if not api:
        return []
    try:
        u = urllib.parse.urlparse(api)
    except Exception:
        return [api]
    inner = urllib.parse.parse_qs(u.query).get("url", [""])[0].strip()
    if inner:
        out = []
        for v in candidate_urls(inner):
            q = urllib.parse.parse_qs(u.query, keep_blank_values=True)
            q["url"] = [v]
            out.append(urllib.parse.urlunparse(u._replace(query=urllib.parse.urlencode(q, doseq=True))))
        return list(OrderedDict.fromkeys(out)) or [api]
    base = strip_probe_params(api).rstrip("/")
    if not base:
        return [api]
    out = [join_query(base, "wd=%s&ac=detail" % urllib.parse.quote(kw)) for kw in SEARCH_KEYWORDS]
    out += [join_query(base, "ac=detail&pg=1"), base]
    return list(OrderedDict.fromkeys(out))


def is_keyword_url(target):
    if "wd=" in target:
        return True
    try:
        return "wd=" in urllib.parse.parse_qs(urllib.parse.urlparse(target).query).get("url", [""])[0]
    except Exception:
        return False


def judge_body(text):
    text = text.lstrip("\ufeff").strip()
    if not text:
        return "limited", 0, "empty"
    items = []
    if text[0] in "{[":
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                lst = data.get("list") or (data.get("data") or {}).get("list") or []
                items = lst if isinstance(lst, list) else []
            elif isinstance(data, list):
                items = data
        except Exception:
            return "limited", 0, "not_api"
    elif text[0] == "<":
        names = re.findall(r"<name>(.*?)</name>", text, re.S | re.I)
        plays = re.findall(r"<(?:play_url|dd)>(.*?)</(?:play_url|dd)>", text, re.S | re.I)
        if not names:
            return "limited", 0, "not_api"
        items = [{"vod_name": n, "vod_play_url": "http" if plays else ""} for n in names]
    else:
        return "limited", 0, "not_api"
    named = playable = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        if str(it.get("vod_name", "")).strip():
            named += 1
        blob = (str(it.get("vod_play_url", "")) + str(it.get("vod_down_url", "")) +
                str(it.get("vod_url", ""))).lower()
        if "http" in blob:
            playable += 1
    if not items or not named:
        return "limited", len(items), "empty"
    if not playable:
        return "limited", len(items), "no_playable"
    return "ok", len(items), ""


def probe_api(api, timeout=8):
    if not api.strip():
        return {"state": "limited", "reason": "bad_url", "ms": 0, "vods": 0, "searchable": False}
    rank_map = {"unreachable": 1, "notfound": 2, "server": 2, "limited": 3, "ok": 6}
    best = {"kind": "unreachable", "reason": "unreachable", "rank": 1, "ms": 0, "vods": 0, "search": 0}
    cap = time.time() + min(timeout * 3, 20)
    for target in candidate_urls(api):
        if time.time() > cap:
            break
        status, text, ms, err = http_get(target, timeout=timeout)
        if status == 0:
            o = {"kind": "unreachable", "reason": err or "conn", "rank": 1, "ms": 0, "vods": 0}
        elif status in (404, 410):
            o = {"kind": "notfound", "reason": "http_404", "rank": 2, "ms": ms, "vods": 0}
        elif status in (403, 429):
            o = {"kind": "limited", "reason": "forbidden", "rank": 3, "ms": ms, "vods": 0}
        elif status >= 500:
            o = {"kind": "server", "reason": "http_5xx", "rank": 2, "ms": ms, "vods": 0}
        elif status != 200:
            o = {"kind": "limited", "reason": "bad_status", "rank": 3, "ms": ms, "vods": 0}
        else:
            kind, vods, reason = judge_body(text)
            o = {"kind": kind, "reason": reason, "rank": rank_map.get(kind, 3),
                 "ms": ms, "vods": vods,
                 "search": 1 if (kind == "ok" and is_keyword_url(target)) else 0}
        if o["rank"] > best["rank"]:
            best = o
        if best["kind"] == "ok":
            break
    state = "ok" if best["kind"] == "ok" else "limited"
    return {"state": state, "reason": "" if state == "ok" else best.get("reason", "unreachable"),
            "ms": best.get("ms", 0), "vods": best.get("vods", 0),
            "searchable": bool(best.get("search", 0))}


# --------------------------------------------------------------------------- #
# 接口提取 / 去重
# --------------------------------------------------------------------------- #
def guess_group(name):
    n = name or ""
    for pat, g in [(r"动漫|动画|番", "动漫"), (r"综艺", "综艺"), (r"短剧", "短剧"),
                   (r"少儿|儿童", "少儿"), (r"体育", "体育"), (r"资讯|新闻", "资讯"),
                   (r"影视|电影|剧集|高清|超清|4k", "影视")]:
        if re.search(pat, n, re.I):
            return g
    return "综合"


def stable_id(api):
    h = hashlib.md5(api.encode("utf-8")).hexdigest()[:8]
    host = urllib.parse.urlparse(api).netloc.lower().lstrip("www.")
    slug = re.sub(r"[^a-z0-9-]", "", host)[:24] or "source"
    return "%s-%s" % (slug, h)


def norm_api_key(api):
    try:
        u = urllib.parse.urlparse(api.strip())
        return "%s://%s%s" % (u.scheme.lower(), u.netloc.lower(), u.path.rstrip("/") or "/")
    except Exception:
        return api.strip()


def site_from_item(it, origin):
    if not isinstance(it, dict):
        return []
    if it.get("type") in (3, 4):
        return []
    ext = it.get("ext")
    if isinstance(ext, str) and (".jar" in ext.lower() or "csp_" in ext.lower()):
        return []
    for k in ("enabled", "isEnabled"):
        if k in it and it[k] is False:
            return []
    api = (it.get("api") or it.get("url") or it.get("baseUrl") or "").strip()
    if not api.startswith("http") or "/api" not in api and "provide" not in api and "vod" not in api:
        return []
    name = (it.get("name") or it.get("title") or urllib.parse.urlparse(api).netloc).strip()
    if ADULT_PATTERNS.search(name):
        return []
    return [{"name": name, "api": api, "origin": origin}]


def extract_cms_apis(text, origin, depth=0, visited=None, max_depth=2):
    """从配置文本递归提取真实 CMS API（跳过 spider/直播）。"""
    if visited is None:
        visited = set()
    text = text.lstrip("\ufeff").strip()
    if not text:
        return []
    out = []
    data = None
    if text[0] in "{[":
        try:
            data = json.loads(text)
        except Exception:
            data = None
    if isinstance(data, list):
        for it in data:
            out.extend(site_from_item(it, origin))
        return out
    if isinstance(data, dict):
        urls = data.get("urls")
        if isinstance(urls, list) and depth < max_depth:
            for entry in urls:
                if not isinstance(entry, dict):
                    continue
                u = entry.get("url", "")
                if not u or u in visited:
                    continue
                visited.add(u)
                st, body, _, _ = http_get(normalize_feed_url(u), timeout=8)
                if st == 200:
                    out.extend(extract_cms_apis(body, entry.get("name", origin),
                                                depth + 1, visited, max_depth))
            return out
        api_site = data.get("api_site")
        if isinstance(api_site, dict):
            for it in api_site.values():
                out.extend(site_from_item(it, origin))
            return out
        sites = data.get("sites")
        if isinstance(sites, list):
            for it in sites:
                out.extend(site_from_item(it, origin))
            return out
        return site_from_item(data, origin)
    # 文本清单
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        parts = re.split(r"[|,]", line, maxsplit=1)
        name, api = (parts[0].strip(), parts[1].strip()) if len(parts) == 2 else ("", line)
        if api.startswith("http"):
            out.extend(site_from_item({"name": name, "api": api}, origin))
    return out


def dedupe_sites(sites):
    seen, out = set(), []
    for s in sites:
        key = norm_api_key(s["api"])
        if not key or key in seen:
            continue
        seen.add(key)
        s["id"] = stable_id(s["api"])
        s["group"] = guess_group(s["name"])
        out.append(s)
    return out


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def atomic_write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    print("  written:", os.path.relpath(path, ROOT))


def atomic_write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    print("  written:", os.path.relpath(path, ROOT))


def valid_config_body(body):
    """判断一段响应是否为有效 TVBox 配置，而非 CDN 缓存的 HTML/图片/重定向页。

    jsDelivr 在源站删除文件后仍会返回旧的缓存页（HTML 重定向、甚至图片），
    仅看 HTTP 200 会把失效源误判为可用。这里要求内容必须是可解析的 JSON
    配置体（含 sites/urls/api_site/lives 等字段）或含接口行的纯文本。
    """
    text = body.lstrip("\ufeff").strip()
    if not text:
        return False
    # HTML / 图片 / 重定向页一律无效（CDN 缓存残留）
    if text[0] in "<\ufffd" or text[:4].lower() in ("<htm", "<!do", "\xff\xd8\xff\xe0"):
        return False
    if text[0] in "{[":
        # 先尝试标准解析
        parsed = None
        try:
            parsed = json.loads(text)
        except Exception:
            # TVBox 配置常带 // 注释，标准解析器会失败；剥离行注释后重试
            import re as _re
            stripped = _re.sub(r"^\s*//.*$", "", text, flags=_re.M)
            stripped = _re.sub(r"(?<!:)\s*//[^\n]*$", "", stripped, flags=_re.M)
            try:
                parsed = json.loads(stripped)
            except Exception:
                parsed = None
        if parsed is not None:
            if isinstance(parsed, list):
                return len(parsed) > 0
            if isinstance(parsed, dict):
                return any(k in parsed for k in
                           ("sites", "urls", "api_site", "lives", "spider", "adblock"))
            return False
        # 解析不了但确实是 JSON 形态且含配置键 -> 仍视为有效（宽容处理注释等变体）
        import re as _re
        return bool(_re.search(r'"(sites|urls|api_site|lives|spider|adblock)"\s*:', text))
    # 纯文本清单：至少有一行形似 "名称|http..." 或 http 接口
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    return any(("http" in ln and ("|" in ln or "," in ln or "/api" in ln)) for ln in lines[:50])


def check_upstreams(cfg, workers=10, timeout=8, collect_apis=True):
    """探活上游配置地址（用于多仓聚合），并顺带提取其中的 CMS API。

    优先 raw 直连验证真实性（避免 CDN 缓存假象），确认有效后再挑选一个
    可用的加速镜像写入多仓配置。
    """
    sources = [s for s in cfg.get("sources", []) if s.get("enabled", True)]
    print("[1/4] 检查 %d 个上游配置地址..." % len(sources))
    status, api_pool = {}, []

    def check_one(src):
        raw = src["url"]
        mirrors = list(src.get("mirrors") or [])
        # 先用 raw 直连确认源站真实存在且内容有效
        st, b, ms, err = http_get(normalize_feed_url(raw), timeout=timeout)
        if st == 200 and b.strip() and valid_config_body(b):
            # 源站有效：优先选一个可用的 CDN 镜像写入多仓
            chosen, body_out = raw, b
            for m in mirrors:
                mst, mb, _, _ = http_get(normalize_feed_url(m), timeout=timeout)
                if mst == 200 and mb.strip() and valid_config_body(mb):
                    chosen, body_out = m, mb
                    break
            return src, "ok", ms, raw, chosen, body_out
        # raw 不可达/无效时，再尝试镜像（防止个别源只有 CDN 可用）
        for m in mirrors:
            mst, mb, mms, _ = http_get(normalize_feed_url(m), timeout=timeout)
            if mst == 200 and mb.strip() and valid_config_body(mb):
                return src, "ok", mms, m, m, mb
        return src, "dead", 0, raw, raw, ""

    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(check_one, s) for s in sources]
        for fut in concurrent.futures.as_completed(futs):
            src, st, ms, raw, used, body = fut.result()
            status[src["name"]] = {"state": st, "ms": ms, "url": used if st == "ok" else src["url"],
                                   "raw": raw, "upstream": src.get("upstream", "")}
            if st == "ok":
                extra = extract_cms_apis(body, src["name"]) if collect_apis else []
                api_pool.extend(extra)
                print("  %-20s ok  %4dms  +%d 接口" % (src["name"], ms, len(extra)))
            else:
                print("  %-20s DEAD (源站失效或内容无效)" % src["name"])
    return status, api_pool


def run_probe(sites, workers=16, timeout=6):
    print("[2/4] 探活 %d 个接口 (并发 %d, 超时 %ds)..." % (len(sites), workers, timeout))
    if not sites:
        return []
    start, done = time.time(), 0
    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(probe_api, s["api"], timeout): s for s in sites}
        for fut in concurrent.futures.as_completed(futs):
            s = futs[fut]
            try:
                s["probe"] = fut.result()
            except Exception:
                s["probe"] = {"state": "limited", "reason": "probe_error",
                              "ms": 0, "vods": 0, "searchable": False}
            done += 1
            if done % 25 == 0 or done == len(sites):
                print("  进度 %d/%d" % (done, len(sites)))
    print("  探活完成，耗时 %.1fs" % (time.time() - start))
    return sites


def build_outputs(sites, upstream_status, live_cfg, dry_run=False):
    print("[3/4] 生成订阅文件...")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    ok_sites = [s for s in sites if s.get("probe", {}).get("state") == "ok"]
    ok_sites.sort(key=lambda s: (s["probe"].get("ms", 99999), s["name"]))

    used, tvbox_sites = set(), []
    for s in ok_sites:
        key = re.sub(r"[^a-z0-9]", "", s["id"].lower()) or "cms"
        if key in used:
            i = 2
            while "%s%d" % (key, i) in used:
                i += 1
            key = "%s%d" % (key, i)
        used.add(key)
        sr = s["probe"]
        tvbox_sites.append({
            "key": key, "name": s["name"], "type": 1, "api": s["api"],
            "searchable": 1 if sr.get("searchable") else 0,
            "quickSearch": 1 if sr.get("searchable") else 0,
            "filterable": 1, "ext": "", "group": s.get("group", "综合"),
        })
    tvbox = {"spider": "", "sites": tvbox_sites, "lives": [], "parses": [],
             "flags": ["youku", "qq", "iqiyi", "qiyi", "letv", "sohu", "tudou",
                       "pptv", "mgtv", "wasu", "bilibili"], "version": "1.0"}

    multi_urls = [{"url": st["url"], "name": name} for name, st in upstream_status.items()
                  if st["state"] == "ok"]
    multi = {"urls": multi_urls}

    healthy = {"updated": stamp, "total": len(ok_sites),
               "sites": [{"name": s["name"], "api": s["api"], "group": s.get("group", "综合"),
                          "latency_ms": s["probe"].get("ms", 0), "vods": s["probe"].get("vods", 0),
                          "searchable": bool(s["probe"].get("searchable")), "origin": s["origin"]}
                         for s in ok_sites]}

    counts = {}
    for s in sites:
        st = s.get("probe", {}).get("state", "unknown")
        counts[st] = counts.get(st, 0) + 1
    report = {"updated": stamp,
              "summary": {"upstream_total": len(upstream_status),
                          "upstream_ok": sum(1 for v in upstream_status.values() if v["state"] == "ok"),
                          "interfaces_total": len(sites), "interfaces_ok": len(ok_sites)},
              "status_counts": counts, "upstreams": upstream_status}

    lives = [{"name": s["name"], "type": 0, "url": s["url"], "playerType": 1}
             for s in live_cfg.get("sources", []) if s.get("enabled", True)]
    live_out = {"lives": lives}

    txt = "# TVBox 接口清单 %s\n" % stamp + "".join(
        "%s|%s\n" % (s["name"], s["api"]) for s in ok_sites)

    if dry_run:
        print("  [dry-run] 跳过写文件")
        return report

    atomic_write_json(os.path.join(OUTPUT_DIR, "tvbox.json"), tvbox)
    atomic_write_json(os.path.join(OUTPUT_DIR, "multi.json"), multi)
    atomic_write_json(os.path.join(OUTPUT_DIR, "healthy.json"), healthy)
    atomic_write_json(os.path.join(OUTPUT_DIR, "status.json"), report)
    atomic_write_json(os.path.join(OUTPUT_DIR, "live.json"), live_out)
    atomic_write_text(os.path.join(OUTPUT_DIR, "sources.txt"), txt)
    return report


def main():
    ap = argparse.ArgumentParser(description="TVBox 订阅聚合器")
    ap.add_argument("--workers", type=int, default=16, help="探活并发数")
    ap.add_argument("--fetch-workers", type=int, default=10, help="上游拉取并发数")
    ap.add_argument("--timeout", type=int, default=6, help="单次请求超时秒数")
    ap.add_argument("--skip-probe", action="store_true", help="跳过探活")
    ap.add_argument("--dry-run", action="store_true", help="只统计不写文件")
    ap.add_argument("--discover", action="store_true", help="先按 star 排名自动发现新上游")
    ap.add_argument("--min-stars", type=int, default=500, help="自动发现最低 star 阈值")
    ap.add_argument("--max-added", type=int, default=3, help="每次最多新增上游数")
    args = ap.parse_args()

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print("=" * 60)
    print("TVBox 订阅聚合器  %s" % dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("=" * 60)

    # 可选：按 star 排名自动发现并写入新上游（失败不影响主流程）
    if args.discover and not args.dry_run:
        try:
            import discover
            added = discover.run(min_stars=args.min_stars, max_added=args.max_added)
            print("  自动发现新增 %d 个上游" % added)
        except Exception as e:
            print("  [warn] 自动发现失败: %s" % e)

    upstream_cfg = load_json(os.path.join(CONFIG_DIR, "upstreams.json"))
    seeds_cfg = load_json(os.path.join(CONFIG_DIR, "api_seeds.json"))
    live_cfg = load_json(os.path.join(CONFIG_DIR, "live.json"))

    upstream_status, extra_apis = check_upstreams(upstream_cfg, args.fetch_workers, args.timeout)

    # 种子接口 + 从上游配置提取的接口 -> 去重
    seed_sites = [{"name": s["name"], "api": s["api"], "origin": s.get("origin", "seed")}
                  for s in seeds_cfg.get("sources", [])]
    sites = dedupe_sites(seed_sites + extra_apis)
    print("  接口池(种子+提取)去重后: %d" % len(sites))

    if not args.skip_probe:
        sites = run_probe(sites, args.workers, args.timeout)

    print("[4/4] 写出产物")
    report = build_outputs(sites, upstream_status, live_cfg, args.dry_run)

    # 生成静态状态看板（失败不影响订阅产物）
    if not args.dry_run:
        try:
            import build_page
            build_page.main()
        except Exception as e:
            print("  [warn] 状态页生成失败: %s" % e)

    print("=" * 60)
    print("完成: 上游可用 %d/%d, 接口可用 %d/%d" % (
        report["summary"]["upstream_ok"], report["summary"]["upstream_total"],
        report["summary"]["interfaces_ok"], report["summary"]["interfaces_total"]))
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
