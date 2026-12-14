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
SNAPSHOT_DIR = os.path.join(OUTPUT_DIR, "snapshots")

from content_filter import is_adult, is_adult_categories  # noqa: E402  (同目录模块，脚本方式运行时可直接导入)
import history as hist  # noqa: E402  (连续失败/历史快照/广告降权/失败域名建议)
import repo_info  # noqa: E402  (仓库信息推断 + 配置占位符展开，全项目共用)
import quality as Q  # noqa: E402  (稳定/高速准入阈值，与 rebuild.py、gatekeeper.py 共用)
import gatekeeper  # noqa: E402  (发布前硬门禁，模块顶层导入便于测试隔离)
import pan_tier  # noqa: E402  (网盘增强档：配置中心 + 网盘扫码授权入口)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
SEARCH_KEYWORDS = ["庆余年"]

# 默认启用证书校验与主机名校验。仅当确实遇到自签名/过期证书的源站时，
# 通过环境变量 TVBOX_INSECURE_HOSTS 显式列出域名才跳过校验（逗号分隔）。
# 例：TVBOX_INSECURE_HOSTS=old.example.com,legacy.example.org python scripts/aggregator.py
INSECURE_HOSTS = {
    h.strip().lower() for h in os.environ.get("TVBOX_INSECURE_HOSTS", "").split(",") if h.strip()
}
_SSL_CTX = ssl.create_default_context()  # 验证证书 + 验证主机名（安全默认值）
_INSECURE_SSL_CTX = None
if INSECURE_HOSTS:
    _INSECURE_SSL_CTX = ssl._create_unverified_context()
    _INSECURE_SSL_CTX.check_hostname = False


def ssl_context_for(url):
    """按域名选择 SSL 上下文：默认严格校验，仅白名单域名例外。"""
    if not INSECURE_HOSTS:
        return _SSL_CTX
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        host = ""
    return _INSECURE_SSL_CTX if host in INSECURE_HOSTS else _SSL_CTX


# --------------------------------------------------------------------------- #
# 网络工具
# --------------------------------------------------------------------------- #
def punycode_url(url):
    """把 URL 中的中文域名转成 Punycode，避免 DNS 解析失败（高星仓库共性做法）。"""
    try:
        u = urllib.parse.urlsplit(url)
        if not u.hostname or u.hostname.isascii():
            return url
        host = u.hostname.encode("idna").decode("ascii")
        netloc = host
        if u.port:
            netloc += ":%d" % u.port
        if u.username:
            netloc = u.username + ((":" + u.password) if u.password else "") + "@" + netloc
        return urllib.parse.urlunsplit((u.scheme, netloc, u.path, u.query, u.fragment))
    except Exception:
        return url


def _http_get_once(url, timeout, limit):
    """单次请求，返回 (status, text, elapsed_ms, error)。"""
    start = time.time()
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "application/json, text/plain, application/xml, text/xml, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
        })
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_context_for(url)) as resp:
            raw = resp.read(limit)
            status = resp.status
        ms = int((time.time() - start) * 1000)
        return status, raw.decode("utf-8-sig", errors="replace"), max(ms, 1), ""
    except urllib.error.HTTPError as e:
        return e.code, "", int((time.time() - start) * 1000), "http_%d" % e.code
    except Exception as e:
        return 0, "", 0, classify_net_error(e)


# 瞬态错误才重试；4xx/5xx 等确定性失败直接跳过（Lightconer/iptv-api 共性做法）
RETRYABLE_ERRORS = {"timeout", "dns", "conn", "tls"}


def http_get(url, timeout=8, limit=4 * 1024 * 1024, retries=2):
    """带智能重试的 GET。返回 (status, text, elapsed_ms, error)。

    仅对 timeout/dns/conn/tls 等瞬态错误退避重试；HTTP 4xx/5xx 不重试。
    """
    url = punycode_url(url)
    for attempt in range(retries + 1):
        status, text, ms, err = _http_get_once(url, timeout, limit)
        if status and status < 400:
            return status, text, ms, err
        if attempt >= retries or (status and status >= 400):
            break
        if err not in RETRYABLE_ERRORS:
            break
        time.sleep(min(0.3 * (2 ** attempt), 1.5))
    return status, text, ms, err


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


def ensure_mirrors(src):
    """为 GitHub raw 上游自动推导 jsdelivr 镜像，防止新增上游忘配造成单点失效。

    返回补全后的镜像列表（不修改传入对象）；非 GitHub 托管地址原样返回。
    """
    mirrors = list(src.get("mirrors") or [])
    raw = src.get("url", "")
    u = urllib.parse.urlparse(raw)
    if "raw.githubusercontent.com" not in u.netloc.lower():
        return mirrors
    segs = [s for s in u.path.strip("/").split("/") if s]
    if len(segs) < 4:
        return mirrors
    owner, repo, branch = segs[0], segs[1], segs[2]
    if branch in ("refs", "blob", "raw"):
        return mirrors
    cdn = "https://cdn.jsdelivr.net/gh/%s/%s@%s/%s" % (
        owner, repo, branch, "/".join(segs[3:]))
    if cdn not in mirrors:
        mirrors.append(cdn)
    return mirrors


def mirror_label(url):
    """给 CDN 线路起一个短标签，用于直播源名称后缀，便于用户手动切换。"""
    host = urllib.parse.urlparse(url).netloc.lower()
    if "jsdmirror" in host:
        return "镜像"
    if host.startswith("fastly."):
        return "Fastly"
    if "jsdelivr" in host:
        return "jsDelivr"
    if "raw.githubusercontent" in host:
        return "直连"
    if "gh-proxy" in host or "ghfast" in host or "ghproxy" in host:
        return "加速"
    return (host[:14] or "备用")


def is_cdn_url(url):
    """判断是否 CDN/加速镜像地址（用于选路时优先）。"""
    h = (urllib.parse.urlparse(url).hostname or "").lower()
    return any(k in h for k in ("jsdelivr", "fastly", "gh-proxy", "gitmirror", "jsdmirror"))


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


# 播放地址必须形如 http(s)://域名/...，单独出现 "http" 字样不算可播放
_URL_RE = re.compile(r"https?://[^\s\"'<>#]+", re.I)


def _has_playable_url(blob):
    for m in _URL_RE.findall(str(blob or "")):
        try:
            host = urllib.parse.urlparse(m).hostname or ""
        except Exception:
            continue
        if "." in host and not host.startswith("."):
            return True
    return False


# 播放链路实拉：只把「所有抽样都明确 404/410/5xx」判为坏源。
# 403(防盗链)、超时、连接失败一律记 unknown —— 探测机(GitHub Actions 美国出口)
# 与用户网络不一致，不能据此把国内可播的源剔掉。
_PLAY_EXT_RE = re.compile(r"\.(m3u8|mp4|m4v|mkv|avi|flv|ts)(\?|$)", re.I)
_PLAY_SPLIT_RE = re.compile(r"[$\s,;\"'<>()\[\]{}]+")
_HARD_FAIL_STATUS = {404, 410, 444, 500, 502, 503, 504}
PLAY_SAMPLES = 2
PLAY_TIMEOUT = 4


def extract_play_urls(blob, limit=PLAY_SAMPLES):
    """从 MacCMS vod_play_url（或整段响应）解析真实播放地址。

    典型形态 ``lzm3u8$https://x/1.m3u8$第01集$$$另一线路$...``；
    JSON 里带引号、XML 里带 CDATA，先按 $ / 引号 / 括号切分再抽直链，
    只保留视频后缀，最多取 limit 条。PHP json_encode 会把 / 转成 \\/，需先还原。
    """
    out = []
    text = str(blob or "").replace(r"\/", "/")
    for chunk in _PLAY_SPLIT_RE.split(text):
        m = _URL_RE.match(chunk.strip())
        if not m:
            continue
        url = m.group(0).rstrip("'\"),;")
        if not _PLAY_EXT_RE.search(url):
            continue
        try:
            if "." not in (urllib.parse.urlparse(url).hostname or ""):
                continue
        except Exception:
            continue
        if url not in out:
            out.append(url)
        if len(out) >= limit:
            break
    return out


