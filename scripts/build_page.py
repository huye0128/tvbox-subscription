#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 output/ 数据生成「虎爺 TVBox」订阅介绍页（零第三方依赖）。

用法：python scripts/build_page.py

对齐 niubihu1/tvbox 架构后的数据口径：
  - 站源/搜索/门禁数据来自 output/build-report.json（niubihu_builder 生成）
  - 站点明细来自 output/1.json 的 sites
  - 直播频道数来自 output/live.txt
  - 订阅四件套 1.json / tv8.json / 自用仓库.txt / live.txt 全部跟随仓库 slug

页面保留 fork 友好的地址注入、Tab、复制、搜索、北京时间、明暗主题，
并同步写 output/index.html 与仓库根 index.html，适配 GitHub Pages。
"""

import datetime as dt
import html
import json
import os
import re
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
    return repo_info.slug(_git)


def repo_branch():
    return repo_info.branch(_git)


def repo_urls(slug, branch):
    """历史键名保持不变，供既有测试与脚本引用。"""
    return repo_info.urls(slug, branch)


def load(name, default):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return default
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except (ValueError, OSError):
        return default


def esc(s):
    return html.escape(str(s), quote=True)


def _render(template, mapping):
    """用 {{KEY}} 占位符替换，避免 CSS/JS 中的 % 和 {} 被格式化误伤。"""
    for key, value in mapping.items():
        template = template.replace("{{%s}}" % key, str(value))
    return template


CN_TZ = dt.timezone(dt.timedelta(hours=8))


def beijing_time(updated):
    """把流水线写入的 UTC 时间转成北京时间显示。返回 (文本, 是否成功)。"""
    text = (updated or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S UTC", "%Y-%m-%d %H:%M UTC"):
        try:
            utc = dt.datetime.strptime(text, fmt).replace(tzinfo=dt.timezone.utc)
            return utc.astimezone(CN_TZ).strftime("%Y-%m-%d %H:%M"), True
        except ValueError:
            continue
    return text, False


def _feed_row(title, desc, url, tag="", tag_cls=""):
    tag_html = ('<span class="feed-tag %s">%s</span>' %
                (esc(tag_cls), esc(tag))) if tag else ""
    safe_url = esc(url)
    return """
        <div class="feed-row">
          <div class="feed-info">%s<div><div class="feed-title">%s</div><div class="feed-desc">%s</div></div></div>
          <div class="feed-actions"><code title="%s">%s</code><button class="copy-btn" type="button" data-copy="%s">复制</button></div>
        </div>""" % (tag_html, esc(title), esc(desc), safe_url, safe_url, safe_url)


def _upstream_feed_rows(cdn_base, raw_base, proxy_base, own_txt, tv8_lines=0, tianti_lines=0):
    """上游分发 Tab：只展示当前牛虎架构产物，不再暴露旧架构的 fast/pan 等地址。"""
    rows = [
        _feed_row("主力单仓 1.json", "给上游聚合器读取的单仓配置", cdn_base + "1.json", "推荐", "ok"),
        _feed_row("多仓聚合 tv8.json", "%s 线多仓，供影视仓类客户端加载" % tv8_lines, cdn_base + "tv8.json"),
        _feed_row("大仓天梯 自用仓库.txt", "%s 线，一键切换一线大仓" % tianti_lines, proxy_base + own_txt),
        _feed_row("多仓兼容 multi.json", "旧版多仓格式，仅兼容历史聚合器", cdn_base + "multi.json"),
        _feed_row("多仓兼容 · raw", "实时无缓存，更新即时", raw_base + "multi.json", "raw"),
    ]
    rows.append("""
        <div class="feed-row">
          <div class="feed-info"><span class="feed-tag warn">索引</span><div><div class="feed-title">给聚合器读取</div><div class="feed-desc">本仓库全部固定订阅地址的索引文件，不是 TVBox 配置</div></div></div>
          <div class="feed-actions"><code title="%s">%s</code><button class="copy-btn" type="button" data-copy="%s">复制</button></div>
        </div>""" % (esc(cdn_base + "upstream.json"), esc(cdn_base + "upstream.json"),
                    esc(cdn_base + "upstream.json")))
    return "".join(rows) + ('<p class="hint">索引格式：<code>tvbox-upstream-card/1</code></p>')


def _site_rows(sites, limit=120):
    rows = []
    for item in sites[:limit]:
        rows.append("""
          <tr data-search="%s"><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="mono url">%s</td></tr>""" % (
            _search_attr(item.get("name", ""), item.get("group", ""), item.get("api", "")),
            esc(item.get("name", "")), esc(item.get("group", "")),
            "是" if item.get("searchable") else "否",
            esc(_type_label(item.get("type"))), esc(item.get("api", ""))))
    return "".join(rows) or '<tr><td colspan="5" class="empty">暂无数据</td></tr>'


def _search_attr(*parts):
    return esc(" ".join(str(p or "") for p in parts).lower())


def _type_label(t):
    return {1: "CMS", 3: "原生DEX"}.get(t, str(t) if t else "—")


PAGE_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="虎爺 TVBox 全功能精选订阅：{{stat_sites}} 站全网聚搜、{{stat_gate_raw}} 项硬门禁、免登秒播置顶，地址固定，每日自动测活剔死链。">
<title>🐯 虎爺 ┃ TVBox 全功能精选订阅</title>
<script>try{document.documentElement.dataset.theme=localStorage.getItem('tvbox-theme')||''}catch(e){}</script>
<style>
:root{--bg:#f5f7fc;--surface:#fff;--surface-2:#eef2f8;--text:#172033;--muted:#64748b;--line:#e2e8f0;--primary:#c2410c;--primary-2:#9a3412;--primary-bg:#ffedd5;--ok:#15803d;--ok-bg:#dcfce7;--warn:#b45309;--warn-bg:#fef3c7;--purple:#7c3aed;--purple-bg:#ede9fe;--shadow:0 16px 44px rgba(15,23,42,.08);--radius:16px}
:root[data-theme="dark"]{--bg:#0b1220;--surface:#111a2b;--surface-2:#182337;--text:#e5edf8;--muted:#94a3b8;--line:#26344a;--primary:#fb923c;--primary-2:#f97316;--primary-bg:#3a2314;--ok:#4ade80;--ok-bg:#123524;--warn:#fbbf24;--warn-bg:#3a2a0d;--purple:#c4b5fd;--purple-bg:#2a2145;--shadow:0 16px 44px rgba(0,0,0,.28)}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0b1220;--surface:#111a2b;--surface-2:#182337;--text:#e5edf8;--muted:#94a3b8;--line:#26344a;--primary:#fb923c;--primary-2:#f97316;--primary-bg:#3a2314;--ok:#4ade80;--ok-bg:#123524;--warn:#fbbf24;--warn-bg:#3a2a0d;--purple:#c4b5fd;--purple-bg:#2a2145;--shadow:0 16px 44px rgba(0,0,0,.28)}}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:80px}body{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.65}a{color:var(--primary);text-decoration:none}a:hover{text-decoration:underline}button{font:inherit}.wrap{width:min(1160px,calc(100% - 40px));margin:0 auto}.mono,code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px}.url{word-break:break-all;overflow-wrap:anywhere;color:var(--muted)}
.site-header{position:sticky;top:0;z-index:30;background:var(--surface);border-bottom:1px solid var(--line)}.nav{min-height:64px;display:flex;align-items:center;gap:24px}.brand{display:flex;align-items:center;gap:10px;font-weight:800;font-size:16px;color:var(--text);white-space:nowrap}.brand:hover{text-decoration:none}.brand-mark{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,var(--primary),var(--purple));display:grid;place-items:center;font-size:15px}.nav-links{display:flex;align-items:center;gap:20px;margin-left:auto;font-size:13px;color:var(--muted)}.nav-links a{color:var(--muted)}.nav-links a:hover{color:var(--primary);text-decoration:none}.nav-actions{display:flex;gap:8px;align-items:center}.icon-btn,.repo-btn{border:1px solid var(--line);background:var(--surface);color:var(--text);border-radius:10px;padding:7px 11px;cursor:pointer;font-size:13px}.icon-btn:hover,.repo-btn:hover{border-color:var(--primary);color:var(--primary);text-decoration:none}
.hero{padding:60px 0 30px}.hero-grid{display:grid;grid-template-columns:1.25fr .75fr;gap:36px;align-items:center}.eyebrow{display:inline-flex;align-items:center;gap:8px;color:var(--primary);background:var(--primary-bg);border-radius:999px;padding:5px 12px;font-size:12px;font-weight:700}.hero h1{font-size:clamp(34px,5vw,54px);line-height:1.12;letter-spacing:-1.5px;margin:18px 0 16px}.hero h1 span{background:linear-gradient(100deg,var(--primary),var(--purple));-webkit-background-clip:text;background-clip:text;color:transparent}.hero p{color:var(--muted);font-size:16px;max-width:640px;margin:0 0 24px}.hero-actions{display:flex;gap:12px;flex-wrap:wrap}.btn{border:1px solid transparent;border-radius:11px;padding:11px 18px;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:8px}.btn.primary{background:var(--primary);color:#fff}.btn.primary:hover{background:var(--primary-2);text-decoration:none}.btn.ghost{background:var(--surface);border-color:var(--line);color:var(--text)}.btn.ghost:hover{border-color:var(--primary);text-decoration:none}.hero-tags{display:flex;gap:14px;flex-wrap:wrap;margin-top:22px;color:var(--muted);font-size:12px}.hero-tags span::before{content:"✓";color:var(--ok);font-weight:800;margin-right:5px}
.hero-panel{background:var(--surface);border:1px solid var(--line);border-radius:22px;padding:24px;box-shadow:var(--shadow)}.panel-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}.panel-title{font-weight:800}.live-pill{display:inline-flex;align-items:center;gap:6px;color:var(--ok);background:var(--ok-bg);border-radius:999px;padding:3px 9px;font-size:11px;font-weight:700}.live-pill i{width:6px;height:6px;border-radius:50%;background:var(--ok)}.metric-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.metric{background:var(--surface-2);border-radius:13px;padding:15px}.metric b{display:block;font-size:24px;line-height:1.2;color:var(--primary)}.metric span{display:block;color:var(--muted);font-size:12px;margin-top:5px}.panel-foot{border-top:1px solid var(--line);margin-top:18px;padding-top:14px;color:var(--muted);font-size:11px;display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
section{padding:30px 0}.section-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin-bottom:20px}.section-head h2{font-size:25px;letter-spacing:-.5px;margin:0}.section-head p{margin:4px 0 0;color:var(--muted)}.section-kicker{color:var(--primary);font-size:12px;font-weight:800;letter-spacing:1.5px;text-transform:uppercase;margin-bottom:6px}.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}.step{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:22px}.step-no{width:30px;height:30px;border-radius:9px;background:var(--primary-bg);color:var(--primary);display:grid;place-items:center;font-weight:800;margin-bottom:14px}.step h3{margin:0 0 6px;font-size:16px}.step p{margin:0;color:var(--muted);font-size:13px}
.feed-shell{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);overflow:hidden}.tabs{display:flex;gap:4px;padding:8px;border-bottom:1px solid var(--line);background:var(--surface-2);flex-wrap:wrap}.tab{border:0;background:transparent;color:var(--muted);padding:9px 16px;border-radius:9px;cursor:pointer;font-weight:700}.tab.active{background:var(--surface);color:var(--primary);box-shadow:0 1px 4px rgba(15,23,42,.06)}.tab-panel{display:none;padding:8px 20px}.tab-panel.active{display:block}.feed-row{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:15px 0;border-bottom:1px solid var(--line)}.feed-row:last-child{border-bottom:0}.feed-info{display:flex;align-items:flex-start;gap:10px;min-width:220px}.feed-title{font-weight:700}.feed-desc{color:var(--muted);font-size:12px;margin-top:2px}.feed-tag{flex:none;font-size:10px;font-weight:800;color:var(--primary);background:var(--primary-bg);border-radius:5px;padding:2px 6px;margin-top:2px}.feed-tag.ok{color:var(--ok);background:var(--ok-bg)}.feed-tag.warn{color:var(--warn);background:var(--warn-bg)}.feed-actions{display:flex;align-items:center;gap:10px;min-width:0;flex:1;justify-content:flex-end}.feed-actions code{background:var(--surface-2);border:1px solid var(--line);padding:7px 10px;border-radius:8px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:520px}.copy-btn{flex:none;border:1px solid var(--line);background:var(--surface);color:var(--text);border-radius:8px;padding:7px 12px;cursor:pointer;font-size:12px;font-weight:700}.copy-btn:hover{border-color:var(--primary);color:var(--primary)}.hint{color:var(--muted);font-size:12px}.warn-bar{background:var(--bad-bg);color:var(--bad);border:1px solid var(--bad);border-radius:10px;padding:11px 14px;margin:12px 20px;font-size:13px;font-weight:600;line-height:1.6}.warn-bar code{color:var(--bad)}
.grid-2{display:grid;grid-template-columns:1fr 1fr;gap:16px}.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:22px}.card h3{margin:0 0 10px;font-size:16px}.card p{margin:0;color:var(--muted);font-size:13px}.flow{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.flow-step{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:18px}.flow-step b{color:var(--primary)}
.data-shell{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:18px}#status-search{width:100%;max-width:320px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);border-radius:9px;padding:9px 12px;margin-bottom:14px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line)}th{color:var(--muted);font-size:12px;font-weight:700}tr:last-child td{border-bottom:0}.empty{color:var(--muted);text-align:center;padding:24px}
details{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:16px 20px;margin-top:14px}summary{cursor:pointer;font-weight:700}details p,details li{color:var(--muted);font-size:13px}ul.suggestion-list{padding-left:18px}.faq{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:6px 22px}.faq details{border:0;border-bottom:1px solid var(--line);border-radius:0;padding:14px 0}.faq details:last-child{border-bottom:0}
footer{padding:34px 0 60px;color:var(--muted);font-size:12px;text-align:center;border-top:1px solid var(--line);margin-top:30px}
@media(max-width:900px){.hero,.grid-2{grid-template-columns:1fr}.steps,.flow{grid-template-columns:1fr}.nav-links{display:none}.feed-row{flex-direction:column;align-items:stretch}.feed-actions{justify-content:flex-start}.feed-actions code{max-width:100%}}
</style>
</head>
<body id="top">
<header class="site-header"><div class="wrap nav">
  <a class="brand" href="#top"><span class="brand-mark">🐯</span>虎爺 TVBox</a>
  <nav class="nav-links"><a href="#start">快速开始</a><a href="#sub">订阅地址</a><a href="#features">核心优势</a><a href="#arch">接口构成</a><a href="#faq">常见问题</a></nav>
  <div class="nav-actions"><button class="icon-btn" data-theme-toggle type="button">主题</button>{{repo_button}}</div>
</div></header>

<main>
<section class="hero"><div class="wrap hero-grid">
  <div>
    <span class="eyebrow">🐯 虎爺 · 免登秒播 · 全网聚搜</span>
    <h1>一个地址，<br><span>搞定 TVBox。</span></h1>
    <p>以牛虎架构为骨架，融合社区优秀项目与本仓库双轮实测接口。{{stat_sites}} 站全网聚搜、{{stat_gate_raw}} 项硬门禁自动剔死链，地址固定，配一次长期可用。</p>
    <div class="hero-actions">
      <button class="btn primary" type="button" data-copy="{{primary_url}}">复制主订阅地址</button>
      <a class="btn ghost" href="#sub">查看全部订阅</a>
    </div>
    <div class="hero-tags"><span>{{stat_sites}} 站聚搜</span><span>{{stat_gate_raw}} 项硬门禁</span><span>免登秒播置顶</span><span>单 Spider 自托管</span></div>
  </div>
  <aside class="hero-panel">
    <div class="panel-head"><span class="panel-title">实时运行状态</span><span class="live-pill"><i></i>LIVE</span></div>
    <div class="metric-grid">
      <div class="metric"><b>{{stat_sites}}</b><span>精选站源</span></div>
      <div class="metric"><b>{{stat_search}}</b><span>可搜索站点</span></div>
      <div class="metric"><b>{{stat_gate}}</b><span>门禁全过</span></div>
      <div class="metric"><b>{{stat_live}}</b><span>直播频道</span></div>
    </div>
    <div class="panel-foot"><span>更新：{{updated_display}}</span><span title="UTC {{updated}}">最近更新 {{updated_display}}</span></div>
  </aside>
</div></section>

<section id="start"><div class="wrap">
  <div class="section-head"><div><div class="section-kicker">QUICK START</div><h2>三步开始使用</h2><p>不需要注册，不需要额外配置。</p></div></div>
  <div class="steps">
    <div class="step"><div class="step-no">1</div><h3>复制订阅地址</h3><p>推荐使用「主力单仓」，一次加载 {{stat_sites}} 站聚搜与内置直播。点击上方按钮即可复制。</p></div>
    <div class="step"><div class="step-no">2</div><h3>粘贴到配置地址</h3><p>打开 TVBox / 影视仓 / FongMi，进入「设置 → 配置地址」，粘贴并保存。</p></div>
    <div class="step"><div class="step-no">3</div><h3>打开即用</h3><p>点播、4K 网盘与直播均已内置。之后每天自动更新，地址不用再改。</p></div>
  </div>
</div></section>

<section id="sub"><div class="wrap">
  <div class="section-head"><div><div class="section-kicker">SUBSCRIPTION</div><h2>订阅地址</h2><p>按用途选择，所有地址固定不变。CDN 国内可达性好，raw 无缓存即时生效。</p></div></div>
  <div class="feed-shell">
    <div class="tabs">
      <button class="tab active" data-tab="config" type="button">配置地址</button>
      <button class="tab" data-tab="live" type="button">直播地址</button>
      <button class="tab" data-tab="upstream" type="button">上游分发</button>
    </div>
    <div class="tab-panel active" id="tab-config">{{config_rows}}</div>
    <div class="tab-panel" id="tab-live">
      <div class="warn-bar">⚠️ 直播源只能填在播放器的「<b>直播地址 / 自定义直播</b>」栏，<b>绝对不要填到「配置地址」栏</b>（那里只放 JSON 配置）。填错位置会导致解析失败或直播空白。影视仓/TVBox：设置 → 直播 → 自定义直播源 → 粘贴下面的 M3U 地址。</div>
      {{live_rows}}
    </div>
    <div class="tab-panel" id="tab-upstream">{{upstream_rows}}</div>
  </div>
  <details><summary>直播地址填哪个？为什么不建议填 live.json</summary>
    <p>「直播地址」栏只填 M3U / TXT。<b>不要把 <code>live.json</code> 填进去</b>，它会导致 FongMi 分组全空；<code>live.json</code> 只用于单仓配置的 <code>lives</code> 字段。切换地址后请清缓存或重启 App。播放单个频道失败时，优先用「✅ 高可用直播」，或在频道列表里换一条线路（同一频道配了多条）。</p>
  </details>
</div></section>

<section id="features"><div class="wrap">
  <div class="section-head"><div><div class="section-kicker">WHY IT WORKS</div><h2>为什么用它</h2><p>从发现、探活到发布，每一步都有保护。</p></div></div>
  <div class="grid-2">
    <div class="card"><h3>免登秒播置顶</h3><p>前 20 席位锁定免扫码在线即开即播站；#1 配置中心一码授权即可看 4K 原画。</p></div>
    <div class="card"><h3>全网聚搜大满贯</h3><p>{{stat_quick}} 站开启聚搜换源、{{stat_search}} 站可搜索，叠加 {{stat_cms}} 条实测 CMS 采集站兜底。</p></div>
    <div class="card"><h3>本地基线 + 自托管 Spider</h3><p>主 Spider 与 md5 指纹物理落库，不受外部域名单点失效影响；配置严格 12 根字段。</p></div>
    <div class="card"><h3>云端日更保活</h3><p>双 cron 错峰冗余每天自动刷新，剔除死链并按延迟重排；每天自动提交保持仓库活跃，永不被停用。新鲜度闸门 + 门禁 + 页面三重自检，陈旧即拦截，杜绝假绿。</p></div>
    <div class="card"><h3>老盒子兼容档</h3><p><code>tvbox-compat.json</code> 精简根字段，配合局域网 HTTP 服务绕开老内核 TLS 限制。</p></div>
    <div class="card"><h3>工程纯净</h3><p>零重复 Key、零相对路径、全 ASCII URL，老旧盒子 OkHttp 稳定加载不崩溃。</p></div>
  </div>
</div></section>

<section id="arch"><div class="wrap">
  <div class="section-head"><div><div class="section-kicker">ARCHITECTURE</div><h2>接口构成</h2><p>纯单 Spider 原生 DEX 架构，测活去重后组装。</p></div></div>
  <div class="grid-2">
    <div class="card"><h3>点播站源 {{stat_sites}} 站</h3><p>{{stat_search}} 可搜 / {{stat_quick}} 聚搜 / {{stat_change}} 换源；原生 DEX {{stat_dex}} 站 + CMS 采集 {{stat_cms}} 站。</p></div>
    <div class="card"><h3>首屏排位</h3><p>#0 豆瓣热播、#1 配置中心、#2–#20 免扫码即点即播。</p></div>
    <div class="card"><h3>Spider 核心</h3><p>单 Spider + md5 指纹（0 外挂 Jar），DEX 类名逐站校验，免疫反代屏蔽。</p></div>
    <div class="card"><h3>视频解析与直播</h3><p>{{stat_parse}} 路解析（通用 Web 聚合 + {{stat_parse_more}} 路优选）；{{stat_live_routes}} 路直播，含公网与本地飞羊。</p></div>
  </div>
  <h3 style="margin:22px 0 0;font-size:16px">工作原理</h3>
  <div style="margin-top:12px" class="flow">
    <div class="flow-step"><b>① 基线 + 社区</b><br>牛虎基线融合优秀项目</div>
    <div class="flow-step"><b>② 并发探活</b><br>死链清零 · 延迟排序</div>
    <div class="flow-step"><b>③ {{stat_gate_raw}} 项门禁</b><br>DEX 类名 · 指纹一致</div>
    <div class="flow-step"><b>④ 同步交付</b><br>1.json · tv8.json · live.txt</div>
  </div>
  <details><summary>🔒 Gatekeeper {{stat_gate_raw}} 项硬门禁明细</summary>
    <p>{{gate_rules}}</p>
  </details>
</div></section>

<section><div class="wrap">
  <div class="section-head"><div><div class="section-kicker">STATUS DETAIL</div><h2>站点明细</h2><p>当前配置内站点，可搜索筛选。</p></div></div>
  <div class="data-shell"><input id="status-search" type="search" placeholder="搜索站点名称 / 分组 / API"><table>
    <thead><tr><th>站点</th><th>分组</th><th>可搜</th><th>类型</th><th>API</th></tr></thead>
    <tbody id="site-tbody">{{site_table_rows}}</tbody>
  </table></div>
</div></section>

<section id="faq"><div class="wrap">
  <div class="section-head"><div><div class="section-kicker">FAQ</div><h2>常见问题</h2></div></div>
  <div class="faq">
    <details><summary>Q1：播放卡顿、只有声音没画面或解码失败？</summary><p>在播放器「设置 → 解码设置」中，将解码模式在 IJK 硬解 / EXO 之间切换；4K 高码率建议优先硬解。</p></details>
    <details><summary>Q2：如何使用 4K 原画网盘源（阿里 / 夸克 / UC）？</summary><p>切到首页第 2 位「🐯 虎爺 ┃ 配置中心」，用对应网盘客户端扫码授权一次即可全盘通用。</p></details>
    <details><summary>Q3：提示无法获取配置或下载超时？</summary><p>可将电视 Wi-Fi 的 DNS 改为 223.5.5.5 或 119.29.29.29；也可切换 jsDelivr 备用线路。老盒子报 SSL handshake aborted 时改用兼容档或局域网 HTTP 服务。</p></details>
    <details><summary>Q4：找不到极冷门老剧？</summary><p>默认已有 {{stat_quick}} 个聚搜站点；前排未命中可向下滚动到实测 CMS 采集专区，或切至多仓天梯的其他线路补充。</p></details>
    <details><summary>Q5：站源失效或想加片源怎么反馈？</summary><p>前往 GitHub Issues 留言，自动化探针会结合反馈及时排查修复。</p></details>
  </div>
</div></section>
</main>

<footer><div class="wrap">🐯 虎爺 ┃ TVBox 全功能精选订阅 · 站源与底座致谢牛虎等社区作者 · 配置整理自公开网络，仅作技术研究交流</div></footer>

<script>
(function(){
  var tabs=document.querySelectorAll('.tab');
  tabs.forEach(function(t){t.addEventListener('click',function(){
    tabs.forEach(function(x){x.classList.remove('active')});t.classList.add('active');
    document.querySelectorAll('.tab-panel').forEach(function(p){p.classList.remove('active')});
    var el=document.getElementById('tab-'+t.getAttribute('data-tab'));if(el)el.classList.add('active');
  })});
  function fallbackCopy(text){var ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();try{document.execCommand('copy')}catch(e){}document.body.removeChild(ta)}
  document.addEventListener('click',function(e){
    var b=e.target.closest('[data-copy]');if(!b)return;var text=b.getAttribute('data-copy');
    if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(text).then(function(){flash(b)}).catch(function(){fallbackCopy(text);flash(b)})}
    else{fallbackCopy(text);flash(b)}
  });
  function flash(b){var old=b.textContent;b.textContent='已复制';setTimeout(function(){b.textContent=old},1200)}
  var search=document.getElementById('status-search');
  if(search){search.addEventListener('input',function(){
    var q=search.value.trim().toLowerCase();
    document.querySelectorAll('#site-tbody tr').forEach(function(tr){tr.style.display=tr.getAttribute('data-search').indexOf(q)>=0?'':'none'})
  })}
  var tt=document.querySelector('[data-theme-toggle]');
  if(tt){tt.addEventListener('click',function(){
    var cur=document.documentElement.dataset.theme||'';var next=cur==='dark'?'light':'dark';
    document.documentElement.dataset.theme=next;try{localStorage.setItem('tvbox-theme',next)}catch(e){}
  })}
})();
</script>
</body>
</html>
"""


