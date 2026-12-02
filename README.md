![订阅状态](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fhuye0128%2Ftvbox-subscription%2Fmain%2Foutput%2Fshield.json)

# TVBox 订阅聚合器

聚合 GitHub 上 star 排名靠前的 TVBox 相关项目的公开视频接口，每日自动探活、去重、分类，生成 TVBox / 影视仓 / FongMi 可直接导入的订阅，**多仓聚合，地址固定不变，配一次即可**。

> 本项目只是配置文本生成与管理工具，只输出供客户端读取的 JSON / TXT，不存储、不缓存、不代理、不分发任何音视频内容。请遵守所在地法律法规，仅用于个人学习与技术交流。

## 工程解法（借鉴牛虎 TVBox）

参考 [`niubihu1/tvbox`](https://github.com/niubihu1/tvbox) 的工程思路，落地了四条核心机制：

| 痛点 | 本项目的工程解法 |
| --- | --- |
| 前排全是需扫码网盘源，老人小孩开箱看不了 | **免登秒播前置**：按 `online > cms > netdisk > other` 分级排序，前 5 席必须免登在线，否则 Gatekeeper 拒绝发布 |
| 发布前无校验，坏配置直接推给客户端 | **Gatekeeper 19 项硬门禁**：JSON 合法 / 唯一 Key / 零相对路径 / 全 ASCII URL / 无冲突标记 / 根字段完整 / 站点数下限 / 聚搜率下限 / 成人零残留 / 首屏排位 / 快速源子集 / 双轨有效性 / 直播频道非空等，任一失败即中止 |
| 上游删文件或外链脚本跑路，全站瘫痪 | **双轨自托管**：20 份有效上游配置快照归档到 `output/snapshots/`，附索引；镜像全部测速后选最低延迟写入多仓 |
| 接口几天就失效无人维护 | **每日定时巡检**（北京时间 08:00）+ 解析修正 + 成人内容名称/域名/路径三重过滤 |
| 直播源写死 raw 地址，盒子端频道列表为空 | **直播测速选路**：逐源实测 raw 与全部 CDN 镜像，解析 M3U/TXT/JSON 频道数，优先选用可用 CDN；结果写入 `live.json` 且内置到 `tvbox.json` / `tvbox-fast.json` |

门禁结果写入 `output/status.json` 的 `gatekeeper` 字段，看板实时展示。手动校验：`python scripts/gatekeeper.py`。看板「直播源选路」区块会显示每个源的频道数、命中线路与实际使用地址。

### 活跃同类仓库机制（每日仍在更新的项目）

调研 246 个近 4 个月活跃的 TVBox 仓库，从 `juhe-subhub`、`lhw828/tvbox-sources`、
`maccms-source-checker`、`looomix`、`hebijunge`、`yuanzl77/IPTV` 等同类项目中提炼：

- **双轨订阅**：`multi.json`（全量，含自动发现）+ `multi-manual.json`（仅手录稳定源，不受自动发现漂移影响）。
- **快速精选**：`tvbox-fast.json` 只收免登在线源且延迟 < 1.5s；广告/落地页分发源自动降权（`adgated`），不进快速源。
- **历史追溯**：`output/history/YYYY-MM-DD.json` 保留最近 8 期，逐接口记录连续失败次数（`fail_streaks`）；连接层失败沿用上次结论（last-good-wins），恢复可用即清零。
- **自动黑名单**：自动上游连续失效被移除时，其域名写入 `config/blacklist.json`，后续发现直接跳过；运行后也输出频繁失败域名建议供人工拉黑。
- **PR 增量校验**：配置/脚本变更的 PR 先跑编译、单测和门禁再合并；workflow 的 action 固定到 commit hash，防供应链投毒。

### 稳定性机制（高星仓库共性做法）

- **智能重试**：仅对超时/DNS/连接/TLS 等瞬态错误退避重试 2 次；HTTP 4xx/5xx 确定性失败直接跳过，不做无谓等待。
- **缓存回退**：上游与镜像全部抓取失败时，沿用 `output/snapshots/` 里的上次成功配置（状态标记 `缓存`），不会让整个源消失。
- **中文域名 Punycode**：URL 中的中文域名自动转 `xn--` 形式，避免 DNS 解析失败。
- **状态徽章**：`output/shield.json` 供 shields.io 读取，README 顶部实时显示源可用数与接口数。
- **配置变更自动刷新**：推送 `config/`、`scripts/` 或 workflow 文件会触发一次更新；自动提交只改 `output/`，不会造成循环触发。

## 订阅地址（把下面任意一个填进 TVBox「设置 → 配置地址」）

部署到你自己的 GitHub 仓库后，把 `huye0128/tvbox-subscription` 替换即可，地址固定不变：

| 用途 | 地址（CDN 加速，国内推荐） |
| --- | --- |
| 多仓聚合（一次加载全部上游配置） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi.json` |
| 多仓精选（仅手录稳定源，集合不漂移） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi-manual.json` |
| 单仓直连（内置 sites + lives） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox.json` |
| 快速精选（免登在线 + 低延迟） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox-fast.json` |
| 直播源 | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live.json` |
| 实时无缓存（把上面 CDN 前缀换成 raw 直连） | `https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/<文件名>` |

## 直播导入（频道为空怎么办）

**最省事**：不用单独填直播地址。`tvbox.json` / `tvbox-fast.json` / 多仓配置都已内置 `lives`，填一次即有「点播 + 直播」。

若要单独填，**「直播地址」栏只填 m3u / txt 直链**：

| 用途 | 地址 |
| --- | --- |
| **M3U（FongMi / 影视仓首选，兼容性最好）** | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live.m3u` |
| **极简 M3U（5 KB，排障用）** | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live-mini.m3u` |
| TXT 频道列表（同样可用） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live.txt` |
| 极简 TXT（3.4 KB） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live-mini.txt` |

> ⚠️ **`live.json` 千万不要填进「直播地址」——这是「分组列表全空」的头号原因。**
> FongMi / 影视仓的 `LiveParser.start()` 逻辑是：`if (Json.isArray(text)) json(...) else text(...)`。即**只有响应是 JSON 数组**才走 json 解析，否则一律按 txt 逐行读。
> `live.json` 是 JSON **对象**（`{"lives":[...]}`），会被当 txt 解析：既没有 `#genre#` 建分组，也没有「名称,http://...」的频道行 → **一个分组都解析不出来**。

> `live.txt` / `live.m3u` 每日从上游拉取并**净化**：约 1600+ 频道、40 个分组，第一个分组就是「📺央视频道」。地址固定不变。

### 已修复的 5 个「频道为空」原因

| # | 原因 | 修复 |
| --- | --- | --- |
| 1 | 直播源写死 `raw.githubusercontent.com`，国内盒子超时 → 空列表 | 逐源实测 raw + 全部 CDN 镜像，CDN 优先选路，并校验真实频道数（M3U/TXT/JSON） |
| 2 | 主订阅 `tvbox.json` 的 `lives` 为空 | `live.json` / `tvbox.json` / `tvbox-fast.json` 统一内置同一份 `lives`（Gatekeeper R14 强制校验） |
| 3 | 上游 iptv-api txt 首个分组是「🕘️更新时间」时间戳伪分组，TVBox 默认选中它 → 看着像空的 | 每日净化生成自托管 `output/live.txt`，去掉伪分组，并把该源**置顶**为 `lives` 第一项 |
| 4 | 两个受限源（YueChan 港台 403、ngo5 移动内网）排在首屏，加载慢且播放失败 | 默认禁用；`lives` 按「净化源 → 频道数降序」排序，主力源始终在前 |
| 5 | `live.txt` 在 Windows 本地写入时曾被转成 CRLF（TVBox 按行解析后 URL 末尾带 `\r`，会导致选中频道播放失败） | 写文件强制 `newline="\n"` 并剥除已有 `\r`。**注：线上 blob 一直是 LF（`core.autocrlf` 在 `git add` 时已转回），所以这不是「列表为空」的根因，属防御性加固** |

**`lives` 现在内置 4 条自托管线路**（`聚合直播(净化)` / `·Fastly` / `·镜像` / `·直连`）。盒子端某条 CDN 被 DNS 污染或超时时，直接在直播源列表切下一条即可，不必改配置。

填的是独立直播配置时，`live.txt` 首选走官方 `cdn.jsdelivr.net`（TVBox 生态事实标准，盒子端可达性最好），`cdn.jsdmirror.com` 作为备用镜像。

### 在盒子上仍为空？按这个顺序排查

**第 0 步 · 先确认格式对，再谈其他**：FongMi / 影视仓的「直播地址」只认 m3u / txt。**填 `live.json` 会 100% 全空**（原因见上一节）。正确填法：

```
https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live-mini.m3u
```

这是极简 M3U（5 KB / 2 分组 / 40 频道），任何盒子秒解析，用于二分定位：

- **极简源能出频道，完整源不行** → 瓶颈是完整文件太大或重复过多（1618 行、单频道最多重复 10 次），低配盒子解析超时。用极简源，或告诉我，我给完整源做去重精简。
- **极简源也空** → 客户端根本没拉到文件，与文件内容无关，继续看下面 1–6 步。

1. **清缓存**：TVBox 切换配置后常读旧数据。设置 → 应用 → TVBox → 存储 → 清除缓存，或直接重启 App。
2. **确认填对位置**：m3u / txt 填「直播地址」；`live.json` / `tvbox.json` 填「配置地址」。**把 JSON 配置填进「直播地址」是最常见误操作**——FongMi 会把 JSON 对象当 txt 逐行读，一行业务行都匹配不上，表现为分组列表完全空白。反之把 txt 填进「配置地址」也会让整个配置失效。
3. **换线路**：直播源列表里依次试 `聚合直播(净化)` → `·Fastly` → `·镜像` → `·直连`，四条都空才是配置问题。
4. **Android 9+ 明文 HTTP**：`live.txt` 里约一半流是 `http://`。部分客户端默认禁止明文流量，需在「设置 → 高级/网络」里开启「允许 HTTP 请求」或 `usesCleartextTraffic`。
5. **等缓存**：jsDelivr 系更新有 10–30 分钟延迟，急用可换 raw 直连。
6. **看日志**：Actions 最近一次运行里的「直播源探活」段，以及看板「直播源选路」区块，会给出每条线路的实测频道数。

> 需要港台 / 移动内网源时，把 `config/live.json` 对应项的 `enabled` 改回 `true` 即可。

### 国内加速线路（实测，多仓 multi.json 同样适用）

把 `output/tvbox.json` 换成 `output/multi.json` 即为多仓加速地址。按实测速度排序：

| 线路 | 地址模板（以 multi.json 为例） | 实测 | 说明 |
| --- | --- | --- | --- |
| **jsDelivr 国内镜像（推荐）** | `https://cdn.jsdmirror.com/gh/huye0128/tvbox-subscription@main/output/multi.json` | 0.23s | 最快，jsDelivr 的国内分发节点 |
| **jsDelivr 官方** | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi.json` | 1.31s | 最稳，兼容性最好 |
| Fastly CDN | `https://fastly.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi.json` | 0.78s | 官方备用节点 |
| gh-proxy | `https://gh-proxy.com/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/multi.json` | 2.09s | 通用代理，兜底用 |
| raw 直连 | `https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/multi.json` | 0.35s | 本地快，但国内部分地区不稳 |

> **缓存提醒**：jsDelivr 系（含 jsdmirror / fastly）有 CDN 缓存，每日更新后可能延迟 10-30 分钟才刷新，需要立刻生效就用 raw 直连加时间戳，或等缓存自然过期。实测中 `ghproxy.net`、`raw.gitmirror.com`、`github.moeyy.xyz`、`gh.llkk.cc` 当前不可用，故不列入推荐。

### 镜像完整性（全链路审计）

已对「配置里配了镜像、但产物没用上」的情况做了一次全链路排查，覆盖三类源与订阅地址本身：

| 对象 | 结论 | 处理 |
| --- | --- | --- |
| 直播源 `config/live.json` | 原本只写 raw、丢弃 mirrors | 逐源实测 raw + 全部 CDN，CDN 优先，共 3523 频道 |
| 上游 `config/upstreams.json` | 原本纯按延迟选路，9 个有镜像的源回退 raw；缓存回退时直接丢镜像 | 改为 CDN 优先；缓存回退仍实测镜像；`ensure_mirrors()` 为 GitHub raw 上游自动推导 jsdelivr 地址 |
| 种子 `config/api_seeds.json` | 76 条都是互不相同的第三方 CMS 域名，**没有 CDN 镜像可配** | 非缺陷；其冗余来自上游配置重新提取接口 |
| 订阅地址本身 | 多仓/精选主推地址用 raw，与实测「CDN 更稳」矛盾 | 看板与 README 主推 CDN，同时保留 raw 实时无缓存版 |

`status.json` 的 `mirror_stats` 记录 CDN 选路覆盖率，看板顶部实时展示；**Gatekeeper R15** 要求多仓 CDN 覆盖率 ≥ 50%，防止选路整体回退到 raw。`discover.py` 发现新仓库时 raw 超时也会回退 CDN 再抓一次。

## 如何查看每日自动结果

每天北京时间 08:00 自动跑完后，用下面任一方式查看结果：

| 方式 | 地址 | 说明 |
| --- | --- | --- |
| **可视化看板（推荐）** | `https://huye0128.github.io/tvbox-subscription/` | 网页看板，显示更新时间、上游/接口可用数、每个源的状态与延迟，随每次自动更新刷新 |
| **运行历史** | `https://github.com/huye0128/tvbox-subscription/actions/workflows/update.yml` | 看每次任务成功/失败、耗时，点进某次可看详细日志（发现/探活/提交过程） |
| **原始数据** | `https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/status.json` | 机器可读的统计：更新时间、汇总、每个源状态 |
| **当前订阅内容** | 上方「订阅地址」表格里的 multi.json / tvbox.json | 直接看最终生效的接口清单 |

> 看板有 1-2 分钟 CDN 缓存；想立刻看最新数据，在 Actions 页面手动点「Run workflow」再刷新看板。

## 产物说明

| 文件 | 适用客户端 | 说明 |
| --- | --- | --- |
| `output/tvbox.json` | TVBox / 影视仓 / FongMi | 单仓配置，内置探活通过的 `sites` |
| `output/multi.json` | 支持多仓的客户端 | 多仓聚合 `urls`，含自动发现源 |
| `output/multi-manual.json` | 支持多仓的客户端 | 仅手录稳定源，集合不随自动发现漂移 |
| `output/tvbox-fast.json` | TVBox / 影视仓 | 免登在线 + 延迟 < 1.5s 的快速精选 |
| `output/live.json` | TVBox 系客户端 | 直播源 `lives` 配置（CDN 选路后地址，净化源置顶；同时内置于 `tvbox.json` / `tvbox-fast.json`） |
| `output/live.txt` | TVBox 系客户端 / 直接当直播源 | 每日从上游拉取并**净化**（去时间戳伪分组）的自托管频道列表，地址固定不变 |
| `output/live.m3u` | FongMi / 影视仓 / 各类播放器 | 同一份频道列表的 **M3U** 版本（`#EXTINF` + `group-title`），各客户端兼容性最好 |
| `output/live-mini.txt` | TVBox 系客户端 | **诊断用极简源**：2 分组 / 40 频道 / 3.4 KB、每频道 1 条线路。用于二分定位「频道为空」是文件体积问题还是客户端没拉到文件 |
| `output/live-mini.m3u` | FongMi / 影视仓 | 极简源的 M3U 版本，5 KB，排障首选 |
| `output/status.json` 的 `live_status` | 内部 / 看板 | 逐源 raw 与 CDN 的延迟、频道数、最终选路，含净化源记录 |
| `output/healthy.json` | 脚本 / 看板 | 仅可用接口，附延迟、条数、可搜标记 |
| `output/status.json` | 内部 | 探活统计、逐源状态、失败域名建议、连续失败记录 |
| `output/upstream.json` | 其他聚合器 / 人工查阅 | **上游接入卡**：把本仓库当上游引用时该填的全部固定地址与统计，非 TVBox 配置 |
| `output/history/` | 内部 | 最近 8 期历史快照，逐接口连续失败次数 |
| `output/sources.txt` | 支持「名称\|API」的客户端 | 纯文本接口清单 |

## 如何把自己变成上游

「上游」在这个系统里就是**一个配置地址**：别人（或别的聚合器）把你的地址填进 TVBox「配置地址」，你就成了上游。下面按从简到繁四条路径，任选其一即可。

### 路径 A：直接把订阅地址给别人（零改动，推荐）

你现在的产物本身已经是合法上游，地址固定不变、每天自动刷新：

| 别人要填的栏目 | 地址 |
| --- | --- |
| 配置地址（多仓，推荐） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/multi.json` |
| 配置地址（单仓） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox.json` |
| 直播地址（txt） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live.txt` |
| 直播地址（m3u） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live.m3u` |

`output/upstream.json` 是**上游接入卡**，集中列出上面全部地址、格式、该填哪一栏、以及四条加速线路。别的聚合器读它就能自动接入：

```
https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/upstream.json
```

> ⚠️ `upstream.json` 是索引文件，**不是** TVBox 配置，不要把它填进「配置地址」。看板首页也列出了这些地址，可直接复制。

想让其他聚合项目收录你，最有效的是去对方仓库提 Issue / PR，附上「单仓 + 多仓 + 直播」三条地址和一句说明（每日自动探活、地址固定）。多数项目维护的是一份类似 `config/upstreams.json` 的清单。

### 路径 B：让本系统每天把你当上游体检（已内置）

`config/upstreams.json` 里已登记一条 `origin: "self"` 条目，指向自己的 `output/tvbox.json`。它会参与每日探活、出现在看板的状态统计里，但**不会污染订阅内容**：

| 字段 | 当前值 | 作用 |
| --- | --- | --- |
| `origin` | `"self"` | 标记为自建上游；自动发现会跳过自己，不会被当成第三方重复收录 |
| `collect_apis` | `false` | 不从自身配置回灌 CMS 接口 |
| `include_in_multi` | `false` | 不写进对外 `multi.json` / `multi-manual.json` |
| `mirrors` | 3 条 CDN | 体检时按实测延迟选路 |

**为什么默认关掉后两项**（这是自己引用自己最容易踩的坑）：

1. **接口回灌闭环**：若把自身 `tvbox.json` 的 `sites` 读回来当种子，一个接口一旦进了产物，下一轮又会从产物里读回来，永远不会被淘汰，接口池只增不减，探活失去意义。
2. **多仓套娃**：把自己塞进 `multi.json`，客户端打开多仓列表会看到「自己」，选它等于再加载一次当前订阅，没有任何收益。

确实想对外分发本订阅时，把该条目的 `include_in_multi` 改成 `true` 即可（仍建议保持 `collect_apis: false`）。改完推送后，Actions 会自动刷新产物。

### 路径 C：让 GitHub 自动发现收录你

`scripts/discover.py` 每天按 star 排名搜索，条件是：

- `star ≥ 500`（`--min-stars` 可改）；
- 被 `tvbox` / `tvbox配置` / `影视仓 配置` 等关键词命中（写在仓库 name / description / README 里）；
- 仓库**根目录**有合法的 JSON 配置文件（含 `sites` / `urls` / `lives` 等键）；
- 不含成人内容，且不是明显的客户端/工具仓库。

所以要做的是：把仓库设为 Public、补好 description 与 topics（如 `tvbox`、`tvbox-config`、`iptv`）、在根目录放一份配置，并积累 star。**注意**：`discover.py` 会主动排除自己（`self_repos()` 从 `origin=self` 条目和 `GITHUB_REPOSITORY` 推导），所以自己不会被自己发现成第三方源。

### 路径 D：把你自己手里的 CMS 接口加进接口池

如果你有自己的 `api.php/provide/vod` 类接口，直接编辑 `config/api_seeds.json` 的 `sources`：

```json
{"name": "我的源", "api": "https://your.domain/api.php/provide/vod", "origin": "seed"}
```

推送后 Actions 下次运行就会把它纳入逐条探活、去重，并写进 `tvbox.json` 的 `sites`。接口必须能被公网访问、返回标准 CMS JSON，且名称/域名不触发成人过滤。

## 工作原理

1. **自动发现**：每日按 star 排名搜索 GitHub 上的 TVBox 高星仓库（`scripts/discover.py`，多关键词 + star≥500 阈值），读取仓库根目录配置文件，内容校验通过后作为新上游写入 `config/upstreams.json`（标记 `origin=auto`、记录 stars 与发现日期），默认每次最多新增 3 个，自动去重不覆盖手录项。发现依赖 `GITHUB_TOKEN`（Actions 自动注入）。自动上游连续 3 天探活失效会被移除（手录项和手动禁用的条目不受影响），避免清单只增不减；失败次数记在条目的 `misses` 字段，可用 `--max-misses N` 调整阈值。
2. **采集**：`config/upstreams.json` 收录高星项目的配置地址（含自动发现的）。先用 raw 直连确认源站真实存在，再校验内容是否为有效配置体（JSON 配置键 / 接口行），CDN 缓存残留的 HTML、重定向页、图片一律判失效并剔除；确认有效后才挑选可用的 jsDelivr 加速镜像写入多仓。**因此失效上游不会进入 `multi.json`**。
3. **提取**：`config/api_seeds.json` 是真实 CMS API 种子清单；同时从各上游配置里递归解析出 `api.php/provide/vod` 类接口，自动跳过需要 jar 的 Spider（type 3/4）站点。`origin=self` 的自建上游与 `collect_apis:false` 的条目只参与可达性体检、不回灌接口，避免自引用闭环。
4. **探活**：对每个接口按真实 CMS 请求形态（`wd=关键词&ac=detail`、`ac=detail&pg=1` 等）逐条验证。判定已收紧：同一条目必须同时有名称与合法 `http(s)://域名/...` 播放地址、返回码须为成功、且至少半数条目有效才算可用；单纯出现 `http` 字样、空列表、HTML 错误页一律不算。网络层失败（DNS/TLS/超时）只判「未验证」不判死。**成人内容默认过滤**（名称与域名/路径双重检查，种子清单也统一过滤，漏网的「黄色仓库 / 湿乐园 / 91-精品」等已拦截）。
5. **直播处理**：`config/live.json` 逐源实测 raw + 全部 CDN 镜像并校验真实频道数（M3U/TXT/JSON，HTML 缓存页判失效），CDN 优先选路；再把 iptv-api 的 txt 去掉「🕘️更新时间」时间戳伪分组，净化成自托管的 `output/live.txt`（地址固定不变）。`lives` 按「净化源 → 频道数降序」排序后置顶，并统一写入 `live.json` / `tvbox.json` / `tvbox-fast.json`。
6. **去重**：以规范化地址（scheme + host + path，忽略探测参数）为键去重，按延迟排序。
7. **生成**：一次产出全部订阅格式、净化直播列表与上游接入卡，原子写入避免半成品；发布前由 Gatekeeper 20 项硬门禁校验，任一失败即中止。自建上游默认从对外多仓中排除。

## 本地运行

```bash
python scripts/aggregator.py                 # 完整跑（拉取+探活+生成）
python scripts/aggregator.py --skip-probe    # 快速模式：跳过探活
python scripts/aggregator.py --dry-run       # 只统计不写文件
python scripts/aggregator.py --workers 24 --timeout 8
```

仅依赖 Python 3 标准库，无需 `pip install`。

### 测试

```bash
python -m unittest discover -s tests -v    # 89 项，覆盖过滤/探活判定/去重/清理/看板地址/自建上游防闭环
```

Daily Update 工作流在生成订阅前会自动跑测试，测试不过不会发布产物。

### HTTPS 证书校验

默认开启证书与主机名校验。若个别源站使用自签名/过期证书导致探活失败，可**显式列出域名**才跳过校验（不推荐）：

```bash
TVBOX_INSECURE_HOSTS=old.example.com,legacy.example.org python scripts/aggregator.py
```

看板会根据 `GITHUB_REPOSITORY`（Actions 自动注入）或本地 `git remote origin` 自动生成订阅地址，fork 后无需改代码。

## 部署到 GitHub（一次性）

1. 新建一个 **Public** 仓库，把本项目文件全部推上去。
2. 进入 **Actions** 启用工作流（`.github/workflows/update.yml`）。
3. 首次可在 Actions 页面点 **Run workflow** 手动生成一次。
4. Settings → Pages：`Deploy from a branch`，选 `main` / `/root`（可选，用于网页版状态页）。
5. 之后每天北京时间 08:00 自动探活并提交更新，订阅地址始终不变。

## 自定义

- 增删上游配置：编辑 `config/upstreams.json`（`enabled` 控制启停，`mirrors` 填加速地址）。
- 增删接口种子：编辑 `config/api_seeds.json`。
- 调整探活强度：`--workers`（并发）、`--timeout`（单次超时秒数）。
- 放开成人内容：从 `scripts/aggregator.py` 的 `ADULT_PATTERNS` 中移除对应规则（不推荐）。

## 免责声明

本项目仅收集整理网络上公开的配置地址与接口索引，不存储、不分发任何影视内容，也不提供任何解析、破解或绕过版权保护的能力。所有内容所有权归各自上游作者所有。因使用第三方接口产生的任何版权或法律风险由使用者自行承担。若你是上游作者且不希望被收录，请提 Issue。