def collect_play_urls(text, limit=PLAY_SAMPLES):
    """优先按 CMS JSON 结构逐条取 vod_play_url（已被 JSON 解码，无 \\/ 转义）；
    非标准 / XML 响应回退到全文正则。只抽带视频后缀的直链，
    无后缀的解析型地址（如 /play/xxx）留作 unknown，不做误判。
    """
    try:
        data = json.loads(str(text).lstrip("\ufeff").strip())
        items = data.get("list") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        out = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            blob = (it.get("vod_play_url") or it.get("vod_down_url")
                    or it.get("vod_url") or it.get("play_url") or "")
            for u in extract_play_urls(blob, max(1, limit - len(out))):
                if u not in out:
                    out.append(u)
                if len(out) >= limit:
                    return out[:limit]
        if out:
            return out[:limit]
    except Exception:
        pass
    return extract_play_urls(text, limit)


def verify_play_url(url, timeout=PLAY_TIMEOUT):
    """轻量实拉播放地址，返回 (是否可播, 状态码)，最多读 32KB。"""
    try:
        status, text, _ms, _err = http_get(url, timeout=timeout,
                                           limit=32 * 1024, retries=0)
    except Exception:
        return False, 0
    if status not in (200, 206):
        return False, status
    head = (text or "").lstrip()[:512]
    if head.startswith("<") or "DOCTYPE HTML" in head.upper():
        return False, status  # 落地页 / 解析页不算可播直链
    if ".m3u8" in url.lower():
        head = (text or "")[:2048].upper()
        return ("#EXTM3U" in head or "#EXT-X" in head), status
    return True, status


def classify_playback(results):
    """results: [(ok, status)]。只有全部抽样硬失败才判 bad，否则 unknown/ok。"""
    if not results:
        return "unknown"
    if any(ok for ok, _ in results):
        return "ok"
    if all(st in _HARD_FAIL_STATUS for _, st in results):
        return "bad"
    return "unknown"


def judge_body(text):
    """严格判定 CMS 响应：同一条目必须同时有名称与合法播放地址，且多数条目有效。"""
    text = text.lstrip("\ufeff").strip()
    if not text:
        return "limited", 0, "empty"
    items = []
    if text[0] in "{[":
        try:
            data = json.loads(text)
        except Exception:
            return "limited", 0, "not_api"
        if isinstance(data, dict):
            # CMS 标准返回 code=1 表示成功；明确失败码直接判无效
            code = data.get("code")
            if code is not None and str(code) not in ("1", "200"):
                return "limited", 0, "api_error"
            inner = data.get("data")
            lst = data.get("list") or (inner.get("list") if isinstance(inner, dict) else None)
            items = lst if isinstance(lst, list) else []
        elif isinstance(data, list):
            items = data
        else:
            return "limited", 0, "not_api"
    elif text[0] == "<":
        # XML 用解析器逐条对应 name 与 play_url，不再用全局正则拼凑
        try:
            import xml.etree.ElementTree as ET
            root = ET.fromstring(text)
        except Exception:
            return "limited", 0, "not_api"
        for row in root.iter():
            if row.tag.lower() not in ("row", "item", "vod"):
                continue
            d = {}
            for child in row:
                d[child.tag.lower()] = (child.text or "").strip()
            if d:
                items.append(d)
        if not items:
            return "limited", 0, "not_api"
    else:
        return "limited", 0, "not_api"

    if not items:
        return "limited", 0, "empty"
    valid = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        name = str(it.get("vod_name") or it.get("name") or "").strip()
        if not name:
            continue
        blob = (it.get("vod_play_url") or it.get("vod_down_url") or it.get("vod_url")
                or it.get("play_url") or it.get("down_url") or "")
        if _has_playable_url(blob):
            valid += 1
    if valid == 0:
        return "limited", len(items), "no_playable"
    # 至少半数条目同时具备名称与合法播放地址，避免用单条脏数据误判整个接口可用
    if valid * 2 < len(items):
        return "limited", len(items), "low_quality"
    return "ok", len(items), ""


def extract_categories(text):
    """从 CMS 响应正文中提取分类名，零额外网络请求。

    优先取标准 class 数组；缺失时退回 list[*].type_name（很多伪装源的
    分类只体现在列表条目上）。返回去重、保序的分类名列表。
    """
    names = []
    if not text or text[0] not in "{[":
        return names
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except Exception:
        return names
    if isinstance(data, dict):
        cl = data.get("class")
        if isinstance(cl, list):
            for c in cl[:120]:
                nm = (c.get("type_name") or c.get("name") or "") if isinstance(c, dict) else str(c)
                if nm and str(nm) not in names:
                    names.append(str(nm))
        if not names:
            inner = data.get("data")
            lst = data.get("list") or (inner.get("list") if isinstance(inner, dict) else None)
            if isinstance(lst, list):
                for c in lst[:120]:
                    if isinstance(c, dict):
                        nm = c.get("type_name") or c.get("name") or ""
                        if nm and str(nm) not in names:
                            names.append(str(nm))
    elif isinstance(data, list):
        for c in data[:120]:
            if isinstance(c, dict):
                nm = c.get("type_name") or c.get("name") or ""
                if nm and str(nm) not in names:
                    names.append(str(nm))
    return names


def probe_categories(api, timeout=8, body_text=None):
    """取 CMS 分类名供成人识别。

    优先复用探活已下载的主响应正文（body_text）——零网络、最可靠，
    能抓到"分类只体现在 list[*].type_name"的伪装源；只有正文不可用
    时才回退到 ?ac=class 请求。失败一律返回 (False, [])，绝不误杀源。
    """
    # 先取 ?ac=class 的完整分类数组（伪装源成人信号往往只在这个数组里），
    # 失败再回退主响应正文的 list[*].type_name（仅当前页，覆盖有限）。
    names = []
    try:
        sep = "&" if "?" in api else "?"
        url = strip_probe_params(api).rstrip("/") + sep + "ac=class"
        status, text, _ms, _err = http_get(url, timeout=min(timeout, 6))
        if status == 200 and text and text[0] in "{[":
            names = extract_categories(text)
    except Exception:
        pass
    if not names and body_text:
        names = extract_categories(body_text)
    if not names:
        return False, []
    return is_adult_categories(names), names


def probe_api(api, timeout=8, check_playback=False, enable_category_check=True):
    if not api.strip():
        return {"state": "limited", "reason": "bad_url", "ms": 0, "vods": 0,
                "searchable": False, "play_state": "unknown", "play_checked": 0}
    rank_map = {"unreachable": 1, "notfound": 2, "server": 2, "limited": 3, "ok": 6}
    best = {"kind": "unreachable", "reason": "unreachable", "rank": 1, "ms": 0,
            "vods": 0, "search": 0, "play_state": "unknown", "play_checked": 0}
    best_body = ""  # 复用最佳响应的正文做分类/成人检测，零额外网络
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
            if check_playback and kind == "ok":
                urls = collect_play_urls(text, PLAY_SAMPLES)
                checks = [verify_play_url(u, min(timeout, PLAY_TIMEOUT)) for u in urls]
                o["play_state"] = classify_playback(checks)
                o["play_checked"] = len(checks)
        if o["rank"] > best["rank"]:
            best = o
            if status == 200 and text and text[0] in "{[<":
                best_body = text
        if best["kind"] == "ok":
            break
    state = "ok" if best["kind"] == "ok" else "limited"
    # 成人源识别（分类内容层）：站点名正常但分类全是色情的伪装源，
    # 单查名称/域名会漏网。优先复用探活已下载的主响应正文取分类，
    # 抓不到才回退 ?ac=class；交给 is_adult_categories 判定写入 adult_cat。
    adult_cat, categories = False, []
    if state == "ok" and enable_category_check:
        adult_cat, categories = probe_categories(api, timeout, body_text=best_body)
    return {"state": state, "reason": "" if state == "ok" else best.get("reason", "unreachable"),
            "ms": best.get("ms", 0), "vods": best.get("vods", 0),
            "searchable": bool(best.get("search", 0)),
            "play_state": best.get("play_state", "unknown"),
            "play_checked": best.get("play_checked", 0),
            "adult_cat": adult_cat, "categories": categories}


# --------------------------------------------------------------------------- #
# 接口提取 / 去重
# --------------------------------------------------------------------------- #
# 质量分级：免登在线 > CMS 采集 > 网盘/需授权 > 其他。
# 借鉴牛虎"前 20 席锁定免扫码即开即播"的思路，让前排优先命中即点即播源。
_NEED_LOGIN_RE = re.compile(
    r"阿里|夸克|UC|百度网盘|网盘|配置中心|扫码|登录|授权|VIP|会员", re.I)
_CMS_RE = re.compile(r"cms|采集|api\.php/provide|vod/json\.html|/api/json\.php", re.I)
_ONLINE_RE = re.compile(
    r"在线|免登|秒播|极速|光速|高速|旗舰|直连|无忧|清水|猫眼|360|百花|非凡|最大|天涯", re.I)


