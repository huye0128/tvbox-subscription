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
        # build-report.json 是页面更新时间的唯一权威来源（status.json 已遗留）
        self.report = {
            "build": "20261202",
            # 故意与 status.json 的 updated(08:00 UTC) 不同，验证页面只认 build-report
            "generated_at": "2026-12-02 10:00:00",
            "total_sites": 2, "searchable": 2, "quick_search": 2,
        }
        self._write("status.json", self.status)
        self._write("build-report.json", self.report)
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

    def test_page_uses_build_report_time_not_stale_status(self):
        """页面更新时间必须来自 build-report，不能是遗留 status.json 的冻结时间。"""
        case = BuildPageOptimizedTest("test_page_has_new_sections_and_interactions")
        case.setUp()
        try:
            page = case._run()
            # build-report.generated_at = 2026-12-02 10:00 UTC -> 北京 18:00
            self.assertIn("更新：2026-12-02 18:00（北京时间）", page)
            self.assertIn('title="UTC 2026-12-02 10:00:00 UTC"', page)
            self.assertIn("最近更新 2026-12-02 18:00（北京时间）", page)
            # status.json 的 08:00 UTC / 北京 16:00 绝不能出现
            self.assertNotIn("16:00（北京时间）", page)
            self.assertNotIn("08:00 UTC", page)
        finally:
            case.tearDown()


if __name__ == "__main__":
    unittest.main()
