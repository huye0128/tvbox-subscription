#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""镜像完整性测试：自动补全、CDN 优先选路、缓存回退、门禁覆盖率。"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import aggregator as A  # noqa: E402
import build_page as B  # noqa: E402
import discover as D  # noqa: E402
import gatekeeper as G  # noqa: E402

BODY = '{"sites":[],"lives":[]}'


def upstream():
    return {"sources": [{
        "name": "测试上游",
        "url": "https://raw.githubusercontent.com/foo/bar/main/config.json",
        "enabled": True,
    }]}


class MirrorUtilsTest(unittest.TestCase):

    def test_ensure_mirrors_autofill(self):
        got = A.ensure_mirrors(upstream()["sources"][0])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0],
                         "https://cdn.jsdelivr.net/gh/foo/bar@main/config.json")

    def test_ensure_mirrors_no_duplicate(self):
        s = upstream()["sources"][0]
        s["mirrors"] = ["https://cdn.jsdelivr.net/gh/foo/bar@main/config.json"]
        self.assertEqual(len(A.ensure_mirrors(s)), 1)

    def test_non_github_untouched(self):
        self.assertEqual(A.ensure_mirrors({"url": "https://api.example.com/x.json",
                                           "mirrors": []}), [])

    def test_is_cdn_url(self):
        self.assertTrue(A.is_cdn_url("https://cdn.jsdelivr.net/gh/a/b@main/x.json"))
        self.assertFalse(A.is_cdn_url("https://raw.githubusercontent.com/a/b/main/x.json"))
        self.assertFalse(A.is_cdn_url("https://api.example.com/x.json"))

    def test_discover_cdn_mirror(self):
        self.assertEqual(
            D.cdn_mirror("https://raw.githubusercontent.com/foo/bar/main/c.json",
                         "foo/bar", "main"),
            "https://cdn.jsdelivr.net/gh/foo/bar@main/c.json")

    def test_repo_urls_has_cdn_variants(self):
        u = B.repo_urls("huye0128/tvbox-subscription", "main")
        self.assertIn("cdn.jsdelivr.net", u["multi_cdn"])
        self.assertIn("cdn.jsdelivr.net", u["manual_cdn"])
        self.assertIn("cdn.jsdelivr.net", u["live_cdn"])


class UpstreamRouteTest(unittest.TestCase):

    def test_cdn_preferred_even_if_raw_faster(self):
        """CDN 优先于延迟更低的 raw，避免国内盒子直连超时。"""
        def fake(url, timeout=8, limit=None, retries=2):
            if "cdn.jsdelivr" in url:
                return 200, BODY, 2500, ""
            if "raw.githubusercontent" in url:
                return 200, BODY, 100, ""
            return 0, "", 0, "conn"

        with mock.patch.object(A, "http_get", side_effect=fake):
            status, _ = A.check_upstreams(upstream(), workers=1, timeout=2,
                                          collect_apis=False)
        st = status["测试上游"]
        self.assertEqual(st["state"], "ok")
        self.assertEqual(st["via"], "cdn")
        self.assertIn("cdn.jsdelivr", st["url"])
        self.assertEqual(st["mirror_count"], 1)

    def test_raw_dead_but_cdn_alive(self):
        def fake(url, timeout=8, limit=None, retries=2):
            if "cdn.jsdelivr" in url:
                return 200, BODY, 300, ""
            return 0, "", 0, "timeout"

        with mock.patch.object(A, "http_get", side_effect=fake):
            status, _ = A.check_upstreams(upstream(), workers=1, timeout=2,
                                          collect_apis=False)
        self.assertEqual(status["测试上游"]["state"], "ok")
        self.assertEqual(status["测试上游"]["via"], "cdn")

    def test_cached_fallback_keeps_mirror(self):
        """缓存回退时仍实测镜像，不把 CDN 加速地址丢掉。"""
        state = {"cached": False}

        def fake(url, timeout=8, limit=None, retries=2):
            if state["cached"] and "cdn.jsdelivr" in url:
                return 200, BODY, 400, ""
            return 0, "", 0, "timeout"

        def fake_snapshot(name):
            state["cached"] = True
            return BODY

        with mock.patch.object(A, "http_get", side_effect=fake), \
             mock.patch.object(A, "load_snapshot", side_effect=fake_snapshot):
            status, _ = A.check_upstreams(upstream(), workers=1, timeout=2,
                                          collect_apis=False)
        st = status["测试上游"]
        self.assertEqual(st["state"], "cached")
        self.assertEqual(st["via"], "cdn")
        self.assertIn("cdn.jsdelivr", st["url"])


class MirrorGateTest(unittest.TestCase):

    def _tvbox(self):
        sites = [{"key": "k%d" % i, "name": "源%d" % i,
                  "api": "https://example.com/api.php/provide/vod",
                  "searchable": 1, "quality": "online"} for i in range(12)]
        return {"spider": "", "sites": sites, "lives": [], "parses": [],
                "flags": [], "version": "1.0"}, sites

    def _run(self, urls, stats):
        tvbox, sites = self._tvbox()
        return G.validate_all(
            tvbox, {"urls": [{"url": u} for u in urls]}, {"sites": []},
            {"summary": {}, "mirror_stats": stats}, {"lives": []}, sites=sites)

    def test_pass_when_cdn_majority(self):
        urls = ["https://cdn.jsdelivr.net/gh/a/b@main/%d.json" % i for i in range(8)]
        urls += ["https://raw.githubusercontent.com/a/b/main/%d.json" % i for i in range(2)]
        passed, rep = self._run(urls, {"with_mirrors": 10, "cdn_ratio": 0.8})
        self.assertTrue(passed, [f["rule"] for f in rep["failures"]])
        self.assertIn("R15_MIRROR_COVERAGE", [r["rule"] for r in rep["rules"]])

    def test_all_raw_blocked(self):
        urls = ["https://raw.githubusercontent.com/a/b/main/%d.json" % i for i in range(10)]
        passed, rep = self._run(urls, {"with_mirrors": 10, "cdn_ratio": 0.0})
        self.assertFalse(passed)
        self.assertIn("R15_MIRROR_COVERAGE", [f["rule"] for f in rep["failures"]])

    def test_skipped_without_mirrors(self):
        urls = ["https://api.example.com/%d.json" % i for i in range(10)]
        passed, rep = self._run(urls, {"with_mirrors": 0, "cdn_ratio": 0.0})
        self.assertTrue(passed)
        self.assertNotIn("R15_MIRROR_COVERAGE", [r["rule"] for r in rep["rules"]])


if __name__ == "__main__":
    unittest.main()