def site_quality(name, api, group=""):
    """返回 quality 标签：online / cms / adgated / netdisk / other。

    adgated = 广告/落地页分发源：可能延迟低但播放前跳广告，整体后置且不进快速源
    （借鉴 lhw828/tvbox-sources 的前置广告降权做法）。
    """
    text = "%s %s %s" % (name or "", api or "", group or "")
    if _NEED_LOGIN_RE.search(text):
        return "netdisk"
    if hist.is_ad_gated(name, api):
        return "adgated"
    if _ONLINE_RE.search(name or ""):
        return "online"
    if _CMS_RE.search(api or ""):
        # 纯 CMS 采集接口默认按在线可用处理（绝大多数无需登录）
        return "online"
    if _CMS_RE.search(text):
        return "cms"
    return "other"


QUALITY_ORDER = {"online": 0, "cms": 1, "adgated": 2, "netdisk": 3, "other": 4}

# 三档订阅规模。站点过多会让 TVBox 首屏并发请求所有站点、聚搜卡顿
# （社区经验：quickSearch 全开时输入即并发请求全部源，应只给稳定源开）。
CORE_SITES = 24          # tvbox.json 精选档
FAST_SITES = 12          # tvbox-fast.json 极速档
QUICK_SEARCH_SLOTS = 12  # 仅前 N 名开启 quickSearch / 快搜
PLAY_ORDER = {"ok": 0, "unknown": 1, "bad": 2}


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
    host = urllib.parse.urlparse(api).netloc.lower()
    host = host[4:] if host.startswith("www.") else host  # 不能用 lstrip("www.")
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
    if is_adult(name, api):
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
    data = parse_json_config(text)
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
    """去重 + 成人内容兜底过滤（种子清单未经 site_from_item，需在此统一拦截）。"""
    seen, out = set(), []
    for s in sites:
        if is_adult(s.get("name", ""), s.get("api", "")):
            continue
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
    # newline="\n" 强制 LF：Windows 文本模式默认把 \n 转成 \r\n，
    # 而 TVBox 的 txt 直播解析器按行切分且不 trim \r，会让 URL 末尾带上 \r
    # 导致整行匹配失败、频道列表全空。上游 result.txt 本身即为 LF。
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text.replace("\r\n", "\n").replace("\r", "\n"))
    os.replace(tmp, path)
    print("  written:", os.path.relpath(path, ROOT))


def parse_json_config(text):
    """宽容解析 TVBox 配置：支持标准 JSON 与带 // 行注释的变体。

    很多高星仓库的配置首行是 // 说明，标准 json.loads 直接失败。
    内容校验此前已做注释剥离，但接口提取器没有，导致「判定有效却提取
    0 个接口」。统一在这里解析，保证校验与提取行为一致。
    """
    if not text:
        return None
    body = text.lstrip("\ufeff").strip()
    # 注释可能出现在 JSON 之前（高星仓库常见），先剥掉整行注释再判断类型
    if not body or body[0] not in "{[":
        body = re.sub(r"^\s*//.*$", "", body, flags=re.M).strip()
        if not body or body[0] not in "{[":
            return None
    try:
        return json.loads(body)
    except Exception:
        pass
    # 行尾注释：负向回顾避免误伤 http:// 中的 //
    body = re.sub(r"(?<!:)\s*//[^\n]*$", "", body, flags=re.M)
    try:
        return json.loads(body)
    except Exception:
        return None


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
    parsed = parse_json_config(text)
    if parsed is not None:
        if isinstance(parsed, list):
            return len(parsed) > 0
        if isinstance(parsed, dict):
            return any(k in parsed for k in
                       ("sites", "urls", "api_site", "lives", "spider", "adblock"))
        return False
    if text[0] in "{[" or text.startswith("//"):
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
        mirrors = ensure_mirrors(src)
        # 先用 raw 直连确认源站真实存在且内容有效（避免 CDN 缓存假象）
        st, b, ms, err = http_get(normalize_feed_url(raw), timeout=timeout)
        raw_ok = st == 200 and b.strip() and valid_config_body(b)
        candidates = []
        if raw_ok:
            candidates.append((ms, raw, b))
        # 镜像全部测一遍（含自动推导的 CDN），内容校验后才作为候选
        for m in mirrors:
            mst, mb, mms, _ = http_get(normalize_feed_url(m), timeout=timeout)
            if mst == 200 and mb.strip() and valid_config_body(mb):
                candidates.append((mms, m, mb))
        if not candidates:
            # 缓存回退：源站与镜像全失败时，沿用上次成功快照。
            # 此时仍实测镜像——上游挂了但 CDN 可能还活着，避免把加速地址一起丢掉。
            cached = load_snapshot(src["name"])
            if cached:
                for m in mirrors:
                    mst, mb, mms, _ = http_get(normalize_feed_url(m), timeout=timeout)
                    if mst == 200 and mb.strip() and valid_config_body(mb):
                        return src, "cached", mms, raw, m, cached
                return src, "cached", 0, raw, raw, cached
            return src, "dead", 0, raw, raw, ""
        # CDN 优先：国内盒子直连 raw.githubusercontent.com 常超时；同类按实测延迟排序
        candidates.sort(key=lambda x: (0 if is_cdn_url(x[1]) else 1, x[0]))
        _, chosen, body_out = candidates[0]
        return src, "ok", candidates[0][0], raw, chosen, body_out

    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(check_one, s) for s in sources]
        for fut in concurrent.futures.as_completed(futs):
            src, st, ms, raw, used, body = fut.result()
            status[src["name"]] = {"state": st, "ms": ms,
                                   "url": used if st in ("ok", "cached") else src["url"],
                                   "raw": raw, "upstream": src.get("upstream", ""),
                                   "via": "cdn" if is_cdn_url(used) else "raw",
                                   "mirror_count": len(ensure_mirrors(src)),
                                   "snapshot": "snapshots/%s.json" % re.sub(
                                       r"[^a-zA-Z0-9._-]", "_", src["name"])[:80]}
            if st in ("ok", "cached"):
                # 自建上游(origin=self)只做可达性体检，不回灌 CMS 接口。
                # 否则会把上一轮产物的 sites 读回来当种子，形成「一旦进了产物
                # 就永远不会被淘汰」的自引用闭环，接口池只增不减。
                # 单条源也可用 collect_apis:false 单独关闭接口提取。
                want_apis = (collect_apis
                             and src.get("collect_apis", True)
                             and src.get("origin") != "self")
                extra = extract_cms_apis(body, src["name"]) if want_apis else []
                api_pool.extend(extra)
                tag = "cached" if st == "cached" else "ok"
                print("  %-20s %-6s %4dms  +%d 接口" % (src["name"], tag, ms, len(extra)))
            else:
                print("  %-20s DEAD (源站失效或内容无效)" % src["name"])
    return status, api_pool


def snapshot_path(name):
    return os.path.join(SNAPSHOT_DIR, re.sub(r"[^a-zA-Z0-9._-]", "_", name)[:80] + ".json")


def load_snapshot(name):
    """读取上次成功的上游配置快照；不存在或内容无效则返回空串。"""
    path = snapshot_path(name)
    if not os.path.exists(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            body = f.read()
        return body if body.strip() and valid_config_body(body) else ""
    except Exception:
        return ""


def save_snapshots(upstream_cfg, upstream_status, timeout=8):
    """把探活通过的上游配置快照归档到本地，消除外部域名单点失效（双轨自托管）。

    快照存到 output/snapshots/<安全文件名>.json，同时记录索引 output/snapshots/index.json。
    上游删文件时，快照仍可供人工恢复或后续切换基线使用。
    """
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    sources = {s["name"]: s for s in upstream_cfg.get("sources", [])}
    index, saved = [], 0
    for name, st in upstream_status.items():
        if st.get("state") not in ("ok", "cached"):
            continue
        src = sources.get(name, {})
        urls = [st.get("url", "")] + ensure_mirrors(src)
        body = ""
        for u in urls:
            if not u:
                continue
            status, text, _, _ = http_get(normalize_feed_url(u), timeout=timeout)
            if status == 200 and text.strip() and valid_config_body(text):
                body = text
                break
        if not body:
            continue
        safe = re.sub(r"[^a-zA-Z0-9._-]", "_", name)[:80] or "source"
        path = os.path.join(SNAPSHOT_DIR, safe + ".json")
        atomic_write_text(path, body)
        index.append({"name": name, "file": safe + ".json", "source": st.get("url", ""),
                      "bytes": len(body.encode("utf-8"))})
        saved += 1
    atomic_write_json(os.path.join(SNAPSHOT_DIR, "index.json"),
                      {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                       "count": saved, "items": index})
    print("  快照归档 %d 份配置到 output/snapshots/" % saved)
    return saved


def run_probe(sites, workers=16, timeout=6, check_playback=False):
    print("[2/4] 探活 %d 个接口 (并发 %d, 超时 %ds, 播放实拉 %s)..." %
          (len(sites), workers, timeout, "开" if check_playback else "关"))
    if not sites:
        return []
    start, done = time.time(), 0
    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(probe_api, s["api"], timeout, check_playback): s for s in sites}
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


