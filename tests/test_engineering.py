#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工程优化测试：质量分级、镜像测速优选、快照归档、聚搜放宽。"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import aggregator as A  # noqa: E402


class QualityTest(unittest.TestCase):

    def test_quality_labels(self):
        self.assertEqual(A.site_quality("在线旗舰", "https://x.com/api.php/provide/vod"), "online")
        self.assertEqual(A.site_quality("阿里网盘", "https://x.com/api.php/provide/vod"), "netdisk")
        self.assertEqual(A.site_quality("扫描授权", "https://x.com/api.php/provide/vod"), "netdisk")
        self.assertEqual(A.site_quality("CMS源", "https://x.com/api/json.php"), "online")

    def test_order_online_first(self):
        sites = [
            {"name": "网盘源", "api": "https://x.com/api.php/provide/vod", "quality": "netdisk",
             "probe": {"ms": 10, "state": "ok"}},
            {"name": "在线源", "api": "https://y.com/api.php/provide/vod", "quality": "online",
             "probe": {"ms": 900, "state": "ok"}},
        ]
        # 直接验证排序键语义
        sites.sort(key=lambda s: (A.QUALITY_ORDER.get(s["quality"], 9), s["probe"]["ms"]))
        self.assertEqual(sites[0]["quality"], "online")


class MirrorTest(unittest.TestCase):

    def test_slowest_mirror_not_chosen(self):
        cfg = {"sources": [{"name": "S", "url": "https://raw.test/x.json",
                            "mirrors": ["https://fast.test/x.json", "https://slow.test/x.json"]}]}
        body = '{"sites": [{"name":"a","api":"https://x.com/api.php/provide/vod"}]}'
        # raw=500ms, fast=50ms, slow=900ms -> 应选 fast
        responses = {
            "https://raw.test/x.json": (200, body, 500, ""),
            "https://fast.test/x.json": (200, body, 50, ""),
            "https://slow.test/x.json": (200, body, 900, ""),
        }
        with mock.patch.object(A, "http_get", side_effect=lambda u, **kw: responses.get(u, (0, "", 0, "err"))), \
             mock.patch.object(A, "extract_cms_apis", return_value=[]):
            status, _ = A.check_upstreams(cfg, workers=1, timeout=2)
        self.assertEqual(status["S"]["url"], "https://fast.test/x.json")
        self.assertEqual(status["S"]["ms"], 50)


class SnapshotTest(unittest.TestCase):

    def test_snapshot_archived(self):
        body = '{"sites": [{"name":"a","api":"https://x.com/api.php/provide/vod"}]}'
        cfg = {"sources": [{"name": "测试源", "url": "https://raw.test/x.json"}]}
        status = {"测试源": {"state": "ok", "url": "https://raw.test/x.json"}}
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(A, "SNAPSHOT_DIR", os.path.join(td, "snapshots")), \
                 mock.patch.object(A, "OUTPUT_DIR", td), \
                 mock.patch.object(A, "http_get", return_value=(200, body, 10, "")):
                saved = A.save_snapshots(cfg, status, timeout=2)
                idx = json.load(open(os.path.join(td, "snapshots", "index.json"), encoding="utf-8"))
            self.assertEqual(saved, 1)
            self.assertEqual(idx["count"], 1)
            self.assertEqual(idx["items"][0]["name"], "测试源")


class SearchableTest(unittest.TestCase):

    def test_cms_searchable_relaxed(self):
        # build_outputs 中标准 CMS 接口即使 probe.searchable=False 也应开启
        def mk(i):
            return {"name": "在线源%d" % i, "api": "https://x%d.com/api.php/provide/vod" % i,
                    "id": "abc%05d" % i, "origin": "seed", "group": "综合",
                    "probe": {"state": "ok", "ms": 10, "vods": 5, "searchable": False}}
        sites = [mk(i) for i in range(12)]
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(A, "OUTPUT_DIR", td):
                A.build_outputs(sites, {}, {"sources": []}, dry_run=True, skip_gate=True)
        self.assertTrue(all(s.get("searchable") for s in sites))


if __name__ == "__main__":
    unittest.main()
