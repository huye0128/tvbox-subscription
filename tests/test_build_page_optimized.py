#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新版介绍页生成测试：Tab、复制、搜索、暗色模式与 fork 地址。"""

import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import build_page as B  # noqa: E402


class BuildPageOptimizedTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.out = os.path.join(self.root, "output")
        os.makedirs(self.out)
        self.status = {
            "updated": "2026-12-02 08:00 UTC",
            "summary": {"upstream_total": 2, "upstream_ok": 1,
                        "interfaces_total": 3, "interfaces_ok": 2},
            "status_counts": {"ok": 2, "limited": 1},
            "upstreams": {
                "A": {"state": "ok", "ms": 10, "via": "cdn", "url": "https://a.example/config.json"},
            },
            "live_status": {
                "L": {"state": "ok", "channels": 40, "via": "cdn", "url": "https://l.example/live.m3u"},
            },
            "fail_streaks": [],
            "blacklist_suggestions": [],
            "mirror_stats": {"cdn_ratio": 0.5},
            "gatekeeper": {"passed": 20, "total": 20},
        }
        self.healthy = {
            "total": 2,
            "sites": [{"name": "S", "group": "综合", "latency_ms": 10,
                       "vods": 5, "searchable": True, "api": "https://s.example/api.php/provide/vod"}],
        }
        self.card = {
            "stats": {"live_channels": 40},
            "feeds": {
                "multi": {"url": "https://cdn.jsdelivr.net/gh/test/tvbox@main/output/multi.json",
                          "format": "tvbox-multi", "fill_into": "配置地址(多仓)", "desc": "test"},
            },
        }
        self._write("status.json", self.status)
        self._write("healthy.json", self.healthy)
        self._write("upstream.json", self.card)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, data):
        with open(os.path.join(self.out, name), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def _run(self):
        with mock.patch.object(B, "ROOT", self.root), \
             mock.patch.object(B, "OUT", self.out), \
             mock.patch.object(B, "repo_slug", return_value="test/tvbox"), \
             mock.patch.object(B, "repo_branch", return_value="main"), \
             contextlib.redirect_stdout(io.StringIO()):
            B.main()
        with open(os.path.join(self.root, "index.html"), encoding="utf-8") as f:
            return f.read()

    def test_page_has_new_sections_and_interactions(self):
        page = self._run()
        for text in ("三步开始使用", "为什么用它", "工作原理", "常见问题",
                     'data-tab="config"', 'data-tab="live"', 'data-tab="upstream"',
                     "data-copy=", "status-search", "data-theme-toggle"):
            self.assertIn(text, page)

    def test_addresses_follow_injected_repo(self):
        page = self._run()
        self.assertIn("https://cdn.jsdelivr.net/gh/test/tvbox@main/output/multi.json", page)
        self.assertIn("https://raw.githubusercontent.com/test/tvbox/main/output/multi.json", page)
        self.assertIn("https://cdn.jsdelivr.net/gh/test/tvbox@main/output/live.m3u", page)
        self.assertIn("https://github.com/test/tvbox", page)

    def test_no_unresolved_placeholders(self):
        page = self._run()
        self.assertIsNone(re.search(r"\{\{[a-z_]+\}\}", page))

    def test_live_json_warning_is_present(self):
        page = self._run()
        self.assertIn("live.json", page)
        self.assertIn("分组全空", page)
        self.assertIn("只填 M3U / TXT", page)

    def test_shield_and_dual_output(self):
        page = self._run()
        with open(os.path.join(self.out, "index.html"), encoding="utf-8") as f:
            self.assertEqual(page, f.read())
        with open(os.path.join(self.out, "shield.json"), encoding="utf-8") as f:
            shield = json.load(f)
        self.assertEqual(shield["message"], "1/2 源 · 2 接口")
        self.assertEqual(shield["color"], "orange")

    def test_upstream_tab_falls_back_without_card(self):
        os.remove(os.path.join(self.out, "upstream.json"))
        page = self._run()
        self.assertIn("tvbox-upstream-card/1", page)
        self.assertIn("upstream.json", page)


class BeijingTimeTest(unittest.TestCase):
    """页面时间必须显示北京时间，避免国内用户把 UTC 日期误读成「昨天」。"""

    def test_convert_with_and_without_seconds(self):
        self.assertEqual(B.beijing_time("2026-12-02 08:00 UTC"),
                         ("2026-12-02 16:00", True))
        self.assertEqual(B.beijing_time("2026-12-02 08:05:52 UTC"),
                         ("2026-12-02 16:05", True))

    def test_utc_midnight_becomes_same_day_morning(self):
        # 北京 08:17 的任务在 UTC 是当天 00:17，不应显示成「昨天」
        self.assertEqual(B.beijing_time("2026-12-03 00:17:00 UTC"),
                         ("2026-12-03 08:17", True))

    def test_cross_day_rollover(self):
        self.assertEqual(B.beijing_time("2026-12-02 23:30 UTC"),
                         ("2026-12-03 07:30", True))

    def test_unparsable_value_is_returned_as_is(self):
        self.assertEqual(B.beijing_time("yesterday"), ("yesterday", False))
        self.assertEqual(B.beijing_time(""), ("", False))

    def test_page_renders_beijing_time_and_keeps_utc_tooltip(self):
        case = BuildPageOptimizedTest("test_page_has_new_sections_and_interactions")
        case.setUp()
        try:
            page = case._run()
            self.assertIn("更新：2026-12-02 16:00（北京时间）", page)
            self.assertIn('title="UTC 2026-12-02 08:00 UTC"', page)
            self.assertIn("最近更新 2026-12-02 16:00（北京时间）", page)
            self.assertNotIn("更新：2026-12-02 08:00 UTC", page)
        finally:
            case.tearDown()


if __name__ == "__main__":
    unittest.main()