def reprobe_unstable(sites, workers=8, timeout=8, check_playback=True):
    """对「本轮探活不达标」的源做低并发复探，取两轮较优结果。

    网络抖动会让一批源在同一时刻集体虚高延迟 / 播放实拉失败（曾出现 18 站
    骤降到 8 站）。这些源往往几秒后即可恢复。低并发复探可显著降低误杀，
    只有当两轮都不达标时才真正淘汰——与重建脚本的「双轮实测」理念一致。

    只复探 reachable（state=ok 或 limited）的源；完全 unreachable 的域名不浪费请求。
    """
    def _grade(p):
        return Q.classify(p.get("ms", 0), p.get("play_state", "unknown"))

    targets = [s for s in sites
                if s.get("probe", {}).get("state") in ("ok", "limited")
                and _grade(s.get("probe", {})) is None]
    if not targets:
        return 0
    print("  复探 %d 个本轮不达标源（低并发 %d）..." % (len(targets), workers))
    recovered = 0
    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(probe_api, s["api"], timeout, check_playback): s for s in targets}
        for fut in concurrent.futures.as_completed(futs):
            s = futs[fut]
            try:
                p2 = fut.result()
            except Exception:
                continue
            p1 = s.get("probe", {})
            # 取较优：能达标的一方；都达标取延迟更低者
            g1, g2 = _grade(p1), _grade(p2)
            if g2 and not g1:
                s["probe"] = p2
                recovered += 1
            elif g1 and g2 and p2.get("ms", 0) < p1.get("ms", 0):
                s["probe"] = p2
    print("  复探恢复 %d 个源" % recovered)
    return recovered


def count_live_channels(text):
    """统计直播列表里的频道数；0 表示该地址不是有效直播列表。

    支持 M3U(#EXTINF)、TXT(#genre# + 频道名,URL) 与 JSON(groups[].channel)。
    """
    if not text:
        return 0
    m3u = len(re.findall(r"^\s*#EXTINF\b", text, re.I | re.M))
    if m3u:
        return m3u
    if "#genre#" in text or re.search(r"^\s*[^#\s].{0,80},\s*https?://", text, re.I | re.M):
        n = sum(1 for line in text.splitlines()
                if line.strip() and not line.lstrip().startswith("#")
                and (re.search(r",\s*https?://", line, re.I)
                     or re.search(r"#https?://", line, re.I)))
        if n:
            return n
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return sum(len(g.get("channel") or []) for g in data if isinstance(g, dict))
        if isinstance(data, dict):
            groups = data.get("groups")
            if isinstance(groups, list):
                return sum(len(g.get("channel") or []) for g in groups if isinstance(g, dict))
    except Exception:
        pass
    return 0


def build_live_m3u(text, cfg=None):
    """把净化后的 txt 频道列表转成标准 M3U。

    FongMi / 影视仓的 LiveParser 有两条独立路径：响应是 JSON 数组走 json()，
    否则走 text() 逐行解析 txt。m3u 走的是成熟的 m3u() 分支，用
    #EXTINF 的 group-title 建分组、逗号后者为频道名，是各客户端兼容性最好的格式。
    """
    out, group = [], ""
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if "#genre#" in s:
            group = s.split(",")[0].strip()
            continue
        if "://" not in s or "," not in s:
            continue
        name, url = s.split(",", 1)
        name, url = name.strip(), url.strip()
        if not name or "://" not in url:
            continue
        g = ' group-title="%s"' % group.replace('"', "") if group else ""
        out.append("#EXTINF:-1%s,%s" % (g, name))
        out.append(url)
    return "#EXTM3U\n" + "\n".join(out) + "\n" if out else ""


def build_live_mini(text, cfg):
    """生成极简诊断源：只保留指定分组、每个频道仅 1 条线路。

    用途是二分定位「频道为空」的原因：完整源 1618 行 / 单频道最多重复 10 次，
    低配盒子解析可能超时或 OOM。若极简源（约 3 KB）能出频道而完整源不行，
    说明瓶颈在文件体积/重复度；若两者都空，则是客户端没拉到文件（填错位置、
    缓存、CDN 不可达），与文件内容无关。
    """
    keep = list(cfg.get("groups") or [])
    per_group = int(cfg.get("per_group", 20))
    groups, cur = [], None
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if "#genre#" in s:
            cur = [s.split(",")[0].strip(), []]
            groups.append(cur)
            continue
        if cur is None or "://" not in s:
            continue
        cur[1].append(s)

    out = []
    for title, lines in groups:
        if keep and not any(k in title for k in keep):
            continue
        seen, picked = set(), []
        for ln in lines:
            name = ln.split(",", 1)[0].strip()
            if name in seen:
                continue
            seen.add(name)
            picked.append(ln)
            if len(picked) >= per_group:
                break
        if picked:
            out.append("%s,#genre#" % title)
            out.extend(picked)
    return "\n".join(out) + "\n" if out else ""


def build_live_good(text, per_channel=3):
    """生成高可用直播档：只保留 m3u8 流，每频道限 per_channel 条，保留全部分组。

    背景：全量 live.txt 里约 40% 是非 m3u8（UDP/数字流/mp4 点播），电视盒子
    普遍只稳播 m3u8；且单频道重复线路过多会拖慢低配盒子解析。本档在保留
    全部频道分组的前提下，剔除兼容性差的流、压缩重复线路，显著降低
    「有频道但点开不播」的概率，作为直播栏首推的稳妥档。
    """
    groups, cur = [], None
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if "#genre#" in s:
            cur = [s.split(",")[0].strip(), []]
            groups.append(cur)
            continue
        if cur is None or "://" not in s or "," not in s:
            continue
        name, url = s.split(",", 1)
        name, url = name.strip(), url.strip()
        if not name or "://" not in url:
            continue
        # 只保留 m3u8（含带查询参数的），剔除 UDP/数字流/mp4/ts 等兼容差的
        path = url.split("?", 1)[0].lower()
        if ".m3u8" not in path:
            continue
        # 剔除 IPv6 字面量地址，绝大多数电视盒子不支持
        if "[" in url.split("://", 1)[-1][:64]:
            continue
        cur[1].append((name, url))

    out = []
    for title, streams in groups:
        seen, per = set(), {}
        kept = []
        for name, url in streams:
            if name in seen and per.get(name, 0) >= per_channel:
                continue
            seen.add(name)
            per[name] = per.get(name, 0) + 1
            kept.append("%s,%s" % (name, url))
        if kept:
            out.append("%s,#genre#" % title)
            out.extend(kept)
    return "\n".join(out) + "\n" if out else ""


def purify_live_txt(text, drop_groups):
    """去掉时间戳等伪分组，让 TVBox 打开直播时第一个分组就是真实频道。

    上游 iptv-api 的 txt 首个分组是「🕘️更新时间」，里面只有一条时间戳伪频道；
    TVBox 默认选中第一个分组，用户看到的就是「频道为空」。
    """
    out, skipping = [], False
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if "#genre#" in s:
            title = s.split(",")[0]
            skipping = any(k in title for k in drop_groups)
            if skipping:
                continue
            out.append(ln)
            continue
        if skipping:
            continue
        out.append(ln)
    return "\n".join(out) + "\n" if out else ""


