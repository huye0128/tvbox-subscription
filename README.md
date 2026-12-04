![订阅状态](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fhuye0128%2Ftvbox-subscription%2Fmain%2Foutput%2Fshield.json)

# TVBox 订阅聚合器

聚合 GitHub 高星 TVBox 项目的公开视频接口，每日自动探活、去重、分类，生成 TVBox / 影视仓 / FongMi 可直接导入的订阅。**多仓聚合 · 地址固定 · 配一次即可**。

> 仅整理公开配置地址与接口索引，不存储、不分发任何音视频内容。

## 优势

- **地址固定**：一次导入长期使用，每日后台自动更新，无需重复配置。
- **多仓聚合**：同时提供「全量聚合 / 手录精选 / 单仓直连 / 快速精选」四种订阅。
- **每日自动探活**：每天自动拉取、探测、去重，失效源自动剔除；GitHub 双时定时 + 每日自检双保险，漏跑自动补刷。
- **CDN 优先选路**：逐源实测 raw 与 CDN，自动选择可用线路，适配国内网络。
- **直播开箱即用**：单仓配置内置直播，也提供独立 M3U / TXT 直播源。
- **发布前门禁**：20 项硬校验，任一失败即中止发布，避免坏配置直接推给客户端。
- **自动发现上游**：按 GitHub star 排名持续发现新的 TVBox 高星仓库。

## 功能

| 功能 | 说明 |
| --- | --- |
| 点播订阅 | 多仓聚合、手录精选、单仓直连、免登低延迟快速精选 |
| 直播订阅 | 每日净化，约 1600+ 频道、40 个分组，支持 M3U / TXT |
| 每日探活 | 自动剔除失效接口，连续失败的自动上游自动移出 |
| 状态看板 | 实时展示上游、接口、直播源状态与延迟 |
| 上游接入卡 | `upstream.json` 集中提供可被别人引用的全部固定地址 |

## 使用方式

### 1. 导入配置

TVBox / 影视仓 / FongMi →「设置 → 配置地址」，任选一条：

| 用途 | 地址 |
| --- | --- |
| 多仓聚合（推荐） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi.json` |
| 多仓精选（仅稳定源） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi-manual.json` |
| 单仓直连（点播 + 直播） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox.json` |
| 快速精选（免登低延迟） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox-fast.json` |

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

---

*仅整理公开配置与接口索引，不存储、不分发音视频内容；请遵守所在地法律法规。*
