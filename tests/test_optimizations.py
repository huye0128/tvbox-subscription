#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本轮优化的行为回归：域名归一化、门禁 O(n) 重复检测、fork 友好配置。"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import discover as D  # noqa: E402
import gatekeeper as G  # noqa: E402


class NormalizeHostTest(unittest.TestCase):

    def test_strips_only_leading_www_prefix(self):
        self.assertEqual(D.norm_host("WWW.Example.COM"), "example.com")
        self.assertEqual(D.norm_host("example.com"), "example.com")

    def test_does_not_eat_wwweb_or_www2(self):
        # lstrip("www.") 会把这些域名削错，是本次修复的核心回归点
        self.assertEqual(D.norm_host("wwweb.com"), "wwweb.com")
        self.assertEqual(D.norm_host("www2.example.com"), "www2.example.com")
        self.assertEqual(D.norm_host("ww.example.com"), "ww.example.com")

    def test_empty_input(self):
        self.assertEqual(D.norm_host(""), "")
        self.assertEqual(D.norm_host(None), "")

    def test_url_host_uses_same_rule(self):
        self.assertEqual(D.url_host("https://wwweb.com/a.json"), "wwweb.com")


class GatekeeperDuplicateTest(unittest.TestCase):

    def test_duplicate_keys_reported(self):
        tvbox = {"spider": "", "parses": [], "flags": [], "version": "1.0",
                 "lives": [], "sites": [{"key": "dup", "api": "https://a.com/api.php/provide/vod",
                                        "name": "A", "quality": "online", "searchable": 1},
                                       {"key": "dup", "api": "https://b.com/api.php/provide/vod",
                                        "name": "B", "quality": "online", "searchable": 1}]}
        rules = []
        G.validate_tvbox(tvbox, rules, sites=tvbox["sites"])
        r2 = next(r for r in rules if r["rule"] == "R2_UNIQUE_KEY")
        self.assertFalse(r2["pass"])

    def test_missing_key_does_not_crash_sorted(self):
        """key 为 None 时 sorted 不能抛 TypeError（改用 key=str）。"""
        tvbox = {"sites": [{"api": "https://a.com/api.php/provide/vod"},
                           {"api": "https://b.com/api.php/provide/vod"}]}
        rules = []
        G.validate_tvbox(tvbox, rules, sites=tvbox["sites"])
        self.assertTrue(any(r["rule"] == "R2_UNIQUE_KEY" for r in rules))


if __name__ == "__main__":
    unittest.main()
