![订阅状态](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fhuye0128%2Ftvbox-subscription%2Fmain%2Foutput%2Fshield.json)

# TVBox 订阅聚合器

聚合 GitHub 高星 TVBox 项目的公开视频接口，每日自动探活、去重、分类，生成 TVBox / 影视仓 / FongMi 可直接导入的订阅。**多仓聚合 · 地址固定 · 配一次即可**。

> 仅整理公开配置地址与接口索引，不存储、不分发任何音视频内容。

## 优势

- **地址固定**：一次导入长期使用，每日后台自动更新，无需重复配置。
- **三档订阅**：精选 / 极速 / 全量单仓 + 双轨多仓，站点少则首屏快，站点全则覆盖广。
- **稳定高速**：接口池可一键从零重建——GitHub 全站搜索 + 双轮实测，只留「两轮可达、播放可播、延迟达标」的源，并按延迟分成极速 / 精选 / 全量三档。
- **播放实拉**：除接口探活外，还抽查真实播放地址；「搜得到却放不了」的禁播源直接隔离到 `quarantine.json`，不进任何订阅档位。
- **快搜不卡**：quickSearch 只给综合排位前 12 名开启，避免输入关键词时并发拉全部源。
- **首屏可定制**：订阅自带深色壁纸、Logo 与统一竖版海报样式，并修正 FongMi 换源字段。
- **每日自动探活**：每天自动拉取、探测、去重，失效源自动剔除；GitHub 双时定时 + 每日自检双保险，漏跑自动补刷。
- **CDN 优先选路**：逐源实测 raw 与 CDN，自动选择可用线路，适配国内网络。
- **直播开箱即用**：单仓配置内置直播，也提供独立 M3U / TXT 直播源。
- **严格门禁 v2**：G01–G30 共 30 项硬规则，分组覆盖产物齐全、站点 Schema、首屏排序、三档包含、禁播隔离、分档速度/播放、慢源回流与统计一致性。借鉴同类优秀项目加入 flags 官方白名单（防客户端 `error_play_parse`）、spider md5 指纹、非 ASCII/Punycode 校验；任一失败即拒绝发布，且独立运行与生产共用同一套校验，不存在「假绿」。
- **自动发现上游**：按 GitHub star 排名持续发现新的 TVBox 高星仓库。

## 功能

| 功能 | 说明 |
| --- | --- |
| 点播订阅 | 单仓精选 / 极速 / 全量三档，外加双轨多仓聚合 |
| 直播订阅 | 每日净化，约 1600+ 频道、40 个分组，支持 M3U / TXT |
| 每日探活 | 接口探活 + 播放地址实拉抽查，自动剔除失效接口、降权坏源 |
| 从零重建 | `scripts/rebuild.py`：全站搜索上游、双轮实测、只写回稳定高速接口，产出重建报告 |
| 门禁 v2 | `scripts/gatekeeper.py`：G01–G30 硬门禁；`python scripts/gatekeeper.py` 独立校验产物 |
| 老设备兼容 | `tvbox-compat.json` 净化版 + `scripts/serve_local.py` 局域网 HTTP，绕开 TLS/旧内核问题 |
| 状态看板 | 实时展示上游、接口、直播源状态与延迟 |
| 上游接入卡 | `upstream.json` 集中提供可被别人引用的全部固定地址 |

## 使用方式

### 1. 导入配置

TVBox / 影视仓 / FongMi →「设置 → 配置地址」，任选一条：

| 用途 | 地址 |
| --- | --- |
| 单仓精选（推荐） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox-current.json` |
| 单仓极速 | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox-fast.json` |
| 单仓全量 | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox-full.json` |
| 单仓兼容（老设备） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox-compat.json` |
| 多仓聚合 | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi.json` |
| 多仓精选（仅稳定源） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi-manual.json` |

> 站点越多，TVBox 打开分类时并发请求越多、首屏越慢。若导入多仓后加载或搜索不理想，改用「单仓精选」或「单仓极速」；想要冷门资源覆盖再换「单仓全量」。

> `tvbox-current.json` 与旧的 `tvbox.json` 内容完全一致、每天同步刷新，只是换了一条不会被 CDN 旧缓存卡住的路径。已导入旧地址的客户端仍可继续使用；若发现拿到的是旧版本，改填 `tvbox-current.json` 并清空 App 缓存即可。

