#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gatekeeper 门禁测试。"""

import os
import sys
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import gatekeeper as G  # noqa: E402


def make_tvbox(sites=None, **kwargs):
    d = {
        "spider": "", "sites": sites if sites is not None else [], "lives": [],
        "parses": [], "flags": [], "version": "1.0",
    }
    d.update(kwargs)
    return d


def site(key, name="正常源", api="https://example.com/api.php/provide/vod",
         searchable=1, quality="online"):
    return {"key": key, "name": name, "api": api,
            "searchable": searchable, "quality": quality}


class GatekeeperTest(unittest.TestCase):

    def _run(self, tvbox, sites=None, **overrides):
        base = {"multi": {"urls": [{"url": "https://x.com/multi.json"}]},
                "healthy": {"sites": []},
                "status": {"summary": {}},
                "live": {"lives": []}}
        base.update(overrides)
        return G.validate_all(tvbox, sites=sites, **base)

    def test_all_pass(self):
        sites = [site("a%d" % i, "在线源%d" % i, quality="online") for i in range(12)]
        passed, rep = self._run(make_tvbox(sites), sites=sites)
        self.assertTrue(passed, [f["rule"] for f in rep["failures"]])
        self.assertEqual(rep["total"], len(rep["rules"]))

    def test_duplicate_key(self):
        sites = [site("dup") for _ in range(12)]
        passed, rep = self._run(make_tvbox(sites), sites=sites)
        self.assertFalse(passed)
        self.assertIn("R2_UNIQUE_KEY", [f["rule"] for f in rep["failures"]])

    def test_relative_path_and_non_ascii(self):
        sites = [site("a%d" % i, "在线%d" % i, "相对路径/x.json" if i == 0 else
                      "https://例え.com/api.php/provide/vod", quality="online")
                 for i in range(12)]
        passed, rep = self._run(make_tvbox(sites), sites=sites)
        fails = [f["rule"] for f in rep["failures"]]
        self.assertIn("R3_NO_RELATIVE_PATH", fails)
        self.assertIn("R4_ASCII_URL", fails)

    def test_root_fields_missing(self):
        tvbox = make_tvbox([site("a%d" % i, quality="online") for i in range(12)])
        del tvbox["flags"]
        passed, rep = self._run(tvbox, sites=tvbox["sites"])
        self.assertIn("R6_ROOT_FIELDS", [f["rule"] for f in rep["failures"]])

    def test_min_sites_and_search_ratio(self):
        sites = [site("a", "在线", searchable=0, quality="online")]
        passed, rep = self._run(make_tvbox(sites), sites=sites)
        fails = [f["rule"] for f in rep["failures"]]
        self.assertIn("R7_MIN_SITES", fails)
        self.assertIn("R8_SEARCH_RATIO", fails)

    def test_adult_residue(self):
        sites = [site("a%d" % i, "黄色仓库" if i == 0 else "在线%d" % i, quality="online")
                 for i in range(12)]
        passed, rep = self._run(make_tvbox(sites), sites=sites)
        self.assertIn("R9_NO_ADULT", [f["rule"] for f in rep["failures"]])

    def test_top_online(self):
        sites = [site("a%d" % i, "网盘源" if i == 0 else "在线%d" % i,
                      quality="netdisk" if i == 0 else "online") for i in range(12)]
        passed, rep = self._run(make_tvbox(sites), sites=sites)
        self.assertIn("R10_TOP_ONLINE", [f["rule"] for f in rep["failures"]])

    def test_conflict_marker(self):
        tvbox = make_tvbox([site("a%d" % i, quality="online") for i in range(12)])
        tvbox["note"] = "<<<<<<< HEAD"
        passed, rep = self._run(tvbox, sites=tvbox["sites"])
        self.assertIn("R5_NO_CONFLICT_MARKER", [f["rule"] for f in rep["failures"]])

    def test_format_report(self):
        _, rep = self._run(make_tvbox([site("a", quality="online")]))
        text = G.format_report(rep)
        self.assertIn("Gatekeeper", text)
        self.assertIn("R7_MIN_SITES", text)


if __name__ == "__main__":
    unittest.main()
