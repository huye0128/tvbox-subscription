#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""共享内容过滤规则：成人内容识别。

设计原则：
  - 只识别明确的成人/擦边信号，避免"色""艳""av"这类过短通用片段误杀正常影视源。
  - 同时检查显示名称与接口 URL（域名 + 路径），避免"名称正常但域名是成人站"漏网。
  - 供 aggregator.py / discover.py 共用，避免各脚本规则不一致。

用法：
    from content_filter import is_adult
    if is_adult(name, api_url):
        continue
"""

import re
import urllib.parse

# 名称/路径中的成人关键词。短英文词用数字/字母边界包裹，防止误伤
# available / avatar / 角色 / 色彩 等正常词。
ADULT_RE = re.compile(
    r"成人|色情|黄色|淫秽|淫乱|强奸|性爱|做爱|自慰|偷拍|艳照|湿乐园|番号|麻豆|玉兔"
    r"|福利|擦边|少妇|熟女|人妻|萝莉|丝袜|制服|诱惑|性感|毛片|成人片"
    # X色仓库 / 色仓库：明确成人向命名。刻意不使用「色资源/色影视/色站」等
    # 泛词，否则会误杀「特色资源」「色彩影视」这类正常名称。
    r"|(?<![a-z0-9])x\s*色|色仓库"
    r"|91\s*[-_·]?\s*精品|91\s*[-_·]?\s*(?:av|porn)"
    r"|(?<![a-z0-9])(?:av|gav|jav|porn|xxx|nsfw|hentai|erotic|adult|sex|milf|slut)(?![a-z0-9])"
    r"|18\s*\+"
    # R18 / 文件名 R18.json / 仓库名以 -18 结尾（如 TVBox-zyjk-18）
    r"|(?<![a-z0-9])r\s*18(?![a-z0-9])"
    r"|(?:^|[-_\s])18(?:$|[-_\s.])",
    re.I,
)

# 成人站常见域名形态：xxavs.com / jav9.com / av01.tv / 91porn.me 等
ADULT_HOST_RE = re.compile(
    r"(?<![a-z0-9])(?:[a-z0-9-]{0,3}av(?:[0-9]|s|day|fun|tv|so|me|one)?"
    r"|91(?:av|porn|jp)[a-z0-9]*|hsck(?:zy)?\d*)"
    r"\.(?:com|net|org|me|tv|cc|xyz|top|club|vip|io|la|su)(?![a-z0-9])",
    re.I,
)


def is_adult(name="", url=""):
    """判断一个站点/上游是否含成人内容信号。name 与 url 任一命中即为 True。"""
    if name and ADULT_RE.search(str(name)):
        return True
    if not url:
        return False
    try:
        parsed = urllib.parse.urlparse(str(url).strip())
    except Exception:
        return bool(ADULT_RE.search(str(url)))
    host = (parsed.hostname or "").lower()
    if ADULT_HOST_RE.search(host):
        return True
    # 路径分隔符换成空格，使独立英文词可按边界匹配
    path = urllib.parse.unquote(parsed.path or "").replace("/", " ").replace("_", " ")
    return bool(ADULT_RE.search(path))