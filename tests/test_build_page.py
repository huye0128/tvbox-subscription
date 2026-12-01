#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""看板仓库地址生成测试（fork 后无需改代码）。"""

import os
import sys
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import build_page as B  # noqa: E402


class RepoInfoTest(unittest.TestCase):

    def test_urls_follow_current_repo(self):
        urls = B.repo_urls("myfork/tvbox-subscription", "dev")
        self.assertEqual(urls["multi"],
                         "https://raw.githubusercontent.com/myfork/tvbox-subscription/dev/output/multi.json")
        self.assertEqual(urls["tvbox"],
                         "https://cdn.jsdelivr.net/gh/myfork/tvbox-subscription@dev/output/tvbox.json")
        self.assertEqual(urls["live"],
                         "https://raw.githubusercontent.com/myfork/tvbox-subscription/dev/output/live.json")

    def test_no_repo_returns_none(self):
        self.assertIsNone(B.repo_urls("", "main"))

    def test_slug_from_actions_env(self):
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "someone/other-repo"}):
            self.assertEqual(B.repo_slug(), "someone/other-repo")

    def test_slug_from_git_remote(self):
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": ""}), \
             mock.patch.object(B, "_git", return_value="https://github.com/owner/repo.git"):
            self.assertEqual(B.repo_slug(), "owner/repo")

    def test_branch_from_git(self):
        with mock.patch.dict(os.environ, {"GITHUB_REF_NAME": ""}), \
             mock.patch.object(B, "_git", return_value="feature/test"):
            self.assertEqual(B.repo_branch(), "feature/test")


if __name__ == "__main__":
    unittest.main()
