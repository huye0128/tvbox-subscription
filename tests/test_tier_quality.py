#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三档订阅的稳定/高速分层测试。"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import aggregator as A  # noqa: E402
import quality as Q  # noqa: E402


def make_sites():
    """构造 fast / core / full / reject 各档站点。"""
    rows = []
    for i in range(6):
        rows.append(("fast%d" % i, 700 + i * 50, "ok"))
    for i in range(6):
        rows.append(("core%d" % i, 1800 + i * 50, "ok"))
    for i in range(4):
        rows.append(("full%d" % i, 4000 + i * 100, "unknown"))
    rows.append(("reject-slow", Q.FULL_MAX_MS + 500, "ok"))
    rows.append(("reject-bad", 900, "bad"))
    out = []
    for idx, (name, ms, play) in enumerate(rows):
        out.append({"name": name, "api": "https://s%d.example.com/api.php/provide/vod" % idx,
                    "id": "id%05d" % idx, "origin": "seed", "group": "综合",
                    "probe": {"state": "ok", "ms": ms, "vods": 10,
                              "searchable": True, "play_state": play, "play_checked": 2}})
    return out


def capture(sites, **kw):
    written = {}

    def fake_json(path, data):
        written[os.path.basename(path)] = data

    with mock.patch.object(A, "atomic_write_json", side_effect=fake_json), \
         mock.patch.object(A, "atomic_write_text", side_effect=lambda p, t: None), \
         mock.patch.object(A.hist, "write_history", return_value=None), \
         mock.patch.object(A.hist, "build_fail_streaks", return_value=None), \
         mock.patch.object(A, "build_upstream_card", return_value=None), \
         mock.patch.object(A, "gatekeeper", create=True) as gk:
        gk.validate_all.return_value = (True, {"rules": [], "failures": [],
                                               "passed": 0, "total": 0})
        gk.format_report.return_value = "ok"
        A.build_outputs(sites, {}, {"sources": []}, **kw, skip_gate=True)
    return written


class TierQualityTest(unittest.TestCase):

    def test_tiers_are_speed_filtered(self):
        w = capture(make_sites())
        core = w["tvbox.json"]["sites"]
        fast = w["tvbox-fast.json"]["sites"]
        full = w["tvbox-full.json"]["sites"]

        self.assertTrue(core and fast and full)
        for s in core:
            self.assertIn(s["grade"], ("fast", "core"))
            self.assertEqual(s["play_state"], "ok")
            self.assertLessEqual(s["latency_ms"], Q.CORE_MAX_MS)
        for s in fast:
            self.assertEqual(s["grade"], "fast")
            self.assertLessEqual(s["latency_ms"], Q.FAST_MAX_MS)
        # 太慢或播放失效的源不进任何档位
        all_apis = {s["api"] for s in full}
        self.assertEqual(len(all_apis & {s["api"] for s in make_sites()
                                         if s["name"].startswith("reject-")}), 0)
        # fast ⊆ core ⊆ full
        self.assertTrue({s["name"] for s in fast} <= {s["name"] for s in core})
        self.assertTrue({s["name"] for s in core} <= {s["name"] for s in full})

    def test_current_alias_matches_core(self):
        """固定别名与精选档内容完全一致，绕开 CDN 对 tvbox.json 的旧缓存。"""
        w = capture(make_sites())
        self.assertIn("tvbox-current.json", w)
        self.assertEqual(w["tvbox-current.json"], w["tvbox.json"])

    def test_quality_fields_written(self):
        w = capture(make_sites())
        for s in w["tvbox.json"]["sites"]:
            for field in ("latency_ms", "play_state", "grade", "quality"):
                self.assertIn(field, s)
