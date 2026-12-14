#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""直播源选路与门禁测试。"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import aggregator as A  # noqa: E402
import gatekeeper as G  # noqa: E402

M3U = ("#EXTM3U\n"
       "#EXTINF:-1,CCTV1\nhttp://a.example/1.m3u8\n"
       "#EXTINF:-1,CCTV2\nhttp://a.example/2.m3u8\n"
       "#EXTINF:-1,CCTV5\nhttp://a.example/5.m3u8\n")
TXT = "央视,#genre#\nCCTV1,http://a.example/1.m3u8\nCCTV2,http://a.example/2.m3u8\n"
JSON_LIVE = '[{"name":"央视","channel":[{"name":"CCTV1"},{"name":"CCTV2"}]}]'


def live_cfg():
    return {"sources": [{
        "name": "测试直播", "url": "https://raw.example/live.m3u",
        "mirrors": ["https://cdn.example/live.m3u"], "enabled": True,
    }]}


class LiveParseTest(unittest.TestCase):

    def test_channel_count_formats(self):
        self.assertEqual(A.count_live_channels(M3U), 3)
        self.assertEqual(A.count_live_channels(TXT), 2)
        self.assertEqual(A.count_live_channels(JSON_LIVE), 2)
        self.assertEqual(A.count_live_channels("<html>404 Not Found</html>"), 0)
        self.assertEqual(A.count_live_channels(""), 0)


class LiveRouteTest(unittest.TestCase):

    def test_cdn_preferred_over_faster_raw(self):
        """CDN 镜像应优先于 raw，即便 raw 测得更快（国内盒子直连 raw 常超时）。"""
        def fake_get(url, timeout=8, limit=None, retries=2):
            if "cdn.example" in url:
                return 200, M3U, 2500, ""
            if "raw.example" in url:
                return 200, M3U, 900, ""
            return 0, "", 0, "conn"

        with mock.patch.object(A, "http_get", side_effect=fake_get):
            lives, status = A.probe_live_sources(live_cfg(), timeout=2, workers=2)

        self.assertEqual(len(lives), 1)
        self.assertIn("cdn.example", lives[0]["url"])
        self.assertEqual(lives[0]["type"], 0)
        self.assertEqual(status["测试直播"]["channels"], 3)
        self.assertEqual(status["测试直播"]["via"], "cdn0")

    def test_raw_used_when_cdn_dead(self):
        def fake_get(url, timeout=8, limit=None, retries=2):
            if "cdn.example" in url:
                return 0, "", 0, "timeout"
            if "raw.example" in url:
                return 200, M3U, 800, ""
            return 0, "", 0, "conn"

        with mock.patch.object(A, "http_get", side_effect=fake_get):
            lives, status = A.probe_live_sources(live_cfg(), timeout=2, workers=2)

        self.assertIn("raw.example", lives[0]["url"])
        self.assertEqual(status["测试直播"]["via"], "raw")

    def test_source_without_channels_excluded(self):
        def fake_get(url, timeout=8, limit=None, retries=2):
            return 200, "<html>缓存页</html>", 100, ""

        with mock.patch.object(A, "http_get", side_effect=fake_get):
            lives, status = A.probe_live_sources(live_cfg(), timeout=2, workers=2)

        self.assertEqual(lives, [])
        self.assertEqual(status["测试直播"]["state"], "dead")
        self.assertEqual(status["测试直播"]["channels"], 0)


if __name__ == "__main__":
    unittest.main()
