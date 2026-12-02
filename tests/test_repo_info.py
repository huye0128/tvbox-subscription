#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仓库信息统一模块测试：地址生成与配置占位符展开。"""

import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import repo_info as R  # noqa: E402


class RepoUrlsTest(unittest.TestCase):

    def test_urls_follow_slug_and_branch(self):
        u = R.urls("someone/fork", "dev")
        self.assertEqual(u["multi"],
                         "https://raw.githubusercontent.com/someone/fork/dev/output/multi.json")
        self.assertEqual(u["tvbox"],
                         "https://cdn.jsdelivr.net/gh/someone/fork@dev/output/tvbox.json")
        self.assertEqual(u["live"],
                         "https://raw.githubusercontent.com/someone/fork/dev/output/live.json")
        self.assertEqual(u["branch"], "dev")

    def test_no_slug_returns_none(self):
        self.assertIsNone(R.urls("", "main"))

    def test_slug_prefers_actions_env(self):
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "a/b"}):
            self.assertEqual(R.slug(), "a/b")

    def test_branch_falls_back_to_main(self):
        with mock.patch.dict(os.environ, {"GITHUB_REF_NAME": "HEAD"}), \
             mock.patch.object(R, "_git", return_value="HEAD"):
            self.assertEqual(R.branch(), "main")


class ExpandTest(unittest.TestCase):

    def test_recursive_expand(self):
        cfg = {
            "primary": "https://cdn.jsdelivr.net/gh/{slug}@{branch}/output/live.txt",
            "mirrors": ["https://raw.githubusercontent.com/{slug}/{branch}/output/live.txt"],
            "nested": {"owner": "{owner}", "repo": "{repo}", "keep": 42},
        }
        out = R.expand_placeholders(cfg, "me/repo", "dev")
        self.assertEqual(
            out["primary"],
            "https://cdn.jsdelivr.net/gh/me/repo@dev/output/live.txt")
        self.assertEqual(
            out["mirrors"][0],
            "https://raw.githubusercontent.com/me/repo/dev/output/live.txt")
        self.assertEqual(out["nested"],
                         {"owner": "me", "repo": "repo", "keep": 42})
        self.assertIn("{slug}", cfg["primary"], "原对象不得被就地修改")

    def test_unknown_repo_keeps_value_unchanged(self):
        cfg = {"url": "https://cdn.jsdelivr.net/gh/{slug}@{branch}/x.json"}
        self.assertEqual(R.expand_placeholders(cfg, "", "main"), cfg)

    def test_real_configs_expand_to_current_repo(self):
        """两份配置里的占位符展开后必须指向当前仓库，不再残留花括号。"""
        slug, branch = "huye0128/tvbox-subscription", "main"
        for name in ("live.json", "upstreams.json"):
            with open(os.path.join(ROOT, "config", name), encoding="utf-8") as f:
                cfg = json.load(f)
            out = R.expand_placeholders(cfg, slug, branch)
            blob = json.dumps(out, ensure_ascii=False)
            self.assertNotIn("{slug}", blob)
            self.assertNotIn("{branch}", blob)
            self.assertIn(slug, blob)


if __name__ == "__main__":
    unittest.main()