def probe_live_sources(live_cfg, timeout=8, workers=8, dry_run=False):
    """实测直播源的 raw 与全部 CDN 镜像，选可用且延迟最低的地址。

    国内电视盒子直连 raw.githubusercontent.com 经常超时，导致客户端频道列表为空；
    这里优先选用可用的 CDN 镜像，并记录每个候选的频道数与延迟供看板展示。

    返回 (lives, status)：lives 为可直接写入产物的直播源列表，status 为逐源明细。
    """
    sources = [s for s in (live_cfg or {}).get("sources", []) if s.get("enabled", True)]
    if not sources:
        return [], {}

    def check(src):
        urls = [("raw", src["url"])]
        urls += [("cdn%d" % i, m) for i, m in enumerate(ensure_mirrors(src))]
        candidates, tried, best_body = [], [], ""
        for label, u in urls:
            st, body, ms, err = http_get(u, timeout=timeout, limit=6 * 1024 * 1024)
            ch = count_live_channels(body) if st == 200 else 0
            tried.append({"url": u, "via": label, "state": "ok" if ch else "dead",
                          "ms": ms if ch else 0, "channels": ch, "error": err})
            if ch > 0:
                candidates.append((ms, label, u, ch))
                if not best_body:
                    best_body = body
        if not candidates:
            return src, {"state": "dead", "url": src["url"], "channels": 0,
                         "raw": src["url"], "tried": tried}, ""
        # CDN 优先（国内可达性远好于 raw），同类按实测延迟排序
        cdn = [c for c in candidates if c[1].startswith("cdn")]
        ms, label, url, ch = sorted(cdn or candidates, key=lambda c: (c[0], c[1]))[0]
        return src, {"state": "ok", "url": url, "via": label, "ms": ms,
                     "channels": ch, "format": src.get("format", ""),
                     "raw": src["url"], "tried": tried}, best_body

    status, bodies = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(check, s) for s in sources]
        for f in concurrent.futures.as_completed(futures):
            src, st, body = f.result()
            status[src["name"]] = st
            if body:
                bodies[src["name"]] = body

    # 净化：生成自托管 live.txt（去掉时间戳伪分组），地址固定不变、走国内 CDN
    purify = (live_cfg or {}).get("purify") or {}
    self_url = (live_cfg or {}).get("self_url") or {}
    if purify.get("enabled") and self_url.get("primary") and not dry_run:
        raw = bodies.get(purify.get("source_name", ""), "")
        if raw:
            cleaned = purify_live_txt(raw, purify.get("drop_groups", []))
            n = count_live_channels(cleaned)
            if n >= purify.get("min_channels", 100):
                out_name = purify.get("output", "live.txt")
                atomic_write_text(os.path.join(OUTPUT_DIR, out_name), cleaned)
                dropped = count_live_channels(raw) - n
                # 主源 + 全部备用线路都作为独立直播源输出。
                # 盒子端某条 CDN 被 DNS 污染/超时时，直接在直播源列表切下一条即可，
                # 不必改配置，也不会「一个源不通就整页全空」。
                line_list = [("", self_url["primary"])] + [
                    ("·%s" % mirror_label(u), u) for u in (self_url.get("mirrors") or [])]
                for rank, (suffix, u) in enumerate(line_list):
                    status["聚合直播(净化)%s" % suffix] = {
                        "state": "ok", "url": u, "via": "self",
                        "ms": 0, "channels": n, "format": "txt",
                        "raw": self_url["primary"], "self_hosted": True,
                        "self_rank": rank,
                        "purified": {"dropped": dropped},
                        "tried": [],
                    }
                print("    [净化] 生成 %s：%d 频道（去掉 %d 个伪频道），%d 条线路可选" % (
                    out_name, n, dropped, len(line_list)))
                # 极简诊断源：用于区分「文件太大解析不了」与「客户端没拉到文件」
                mini = ""
                mini_cfg = purify.get("mini") or {}
                if mini_cfg.get("enabled"):
                    mini = build_live_mini(cleaned, mini_cfg)
                    mn = count_live_channels(mini)
                    if mn >= mini_cfg.get("min_channels", 10):
                        mini_name = mini_cfg.get("output", "live-mini.txt")
                        atomic_write_text(os.path.join(OUTPUT_DIR, mini_name), mini)
                        print("    [净化] 生成 %s：%d 频道 / %d 字节（诊断用极简源）" % (
                            mini_name, mn, len(mini.encode("utf-8"))))
                    else:
                        mini = ""
                # 高可用档：只保留 m3u8、每频道限 3 条，显著降低「点开不播」
                good_cfg = purify.get("good") or {}
                good = ""
                if good_cfg.get("enabled", True):
                    good = build_live_good(cleaned, good_cfg.get("per_channel", 3))
                    gn = count_live_channels(good)
                    if gn >= good_cfg.get("min_channels", 100):
                        atomic_write_text(os.path.join(OUTPUT_DIR, "live-good.txt"), good)
                        print("    [净化] 生成 live-good.txt：%d 频道（仅 m3u8/每频道≤%s）" % (
                            gn, good_cfg.get("per_channel", 3)))
                    else:
                        good = ""
                # M3U 格式：FongMi / 影视仓的 m3u 解析分支最成熟，兼容性最好
                for src_txt, out_file, tag in ((cleaned, "live.m3u", "完整"),
                                               (mini, "live-mini.m3u", "极简"),
                                               (good, "live-good.m3u", "高可用")):
                    if not src_txt:
                        continue
                    m3u = build_live_m3u(src_txt)
                    if m3u:
                        atomic_write_text(os.path.join(OUTPUT_DIR, out_file), m3u)
                        print("    [净化] 生成 %s：%d 频道 / %d 字节（%s M3U）" % (
                            out_file, m3u.count("#EXTINF"), len(m3u.encode("utf-8")), tag))
            else:
                print("    [warn] 净化后频道不足(%d)，跳过自托管源" % n)

    # 排序：自托管净化源置顶（主线路在前），其余按频道数降序。
    # TVBox 打开直播默认选中第一个源，主力源必须排在最前，避免受限源/空分组占首屏。
    ordered = sorted(status.items(), key=lambda kv: (
        0 if kv[1].get("self_hosted") else 1,
        kv[1].get("self_rank", 9),
        -kv[1].get("channels", 0), kv[0]))
    lives = [{"name": n, "type": 0, "url": st["url"], "playerType": 1}
             for n, st in ordered if st.get("state") == "ok"]
    ok = len(lives)
    print("  直播源探活: %d/%d 可用, 共 %d 频道" % (
        ok, len(sources), sum(v.get("channels", 0) for v in status.values())))
    for n, st in ordered:
        print("    %-24s %-5s %5d 频道  %s" % (
            n[:24], st.get("via", "-"), st.get("channels", 0),
            ("%dms" % st["ms"]) if st.get("ms") else ""))
    return lives, status


def self_repo():
    """推断当前仓库 owner/repo 与分支（统一委托 repo_info，避免多处重复实现）。"""
    return repo_info.slug(), repo_info.branch()


