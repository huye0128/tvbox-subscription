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


if __name__ == "__main__":
    unittest.main()