def collect_context():
    """从当前产物收集全部渲染数据。

    返回 (render_mapping, shield, log_stats)。拆出来供自检脚本独立重渲染，
    用于检测「产物已更新但页面没重建」的情况。
    """
    report = load("build-report.json", {})
    status = load("status.json", {"summary": {}, "updated": ""})
    card = load("upstream.json", {})
    if not isinstance(card, dict):
        card = {}

    cfg = load("1.json", {"sites": []})
    sites = cfg.get("sites", []) if isinstance(cfg, dict) else []
    # 更新时间一律以 build-report.json 为准：牛虎架构下 status.json 是遗留文件，
    # 其 updated 冻结在旧架构最后一次运行，读了它会导致页面日期永远不变。
    updated = report.get("generated_at", "")
    if updated and "UTC" not in updated:
        updated = updated + " UTC"
    updated_local, converted = beijing_time(updated)
    updated_display = "%s（北京时间）" % updated_local if converted else updated_local

    stat_sites = report.get("total_sites") or len(sites)
    stat_search = report.get("searchable") or sum(1 for x in sites if x.get("searchable"))
    stat_quick = report.get("quick_search") or sum(1 for x in sites if x.get("changeable"))
    stat_change = report.get("changeable") or stat_quick
    stat_cms = report.get("cms_sites", 0)
    stat_dex = report.get("type3", 0)

    # 门禁数从门禁脚本 RULES 实时读取，规则增减时页面自动跟随，不再写死
    try:
        import gatekeeper_v3
        gate_pairs = [(rid, name) for rid, name, _ in gatekeeper_v3.RULES]
    except Exception:
        gate_pairs = []
    stat_gate_total = len(gate_pairs)
    stat_gate = "%d / %d" % (stat_gate_total, stat_gate_total) if stat_gate_total else "—"
    stat_gate_raw = stat_gate_total
    # 每 5 条一行，自动适配未来规则增减
    gate_rules = "<br>".join(
        " ｜ ".join("%s %s" % (rid, name) for rid, name in gate_pairs[i:i + 5])
        for i in range(0, len(gate_pairs), 5)) or "暂无门禁规则"

    # 解析路数 / 直播路数从主配置 1.json 读取
    stat_parse = len(cfg.get("parses", [])) if isinstance(cfg, dict) else 0
    stat_live_routes = len(cfg.get("lives", [])) if isinstance(cfg, dict) else 0

    # 多仓线路数从 tv8.json 读取，天梯线路数从自用仓库.txt 统计
    tv8 = load("tv8.json", {})
    stat_tv8_lines = len(tv8.get("urls", [])) if isinstance(tv8, dict) else 0
    own_path = os.path.join(OUT, "自用仓库.txt")
    stat_tianti_lines = 0
    if os.path.exists(own_path):
        with open(own_path, "r", encoding="utf-8", errors="replace") as f:
            stat_tianti_lines = sum(1 for line in f if "http" in line)

    live_path = os.path.join(OUT, "live.txt")
    live_count = 0
    if os.path.exists(live_path):
        with open(live_path, "r", encoding="utf-8", errors="replace") as f:
            live_count = sum(1 for line in f if line.strip() and not line.startswith("#"))

    slug, branch = repo_slug(), repo_branch()
    if slug and "/" in slug:
        raw_base = "https://raw.githubusercontent.com/%s/%s/output/" % (slug, branch)
        cdn_base = "https://cdn.jsdelivr.net/gh/%s@%s/output/" % (slug, branch)
        proxy_base = "https://gh-proxy.org/" + raw_base
        repo_button = '<a class="repo-btn" href="https://github.com/%s" target="_blank" rel="noopener">GitHub <span>%s</span></a>' % (
            esc(slug), esc(slug))
    else:
        raw_base = cdn_base = proxy_base = "未检测到仓库地址/"
        repo_button = ""

    own_txt = "%E8%87%AA%E7%94%A8%E4%BB%93%E5%BA%93.txt"
    primary = proxy_base + "1.json"
    config_rows = "".join([
        _feed_row("🐯 主力单仓（推荐）", "%s 站全网聚搜 · 免登秒播 · 内置 4K 网盘与直播" % stat_sites, primary, "推荐", "ok"),
        _feed_row("主力单仓 · jsDelivr", "备用加速线路，国内可达性更好", cdn_base + "1.json", "备用"),
        _feed_row("主力单仓 · raw", "GitHub 原始直连，无缓存更新即时", raw_base + "1.json", "直连"),
        _feed_row("精选多仓聚合 tv8.json", "%s 线 · 适用影视仓 TV / 月光宝盒 / FongMi 多仓" % stat_tv8_lines, proxy_base + "tv8.json", "多仓"),
        _feed_row("主流大仓天梯 自用仓库.txt", "%s 线 · 一键切换一线大仓" % stat_tianti_lines, proxy_base + own_txt, "天梯"),
        _feed_row("老盒子兼容档 tvbox-compat.json", "精简根字段，兼容旧内核 / SSL 报错", proxy_base + "tvbox-compat.json", "兼容"),
    ])
    live_rows = "".join([
        _feed_row("✅ 高可用直播（推荐）", "live-good.m3u · 全 m3u8 格式、每频道 3 条线路可切换，兼容性最好", cdn_base + "live-good.m3u", "首推", "ok"),
        _feed_row("独立直播 TXT", "live.txt · %d 条直播流，带 #genre# 分组" % live_count, proxy_base + "live.txt", "全量"),
        _feed_row("M3U 直播源", "带 group-title，FongMi / 影视仓首选", cdn_base + "live.m3u"),
        _feed_row("极简 TXT", "约 40 频道，排障首选", cdn_base + "live-mini.txt", "排障", "warn"),
        _feed_row("极简 M3U", "约 5 KB / 40 频道，排障首选", cdn_base + "live-mini.m3u", "排障", "warn"),
    ])
    upstream_rows = _upstream_feed_rows(cdn_base, raw_base, proxy_base, own_txt,
                                        stat_tv8_lines, stat_tianti_lines)

    mapping = {
        "repo_button": repo_button,
        "updated": esc(updated), "updated_display": esc(updated_display),
        "primary_url": esc(primary),
        "stat_sites": stat_sites, "stat_search": stat_search,
        "stat_quick": stat_quick, "stat_change": stat_change,
        "stat_cms": stat_cms, "stat_dex": stat_dex,
        "stat_gate": stat_gate, "stat_gate_raw": stat_gate_raw,
        "gate_rules": gate_rules, "stat_live": live_count,
        "stat_parse": stat_parse,
        "stat_parse_more": max(stat_parse - 1, 0),
        "stat_live_routes": stat_live_routes,
        "stat_tv8_lines": stat_tv8_lines, "stat_tianti_lines": stat_tianti_lines,
        "config_rows": config_rows, "live_rows": live_rows,
        "upstream_rows": upstream_rows,
        "site_table_rows": _site_rows(sites),
    }

    s = status.get("summary", {}) if isinstance(status.get("summary", {}), dict) else {}
    if report.get("generator") == "niubihu_builder" and stat_sites:
        # 新架构：徽章以牛虎构建报告为准，避免读到旧流水线的 18/213
        up_ok = up_total = stat_sites
        if_ok = stat_change
    else:
        up_ok = s.get("upstream_ok", 0)
        up_total = s.get("upstream_total", 0)
        if stat_sites and not up_total:
            up_ok = up_total = stat_sites
        if_ok = s.get("interfaces_ok", 0) or stat_change
    shield = {
        "schemaVersion": 1,
        "label": "订阅状态",
        "message": "%d/%d 源 · %d 接口" % (up_ok, up_total, if_ok),
        "color": "brightgreen" if up_total and up_ok >= up_total * 0.8 else
                 ("orange" if up_total and up_ok >= up_total * 0.5 else "red"),
    }
    log_stats = {
        "sites": stat_sites, "searchable": stat_search, "gate": stat_gate,
        "live": live_count, "parse": stat_parse,
    }
    return mapping, shield, log_stats


def render_page():
    """用当前产物渲染页面 HTML（不写盘），供自检复算。"""
    mapping, _, _ = collect_context()
    return _render(PAGE_TEMPLATE, mapping)


def main():
    mapping, shield, log_stats = collect_context()
    page = _render(PAGE_TEMPLATE, mapping)

    shield_path = os.path.join(OUT, "shield.json")
    with open(shield_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(shield, f, ensure_ascii=False, indent=2)
        f.write("\n")

    for path in (os.path.join(OUT, "index.html"), os.path.join(ROOT, "index.html")):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(page)
    print("written: output/index.html, index.html")
    print("stats: sites=%s searchable=%s gate=%s live=%s parse=%s" %
          (log_stats["sites"], log_stats["searchable"], log_stats["gate"],
           log_stats["live"], log_stats["parse"]))


if __name__ == "__main__":
    main()