def build_upstream_card(tvbox, multi, report, stamp):
    """生成对外发布的「上游接入卡」output/upstream.json。

    这是给别的 TVBox 用户 / 聚合器看的索引文件：说明「把本仓库当上游」时
    该填哪个固定地址。它不是 TVBox 配置，不要填进客户端的「配置地址」。
    """
    slug, branch = self_repo()
    if not slug:
        return None
    raw = "https://raw.githubusercontent.com/%s/%s/output/" % (slug, branch)
    cdn = "https://cdn.jsdelivr.net/gh/%s@%s/output/" % (slug, branch)
    fastly = "https://fastly.jsdelivr.net/gh/%s@%s/output/" % (slug, branch)
    mirror = "https://cdn.jsdmirror.com/gh/%s@%s/output/" % (slug, branch)

    live_channels = 0
    try:
        with open(os.path.join(OUTPUT_DIR, "live.txt"), "r", encoding="utf-8") as f:
            live_channels = count_live_channels(f.read())
    except Exception:
        pass
    core_count = len(tvbox.get("sites", []))
    full_count = report.get("summary", {}).get("interfaces_ok", core_count)

    def feed(url, fmt, where, desc):
        return {"url": url, "format": fmt, "fill_into": where, "desc": desc}

    return {
        "name": "%s TVBox 聚合订阅" % slug.split("/")[-1],
        "repo": "https://github.com/%s" % slug,
        "branch": branch,
        "updated": stamp,
        "schema": "tvbox-upstream-card/1",
        "note": ("本文件是上游接入索引，不是 TVBox 配置；请把 feeds 里的地址填进"
                 "客户端「配置地址 / 直播地址」，不要填本文件。"),
        "stats": {
            "sites": full_count,
            "upstreams": len(multi.get("urls", [])),
            "live_channels": live_channels,
            "upstream_ok": report["summary"]["upstream_ok"],
            "interfaces_ok": report["summary"]["interfaces_ok"],
        },
        "feeds": {
            "multi": feed(cdn + "multi.json", "tvbox-multi", "配置地址(多仓)",
                         "一次加载全部有效上游配置，推荐"),
            "multi_manual": feed(cdn + "multi-manual.json", "tvbox-multi", "配置地址(多仓)",
                                 "仅手录稳定源，不受自动发现漂移影响"),
            "single": feed(cdn + "tvbox-current.json", "tvbox-single", "配置地址(单仓)",
                           "综合排位前 %d 个优质站点（推荐），内置直播" % core_count),
            "full": feed(cdn + "tvbox-full.json", "tvbox-single", "配置地址(单仓)",
                         "全部 %d 个探活站点，资源最全但首屏较慢" % full_count),
            "fast": feed(cdn + "tvbox-fast.json", "tvbox-single", "配置地址(单仓)",
                         "综合排位前 %d 名，首屏最快" %
                         report.get("summary", {}).get("fast_sites", 0)),
            "live_good_m3u": feed(cdn + "live-good.m3u", "m3u", "直播地址",
                                  "高可用档：仅 m3u8 流，点开即播成功率高（推荐）"),
            "live_txt": feed(cdn + "live.txt", "tvbox-live-txt", "直播地址",
                             "净化后的 %d 频道 / #genre# 分组" % live_channels),
            "live_mini_txt": feed(cdn + "live-mini.txt", "tvbox-live-txt", "直播地址",
                                  "极简诊断源，2 分组 40 频道"),
            "live_m3u": feed(cdn + "live.m3u", "m3u", "直播地址",
                             "带 group-title 的 M3U 版本"),
            "live_mini_m3u": feed(cdn + "live-mini.m3u", "m3u", "直播地址",
                                 "极简源的 M3U 版本，5 KB，排障首选"),
            "upstream_card": feed(cdn + "upstream.json", "tvbox-upstream-card/1",
                                  "给聚合器读取", "本文件，索引用"),
        },
        "mirrors": {"jsdelivr": cdn, "fastly": fastly,
                    "jsdmirror": mirror, "raw": raw},
    }


def split_quarantine(ok_sites):
    """把不可用的源隔离出去：不进入任何订阅档位与可用清单。

    两类隔离原因：
      - bad：抽样播放地址全部硬失败（404/5xx/落地页），点了也放不出来。
      - adult_cat：站点名正常但分类数据含明确成人信号（无码/乱伦/嫖妓等），
        这类伪装源单查名称会漏网，必须按分类内容隔离。
    unknown（未验证、可能因网络差异抽不到）保留，不隔离。
    """
    active, quarantined = [], []
    for s in ok_sites:
        pr = s.get("probe") or {}
        reason = "bad_play" if pr.get("play_state") == "bad" else (
            "adult_category" if pr.get("adult_cat") else "")
        if reason:
            s["quarantine_reason"] = reason
            quarantined.append(s)
        else:
            active.append(s)
    return active, quarantined


# 老设备兼容版：剔除本项目新增的诊断字段与外链视觉资源，只保留 TVBox 标准字段。
COMPAT_DROP_ROOT_KEYS = ("build", "wallpaper", "logo")
COMPAT_DROP_SITE_KEYS = ("grade", "latency_ms", "play_state", "quality",
                         "timeout", "categories")


def make_compat_config(tvbox):
    """从精选档派生最小字段配置，供旧 TVBox 内核 / 解析配置失败时兜底。

    站点与精选档完全一致、每天同步刷新；去掉诊断字段避免旧内核严格解析失败，
    去掉外链壁纸/Logo 避免首屏二次 HTTPS 请求在老设备上再次握手失败。
    """
    out = {k: v for k, v in tvbox.items() if k not in COMPAT_DROP_ROOT_KEYS}
    out["sites"] = [
        {k: v for k, v in s.items() if k not in COMPAT_DROP_SITE_KEYS}
        for s in tvbox.get("sites", [])
    ]
    return out


