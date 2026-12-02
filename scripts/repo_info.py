#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一的仓库信息推断与配置占位符展开。

之前 aggregator 与 build_page 各写了一份 git remote 推断逻辑，且
config/live.json、config/upstreams.json 里把 owner/repo 写死，导致 fork
之后订阅地址仍指向原仓库。这里收敛成单一来源：

  - slug() / branch()   优先读 Actions 注入的环境变量，其次读 git remote
  - urls()              生成各条线路的订阅地址（保持 build_page.repo_urls 兼容）
  - expand_placeholders()  把配置里的 {slug} / {branch} / {owner} / {repo}
                           递归展开成真实值，让配置文件与仓库解耦

仅用标准库，可直接被同目录脚本 import。
"""

import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_PLACEHOLDERS = ("{slug}", "{branch}", "{owner}", "{repo}")


def _git(*args):
    """读取本地 git 信息，失败时返回空串（环境可能不是 git 仓库）。"""
    try:
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL,
            text=True, timeout=5).strip()
    except Exception:
        return ""


def slug(git_func=None):
    """返回 owner/repo；无法推断时返回空串。

    git_func 可选，供调用方注入自己的 git 读取函数（保持既有测试可注入）。
    """
    env_slug = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if "/" in env_slug:
        return env_slug
    read_git = git_func or _git
    remote = read_git("remote", "get-url", "origin")
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", remote)
    return m.group(1) if m else ""


def branch(git_func=None):
    """返回当前分支名；无法推断时回退 main。"""
    env_branch = os.environ.get("GITHUB_REF_NAME", "").strip()
    if env_branch and env_branch != "HEAD":
        return env_branch
    read_git = git_func or _git
    local = read_git("rev-parse", "--abbrev-ref", "HEAD")
    return local if local and local != "HEAD" else "main"


def urls(repo_slug=None, repo_branch=None):
    """生成订阅地址字典；slug 为空时返回 None。

    返回的键名与历史版本保持一致，build_page / 既有测试都依赖这些键。
    """
    repo_slug = repo_slug if repo_slug is not None else slug()
    repo_branch = repo_branch or branch()
    if not repo_slug or "/" not in repo_slug:
        return None
    raw = "https://raw.githubusercontent.com/%s/%s/output/%%s" % (
        repo_slug, repo_branch)
    cdn = "https://cdn.jsdelivr.net/gh/%s@%s/output/%%s" % (
        repo_slug, repo_branch)
    return {
        "multi": raw % "multi.json",
        "multi_cdn": cdn % "multi.json",
        "tvbox": cdn % "tvbox.json",
        "live": raw % "live.json",
        "live_cdn": cdn % "live.json",
        "multi_manual": raw % "multi-manual.json",
        "manual_cdn": cdn % "multi-manual.json",
        "fast": cdn % "tvbox-fast.json",
        "slug": repo_slug,
        "branch": repo_branch,
    }


def expand_placeholders(value, repo_slug=None, repo_branch=None):
    """递归展开配置里的 {slug}/{branch}/{owner}/{repo} 占位符。

    推断不出仓库时原样返回，避免把地址展开成无效的空串。
    支持 dict / list / str / 其他标量，返回同结构的新对象（不改原对象）。
    """
    repo_slug = repo_slug if repo_slug is not None else slug()
    repo_branch = repo_branch or branch()
    if not repo_slug:
        return value
    owner, _, repo = repo_slug.partition("/")
    mapping = {"{slug}": repo_slug, "{branch}": repo_branch,
               "{owner}": owner, "{repo}": repo}

    def walk(v):
        if isinstance(v, str):
            if not any(p in v for p in _PLACEHOLDERS):
                return v
            for k, val in mapping.items():
                v = v.replace(k, val)
            return v
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    return walk(value)
