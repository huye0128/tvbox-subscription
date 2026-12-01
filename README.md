# TVBox 订阅聚合器

聚合 GitHub 上 star 排名靠前的 TVBox 相关项目的公开视频接口，每日自动探活、去重、分类，生成 TVBox / 影视仓 / FongMi 可直接导入的订阅，**多仓聚合，地址固定不变，配一次即可**。

> 本项目只是配置文本生成与管理工具，只输出供客户端读取的 JSON / TXT，不存储、不缓存、不代理、不分发任何音视频内容。请遵守所在地法律法规，仅用于个人学习与技术交流。

## 订阅地址（把下面任意一个填进 TVBox「设置 → 配置地址」）

部署到你自己的 GitHub 仓库后，把 `huye0128/tvbox-subscription` 替换即可，地址固定不变：

| 用途 | 地址 |
| --- | --- |
| 多仓聚合（推荐，一次加载全部上游配置） | `https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/multi.json` |
| 单仓直连（已探活去重的接口，直接内置 sites） | `https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/tvbox.json` |
| jsDelivr CDN 加速（国内推荐） | `https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/tvbox.json` |
| 直播源配置 | `https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/live.json` |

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

## 如何查看每日自动结果

每天北京时间 12:00 自动跑完后，用下面任一方式查看结果：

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
| `output/multi.json` | 支持多仓的客户端 | 多仓聚合 `urls`，一次加载全部上游 |
| `output/live.json` | TVBox 系客户端 | 直播源 `lives` 配置 |
| `output/healthy.json` | 脚本 / 看板 | 仅可用接口，附延迟、条数、可搜标记 |
| `output/status.json` | 内部 | 探活统计与逐源状态 |
| `output/sources.txt` | 支持「名称\|API」的客户端 | 纯文本接口清单 |

## 工作原理

1. **自动发现**：每日按 star 排名搜索 GitHub 上的 TVBox 高星仓库（`scripts/discover.py`，多关键词 + star≥500 阈值），读取仓库根目录配置文件，内容校验通过后作为新上游写入 `config/upstreams.json`（标记 `origin=auto`、记录 stars 与发现日期），默认每次最多新增 3 个，自动去重不覆盖手录项。发现依赖 `GITHUB_TOKEN`（Actions 自动注入）。
2. **采集**：`config/upstreams.json` 收录高星项目的配置地址（含自动发现的）。先用 raw 直连确认源站真实存在，再校验内容是否为有效配置体（JSON 配置键 / 接口行），CDN 缓存残留的 HTML、重定向页、图片一律判失效并剔除；确认有效后才挑选可用的 jsDelivr 加速镜像写入多仓。**因此失效上游不会进入 `multi.json`**。
3. **提取**：`config/api_seeds.json` 是真实 CMS API 种子清单；同时从各上游配置里递归解析出 `api.php/provide/vod` 类接口，自动跳过需要 jar 的 Spider（type 3/4）站点。
4. **探活**：对每个接口按真实 CMS 请求形态（`wd=关键词&ac=detail`、`ac=detail&pg=1` 等）逐条验证，只有返回「含名称且带可播放链接的 VOD 列表」才算可用。网络层失败（DNS/TLS/超时）只判「未验证」不判死，避免误杀。**成人内容默认过滤**。
5. **去重**：以规范化地址（scheme + host + path，忽略探测参数）为键去重，按延迟排序。
6. **生成**：一次产出六种订阅格式，原子写入避免半成品。

## 本地运行

```bash
python scripts/aggregator.py                 # 完整跑（拉取+探活+生成）
python scripts/aggregator.py --skip-probe    # 快速模式：跳过探活
python scripts/aggregator.py --dry-run       # 只统计不写文件
python scripts/aggregator.py --workers 24 --timeout 8
```

仅依赖 Python 3 标准库，无需 `pip install`。

## 部署到 GitHub（一次性）

1. 新建一个 **Public** 仓库，把本项目文件全部推上去。
2. 进入 **Actions** 启用工作流（`.github/workflows/update.yml`）。
3. 首次可在 Actions 页面点 **Run workflow** 手动生成一次。
4. Settings → Pages：`Deploy from a branch`，选 `main` / `/root`（可选，用于网页版状态页）。
5. 之后每天北京时间 12:00 自动探活并提交更新，订阅地址始终不变。

## 自定义

- 增删上游配置：编辑 `config/upstreams.json`（`enabled` 控制启停，`mirrors` 填加速地址）。
- 增删接口种子：编辑 `config/api_seeds.json`。
- 调整探活强度：`--workers`（并发）、`--timeout`（单次超时秒数）。
- 放开成人内容：从 `scripts/aggregator.py` 的 `ADULT_PATTERNS` 中移除对应规则（不推荐）。

## 免责声明

本项目仅收集整理网络上公开的配置地址与接口索引，不存储、不分发任何影视内容，也不提供任何解析、破解或绕过版权保护的能力。所有内容所有权归各自上游作者所有。因使用第三方接口产生的任何版权或法律风险由使用者自行承担。若你是上游作者且不希望被收录，请提 Issue。