def build_outputs(sites, upstream_status, live_cfg, dry_run=False, upstream_cfg=None,
                  live_status=None, strict_gate=False, skip_gate=False):
    print("[3/4] 生成订阅文件...")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    # 首屏视觉资源：壁纸与 Logo 随仓库 slug/分支自动生成，fork 后无需改代码。
    # FongMi 在 VodConfig.initWall() 读取顶层 wallpaper / logo，tvbox 系列三档共用。
    _slug, _branch = repo_info.slug(), repo_info.branch()
    _asset_base = ("https://cdn.jsdelivr.net/gh/%s@%s/assets/" % (_slug, _branch)
                   if _slug else "")
    # 连续失败次数：与上一期历史对比累计（last-good-wins，连接层失败不额外加倍）
    hist.build_fail_streaks(sites, hist.load_last_history(OUTPUT_DIR))
    # 速度门槛在「每日刷新」同样生效（此前只在重建时生效，导致慢源回流）：
    # grade=reject（超过 FULL_MAX_MS 或播放失效）的源不进可用清单、不进订阅。
    def _daily_grade(s):
        pr = s.get("probe", {})
        return Q.classify(pr.get("ms", 0), pr.get("play_state", "unknown"))

    rejected_slow = []
    ok_sites = []
    for s in sites:
        if s.get("probe", {}).get("state") != "ok":
            continue
        if _daily_grade(s) is None:
            rejected_slow.append(s)
            continue
        ok_sites.append(s)
    if rejected_slow:
        print("  速度/播放门槛淘汰 %d 个: %s" % (
            len(rejected_slow),
            ", ".join("%s(%dms)" % (x["name"], x["probe"].get("ms", 0))
                      for x in rejected_slow[:6])))
    # 禁播隔离：播放实拉判 bad 的源从所有订阅档位与可用清单中剔除，
    # 单独写入 quarantine.json 供核对；避免用户导入后点到「搜得到却放不了」的源。
    active_sites, quarantined_sites = split_quarantine(ok_sites)
    if quarantined_sites:
        print("  禁播隔离 %d 个: %s" % (
            len(quarantined_sites), ", ".join(s["name"] for s in quarantined_sites[:6])))
    # 首屏排位：免登在线优先，其次 CMS 采集，广告/网盘/需授权靠后；同级按延迟
    for s in active_sites:
        s["quality"] = site_quality(s["name"], s["api"], s.get("group", ""))
    # 综合排位：免登在线 > 播放地址实拉可播 > 可搜 > 低延迟 > 片量多。
    # play_state=bad（抽样全为 404/5xx）只降权不剔除，避免网络差异误杀。
    def _rank(s):
        pr = s.get("probe", {})
        searchable = bool(pr.get("searchable")) or bool(_CMS_RE.search(s["api"]))
        return (QUALITY_ORDER.get(s["quality"], 9),
                PLAY_ORDER.get(pr.get("play_state", "unknown"), 1),
                0 if searchable else 1,
                pr.get("ms") or 99999, -pr.get("vods", 0), s["name"])

    active_sites.sort(key=_rank)

    used, tvbox_sites = set(), []
    for idx, s in enumerate(active_sites):
        key = re.sub(r"[^a-z0-9]", "", s["id"].lower()) or "cms"
        if key in used:
            i = 2
            while "%s%d" % (key, i) in used:
                i += 1
            key = "%s%d" % (key, i)
        used.add(key)
        sr = s["probe"]
        # 稳定/高速分级：阈值来自 quality.py，写入产物供 Gatekeeper R25/R26 硬校验。
        # grade=reject（太慢或播放失效）的源不进入任何订阅档位。
        latency_ms = sr.get("ms", 0)
        play_state = sr.get("play_state", "unknown")
        grade = Q.classify(latency_ms, play_state) or "reject"
        # 聚搜放宽：标准 CMS 接口(api.php/provide/vod)默认支持 wd 搜索，
        # 即使探测时未命中 wd 参数（探测词无结果）也应开启快搜/聚搜。
        searchable = bool(sr.get("searchable")) or bool(_CMS_RE.search(s["api"]))
        s["searchable"] = searchable
        # quickSearch 会在输入关键词时实时并发请求所有开启的源；
        # 全开 75 个是搜索卡顿的主因，只给排位前 N 的优质源开启。
        # searchable / changeable 保持全开，不影响聚搜覆盖与换源能力。
        quick = idx < QUICK_SEARCH_SLOTS and searchable
        tvbox_sites.append({
            "key": key, "name": s["name"], "type": 1, "api": s["api"],
            "searchable": 1 if searchable else 0,
            "quickSearch": 1 if quick else 0,
            # FongMi Site.java 认的是 changeable；changeSource 是旧字段，
            # 仅保留给仍读它的客户端。两者同值，避免换源按钮失效。
            "changeable": 1 if searchable else 0,
            "changeSource": 1 if searchable else 0,
            "filterable": 1, "ext": "", "group": s.get("group", "综合"),
            # FongMi 首页海报样式：rect + 0.75 竖版，适配 CMS 的 vod_pic 封面。
            # 显式写出可覆盖客户端被其他配置改过的默认值。
            "style": {"type": "rect", "ratio": 0.75},
            "timeout": 8, "hide": 0,
            # 质量标签写入产物，便于 gatekeeper 独立运行时校验首屏排位
            # （TVBox 客户端会忽略未知字段）
            "quality": s["quality"],
            # 稳定/高速指标：Gatekeeper strict 模式逐档硬校验
            "latency_ms": latency_ms,
            "play_state": play_state,
            "grade": grade,
            # 分类内容快照：供 Gatekeeper G18 独立校验「名正常但分类色情」的伪装源。
            # TVBox 客户端忽略未知字段；compat 版会剔除。
            "categories": sr.get("categories", [])[:40],
        })
    FLAGS = ["youku", "qq", "iqiyi", "qiyi", "letv", "sohu", "tudou",
             "pptv", "mgtv", "wasu", "bilibili"]

    def _single(site_list):
        out = {"spider": "", "sites": [dict(x) for x in site_list], "lives": [],
               "parses": [], "flags": list(FLAGS), "version": "1.0",
               # 构建标识：用户可据此判断是否拿到最新订阅；同时让内容随每次
               # 刷新变化，避免 CDN 对 @main 别名长期命中旧缓存条目。
               "build": stamp}
        if _asset_base:
            out["wallpaper"] = _asset_base + "wallpaper.jpg"
            out["logo"] = _asset_base + "logo.png"
        return out

    # 三档按「稳定 + 高速」分层，阈值来自 quality.py：
    #   极速档只收 grade=fast（播放实拉 ok 且 <= FAST_MAX_MS）
    #   精选档收 grade=fast/core（播放实拉 ok 且 <= CORE_MAX_MS）
    #   全量档收全部达标源（grade != reject）
    # 档位大小自适应，不为凑数递补慢源/未验证源；三者天然满足 fast ⊆ core ⊆ full。
    graded = [x for x in tvbox_sites if x.get("grade") != "reject"]
    fast_pool = [x for x in graded if x["grade"] == "fast"][:FAST_SITES]
    core_pool = [x for x in graded if x["grade"] in ("fast", "core")][:CORE_SITES]
    # 结构兜底：完全没有高速源时（如 --skip-probe / 单测假数据）回退到达标池，
    # 保持三档非空与包含关系；严格模式下这类源仍会被 R26 判定不合格并拒绝发布。
    if not fast_pool:
        fast_pool = core_pool[:FAST_SITES] or graded[:FAST_SITES]
    if not core_pool:
        core_pool = graded[:CORE_SITES]
    if not graded:
        graded = list(tvbox_sites)
    tvbox_full = _single(graded)
    tvbox = _single(core_pool)
    tvbox_fast = _single(fast_pool)

    # 双轨多仓：全量聚合 + 人工精选（只含 origin!=auto 的手录/高质上游）
    # 借鉴 juhe-subhub：自动发现源会随上游变动漂移，提供不含自动发现源的稳定集合。
    # 自建上游(origin=self)默认不写进对外多仓：它本身就是本订阅的产物，写进去
    # 只会让客户端在自己的多仓列表里再选一次自己（套娃）。想对外分发本订阅时，
    # 把该条目的 include_in_multi 置为 true 即可。
    self_hidden = {s.get("name", "") for s in (upstream_cfg or {}).get("sources", [])
                    if s.get("origin") == "self" and not s.get("include_in_multi")}
    multi_urls = [{"url": st["url"], "name": name} for name, st in upstream_status.items()
                  if st["state"] in ("ok", "cached") and name not in self_hidden]
    multi = {"urls": multi_urls}
    manual_names = set()
    for s in (upstream_cfg or {}).get("sources", []):
        if s.get("origin") == "auto" or not s.get("enabled", True):
            continue
        if s.get("name", "") in self_hidden:
            continue
        manual_names.add(s.get("name", ""))
    manual_urls = [u for u in multi_urls if u["name"] in manual_names]
    # 手录源全失效时回退到全量，避免精选订阅为空
    multi_manual = {"urls": manual_urls or list(multi_urls)}

    # 极速档按综合排位取前 N 名（不再用单一延迟阈值）；播放实拉结果汇总进报告。
    play_stats = {"ok": 0, "unknown": 0, "bad": 0, "urls_checked": 0,
                  "quarantined": len(quarantined_sites)}
    for s in active_sites:
        pr = s.get("probe", {})
        key = pr.get("play_state", "unknown")
        play_stats[key if key in ("ok", "unknown", "bad") else "unknown"] += 1
        play_stats["urls_checked"] += pr.get("play_checked", 0)

    def _site_row(s):
        return {"name": s["name"], "api": s["api"], "group": s.get("group", "综合"),
                "latency_ms": s["probe"].get("ms", 0), "vods": s["probe"].get("vods", 0),
                "searchable": bool(s["probe"].get("searchable")), "origin": s["origin"],
                "play_state": s["probe"].get("play_state", "unknown"),
                "categories": (s["probe"].get("categories") or [])[:40],
                "consecutive_failures": s.get("consecutive_failures", 0)}

    healthy = {"updated": stamp, "total": len(active_sites),
               "sites": [_site_row(s) for s in active_sites]}
    # 禁播隔离清单：单独产物，不进入任何订阅档位，供人工核对/复核恢复。
    quarantine = {"updated": stamp, "total": len(quarantined_sites),
                  "reason": "bad_play=播放地址实拉全部硬失败；adult_category=分类含成人内容的伪装源。均已从所有订阅档位隔离",
                  "sites": [_site_row(s) for s in quarantined_sites]}

    counts, reasons = {}, {}
    for s in sites:
        probe = s.get("probe", {})
        st = probe.get("state", "unknown")
        counts[st] = counts.get(st, 0) + 1
        # 保留失败原因分布，避免所有异常都折叠成 "limited" 无法排查
        if st != "ok" and probe.get("reason"):
            r = probe["reason"]
            reasons[r] = reasons.get(r, 0) + 1
    suggestions = hist.failure_domain_suggestions(sites)
    usable_up = [v for v in upstream_status.values() if v.get("state") in ("ok", "cached")]
    via_cdn = sum(1 for v in usable_up if v.get("via") == "cdn")
    mirror_stats = {"usable": len(usable_up),
                    "with_mirrors": sum(1 for v in usable_up if v.get("mirror_count", 0) > 0),
                    "chosen_cdn": via_cdn, "chosen_raw": len(usable_up) - via_cdn,
                    "cdn_ratio": round(via_cdn / len(usable_up), 3) if usable_up else 0.0}
    report = {"updated": stamp,
              "summary": {"upstream_total": len(upstream_status),
                          "upstream_ok": sum(1 for v in upstream_status.values()
                                             if v["state"] in ("ok", "cached")),
                          "interfaces_total": len(sites), "interfaces_ok": len(active_sites),
                          "quarantined": len(quarantined_sites),
                          "core_sites": len(tvbox["sites"]),
                          "fast_sites": len(tvbox_fast["sites"]),
                          "full_sites": len(tvbox_full["sites"]),
                          "grade_fast": sum(1 for s in tvbox_full["sites"]
                                            if s.get("grade") == "fast"),
                          "grade_core": sum(1 for s in tvbox_full["sites"]
                                            if s.get("grade") == "core"),
                          "grade_full": sum(1 for s in tvbox_full["sites"]
                                            if s.get("grade") == "full"),
                          "speed_thresholds_ms": {"fast": Q.FAST_MAX_MS,
                                                  "core": Q.CORE_MAX_MS,
                                                  "full": Q.FULL_MAX_MS},
                          "manual_upstreams": len(manual_urls)},
              "playback": play_stats,
              "status_counts": counts, "status_reasons": reasons, "upstreams": upstream_status,
              "blacklist_suggestions": [{"domain": h, "fails": c} for h, c in suggestions],
              "live_status": live_status or {},
              "mirror_stats": mirror_stats,
              "fail_streaks": [{"name": s["name"], "api": s["api"],
                                "state": s.get("probe", {}).get("state", "unknown"),
                                "streak": s.get("consecutive_failures", 0)}
                               for s in sites if s.get("consecutive_failures", 0) > 0]}

    if live_status:
        # 使用探活选路结果（CDN 优先），只保留确实能解析出频道的源。
        # 排序：自托管净化源置顶，其余按频道数降序。TVBox 打开直播默认选中
        # 第一个源，必须让「打开即见央视频道」的净化源占首屏，避免伪分组/
        # 受限源排在前面被误判为「频道为空」。
        ordered = sorted(live_status.items(), key=lambda kv: (
            0 if kv[1].get("self_hosted") else 1,
            kv[1].get("self_rank", 9),
            -kv[1].get("channels", 0), kv[0]))
        lives = [{"name": n, "type": 0, "url": st["url"], "playerType": 1}
                 for n, st in ordered if st.get("state") == "ok"]
    else:
        # 兼容未探活的调用方（单测 / --skip-probe）
        lives = [{"name": s["name"], "type": 0, "url": s["url"], "playerType": 1}
                 for s in live_cfg.get("sources", []) if s.get("enabled", True)]
    live_out = {"lives": lives}
    # 主订阅与快速订阅也内置直播源：只导入 tvbox.json 的客户端同样能看到直播频道
    tvbox["lives"] = lives
    tvbox_full["lives"] = lives
    tvbox_fast["lives"] = lives

    # 接口清单与全量档保持一致（只含达标源），便于人工逐条核对
    txt = "# TVBox 接口清单 %s\n" % stamp + "".join(
        "%s|%s\n" % (s["name"], s["api"]) for s in tvbox_full["sites"])

    # Gatekeeper 硬门禁：任一规则失败即中止发布，避免坏配置推送给客户端。
    # skip_gate 仅用于单元测试隔离聚合逻辑；生产 CLI 路径绝不传该开关。
    if skip_gate:
        passed, gate_report = True, {"rules": [], "failures": [], "passed": 0,
                                     "total": 0, "strict": strict_gate, "skipped": True}
    else:
        passed, gate_report = gatekeeper.validate_all(
            tvbox, multi, healthy, report, live_out, sites=active_sites,
            tvbox_fast=tvbox_fast, tvbox_full=tvbox_full,
            multi_manual=multi_manual, quarantine=quarantine,
            strict=strict_gate)
    print(gatekeeper.format_report(gate_report))
    report["gatekeeper"] = gate_report
    if not passed:
        raise RuntimeError("Gatekeeper 门禁未通过，拒绝发布: %s" %
                           [f["rule"] for f in gate_report["failures"]])

    # 网盘增强档独立门禁：CSP 架构与主档 CMS 规则不同（api=csp_* 非 URL），
    # 单独校验 spider 指纹、配置中心第2位、网盘入口齐全，失败同样拒绝发布。
    pan = pan_tier.build_pan_config(tvbox, stamp)
    pan_ok, pan_report = pan_tier.validate_pan(pan)
    print(pan_tier.format_report(pan_report))
    report["pan_gatekeeper"] = pan_report
    if not pan_ok and not skip_gate:
        raise RuntimeError("网盘档门禁未通过，拒绝发布: %s" %
                           [f["rule"] for f in pan_report["failures"]])

    if suggestions:
        print("  失败域名建议(可加入黑名单): %s" %
              ", ".join("%s(%d)" % (h, c) for h, c in suggestions[:5]))

    if dry_run:
        print("  [dry-run] 跳过写文件")
        return report

    atomic_write_json(os.path.join(OUTPUT_DIR, "tvbox.json"), tvbox)
    # 固定别名：与精选档内容完全一致、每天同步刷新。jsDelivr 偶发对热点路径
    # tvbox.json 的 @main 缓存刷新失效，用一条无历史缓存的新路径保证立即可用。
    atomic_write_json(os.path.join(OUTPUT_DIR, "tvbox-current.json"), tvbox)
    # 老设备兼容版：与精选档同源、每天同步，供「解析配置失败」/旧内核兜底
    atomic_write_json(os.path.join(OUTPUT_DIR, "tvbox-compat.json"),
                      make_compat_config(tvbox))
    # 网盘增强档：第2位配置中心，扫码授权阿里/夸克/UC 网盘（与主档隔离）
    atomic_write_json(os.path.join(OUTPUT_DIR, "tvbox-pan.json"), pan)
    atomic_write_json(os.path.join(OUTPUT_DIR, "tvbox-full.json"), tvbox_full)
    atomic_write_json(os.path.join(OUTPUT_DIR, "multi.json"), multi)
    atomic_write_json(os.path.join(OUTPUT_DIR, "multi-manual.json"), multi_manual)
    atomic_write_json(os.path.join(OUTPUT_DIR, "tvbox-fast.json"), tvbox_fast)
    atomic_write_json(os.path.join(OUTPUT_DIR, "healthy.json"), healthy)
    atomic_write_json(os.path.join(OUTPUT_DIR, "quarantine.json"), quarantine)
    atomic_write_json(os.path.join(OUTPUT_DIR, "status.json"), report)
    atomic_write_json(os.path.join(OUTPUT_DIR, "live.json"), live_out)
    # 上游接入卡：把本仓库可被别人当作上游引用的固定地址集中发布
    upstream_card = build_upstream_card(tvbox, multi, report, stamp)
    if upstream_card:
        atomic_write_json(os.path.join(OUTPUT_DIR, "upstream.json"), upstream_card)
    atomic_write_text(os.path.join(OUTPUT_DIR, "sources.txt"), txt)
    hist.write_history(OUTPUT_DIR, report, sites)
    return report


