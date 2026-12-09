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
- **严格门禁**：重写后的 Gatekeeper 全量校验必需产物、配置结构、三档包含、禁播隔离，以及延迟 / 播放 / 稳定性硬指标；不再因参数缺失静默跳过，任一失败即拒绝发布。
- **自动发现上游**：按 GitHub star 排名持续发现新的 TVBox 高星仓库。

## 功能

| 功能 | 说明 |
| --- | --- |
| 点播订阅 | 单仓精选 / 极速 / 全量三档，外加双轨多仓聚合 |
| 直播订阅 | 每日净化，约 1600+ 频道、40 个分组，支持 M3U / TXT |
| 每日探活 | 接口探活 + 播放地址实拉抽查，自动剔除失效接口、降权坏源 |
| 从零重建 | `scripts/rebuild.py`：全站搜索上游、双轮实测、只写回稳定高速接口，产出重建报告 |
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

---

*仅整理公开配置与接口索引，不存储、不分发音视频内容；请遵守所在地法律法规。*
