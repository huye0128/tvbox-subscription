#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 output/ 数据生成 TVBox 订阅介绍页（零第三方依赖）。

用法：python scripts/build_page.py

页面包含：实时状态、三步快速开始、订阅地址 Tab、功能介绍、工作原理、
可搜索的状态明细与 FAQ。支持 light / dark 主题，适配 GitHub Pages。
"""

import datetime as dt
import html
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import repo_info  # noqa: E402


def _git(*args):
    """读取本地 git 信息，失败时返回空串（保留可注入接口供测试使用）。"""
    try:
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL,
            text=True, timeout=5).strip()
    except Exception:
        return ""


def repo_slug():
    """优先 Actions 环境变量，其次从 git remote 推断。"""
    return repo_info.slug(_git)


def repo_branch():
    """当前分支，无法推断时回退 main。"""
    return repo_info.branch(_git)


def repo_urls(slug, branch):
    """生成当前仓库订阅地址；保持历史键名兼容。"""
    return repo_info.urls(slug, branch)


def load(name, default):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return default
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def esc(s):
    return html.escape(str(s), quote=True)


def _badge(state):
    state = str(state or "")
    if state == "ok":
        cls, text = "ok", "可用"
    elif state == "cached":
        cls, text = "warn", "缓存"
    elif state in ("limited", "warn", "warning"):
        cls, text = "warn", "受限"
    elif state in ("", "-", "unknown"):
        cls, text = "muted", "未知"
    else:
        cls, text = "bad", "失效"
    return '<span class="badge %s">%s</span>' % (cls, esc(text))


def _search_attr(*parts):
    return esc(" ".join(str(p or "") for p in parts).lower())


def _feed_row(title, desc, url, tag="", tag_cls=""):
    tag_html = ('<span class="feed-tag %s">%s</span>' %
                (esc(tag_cls), esc(tag))) if tag else ""
    safe_url = esc(url)
    return """
        <div class="feed-row">
          <div class="feed-info">%s<div><div class="feed-title">%s</div><div class="feed-desc">%s</div></div></div>
          <div class="feed-actions"><code title="%s">%s</code><button class="copy-btn" type="button" data-copy="%s">复制</button></div>
        </div>""" % (tag_html, esc(title), esc(desc), safe_url, safe_url, safe_url)


def _status_bar(counts):
    total = sum(v for v in counts.values() if isinstance(v, int)) or 1
    labels = {"ok": "可用", "limited": "受限", "cached": "缓存",
              "dead": "失效", "error": "错误"}
    classes = {"ok": "ok", "limited": "warn", "cached": "warn",
               "dead": "bad", "error": "bad"}
    segs, legend = [], []
    for key, value in counts.items():
        if not isinstance(value, int) or value <= 0:
            continue
        width = value * 100.0 / total
        label = labels.get(key, key)
        segs.append('<span class="seg %s" style="width:%.2f%%">%s %d</span>' %
                    (classes.get(key, "muted"), width, esc(label), value))
        legend.append('<span><i class="dot %s"></i>%s %d</span>' %
                      (classes.get(key, "muted"), esc(label), value))
    if not segs:
        return '<div class="empty">暂无状态数据</div>'
    return '<div class="status-bar">%s</div><div class="status-legend">%s</div>' % (
        "".join(segs), "".join(legend))


def _upstream_rows(upstreams):
    rows = []
    ordered = sorted(upstreams.items(),
                     key=lambda kv: (kv[1].get("state") not in ("ok", "cached"), kv[0]))
    for name, value in ordered:
        if not isinstance(value, dict):
            continue
        ok = value.get("state") in ("ok", "cached")
        latency = "%s ms" % value.get("ms", 0) if ok else "—"
        via = value.get("via", "-")
        via_cls = "ok" if via == "cdn" else ("warn" if via else "muted")
        rows.append("""
          <tr data-search="%s"><td>%s</td><td>%s</td><td>%s</td><td><span class="badge %s">%s</span></td><td class="mono url">%s</td></tr>""" % (
            _search_attr(name, value.get("url", "")), esc(name), _badge(value.get("state")),
            esc(latency), via_cls, esc(via), esc(value.get("url", ""))))
    return "".join(rows) or '<tr><td colspan="5" class="empty">暂无数据</td></tr>'


def _play_label(state):
    return {"ok": "可播", "bad": "失效", "unknown": "未验证"}.get(state, "未验证")


def _site_rows(sites):
    rows = []
    for item in sites[:300]:
        rows.append("""
          <tr data-search="%s"><td>%s</td><td>%s</td><td>%s ms</td><td>%s</td><td>%s</td><td>%s</td><td class="mono url">%s</td></tr>""" % (
            _search_attr(item.get("name", ""), item.get("group", ""), item.get("api", "")),
            esc(item.get("name", "")), esc(item.get("group", "")),
            esc(item.get("latency_ms", 0)), esc(item.get("vods", 0)),
            "是" if item.get("searchable") else "否",
            esc(_play_label(item.get("play_state", "unknown"))),
            esc(item.get("api", ""))))
    return "".join(rows) or '<tr><td colspan="7" class="empty">暂无数据</td></tr>'


def _live_rows(live_status):
    rows = []
    for name, value in live_status.items():
        if not isinstance(value, dict):
            continue
        rows.append("""
          <tr data-search="%s"><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="mono url">%s</td></tr>""" % (
            _search_attr(name, value.get("url", "")), esc(name), _badge(value.get("state")),
            esc(value.get("channels", 0)), esc(value.get("via", "-")), esc(value.get("url", ""))))
    return "".join(rows) or '<tr><td colspan="5" class="empty">暂无数据</td></tr>'


def _fail_rows(streaks):
    rows = []
    for item in streaks[:100]:
        rows.append("""
          <tr data-search="%s"><td>%s</td><td>%s</td><td>%s</td><td class="mono url">%s</td></tr>""" % (
            _search_attr(item.get("name", ""), item.get("api", "")), esc(item.get("name", "")),
            _badge(item.get("state")), esc(item.get("streak", 0)), esc(item.get("api", ""))))
    return "".join(rows) or '<tr><td colspan="4" class="empty">暂无连续失败记录</td></tr>'


def _suggestion_list(suggestions):
    if not suggestions:
        return '<p class="empty">暂无失败域名建议</p>'
    return "<ul class=\"suggestion-list\">%s</ul>" % "".join(
        '<li><code>%s</code><span>失败 %d 次</span></li>' %
        (esc(item.get("domain", "")), item.get("fails", 0)) for item in suggestions)


def _upstream_feed_rows(feeds, fallback_card_url):
    order = ["multi", "multi_manual", "single", "full", "fast", "live_txt",
             "live_mini_txt", "live_m3u", "live_mini_m3u", "upstream_card"]
    rows = []
    for key in order:
        feed = feeds.get(key)
        if not isinstance(feed, dict):
            continue
        url = feed.get("url", "")
        title = feed.get("fill_into", key)
        desc = feed.get("desc", "")
        fmt = feed.get("format", "")
        rows.append("""
          <tr data-search="%s"><td>%s</td><td><span class="format">%s</span><div class="feed-desc">%s</div></td><td class="mono url">%s</td><td><button class="copy-btn small" type="button" data-copy="%s">复制</button></td></tr>""" % (
            _search_attr(title, desc, url), esc(title), esc(fmt), esc(desc),
            esc(url), esc(url)))
    if not rows:
        rows.append("""
          <tr data-search="upstream"><td>给聚合器读取</td><td><span class="format">tvbox-upstream-card/1</span><div class="feed-desc">本仓库全部固定订阅地址的索引文件</div></td><td class="mono url">%s</td><td><button class="copy-btn small" type="button" data-copy="%s">复制</button></td></tr>""" % (
            esc(fallback_card_url), esc(fallback_card_url)))
    return "".join(rows)


PAGE_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="TVBox 订阅聚合器：聚合高星公开视频接口，每日自动探活去重，地址固定，支持 TVBox、影视仓、FongMi。">
<title>TVBox 订阅聚合器 · 地址固定，每日自动更新</title>
<script>try{document.documentElement.dataset.theme=localStorage.getItem('tvbox-theme')||''}catch(e){}</script>
<style>
:root{--bg:#f5f7fc;--surface:#ffffff;--surface-2:#eef2f8;--text:#172033;--muted:#64748b;--line:#e2e8f0;--primary:#2563eb;--primary-2:#1d4ed8;--primary-bg:#dbeafe;--ok:#15803d;--ok-bg:#dcfce7;--warn:#b45309;--warn-bg:#fef3c7;--bad:#b91c1c;--bad-bg:#fee2e2;--purple:#7c3aed;--purple-bg:#ede9fe;--shadow:0 16px 44px rgba(15,23,42,.08);--radius:16px}
:root[data-theme="dark"]{--bg:#0b1220;--surface:#111a2b;--surface-2:#182337;--text:#e5edf8;--muted:#94a3b8;--line:#26344a;--primary:#60a5fa;--primary-2:#3b82f6;--primary-bg:#172f55;--ok:#4ade80;--ok-bg:#123524;--warn:#fbbf24;--warn-bg:#3a2a0d;--bad:#f87171;--bad-bg:#3d1717;--purple:#c4b5fd;--purple-bg:#2a2145;--shadow:0 16px 44px rgba(0,0,0,.28)}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0b1220;--surface:#111a2b;--surface-2:#182337;--text:#e5edf8;--muted:#94a3b8;--line:#26344a;--primary:#60a5fa;--primary-2:#3b82f6;--primary-bg:#172f55;--ok:#4ade80;--ok-bg:#123524;--warn:#fbbf24;--warn-bg:#3a2a0d;--bad:#f87171;--bad-bg:#3d1717;--purple:#c4b5fd;--purple-bg:#2a2145;--shadow:0 16px 44px rgba(0,0,0,.28)}}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:80px}body{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.65}a{color:var(--primary);text-decoration:none}a:hover{text-decoration:underline}button{font:inherit}.wrap{width:min(1160px,calc(100% - 40px));margin:0 auto}.mono,code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}.mono,code{font-size:12px}.url{word-break:break-all;overflow-wrap:anywhere;color:var(--muted)}
.site-header{position:sticky;top:0;z-index:30;background:var(--surface);border-bottom:1px solid var(--line)}.nav{min-height:64px;display:flex;align-items:center;gap:24px}.brand{display:flex;align-items:center;gap:10px;font-weight:800;font-size:16px;color:var(--text);white-space:nowrap}.brand:hover{text-decoration:none}.brand-mark{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,var(--primary),var(--purple));display:grid;place-items:center;color:#fff;font-size:13px;font-weight:800}.nav-links{display:flex;align-items:center;gap:20px;margin-left:auto;font-size:13px;color:var(--muted)}.nav-links a{color:var(--muted)}.nav-links a:hover{color:var(--primary);text-decoration:none}.nav-actions{display:flex;gap:8px;align-items:center}.icon-btn{border:1px solid var(--line);background:var(--surface);color:var(--text);border-radius:10px;padding:7px 10px;cursor:pointer;line-height:1}.icon-btn:hover{border-color:var(--primary);color:var(--primary)}.repo-btn{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line);border-radius:10px;padding:7px 11px;color:var(--text);background:var(--surface);font-size:13px}.repo-btn:hover{border-color:var(--primary);text-decoration:none}
.hero{padding:64px 0 34px;display:grid;grid-template-columns:1.25fr .75fr;gap:36px;align-items:center}.eyebrow{display:inline-flex;align-items:center;gap:8px;color:var(--primary);background:var(--primary-bg);border-radius:999px;padding:5px 12px;font-size:12px;font-weight:700}.hero h1{font-size:clamp(34px,5vw,54px);line-height:1.12;letter-spacing:-1.5px;margin:18px 0 16px}.hero h1 span{background:linear-gradient(100deg,var(--primary),var(--purple));-webkit-background-clip:text;background-clip:text;color:transparent}.hero p{color:var(--muted);font-size:16px;max-width:640px;margin:0 0 24px}.hero-actions{display:flex;gap:12px;flex-wrap:wrap}.btn{border:1px solid transparent;border-radius:11px;padding:11px 18px;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:8px}.btn.primary{background:var(--primary);color:#fff}.btn.primary:hover{background:var(--primary-2);text-decoration:none}.btn.ghost{background:var(--surface);border-color:var(--line);color:var(--text)}.btn.ghost:hover{border-color:var(--primary);text-decoration:none}.hero-tags{display:flex;gap:14px;flex-wrap:wrap;margin-top:22px;color:var(--muted);font-size:12px}.hero-tags span::before{content:"✓";color:var(--ok);font-weight:800;margin-right:5px}
.hero-panel{background:var(--surface);border:1px solid var(--line);border-radius:22px;padding:24px;box-shadow:var(--shadow)}.panel-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}.panel-title{font-weight:800}.live-pill{display:inline-flex;align-items:center;gap:6px;color:var(--ok);background:var(--ok-bg);border-radius:999px;padding:3px 9px;font-size:11px;font-weight:700}.live-pill i{width:6px;height:6px;border-radius:50%;background:var(--ok)}.metric-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.metric{background:var(--surface-2);border-radius:13px;padding:15px}.metric b{display:block;font-size:24px;line-height:1.2;color:var(--primary)}.metric span{display:block;color:var(--muted);font-size:12px;margin-top:5px}.panel-foot{border-top:1px solid var(--line);margin-top:18px;padding-top:14px;color:var(--muted);font-size:12px;display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
section{padding:30px 0}.section-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin-bottom:20px}.section-head h2{font-size:25px;letter-spacing:-.5px;margin:0}.section-head p{margin:4px 0 0;color:var(--muted)}.section-kicker{color:var(--primary);font-size:12px;font-weight:800;letter-spacing:1.5px;text-transform:uppercase;margin-bottom:6px}.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}.step{position:relative;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:22px}.step-no{width:30px;height:30px;border-radius:9px;background:var(--primary-bg);color:var(--primary);display:grid;place-items:center;font-weight:800;margin-bottom:14px}.step h3{margin:0 0 6px;font-size:16px}.step p{margin:0;color:var(--muted);font-size:13px}.step code{color:var(--primary)}
.feed-shell{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);overflow:hidden}.tabs{display:flex;gap:4px;padding:8px;border-bottom:1px solid var(--line);background:var(--surface-2)}.tab{border:0;background:transparent;color:var(--muted);padding:9px 16px;border-radius:9px;cursor:pointer;font-weight:700}.tab.active{background:var(--surface);color:var(--primary);box-shadow:0 1px 4px rgba(15,23,42,.06)}.tab-panel{display:none;padding:8px 20px}.tab-panel.active{display:block}.feed-row{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:16px 0;border-bottom:1px solid var(--line)}.feed-row:last-child{border-bottom:0}.feed-info{display:flex;align-items:flex-start;gap:10px;min-width:220px}.feed-title{font-weight:700}.feed-desc{color:var(--muted);font-size:12px;margin-top:2px}.feed-tag{flex:none;font-size:10px;font-weight:800;color:var(--primary);background:var(--primary-bg);border-radius:5px;padding:2px 6px;margin-top:2px}.feed-tag.ok{color:var(--ok);background:var(--ok-bg)}.feed-tag.warn{color:var(--warn);background:var(--warn-bg)}.feed-actions{display:flex;align-items:center;gap:10px;min-width:0;flex:1;justify-content:flex-end}.feed-actions code{background:var(--surface-2);border:1px solid var(--line);padding:7px 10px;border-radius:8px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:560px}.copy-btn{flex:none;border:1px solid var(--line);background:var(--surface);color:var(--text);border-radius:8px;padding:7px 12px;cursor:pointer;font-size:12px;font-weight:700}.copy-btn:hover{border-color:var(--primary);color:var(--primary)}.copy-btn.small{padding:5px 9px}.format{display:inline-block;color:var(--purple);background:var(--purple-bg);padding:2px 7px;border-radius:6px;font-size:11px;font-weight:700}
.features{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}.feature{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:20px;transition:transform .18s,border-color .18s}.feature:hover{transform:translateY(-3px);border-color:var(--primary)}.feature-icon{width:34px;height:34px;border-radius:10px;background:var(--primary-bg);color:var(--primary);display:grid;place-items:center;font-weight:900;margin-bottom:13px}.feature h3{font-size:15px;margin:0 0 6px}.feature p{font-size:12px;color:var(--muted);margin:0}
.flow{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}.flow-item{position:relative;background:var(--surface);border:1px solid var(--line);border-radius:13px;padding:18px 14px;text-align:center}.flow-item:not(:last-child)::after{content:"→";position:absolute;right:-11px;top:50%;transform:translateY(-50%);color:var(--muted);z-index:2;background:var(--bg);padding:0 2px}.flow-item b{display:block;color:var(--primary);margin-bottom:5px}.flow-item span{font-size:12px;color:var(--muted)}
.status-card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:22px}.status-bar{height:12px;border-radius:999px;overflow:hidden;display:flex;background:var(--surface-2);margin:14px 0 10px}.seg{display:flex;align-items:center;justify-content:center;color:#fff;font-size:10px;font-weight:800;min-width:2px}.seg.ok{background:var(--ok)}.seg.warn{background:var(--warn)}.seg.bad{background:var(--bad)}.seg.muted{background:var(--muted)}.status-legend{display:flex;gap:18px;flex-wrap:wrap;color:var(--muted);font-size:12px}.dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:5px}.dot.ok{background:var(--ok)}.dot.warn{background:var(--warn)}.dot.bad{background:var(--bad)}.dot.muted{background:var(--muted)}.status-toolbar{display:flex;align-items:center;justify-content:space-between;gap:14px;margin:24px 0 12px}.search{flex:1;max-width:360px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);border-radius:9px;padding:9px 12px;outline:none}.search:focus{border-color:var(--primary)}details{border:1px solid var(--line);border-radius:12px;margin-top:12px;background:var(--surface);overflow:hidden}summary{cursor:pointer;padding:15px 18px;font-weight:800;list-style:none;display:flex;align-items:center;justify-content:space-between}summary::-webkit-details-marker{display:none}summary::after{content:"+";color:var(--muted);font-size:18px}details[open] summary::after{content:"−"}details[open] summary{border-bottom:1px solid var(--line)}.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:12px}th,td{text-align:left;padding:10px 14px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-weight:700;background:var(--surface-2);white-space:nowrap}tr:last-child td{border-bottom:0}.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:800;white-space:nowrap}.badge.ok{color:var(--ok);background:var(--ok-bg)}.badge.warn{color:var(--warn);background:var(--warn-bg)}.badge.bad{color:var(--bad);background:var(--bad-bg)}.badge.muted{color:var(--muted);background:var(--surface-2)}.empty{color:var(--muted);text-align:center;padding:18px}.suggestion-list{list-style:none;margin:0;padding:14px 18px;display:flex;gap:10px;flex-wrap:wrap}.suggestion-list li{background:var(--surface-2);border-radius:8px;padding:7px 10px;display:flex;gap:10px;align-items:center}.suggestion-list span{color:var(--muted);font-size:11px}
.faq{display:grid;grid-template-columns:1fr 1fr;gap:12px}.faq details{margin:0}.faq summary{font-size:14px}.faq-body{padding:0 18px 18px;color:var(--muted);font-size:13px}.faq-body p{margin:0 0 8px}.faq-body p:last-child{margin:0}.faq-body code{color:var(--primary)}.notice{border:1px solid var(--warn);background:var(--warn-bg);color:var(--warn);border-radius:10px;padding:12px 14px;margin-top:12px;font-size:12px}
.home-preview{display:grid;grid-template-columns:1.15fr 1fr;gap:18px;align-items:stretch}.home-shot{position:relative;min-height:290px;border-radius:16px;background-size:cover;background-position:center;display:flex;align-items:center;gap:12px;padding:30px 22px;overflow:hidden;border:1px solid var(--line)}.home-badge{position:absolute;top:14px;left:16px;color:#dbe4ff;background:rgba(9,12,28,.6);border:1px solid rgba(255,255,255,.12);padding:5px 10px;border-radius:99px;font-size:11px;font-weight:700}.home-poster{width:92px;min-width:92px;height:138px;border-radius:9px;background:linear-gradient(160deg,#313a5e,#161c33);border:1px solid rgba(255,255,255,.1);box-shadow:0 12px 26px rgba(0,0,0,.38)}.home-notes{display:grid;gap:10px}.home-notes>div{border:1px solid var(--line);background:var(--surface);border-radius:12px;padding:13px 15px}.home-notes b{display:block;font-size:13px;margin-bottom:3px}.home-notes span{font-size:12px;color:var(--muted);line-height:1.55}
.footer{border-top:1px solid var(--line);padding:26px 0 40px;color:var(--muted);font-size:12px}.footer-inner{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}
@media(max-width:920px){.home-preview{grid-template-columns:1fr}.hero{grid-template-columns:1fr;padding-top:44px}.hero-panel{max-width:620px}.features{grid-template-columns:repeat(2,1fr)}.feed-row{align-items:flex-start;flex-direction:column}.feed-actions{width:100%;justify-content:flex-start}.feed-actions code{max-width:none;flex:1}.flow{grid-template-columns:repeat(3,1fr)}.flow-item:nth-child(3)::after{display:none}}
@media(max-width:680px){.wrap{width:min(100% - 28px,1160px)}.nav-links{display:none}.nav{gap:10px}.repo-btn span{display:none}.hero{padding-top:34px}.hero h1{letter-spacing:-.8px}.steps{grid-template-columns:1fr}.features{grid-template-columns:1fr 1fr;gap:10px}.feature{padding:16px}.flow{grid-template-columns:1fr 1fr}.flow-item::after{display:none}.faq{grid-template-columns:1fr}.section-head h2{font-size:22px}.tab-panel{padding:6px 12px}.feed-actions{flex-wrap:wrap}.feed-actions code{width:100%;flex:auto}.metric b{font-size:21px}.status-toolbar{align-items:stretch;flex-direction:column}.search{max-width:none}.footer-inner{flex-direction:column}}
</style>
</head>
<body>
<header class="site-header">
  <div class="wrap nav">
    <a class="brand" href="#top"><span class="brand-mark">TV</span><span>TVBox 订阅聚合器</span></a>
    <nav class="nav-links">
      <a href="#start">快速开始</a><a href="#feeds">订阅地址</a><a href="#features">功能</a><a href="#status">状态</a><a href="#faq">常见问题</a>
    </nav>
    <div class="nav-actions">
      <button class="icon-btn" type="button" data-theme-toggle aria-label="切换主题">主题</button>
      {{repo_button}}
    </div>
  </div>
</header>

<main id="top" class="wrap">
  <div class="hero">
    <div class="hero-copy">
      <span class="eyebrow">TVBox / 影视仓 / FongMi 通用</span>
      <h1>一个地址，<br><span>搞定 TVBox。</span></h1>
      <p>聚合 GitHub 高星项目的公开视频接口，每日自动探活、去重、分类。多仓聚合、地址固定，配一次即可长期使用。</p>
      <div class="hero-actions">
        <button class="btn primary" type="button" data-copy="{{multi_cdn_url}}">复制多仓配置地址</button>
        <a class="btn ghost" href="#feeds">查看全部订阅</a>
      </div>
      <div class="hero-tags"><span>播放实拉 · 三档订阅 · 漏跑补刷</span><span>CDN 优先选路</span><span>发布前 20 项门禁</span><span>内置直播</span></div>
    </div>
    <aside class="hero-panel" aria-label="实时状态">
      <div class="panel-head"><span class="panel-title">实时运行状态</span><span class="live-pill"><i></i>自动巡检</span></div>
      <div class="metric-grid">
        <div class="metric"><b>{{up_ok}} / {{up_total}}</b><span>上游配置可用</span></div>
        <div class="metric"><b>{{if_ok}} / {{if_total}}</b><span>视频接口可用</span></div>
        <div class="metric"><b>{{site_count}}</b><span>订阅内置站点</span></div>
        <div class="metric"><b>{{live_count}}</b><span>直播频道</span></div>
      </div>
      <div class="panel-foot"><span title="UTC {{updated}}">更新：{{updated_display}}</span><span>播放实拉 {{play_ok}}/{{site_count}}</span><span>门禁 {{gate_passed}} / {{gate_total}}</span></div>
    </aside>
  </div>

  <section id="start">
    <div class="section-head"><div><div class="section-kicker">Quick start</div><h2>三步开始使用</h2><p>不需要注册，不需要额外配置。</p></div></div>
    <div class="steps">
      <div class="step"><div class="step-no">1</div><h3>复制订阅地址</h3><p>推荐使用「多仓聚合」，一次加载全部有效上游。点击上方按钮即可复制。</p></div>
      <div class="step"><div class="step-no">2</div><h3>粘贴到配置地址</h3><p>打开 TVBox / 影视仓 / FongMi，进入「设置 → 配置地址」，粘贴并保存。</p></div>
      <div class="step"><div class="step-no">3</div><h3>打开即用</h3><p>点播与直播均已内置。之后每天自动更新，地址不用再改。</p></div>
    </div>
  </section>

  <section id="feeds">
    <div class="section-head"><div><div class="section-kicker">Subscription</div><h2>订阅地址</h2><p>按用途选择，所有地址固定不变。</p></div></div>
    <div class="feed-shell">
      <div class="tabs" role="tablist">
        <button class="tab active" type="button" data-tab="config" role="tab">配置地址</button>
        <button class="tab" type="button" data-tab="live" role="tab">直播地址</button>
        <button class="tab" type="button" data-tab="upstream" role="tab">上游分发</button>
      </div>
      <div class="tab-panel active" id="tab-config" role="tabpanel">
        {{config_rows}}
        <div class="notice">CDN 地址国内可达性更好；raw 地址无缓存、更新即时。遇到 CDN 缓存延迟时，可临时换用 raw。</div>
      </div>
      <div class="tab-panel" id="tab-live" role="tabpanel">
        {{live_feed_rows}}
        <div class="notice"><b>「直播地址」栏只填 M3U / TXT。</b>不要把 <code>live.json</code> 填进去，它会导致 FongMi 分组全空；<code>live.json</code> 只用于单仓配置的 <code>lives</code> 字段。切换地址后请清缓存或重启 App。</div>
      </div>
      <div class="tab-panel" id="tab-upstream" role="tabpanel">
        <div class="table-wrap"><table><thead><tr><th>填进哪一栏</th><th>格式 / 说明</th><th>地址</th><th></th></tr></thead><tbody>{{upstream_rows}}</tbody></table></div>
        <div class="notice"><code>upstream.json</code> 是给其他聚合器读取的索引文件，<b>不是 TVBox 配置</b>，不要填进「配置地址」。</div>
      </div>
    </div>
  </section>

  <section id="features">
    <div class="section-head"><div><div class="section-kicker">Features</div><h2>为什么用它</h2><p>从发现、探活到发布，每一步都有保护。</p></div></div>
    <div class="features">
      <div class="feature"><div class="feature-icon">1</div><h3>多仓聚合</h3><p>全量、精选、单仓、快速四种订阅，按需选择。</p></div>
      <div class="feature"><div class="feature-icon">2</div><h3>每日探活</h3><p>真实 CMS 请求验证，失效接口自动剔除。</p></div>
      <div class="feature"><div class="feature-icon">3</div><h3>CDN 选路</h3><p>逐源实测 raw 与镜像，优先选择可用线路。</p></div>
      <div class="feature"><div class="feature-icon">4</div><h3>直播净化</h3><p>去掉时间戳伪分组，主力央视频道置顶。</p></div>
      <div class="feature"><div class="feature-icon">5</div><h3>20 项门禁</h3><p>发布前硬校验，坏配置不会推送给客户端。</p></div>
      <div class="feature"><div class="feature-icon">6</div><h3>自动发现</h3><p>按 star 排名持续发现新的高星上游仓库。</p></div>
      <div class="feature"><div class="feature-icon">7</div><h3>快照回退</h3><p>临时抓取失败沿用上次成功配置，不突然消失。</p></div>
      <div class="feature"><div class="feature-icon">8</div><h3>历史追溯</h3><p>记录连续失败与域名建议，方便定位坏源。</p></div>
    </div>
  </section>

  <section id="home-ui">
    <div class="section-head"><div><div class="section-kicker">Home screen</div><h2>首屏体验</h2><p>壁纸、Logo、海报样式与首页站点都写进订阅，导入即生效。</p></div></div>
    <div class="home-preview">
      <div class="home-shot" style="background-image:url('{{wallpaper_url}}')">
        <span class="home-badge">TVBox 首屏预览</span>
        <div class="home-poster"></div><div class="home-poster"></div><div class="home-poster"></div><div class="home-poster"></div>
      </div>
      <div class="home-notes">
        <div><b>专属壁纸 + Logo</b><span>深色渐变壁纸随订阅自动加载，无需额外安装主题。</span></div>
        <div><b>首页站点优选</b><span>播放实拉可播、延迟低的源排第一位，打开即见内容。</span></div>
        <div><b>海报样式统一</b><span>rect / 0.75 竖版海报，适配资源站的封面比例。</span></div>
        <div><b>换源按钮修复</b><span>补齐 FongMi 认识的 changeable 字段，换源不再失效。</span></div>
      </div>
    </div>
    <div class="notice">换地址后请清空 App 缓存或强制重启，否则首屏仍读取旧配置。</div>
  </section>

  <section>
    <div class="section-head"><div><div class="section-kicker">How it works</div><h2>工作原理</h2><p>一条全自动流水线：接口探活、播放地址实拉抽查、综合排位后输出精选 / 全量 / 极速三档；每天北京时间 08:17 / 20:17 双时巡检，漏跑自动补刷。</p></div></div>
    <div class="flow">
      <div class="flow-item"><b>01 发现</b><span>搜索高星仓库</span></div>
      <div class="flow-item"><b>02 采集</b><span>拉取有效配置</span></div>
      <div class="flow-item"><b>03 探活</b><span>验证真实接口</span></div>
      <div class="flow-item"><b>04 去重</b><span>规范化并按延迟排序</span></div>
      <div class="flow-item"><b>05 发布</b><span>门禁通过后原子写入</span></div>
    </div>
  </section>

  <section id="status">
    <div class="section-head"><div><div class="section-kicker">Live status</div><h2>状态明细</h2><p>数据来自最近一次自动巡检。</p></div></div>
    <div class="status-card">
      {{status_bar}}
      <div class="status-toolbar"><input class="search" id="status-search" type="search" placeholder="搜索上游名称、接口地址或分组…"><span class="feed-desc">CDN 选路覆盖率 {{cdn_ratio}}%</span></div>
      <div id="status-details">
        <details open><summary>上游配置状态（{{up_total}}）</summary><div class="table-wrap"><table><thead><tr><th>名称</th><th>状态</th><th>延迟</th><th>线路</th><th>实际地址</th></tr></thead><tbody>{{upstream_table_rows}}</tbody></table></div></details>
        <details><summary>可用视频接口（{{site_count}}，前 300 条）</summary><div class="table-wrap"><table><thead><tr><th>名称</th><th>分类</th><th>延迟</th><th>条数</th><th>可搜</th><th>播放</th><th>API</th></tr></thead><tbody>{{site_table_rows}}</tbody></table></div></details>
        <details><summary>直播源选路</summary><div class="table-wrap"><table><thead><tr><th>名称</th><th>状态</th><th>频道数</th><th>线路</th><th>实际地址</th></tr></thead><tbody>{{live_table_rows}}</tbody></table></div></details>
        <details><summary>连续失败接口</summary><div class="table-wrap"><table><thead><tr><th>名称</th><th>状态</th><th>连续次数</th><th>API</th></tr></thead><tbody>{{fail_table_rows}}</tbody></table></div></details>
        <details><summary>失败域名建议</summary>{{suggestion_list}}</details>
      </div>
    </div>
  </section>

  <section id="faq">
    <div class="section-head"><div><div class="section-kicker">FAQ</div><h2>常见问题</h2><p>遇到问题先看这里。</p></div></div>
    <div class="faq">
      <details open><summary>导入后没有内容怎么办？</summary><div class="faq-body"><p>先确认地址填在「配置地址」而不是「直播地址」。切换配置后清缓存或重启 App；CDN 有缓存时，可换 raw 地址验证。</p></div></details>
      <details open><summary>如何使用 4K 网盘源（阿里 / 夸克 / UC）？</summary><div class="faq-body"><p>改用「网盘增强」档 <code>tvbox-pan.json</code>：切到首页<b>第 2 位「🦁牛虎 ┃ 配置中心」</b>，用手机对应网盘客户端扫码登录授权一次即可全盘通用；下方夸克 / UC / 阿里 / 百度 / 迅雷入口随后可直接观看自己的网盘内容。第 1 位仍是免登在线源。授权凭证只存在你自己的设备上，本项目不收集 token。</p></div></details>
      <details open><summary>直播频道列表为空？</summary><div class="faq-body"><p>「直播地址」只填 M3U / TXT，<b>不要填 live.json</b>。可先用极简源 <code>live-mini.m3u</code> 排障，再换完整源。</p></div></details>
      <details><summary>CDN 和 raw 有什么区别？</summary><div class="faq-body"><p>CDN 国内可达性更好，但有 10–30 分钟缓存；raw 无缓存、更新即时，部分地区可能访问较慢。日常推荐 CDN。</p></div></details>
      <details><summary>导入后首屏慢、搜索卡、播放失败怎么办？</summary><div class="faq-body"><p>优先用「单仓精选」或「单仓极速」：站点越多，TVBox 打开分类时并发请求越多，首屏越慢。本订阅已把 quickSearch 只开放给综合排位前 12 名，避免输入关键词时并发拉全部源；想覆盖更多冷门资源再换「单仓全量」或「多仓聚合」。播放失败多为源站播放地址失效，流水线会实拉抽查并把明确失效的源降权，但第三方资源站随时变化，可在站点列表里换源重试。</p></div></details>
      <details><summary>导入后壁纸或首屏样式没变化？</summary><div class="faq-body"><p>壁纸与 Logo 写在订阅顶层，换地址后需清空缓存或强制重启 App 才会重新加载。少数客户端不支持壁纸字段，会沿用自带主题，不影响点播与直播。</p></div></details>
      <details><summary>多久更新一次？</summary><div class="faq-body"><p>每天北京时间 08:17 与 20:17 各巡检一次（均避开 GitHub 整点调度高峰），当天已刷新则自动跳过，保证每天最多刷新一次；另有每日自检，漏跑会补刷。推送配置或脚本变更时也会触发更新，订阅地址始终不变。</p></div></details>
      <details><summary>如何自己部署？</summary><div class="faq-body"><p>Fork 仓库 → 启用 Actions → 手动运行一次 → 开启 GitHub Pages。脚本会根据你的仓库自动生成地址，无需改代码。</p></div></details>
      <details><summary>如何把自己变成上游？</summary><div class="faq-body"><p>把「上游分发」里的单仓或多仓地址提供给其他人或其他聚合器即可。机器可读的索引地址是 <code>upstream.json</code>。</p></div></details>
    </div>
  </section>
</main>

<footer class="footer"><div class="wrap footer-inner"><span>TVBox 订阅聚合器 · 最近更新 {{updated_display}}</span><span>仅整理公开配置与接口索引，不存储、不分发音视频内容。</span></div></footer>
<script>
(function(){
  var root=document.documentElement;
  var toggle=document.querySelector('[data-theme-toggle]');
  if(toggle){toggle.addEventListener('click',function(){
    root.dataset.theme=root.dataset.theme==='light'?'dark':'light';
    try{localStorage.setItem('tvbox-theme',root.dataset.theme)}catch(e){}
  });}
  function fallbackCopy(text){
    var ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';
    document.body.appendChild(ta);ta.select();try{document.execCommand('copy')}catch(e){}document.body.removeChild(ta);
  }
  document.addEventListener('click',function(e){
    var btn=e.target.closest('[data-copy]');if(!btn)return;
    var text=btn.getAttribute('data-copy')||'';
    function done(){var old=btn.textContent;btn.textContent='已复制';setTimeout(function(){btn.textContent=old},1600);}
    if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(text).then(done).catch(function(){fallbackCopy(text);done();});}
    else{fallbackCopy(text);done();}
  });
  var tabs=document.querySelectorAll('.tab');
  tabs.forEach(function(btn){btn.addEventListener('click',function(){
    var target=btn.getAttribute('data-tab');
    tabs.forEach(function(b){b.classList.toggle('active',b===btn);});
    document.querySelectorAll('.tab-panel').forEach(function(p){p.classList.toggle('active',p.id==='tab-'+target);});
  });});
  var search=document.getElementById('status-search');
  if(search){search.addEventListener('input',function(){
    var q=this.value.trim().toLowerCase();
    document.querySelectorAll('#status-details tbody tr[data-search]').forEach(function(tr){
      tr.style.display=(q&&tr.getAttribute('data-search').indexOf(q)===-1)?'none':'';
    });
  });}
})();
</script>
</body>
</html>
"""


