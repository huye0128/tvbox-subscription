<div align="center">

<img src="./assets/logo.png" alt="虎爺 TVBox" width="96" />

# 🐯 虎爺 ┃ TVBox 全功能精选订阅

**免登秒播置顶 · 230 站全网聚搜 · 10 项硬门禁 · 每日自动测活剔死链**

[![Star 收藏](https://img.shields.io/github/stars/huye0128/tvbox-subscription?style=flat-square&color=gold&label=Star%20%E6%94%B6%E8%97%8F)](https://github.com/huye0128/tvbox-subscription/stargazers)
[![最近更新](https://img.shields.io/github/last-commit/huye0128/tvbox-subscription?style=flat-square&color=blue&label=%E6%9C%80%E8%BF%91%E6%9B%B4%E6%96%B0)](https://github.com/huye0128/tvbox-subscription/commits/main)
[![接口状态](https://img.shields.io/badge/接口状态-高速存活-brightgreen?style=flat-square)](https://github.com/huye0128/tvbox-subscription)
[![精选站源](https://img.shields.io/badge/精选站源-230%20站-blue?style=flat-square)](./output/1.json)
[![聚搜支持](https://img.shields.io/badge/聚搜换源-156%20站-ff69b4?style=flat-square)](./output/1.json)
[![安全门禁](https://img.shields.io/badge/Gatekeeper-10%20项全过-red?style=flat-square)](./scripts/gatekeeper_v3.py)

[🚀 一键订阅](#-订阅地址) · [✨ 核心优势](#-核心优势) · [📊 接口构成](#-接口构成) · [📥 客户端下载](#-客户端下载) · [📖 三步导入](#-三步导入) · [💡 常见问题](#-常见问题)

</div>

<p align="center">
  以 <b>niubihu1/tvbox</b> 架构为骨架，融合 25175/tvyuan、qist/tvbox 等社区优秀项目，
  叠加本仓库双轮实测的高速 CMS 接口。经并发测活与 <b>10 项 Gatekeeper 硬门禁</b> 自动剔除死链，
  每日自动巡检更新。<br>
  站源与底座致谢：感谢 <b>牛虎、肥猫、饭太硬、摸鱼、王二小、EasyTV、俊于、道长、心魔</b> 等一线大仓作者的持续维护与无私分享。
</p>

---

## 🚀 订阅地址

> [!TIP]
> **99% 的用户只需复制下面这一条主力单仓接口**：点击代码框右上角 **复制图标**，粘贴到播放器 **「设置 ➔ 配置地址」** 确定即可（点播、4K 网盘、电视直播一站全包）。

```text
https://gh-proxy.org/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/1.json
```

### 🧩 扩展接口（按需选用）

* **📦 精选多仓聚合**（[`tv8.json`](./output/tv8.json) · 16 线 · 适用 影视仓 TV / 月光宝盒 / FongMi 多仓）
  ```text
  https://gh-proxy.org/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/tv8.json
  ```

* **🪜 主流大仓天梯**（[`自用仓库.txt`](./output/%E8%87%AA%E7%94%A8%E4%BB%93%E5%BA%93.txt) · 22 线 · 一键切换肥猫、饭太硬、摸鱼儿等一线大仓）
  ```text
  https://gh-proxy.org/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/%E8%87%AA%E7%94%A8%E4%BB%93%E5%BA%93.txt
  ```

* **📺 独立电视直播**（推荐高可用档 [`live-good.m3u`](./output/live-good.m3u) · 全 m3u8 / 每频道 3 条线路，兼容性最好）
  ```text
  https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/live-good.m3u
  ```
  * 全量档 [`live.txt`](./output/live.txt)（1,999 条流）备用：`https://gh-proxy.org/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/live.txt`
  * 适用 TVBox / TiviMate / APTV / PotPlayer

> [!IMPORTANT]
> **直播源只能填在播放器的「直播地址 / 自定义直播源」栏，不要填到「配置地址」栏**（那里只放 JSON 配置）。影视仓 / TVBox：设置 → 直播 → 自定义直播源 → 粘贴 M3U 地址。单个频道播放失败时，在同一频道的多条线路间切换即可。

<details>
<summary>🌐 备用加速节点与 GitHub 原始直连（主线超时或海外网络请点此展开）</summary>

* **备用加速线路（jsDelivr CDN）**：
  ```text
  https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/1.json
  ```

* **GitHub 原始直连（无加速前缀，适合海外网络或透明代理）**：
  ```text
  https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/1.json
  ```

* **老盒子兼容档**（去掉弹幕 / IJK 等新字段，减少解析崩溃）：
  ```text
  https://gh-proxy.org/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/tvbox-compat.json
  ```

</details>

---

## ✨ 核心优势

| 传统接口常见痛点 | 🐯 虎爺接口的工程解法 |
| :--- | :--- |
| **一打开前排全是要扫码的网盘，不买会员根本看不了** | **免登秒播前置**：前 20 席位锁定免扫码在线即开即播旗舰站；`#1` 配置中心一码授权即可全盘畅看 4K 原画。 |
| **冷门老剧搜不到、点进去只有一条线还卡死** | **全网聚搜大满贯**：**156 站** 开启聚搜换源，**208 站** 可搜索，并叠加 **55 条** 双轮实测高速 CMS 采集站兜底。 |
| **上游突然删文件 404，或外链脚本跑路全站瘫痪** | **本地基线 + 自托管 Spider**：主 Spider 与 md5 指纹物理落库，不受外部域名单点失效影响；配置字段严格 12 项。 |
| **接口用几天就大面积失效，无人维护只能到处重新找** | **云端日更保活**：GitHub Actions 每天自动并发探活，自动剔除 404/500 死链、按实测延迟重排首屏。 |
| **老电视盒加载配置就闪退 / SSL 握手失败** | **兼容档 + 局域网服务**：`tvbox-compat.json` 精简根字段，`scripts/serve_local.py` 提供局域网 HTTP 直连，绕开老内核 TLS 限制。 |

---

## 📊 接口构成

基于牛虎「纯单 Spider 原生 DEX」架构，从社区优秀项目与全网候选中测活、去重、剔除死链后组装：

| 模块 | 当前规格 | 核心说明 |
| :--- | :--- | :--- |
| **点播站源** | **230 站**（208 可搜 / 156 聚搜 / 176 换源） | 单仓型 175 站 + 实测 CMS 采集 55 站；免登在线、4K 网盘、特色专区分区排列 |
| **首屏排位** | **豆瓣热播 + 配置中心 + 免登旗舰阵** | `#0` 豆瓣热播、`#1` 配置中心、`#2–#20` 免扫码即点即播 |
| **Spider 核心** | **单 Spider + md5 指纹（0 外挂 Jar）** | `assets/easy12.11.png` 本地自托管，DEX 类名逐站校验，免疫反代屏蔽 |
| **视频解析** | **15 路** | 首位通用 `Web` 聚合 + 14 路测速优选解析 |
| **电视直播** | **14 路** / [`live.txt`](./output/live.txt) 1,999 流 | 含公网直播 + 本地飞羊，带 EPG / 台标 |
| **观影配套** | **弹幕 + 去广告 + DoH** | 原生 `9978` 实时弹幕、6 条去广告切片规则、7 组抗污染 DoH |
| **工程兼容** | **零重复 Key · 零相对路径 · 全 ASCII URL** | `dupK=0`、`rel=0`、`nonAsc=0`，老旧盒子 OkHttp 稳定加载不崩溃 |

---

## 🛡️ 工程保障

```mermaid
flowchart LR
    A["牛虎基线 + 社区优秀项目<br/>230 站 / 双轮实测"] --> B["并发探活与自愈<br/>死链清零 · 延迟排序 · 免登前置"]
    B --> C["10 项 Gatekeeper 硬门禁<br/>DEX 类名 · 指纹一致 · 零冲突"]
    C --> D["同步交付本仓库<br/>1.json · tv8.json · 自用仓库.txt · live.txt"]
```

### 🔄 日更保活机制（无需人工干预）

订阅地址固定不变，云端每天自动刷新，配一次长期可用：

| 环节 | 机制 | 说明 |
| :--- | :--- | :--- |
| **定时触发** | 双 cron 错峰冗余 | 主流程北京时间 `08:25 / 20:25`，独立触发器 `08:17 / 20:17`；两条错峰，互为备份，GitHub 高峰调度延迟也不怕漏更。 |
| **幂等补活** | 以产物 `build` 日期为准 | 触发器先看线上产物是否已是当天，是则跳过，否则补触发——刷新后即使有代码提交也不会误判重复。 |
| **保活心跳** | 每天自动提交 | 每次刷新产生 `chore: 刷新 TVBox 订阅` 提交，仓库保持活跃，永远不会因 60 天无活动被 GitHub 停用定时任务。 |
| **新鲜度闸门** | `check_freshness.py` | 日更末尾强制校验产物是当天，陈旧即以非零码失败，杜绝「假绿」；门禁 + 页面 + 新鲜度三重自检。 |
| **CDN 同步** | 主动 purge | 每次发布后主动刷新 jsDelivr 缓存，保证固定地址拿到的永远是最新产物。 |

> **随时体检**：运行 `python scripts/check_freshness.py --online`，一秒确认产物是否新鲜、线上是否已同步。

<details>
<summary>🔒 点击展开：Gatekeeper 10 项自动化门禁铁律明细</summary>

| 规则 | 检查项 | 守护内容 |
| :---: | :--- | :--- |
| **R01** | **JSON 与唯一 Key** | 校验配置合法性，严禁站点 Key 重复与 Git 冲突标记残留 |
| **R02** | **首页导航与配置中心** | `#0` 必须为豆瓣热播且禁用 `filterable`，`#1` 严格绑定配置中心 |
| **R03** | **直播源完整性** | 校验直播线路数量与 `live.txt` 分类 / 流数量 |
| **R04** | **免登秒播置顶** | 前 20 席位严禁被需扫码网盘源挤占 |
| **R05** | **4K 网盘防越界** | 主流网盘源完备，`ext.site` 严禁空数组与已知死链 |
| **R06** | **纯单 Spider 与聚搜率** | 零外挂 Jar，强制搜索 / 快搜 / 换源各 ≥100 站 |
| **R07** | **DEX 字节码零缺失** | 逐一核对 `csp_X` 与 Spider DEX 内真实类名，杜绝 `ClassNotFound` |
| **R08** | **Spider 指纹校验** | 配置 `;md5;` 与本地物理 JAR 严格一致 |
| **R09** | **纯净链路与编码** | 严禁多层代理、外挂 Jar、相对路径与非 ASCII URL |
| **R10** | **防闪退根结构** | 严格 12 个根字段，核验弹幕、规则、解析、DoH 与 Logo |

</details>

---

## 📥 客户端下载

> **选型一句话指南**：安卓电视/手机主力首选 **FongMi 影视**；喜欢随时切换多条路线选 **影视仓 + `tv8.json`**；老旧低内存电视盒选 **TVBox Takagen99**。（电视多为 32 位 `armeabi_v7a`，新盒子/手机多为 64 位 `arm64_v8a`）

### 📺 电视 TV / 盒子端

| 播放器 | 推荐版本 | 特点 | 下载地址 |
| :--- | :---: | :--- | :--- |
| **FongMi 影视 (蜂蜜)** | `v5.9.3` | 开源口碑首选，原生 TV 架构、流畅且支持杜比 | [32位通用](https://gh-proxy.org/https://github.com/FongMi/Release/releases/download/5.9.3/leanback-armeabi_v7a.apk) ｜ [64位](https://gh-proxy.org/https://github.com/FongMi/Release/releases/download/5.9.3/leanback-arm64_v8a.apk) ｜ [夸克](https://pan.quark.cn/s/b55be5547a68) ｜ [UC](https://drive.uc.cn/s/f8e067cede5f4?public=1) |
| **TVBox Takagen99** | `20260227` | 轻量低内存，老旧安卓盒子兼容性好 | [32位通用](https://gh-proxy.org/https://raw.githubusercontent.com/youhunwl/TVAPP/main/TVBox/TVBox_takagen99_20260227-1116-armeabi-generic-java.apk) ｜ [64位](https://gh-proxy.org/https://raw.githubusercontent.com/youhunwl/TVAPP/main/TVBox/TVBox_takagen99_20260227-1116-arm64-generic-java.apk) |
| **月光宝盒 Max** | `20260926` | 界面美观，支持单仓/多仓切换 | [APK直链](https://gh-proxy.org/https://raw.githubusercontent.com/youhunwl/TVAPP/main/%E5%BD%B1%E8%A7%86/%E6%9C%88%E5%85%89%E5%AE%9D%E7%9B%92/%E6%9C%88%E5%85%89%E5%AE%9D%E7%9B%92Max1017.apk) ｜ [夸克](https://pan.quark.cn/s/a2c78537f5df) |
| **影视仓 原版 TV** | `v6.2.14` | 原生支持多仓与 `tv8.json` 聚合切换 | [32位通用](https://gh-proxy.org/https://raw.githubusercontent.com/youhunwl/TVAPP/main/%E5%BD%B1%E8%A7%86/%E5%BD%B1%E8%A7%86%E4%BB%93/%E5%BD%B1%E8%A7%86%E4%BB%93-TV6.2.14-32%E4%BD%8D.apk) ｜ [64位](https://gh-proxy.org/https://raw.githubusercontent.com/youhunwl/TVAPP/main/%E5%BD%B1%E8%A7%86/%E5%BD%B1%E8%A7%86%E4%BB%93/%E5%BD%B1%E8%A7%86%E4%BB%93-TV6.2.14-64%E4%BD%8D.apk) |

### 📱 手机 / 平板端

| 播放器 | 推荐版本 | 特点 | 下载地址 |
| :--- | :---: | :--- | :--- |
| **FongMi 影视 手机版** | `v5.9.3` | 触控手势、画中画与一键投屏体验最佳 | [64位](https://gh-proxy.org/https://github.com/FongMi/Release/releases/download/5.9.3/mobile-arm64_v8a.apk) ｜ [32位](https://gh-proxy.org/https://github.com/FongMi/Release/releases/download/5.9.3/mobile-armeabi_v7a.apk) |
| **影视仓 手机平板优化版** | `v3.3.1` | 适配手机/平板横竖屏，支持多仓管理 | [APK直链](https://gh-proxy.org/https://raw.githubusercontent.com/youhunwl/TVAPP/main/%E5%BD%B1%E8%A7%86/%E5%BD%B1%E8%A7%86%E4%BB%93/%E5%BD%B1%E8%A7%86%E4%BB%93%E6%89%8B%E6%9C%BA%E7%89%88_3.3.1_360.apk) |

---

## 📖 三步导入

1. **打开设置**：打开电视端 **FongMi / TVBox / 影视仓**，进入 **「设置」➔「配置地址」**；
2. **手机扫码推送**（告别遥控器打字）：保证手机与电视处于同一 Wi-Fi，用手机浏览器或微信扫描屏幕二维码（或访问页面显示的 `http://192.168.x.x:9978`）；
3. **填入接口并确定**：粘贴上方主线地址并点击确定：
   ```text
   https://gh-proxy.org/https://raw.githubusercontent.com/huye0128/tvbox-subscription/main/output/1.json
   ```

---

## 💡 常见问题

**Q1：播放偶发卡顿、只有声音没画面，或提示解码失败？**
* 在播放器 **「设置 ➔ 解码设置」** 中，将默认播放器或解码模式在 **IJK 硬解 / EXO** 之间切换尝试；4K 高码率片源建议优先开启硬解。

**Q2：如何使用 4K 原画网盘源（阿里 / 夸克 / UC）？**
* 切到首页第 2 位 **`🐯 配置中心`**，用手机对应网盘客户端扫码登录授权一次即可全盘通用。

**Q3：提示“无法获取配置 / 下载超时”怎么办？**
* 运营商偶发污染 DNS 时，可将电视 Wi-Fi 的 DNS 改为 `223.5.5.5` 或 `119.29.29.29`；
* 也可切换为备用加速线路（jsDelivr）：`https://cdn.jsdelivr.net/gh/huye0128/tvbox-subscription@main/output/1.json`；
* 老盒子若报 `SSL handshake aborted`，请改用 `tvbox-compat.json` 或运行 `scripts/serve_local.py` 走局域网 HTTP。

**Q4：找不到极冷门老剧怎么办？**
* 默认全站已有 **156** 个开启聚搜的站点；如前排未命中，可继续向下滚动到 **实测 CMS 采集专区**，或切至多仓列表 [`自用仓库.txt`](./output/%E8%87%AA%E7%94%A8%E4%BB%93%E5%BA%93.txt) 中的其他线路补充。

**Q5：某个站源失效或有想加的片源怎么反馈？**
* 欢迎直接前往 [Issues 问题反馈区](https://github.com/huye0128/tvbox-subscription/issues) 留言，我们会结合自动化探针及时排查修复。

---

## ⚖️ 免责声明

* 本项目所有配置、规则、解析与接口链接均整理自公开网络与开源社区，仅作个人技术研究与多媒体协议学习交流；
* 本仓库不制作、不存储任何音视频文件，亦不参与任何商业收费行为；如有版权或侵权问题请通过 Issue 联系删除。

<div align="center">

### ⭐ 如果这个项目帮到了你，欢迎点亮右上角 **Star** 收藏防走丢！

</div>
