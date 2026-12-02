#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 output/status.json + healthy.json 生成静态状态看板 output/index.html。

用法：python scripts/build_page.py
无第三方依赖；light 主题，适配 GitHub Pages。
"""

import datetime as dt
import html
import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output")


def _git(*args):
    """读取本地 git 信息，失败时返回空串（环境可能不是 git 仓库）。"""
    try:
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL,
            text=True, timeout=5).strip()
    except Exception:
        return ""


def repo_slug():
    """优先用 Actions 注入的 GITHUB_REPOSITORY，其次从 git remote 推断。"""
    slug = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if "/" in slug:
        return slug
    remote = _git("remote", "get-url", "origin")
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", remote)
    return m.group(1) if m else ""


def repo_branch():
    branch = os.environ.get("GITHUB_REF_NAME", "").strip()
    if branch:
        return branch
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    return branch if branch and branch != "HEAD" else "main"


def repo_urls(slug, branch):
    """生成当前仓库的订阅地址；无法推断仓库时返回 None 由页面显示占位提示。"""
    if not slug or "/" not in slug:
        return None
    raw = "https://raw.githubusercontent.com/%s/%s/output/%%s" % (slug, branch)
    cdn = "https://cdn.jsdelivr.net/gh/%s@%s/output/%%s" % (slug, branch)
    return {
        "multi": raw % "multi.json",
        "multi_cdn": cdn % "multi.json",
        "tvbox": cdn % "tvbox.json",
        "live": raw % "live.json",
        "live_cdn": cdn % "live.json",
        "multi_manual": raw % "multi-manual.json",
        "manual_cdn": cdn % "multi-manual.json",
        "fast": cdn % "tvbox-fast.json",
        "slug": slug,
    }


def load(name, default):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return default
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def esc(s):
    return html.escape(str(s))


def main():
    status = load("status.json", {"summary": {}, "upstreams": {}, "status_counts": {}})
    healthy = load("healthy.json", {"sites": []})
    s = status.get("summary", {})
    upstreams = status.get("upstreams", {})
    sites = healthy.get("sites", [])
    updated = status.get("updated", dt.datetime.now().strftime("%Y-%m-%d %H:%M UTC"))

    urls = repo_urls(repo_slug(), repo_branch())
    if urls:
        multi_url, tvbox_url, live_url = urls["multi"], urls["tvbox"], urls["live"]
        manual_url, fast_url = urls["multi_manual"], urls["fast"]
        live_cdn_url = urls["live_cdn"]
        multi_cdn_url, manual_cdn_url = urls["multi_cdn"], urls["manual_cdn"]
        repo_note = "地址固定不变，配一次即可（当前仓库：%s）" % esc(urls["slug"])
    else:
        multi_url = tvbox_url = live_url = live_cdn_url = "未检测到仓库地址"
        multi_cdn_url = manual_cdn_url = manual_url = fast_url = "未检测到仓库地址"
        repo_note = "未能识别仓库地址：请设置 GITHUB_REPOSITORY 环境变量或配置 git remote origin"

    # 失败域名建议 + 连续失败统计
    suggestions = status.get("blacklist_suggestions", [])
    if suggestions:
        sugg_html = "".join("<li class='mono'>%s · 连续/累计失败 %d 次</li>" %
                            (esc(x.get("domain", "")), x.get("fails", 0)) for x in suggestions)
        sugg_block = "<h3>失败域名建议（可人工加入 config/blacklist.json）</h3><ul>%s</ul>" % sugg_html
    else:
        sugg_block = ""
    streak_sites = status.get("fail_streaks", [])
    if streak_sites:
        streak_rows = "".join(
            "<tr><td>%s</td><td><span class='badge dead'>%s</span></td><td>%d</td><td class='mono url'>%s</td></tr>" %
            (esc(x.get("name", "")), esc(x.get("state", "")), x.get("streak", 0), esc(x.get("api", "")))
            for x in streak_sites[:100])
        streak_block = ("<section><h2>连续失败接口（历史追溯）</h2><table>"
                        "<tr><th>名称</th><th>状态</th><th>连续次数</th><th>API</th></tr>%s</table>"
                        "<p class='note'>连接层失败沿用上次结论（last-good-wins），连续 N 次失败可能是源已失效。</p></section>"
                        % streak_rows)
    else:
        streak_block = ""

    # 直播源探活选路明细：频道数为 0 的源不会写入订阅
    live_status = status.get("live_status", {})
    if live_status:
        live_rows = "".join(
            "<tr><td>%s</td><td><span class='badge %s'>%s</span></td><td>%d</td>"
            "<td>%s</td><td class='mono url'>%s</td></tr>" %
            (esc(n), "ok" if v.get("state") == "ok" else "dead",
             "可用" if v.get("state") == "ok" else "失效",
             v.get("channels", 0), esc(v.get("via", "-")), esc(v.get("url", "")))
            for n, v in live_status.items())
        live_block = ("<section><h2>直播源选路（raw / CDN 实测）</h2><table>"
                      "<tr><th>名称</th><th>状态</th><th>频道数</th><th>线路</th><th>实际使用地址</th></tr>%s</table>"
                      "<p class='note'>优先选用可用的 CDN 镜像，避免盒子直连 raw.githubusercontent.com 超时导致频道列表为空；「聚合直播(净化)」为自托管源，已去掉上游的时间戳伪分组并置顶，打开直播即见央视频道。</p></section>"
                      % live_rows)
    else:
        live_block = ""

    # 上游接入卡：把本仓库当上游引用时该填的全部固定地址，便于直接复制给别人
    card = load("upstream.json", {})
    feeds = card.get("feeds", {}) if isinstance(card, dict) else {}
    if feeds:
        feed_order = ["multi", "multi_manual", "single", "fast",
                      "live_txt", "live_mini_txt", "live_m3u", "upstream_card"]
        card_rows = []
        for key in feed_order:
            f = feeds.get(key)
            if not isinstance(f, dict):
                continue
            card_rows.append(
                "<tr><td>%s</td><td>%s</td><td class='mono'>%s</td></tr>" %
                (esc(f.get("fill_into", "")), esc(f.get("format", "")),
                 esc(f.get("url", ""))))
        upstream_block = (
            "<section><h2>把自己变成上游（对外分发）</h2>"
            "<p class='note'>别人把下面地址填进客户端即可把你当上游；"
            "<b>upstream.json 是索引文件，不是 TVBox 配置，不要填进「配置地址」</b>。</p>"
            "<table><tr><th>填进哪一栏</th><th>格式</th><th>地址</th></tr>%s</table>"
            "<p class='note'>已登记 <code>origin=self</code> 的自建上游：每天参与可达性体检，"
            "但不回灌 CMS 接口、不写进对外多仓，避免自引用闭环。想让本订阅出现在多仓列表里，"
            "把 <code>config/upstreams.json</code> 该条目的 <code>include_in_multi</code> "
            "改成 true。</p></section>" % "".join(card_rows))
    else:
        upstream_block = ""

    up_rows = []
    for name, v in sorted(upstreams.items(), key=lambda kv: (kv[1].get("state") not in ("ok", "cached"), kv[0])):
        state = v.get("state")
        ok = state in ("ok", "cached")
        if state == "cached":
            badge = '<span class="badge warn">缓存</span>'
        else:
            badge = '<span class="badge ok">可用</span>' if ok else '<span class="badge dead">失效</span>'
        via = v.get("via", "-")
        via_html = ("<span class='badge ok'>CDN</span>" if via == "cdn"
                    else "<span class='badge warn'>raw</span>")
        up_rows.append(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class='mono'>%s</td></tr>" % (
                esc(name), badge, esc(v.get("ms", 0)) + " ms" if ok else "—",
                via_html, esc(v.get("url", ""))))

    site_rows = []
    for it in sites[:300]:
        site_rows.append(
            "<tr><td>%s</td><td><span class='badge g'>%s</span></td><td>%s</td>"
            "<td>%s</td><td>%s</td><td class='mono url'>%s</td></tr>" % (
                esc(it.get("name", "")), esc(it.get("group", "")),
                esc(it.get("latency_ms", 0)) + " ms", esc(it.get("vods", 0)),
                "是" if it.get("searchable") else "否", esc(it.get("api", ""))))

    page = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TVBox 订阅聚合器 · 状态看板</title>
<style>
:root{--bg:#f7f8fa;--card:#fff;--line:#e5e7eb;--text:#1f2329;--muted:#6b7280;--ok:#16a34a;--okbg:#dcfce7;--dead:#dc2626;--deadbg:#fee2e2;--accent:#2563eb}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.6}
.wrap{max-width:1080px;margin:0 auto;padding:32px 20px 60px}
h1{font-size:26px;margin:0 0 6px}
.sub{color:var(--muted);margin-bottom:24px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin-bottom:28px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px}
.card .n{font-size:30px;font-weight:700;color:var(--accent)}
.card .l{color:var(--muted);font-size:13px;margin-top:4px}
section{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px;margin-bottom:22px}
h2{font-size:17px;margin:0 0 14px}
table{width:100%%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600;background:#fafafa}
tr:last-child td{border-bottom:none}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600}
.badge.ok{color:var(--ok);background:var(--okbg)}
.badge.dead{color:var(--dead);background:var(--deadbg)}
.badge.warn{color:#b45309;background:#fef3c7}
.badge.g{color:#7c3aed;background:#ede9fe}
.mono,.url{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;word-break:break-all;color:var(--muted)}
.url{max-width:480px}
a{color:var(--accent)}
.note{color:var(--muted);font-size:12px}
</style>
</head>
<body>
<div class="wrap">
  <h1>TVBox 订阅聚合器</h1>
  <div class="sub">最近更新：%(updated)s · 每日北京时间 08:00 自动探活去重 · Gatekeeper %(gate)s</div>

  <div class="cards">
    <div class="card"><div class="n">%(up_ok)d / %(up_total)d</div><div class="l">上游配置可用</div></div>
    <div class="card"><div class="n">%(if_ok)d / %(if_total)d</div><div class="l">视频接口可用</div></div>
    <div class="card"><div class="n">%(sites)d</div><div class="l">订阅内置站点</div></div>
    <div class="card"><div class="n">%(counts)s</div><div class="l">状态分布</div></div>
    <div class="card"><div class="n">%(mirror_pct)s%%</div><div class="l">上游 CDN 选路</div></div>
  </div>

  <section>
    <h2>订阅地址</h2>
    <p class="note">把下面地址填进 TVBox / 影视仓「设置 → 配置地址」，%(repo_note)s。</p>
    <table>
      <tr><th>用途</th><th>地址</th></tr>
      <tr><td>多仓聚合 · CDN（推荐）</td><td class="mono">%(multi_cdn_url)s</td></tr>
      <tr><td>多仓聚合 · raw（实时无缓存）</td><td class="mono">%(multi_url)s</td></tr>
      <tr><td>多仓精选 · CDN（仅手录稳定源）</td><td class="mono">%(manual_cdn_url)s</td></tr>
      <tr><td>多仓精选 · raw</td><td class="mono">%(manual_url)s</td></tr>
      <tr><td>单仓直连 · CDN</td><td class="mono">%(tvbox_url)s</td></tr>
      <tr><td>快速精选 · CDN（免登低延迟）</td><td class="mono">%(fast_url)s</td></tr>
      <tr><td>直播源 · CDN（国内推荐）</td><td class="mono">%(live_cdn_url)s</td></tr>
      <tr><td>直播源 · raw</td><td class="mono">%(live_url)s</td></tr>
    </table>
    <p class="note">CDN 地址国内可达性更好；raw 地址无缓存、更新即时，适合需要立刻生效的场景。</p>
  </section>

  %(live_block)s
  %(upstream_block)s
  %(sugg_block)s
  %(streak_block)s

  <section>
    <h2>上游配置状态</h2>
    <table>
      <tr><th>名称</th><th>状态</th><th>延迟</th><th>线路</th><th>地址</th></tr>
      %(up_rows)s
    </table>
  </section>

  <section>
    <h2>可用视频接口（前 300 条，按延迟排序）</h2>
    <table>
      <tr><th>名称</th><th>分类</th><th>延迟</th><th>条数</th><th>可搜</th><th>API</th></tr>
      %(site_rows)s
    </table>
    <p class="note">仅展示探活通过的接口。成人内容默认不纳入订阅。</p>
  </section>
</div>
</body>
</html>
""" % {
        "updated": esc(updated),
        "up_ok": s.get("upstream_ok", 0), "up_total": s.get("upstream_total", 0),
        "if_ok": s.get("interfaces_ok", 0), "if_total": s.get("interfaces_total", 0),
        "sites": healthy.get("total", len(sites)),
        "counts": ", ".join("%s:%d" % (k, v) for k, v in status.get("status_counts", {}).items()),
        "gate": "%d/%d" % (status.get("gatekeeper", {}).get("passed", 0),
                           status.get("gatekeeper", {}).get("total", 0)),
        "repo_note": repo_note, "multi_url": esc(multi_url),
        "tvbox_url": esc(tvbox_url), "live_url": esc(live_url),
        "live_cdn_url": esc(live_cdn_url),
        "multi_cdn_url": esc(multi_cdn_url), "manual_cdn_url": esc(manual_cdn_url),
        "manual_url": esc(manual_url), "fast_url": esc(fast_url),
        "live_block": live_block,
        "upstream_block": upstream_block,
        "sugg_block": sugg_block, "streak_block": streak_block,
        "mirror_pct": int(round(status.get("mirror_stats", {}).get("cdn_ratio", 0) * 100)),
        "up_rows": "".join(up_rows) or "<tr><td colspan=5>暂无数据</td></tr>",
        "site_rows": "".join(site_rows) or "<tr><td colspan=6>暂无数据</td></tr>",
    }

    # shields.io 状态徽章数据（高星仓库标配，README 可直接引用）
    up_ok = s.get("upstream_ok", 0)
    up_total = s.get("upstream_total", 0)
    if_ok = s.get("interfaces_ok", 0)
    shield = {
        "schemaVersion": 1,
        "label": "订阅状态",
        "message": "%d/%d 源 · %d 接口" % (up_ok, up_total, if_ok),
        "color": "brightgreen" if up_ok >= up_total * 0.8 else
                 ("orange" if up_ok >= up_total * 0.5 else "red"),
    }
    shield_path = os.path.join(OUT, "shield.json")
    with open(shield_path, "w", encoding="utf-8") as f:
        json.dump(shield, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("written:", os.path.relpath(shield_path, ROOT))

    # 同时写两份：output/ 内供仓库内查看，根目录供 GitHub Pages 发布
    for path in (os.path.join(OUT, "index.html"), os.path.join(ROOT, "index.html")):
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        print("written:", os.path.relpath(path, ROOT))


if __name__ == "__main__":
    main()