def _render(template, mapping):
    """用 {{KEY}} 占位符替换，避免 CSS/JS 中的 % 和 {} 被格式化误伤。"""
    for key, value in mapping.items():
        template = template.replace("{{%s}}" % key, str(value))
    return template


CN_TZ = dt.timezone(dt.timedelta(hours=8))


def beijing_time(updated):
    """把流水线写入的 UTC 时间转成北京时间显示，避免国内用户把 UTC 日期误读成「昨天」。

    返回 (本地时间串, 是否成功转换)。支持带秒/不带秒两种格式；
    无法解析时原样返回，页面不标注「北京时间」。
    """
    text = (updated or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S UTC", "%Y-%m-%d %H:%M UTC"):
        try:
            utc = dt.datetime.strptime(text, fmt).replace(tzinfo=dt.timezone.utc)
            return utc.astimezone(CN_TZ).strftime("%Y-%m-%d %H:%M"), True
        except ValueError:
            continue
    return text, False


def main():
    status = load("status.json", {"summary": {}, "upstreams": {}, "status_counts": {}})
    healthy = load("healthy.json", {"sites": []})
    card = load("upstream.json", {})
    if not isinstance(card, dict):
        card = {}
    s = status.get("summary", {})
    upstreams = status.get("upstreams", {})
    sites = healthy.get("sites", [])
    updated = status.get("updated", dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"))
    updated_local, converted = beijing_time(updated)
    updated_display = "%s（北京时间）" % updated_local if converted else updated_local

    slug, branch = repo_slug(), repo_branch()
    urls = repo_urls(slug, branch)
    if urls:
        cdn_base = "https://cdn.jsdelivr.net/gh/%s@%s/output/" % (slug, branch)
        multi_cdn_url, multi_url = urls["multi_cdn"], urls["multi"]
        manual_cdn_url, manual_url = urls["manual_cdn"], urls["multi_manual"]
        # 主推荐走无缓存历史的固定别名；urls["tvbox"] 仍保留供其他引用使用
        tvbox_url = cdn_base + "tvbox-current.json"
        compat_url = cdn_base + "tvbox-compat.json"
        pan_url = cdn_base + "tvbox-pan.json"
        fast_url = urls["fast"]
        live_json_url = cdn_base + "live.json"
        full_url = cdn_base + "tvbox-full.json"
        wallpaper_url = cdn_base.replace("/output/", "/assets/") + "wallpaper.jpg"
        repo_url = "https://github.com/%s" % slug
        repo_button = '<a class="repo-btn" href="%s" target="_blank" rel="noopener">GitHub <span>%s</span></a>' % (
            esc(repo_url), esc(slug))
    else:
        cdn_base = ""
        multi_cdn_url = multi_url = manual_cdn_url = manual_url = "未检测到仓库地址"
        tvbox_url = fast_url = live_json_url = full_url = "未检测到仓库地址"
        compat_url = pan_url = "未检测到仓库地址"
        wallpaper_url = ""
        repo_url = ""
        repo_button = ""

    live_m3u_url = cdn_base + "live.m3u"
    live_mini_m3u_url = cdn_base + "live-mini.m3u"
    live_txt_url = cdn_base + "live.txt"
    live_mini_txt_url = cdn_base + "live-mini.txt"
    upstream_card_url = cdn_base + "upstream.json"

    config_rows = "".join([
        _feed_row("单仓精选（推荐）", "综合排位前 24 名，首屏快、搜索不卡，内置直播",
                  tvbox_url, "推荐", "ok"),
        _feed_row("单仓极速", "综合排位前 12 名，打开最快", fast_url, "最快", "ok"),
        _feed_row("单仓兼容（老设备）", "剔除诊断字段与外链资源，兼容旧内核 / SSL 报错", compat_url),
        _feed_row("网盘增强（配置中心）", "第2位配置中心，扫码授权阿里/夸克/UC 网盘源", pan_url, "网盘"),
        _feed_row("单仓全量", "全部探活站点，资源最全但首屏较慢", full_url, "全量"),
        _feed_row("多仓聚合", "一次加载全部上游，站点多、首屏较慢", multi_cdn_url),
        _feed_row("多仓聚合 · raw", "实时无缓存，更新即时", multi_url),
        _feed_row("多仓精选", "仅手录稳定源，集合不漂移", manual_cdn_url, "稳定", "ok"),
        _feed_row("多仓精选 · raw", "精选集合的 raw 版本", manual_url),
    ])
    live_feed_rows = "".join([
        _feed_row("M3U 直播源", "带 group-title，FongMi / 影视仓首选", live_m3u_url, "推荐", "ok"),
        _feed_row("极简 M3U", "约 5 KB / 40 频道，排障首选", live_mini_m3u_url, "排障", "warn"),
        _feed_row("TXT 直播源", "#genre# 分组格式", live_txt_url),
        _feed_row("极简 TXT", "约 3.4 KB / 40 频道", live_mini_txt_url),
    ])
    feeds = card.get("feeds", {}) if isinstance(card.get("feeds", {}), dict) else {}
    upstream_rows = _upstream_feed_rows(feeds, upstream_card_url)

    card_stats = card.get("stats", {}) if isinstance(card.get("stats", {}), dict) else {}
    live_count = card_stats.get("live_channels", 0)
    site_count = healthy.get("total", len(sites))
    gate = status.get("gatekeeper", {})
    gate_passed = gate.get("passed", 0)
    gate_total = gate.get("total", 0)
    cdn_ratio = int(round(status.get("mirror_stats", {}).get("cdn_ratio", 0) * 100))
    play_ok = status.get("playback", {}).get("ok", 0)

    page = _render(PAGE_TEMPLATE, {
        "updated": esc(updated), "updated_display": esc(updated_display),
        "repo_button": repo_button,
        "multi_cdn_url": esc(multi_cdn_url), "multi_url": esc(multi_url),
        "manual_cdn_url": esc(manual_cdn_url), "manual_url": esc(manual_url),
        "tvbox_url": esc(tvbox_url), "fast_url": esc(fast_url),
        "full_url": esc(full_url), "live_json_url": esc(live_json_url),
        "wallpaper_url": esc(wallpaper_url),
        "play_ok": play_ok,
        "up_ok": s.get("upstream_ok", 0), "up_total": s.get("upstream_total", 0),
        "if_ok": s.get("interfaces_ok", 0), "if_total": s.get("interfaces_total", 0),
        "site_count": site_count, "live_count": live_count,
        "gate_passed": gate_passed, "gate_total": gate_total,
        "cdn_ratio": cdn_ratio,
        "config_rows": config_rows, "live_feed_rows": live_feed_rows,
        "upstream_rows": upstream_rows,
        "status_bar": _status_bar(status.get("status_counts", {})),
        "upstream_table_rows": _upstream_rows(upstreams),
        "site_table_rows": _site_rows(sites),
        "live_table_rows": _live_rows(status.get("live_status", {})),
        "fail_table_rows": _fail_rows(status.get("fail_streaks", [])),
        "suggestion_list": _suggestion_list(status.get("blacklist_suggestions", [])),
    })

    up_ok = s.get("upstream_ok", 0)
    up_total = s.get("upstream_total", 0)
    if_ok = s.get("interfaces_ok", 0)
    shield = {
        "schemaVersion": 1,
        "label": "订阅状态",
        "message": "%d/%d 源 · %d 接口" % (up_ok, up_total, if_ok),
        "color": "brightgreen" if up_total and up_ok >= up_total * 0.8 else
                 ("orange" if up_total and up_ok >= up_total * 0.5 else "red"),
    }
    shield_path = os.path.join(OUT, "shield.json")
    with open(shield_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(shield, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("written:", os.path.relpath(shield_path, ROOT))

    for path in (os.path.join(OUT, "index.html"), os.path.join(ROOT, "index.html")):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(page)
        print("written:", os.path.relpath(path, ROOT))


if __name__ == "__main__":
    main()