def main():
    ap = argparse.ArgumentParser(description="TVBox 订阅聚合器")
    ap.add_argument("--workers", type=int, default=16, help="探活并发数")
    ap.add_argument("--fetch-workers", type=int, default=10, help="上游拉取并发数")
    ap.add_argument("--timeout", type=int, default=6, help="单次请求超时秒数")
    ap.add_argument("--skip-probe", action="store_true", help="跳过探活")
    ap.add_argument("--skip-playback", action="store_true",
                    help="跳过播放地址实拉校验（只做接口探活）")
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

    # 配置里的 {slug}/{branch} 统一展开：fork 本仓库后无需改任何配置文件，
    # 自托管直播源与自建上游都会自动指向新仓库。
    upstream_cfg = repo_info.expand_placeholders(
        load_json(os.path.join(CONFIG_DIR, "upstreams.json")))
    seeds_cfg = repo_info.expand_placeholders(
        load_json(os.path.join(CONFIG_DIR, "api_seeds.json")))
    live_cfg = repo_info.expand_placeholders(
        load_json(os.path.join(CONFIG_DIR, "live.json")))

    upstream_status, extra_apis = check_upstreams(upstream_cfg, args.fetch_workers, args.timeout)

    # 种子接口 + 从上游配置提取的接口 -> 去重
    seed_sites = [{"name": s["name"], "api": s["api"], "origin": s.get("origin", "seed")}
                  for s in seeds_cfg.get("sources", [])]
    sites = dedupe_sites(seed_sites + extra_apis)
    print("  接口池(种子+提取)去重后: %d" % len(sites))

    if not args.skip_probe:
        sites = run_probe(sites, args.workers, args.timeout,
                          check_playback=not args.skip_playback)
        # 网络抖动会让一批源集体虚高/实拉失败，低并发复探一次取较优结果，
        # 避免门禁因偶发波动把达标源误杀到下限以下导致整天不发布。
        try:
            reprobe_unstable(sites, workers=8, timeout=max(args.timeout, 8),
                             check_playback=not args.skip_playback)
        except Exception as e:
            print("  [warn] 复探失败，沿用首轮结果: %s" % e)

    # 直播源单独探活：raw 与全部 CDN 镜像实测后选路，避免盒子直连 raw 超时导致频道为空
    if not args.skip_probe:
        print("[2.5/4] 直播源探活选路...")
        _, live_status = probe_live_sources(live_cfg, args.timeout, dry_run=args.dry_run)
    else:
        live_status = {}

    # 双轨自托管：把有效上游配置快照归档，防止上游删文件导致全站瘫痪
    if not args.dry_run:
        try:
            save_snapshots(upstream_cfg, upstream_status, args.timeout)
        except Exception as e:
            print("  [warn] 快照归档失败: %s" % e)

    print("[4/4] 写出产物")
    report = build_outputs(sites, upstream_status, live_cfg, args.dry_run,
                           upstream_cfg=upstream_cfg, live_status=live_status,
                           strict_gate=True)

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
