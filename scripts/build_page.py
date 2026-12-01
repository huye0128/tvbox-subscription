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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output")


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

    up_rows = []
    for name, v in sorted(upstreams.items(), key=lambda kv: (kv[1].get("state") != "ok", kv[0])):
        ok = v.get("state") == "ok"
        badge = '<span class="badge ok">可用</span>' if ok else '<span class="badge dead">失效</span>'
        up_rows.append(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td class='mono'>%s</td></tr>" % (
                esc(name), badge, esc(v.get("ms", 0)) + " ms" if ok else "—",
                esc(v.get("url", ""))))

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
  <div class="sub">最近更新：%(updated)s · 每日北京时间 08:00 自动探活去重</div>

  <div class="cards">
    <div class="card"><div class="n">%(up_ok)d / %(up_total)d</div><div class="l">上游配置可用</div></div>
    <div class="card"><div class="n">%(if_ok)d / %(if_total)d</div><div class="l">视频接口可用</div></div>
    <div class="card"><div class="n">%(sites)d</div><div class="l">订阅内置站点</div></div>
    <div class="card"><div class="n">%(counts)s</div><div class="l">状态分布</div></div>
  </div>

  <section>
    <h2>订阅地址</h2>
    <p class="note">把下面地址填进 TVBox / 影视仓「设置 → 配置地址」，固定不变，配一次即可（替换用户名与仓库名）：</p>
    <table>
      <tr><th>用途</th><th>地址</th></tr>
      <tr><td>多仓聚合</td><td class="mono">https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi.json</td></tr>
      <tr><td>单仓直连</td><td class="mono">https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox.json</td></tr>
      <tr><td>直播源</td><td class="mono">https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live.json</td></tr>
    </table>
  </section>

  <section>
    <h2>上游配置状态</h2>
    <table>
      <tr><th>名称</th><th>状态</th><th>延迟</th><th>地址</th></tr>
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
        "up_rows": "".join(up_rows) or "<tr><td colspan=4>暂无数据</td></tr>",
        "site_rows": "".join(site_rows) or "<tr><td colspan=6>暂无数据</td></tr>",
    }

    # 同时写两份：output/ 内供仓库内查看，根目录供 GitHub Pages 发布
    for path in (os.path.join(OUT, "index.html"), os.path.join(ROOT, "index.html")):
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        print("written:", os.path.relpath(path, ROOT))


if __name__ == "__main__":
    main()