> 订阅自带首屏壁纸、Logo 与统一海报样式。换地址后请清空 App 缓存或重启，首屏才会重新加载。

需要实时无缓存地址时，把 CDN 前缀

```
https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/
```

换成

```
https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/
```

即可，文件名不变。

### 2. 单独导入直播（可选）

单仓配置已内置直播，通常不用单独设置。如需单独导入，「直播地址」栏**只填 M3U / TXT**：

| 用途 | 地址 |
| --- | --- |
| M3U（推荐） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live.m3u` |
| 极简 M3U（排障） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live-mini.m3u` |
| TXT 频道列表 | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live.txt` |
| 极简 TXT | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live-mini.txt` |

> **不要把 `live.json` 填进「直播地址」**，它会导致 FongMi 分组全空；`live.json` 只用于单仓配置的 `lives` 字段。

### 3. 查看每日结果

- 状态看板：https://huye0128.github.io/tvbox-subscription/
- 运行记录：https://github.com/huye0128/tvbox-subscription/actions/workflows/update.yml

### 4. 自己部署（可选）

1. Fork 本仓库。
2. 启用 GitHub Actions，并手动运行一次工作流。
3. Settings → Pages 选择 `main` 分支根目录，即可拥有自己的介绍页。
4. 订阅地址会根据你的仓库自动生成，无需改代码；每天自动刷新（双时定时 + 漏跑自检补刷）。

### 5. 导入失败排查（SSL / 解析配置失败）

电视上出现「拉取配置失败 / SSL handshake aborted … Connection reset by peer」或「解析配置失败」时，先明确一点：**订阅本身是好的** —— 线上 jsDelivr / raw / jsdmirror / fastly 实测均返回同一份 14KB 合法 JSON，报错发生在电视盒子到网络这一段。

按顺序处理：

1. **核对盒子系统时间**。日期或年份不对会导致证书校验失败，表现正是 `SSL handshake aborted`。开启自动同步或手动调准后重试。
2. **换一条国内可直连线路**。把主地址的 CDN 前缀整体替换，文件名不变（以下前缀均已实测直连返回正确 JSON）：

   | 线路 | 前缀 |
   | --- | --- |
   | jsDelivr 国内镜像 | `https://cdn.jsdmirror.com/gh/huye0128/tvbox-subscription@main/output/` |
   | ghfast 代理 | `https://ghfast.top/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/` |
   | ghproxy 代理 | `https://ghproxy.net/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/` |
   | gh-proxy 代理 | `https://gh-proxy.com/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/` |
   | raw 直连 | `https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/` |

3. **换网络 / 换 DNS**。盒子 DNS 改为 `223.5.5.5` 或 `119.29.29.29`；用手机热点试一次，可排除运营商对 GitHub CDN 的 TLS 干扰。
4. **改用兼容版** `tvbox-compat.json`：站点与精选档完全一致，但剔除了诊断字段与外链壁纸/Logo，只保留 TVBox 标准字段，兼容旧内核；也避免首屏二次 HTTPS 请求再次握手失败。
5. **升级客户端**。Android 5/6 老盒子默认只启用 TLS 1.0/1.1，而这些 CDN 只接受 TLS 1.2+，必然握手失败 —— 装较新的 TVBox / FongMi 版本可根治。
6. **清空 App 缓存后重启**。「解析配置失败」常是上次拉到半截内容被缓存，清缓存重新导入即可。

> 所有公网 `http://` 线路都会 301 跳回 `https://`，**把 https 改成 http 不能绕过 TLS 问题**。

**彻底绕开公网（老盒子最稳）**：在局域网内用纯 HTTP 提供配置，不经 TLS、不经公网。在电脑上运行 `python scripts/serve_local.py`，控制台会打印可直接填入电视的 `http://192.168.x.x:8080/tvbox-compat.json`。要求电脑与电视同一 Wi-Fi、保持脚本运行；也可把 `output/tvbox-compat.json` 拷到 U 盘 / 盒子存储用本地路径导入（视客户端版本支持）。

---

*仅整理公开配置与接口索引，不存储、不分发音视频内容；请遵守所在地法律法规。*
