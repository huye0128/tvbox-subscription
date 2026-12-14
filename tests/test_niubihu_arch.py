#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""牛虎架构产物与 10 项硬门禁回归测试。"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import gatekeeper_v3 as G  # noqa: E402
import niubihu_builder as N  # noqa: E402


def load_cfg():
    p = os.path.join(ROOT, "output", "1.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


class NiubihuArchTest(unittest.TestCase):

    def test_root_fields_strict(self):
        cfg = load_cfg()
        self.assertEqual(list(cfg.keys()), N.ROOT_FIELDS)
        self.assertEqual(len(cfg), 12)

    def test_front_contract(self):
        cfg = load_cfg()
        self.assertEqual(cfg["sites"][0]["api"], "csp_Douban")
        self.assertEqual(cfg["sites"][0].get("filterable"), 0)
        self.assertEqual(cfg["sites"][1]["api"], "csp_Config")

    def test_scale_and_search_rate(self):
        cfg = load_cfg()
        sites = cfg["sites"]
        self.assertGreaterEqual(len(sites), 200)
        self.assertGreaterEqual(sum(1 for s in sites if s.get("searchable")), 100)
        self.assertGreaterEqual(sum(1 for s in sites if s.get("quickSearch")), 100)
        self.assertGreaterEqual(sum(1 for s in sites if s.get("changeable")), 100)

    def test_spider_single_and_fingerprint(self):
        cfg = load_cfg()
        self.assertTrue(cfg["spider"].endswith(";md5;" + N.SPIDER_MD5))
        for s in cfg["sites"]:
            self.assertNotIn("spider", s)
            self.assertNotIn("jar", s)

    def test_gatekeeper_all_pass(self):
        ok, results = G.validate(os.path.join(ROOT, "output", "1.json"))
        failed = [k for k, v in results.items() if not v["ok"]]
        self.assertTrue(ok, "门禁未过: %s" % failed)
        self.assertEqual(len(results), 10)

    def test_gatekeeper_rejects_broken_config(self):
        cfg = load_cfg()
        cfg["sites"][1]["api"] = "csp_Broken"
        dup = copy.deepcopy(cfg)
        dup["sites"][2]["key"] = dup["sites"][3]["key"]
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "broken.json")
            for c in (cfg, dup):
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(c, f, ensure_ascii=False)
                ok, results = G.validate(p)
                self.assertFalse(ok)

    def test_four_artifacts_exist(self):
        for name in ("1.json", "tv8.json", "自用仓库.txt", "live.txt"):
            p = os.path.join(ROOT, "output", name)
            self.assertTrue(os.path.isfile(p), "缺少产物: " + name)
        with open(os.path.join(ROOT, "output", "tv8.json"), encoding="utf-8") as f:
            t = json.load(f)
        self.assertIn("storeHouse", t)
        self.assertIn("urls", t)

    def test_cms_sites_are_measured(self):
        cfg = load_cfg()
        cms = [s for s in cfg["sites"] if str(s.get("key", "")).startswith("cms-")]
        self.assertGreaterEqual(len(cms), 10)
        for s in cms:
            self.assertRegex(s["name"], r"^\[\d+ms\|(fast|core|full)\]")
            self.assertEqual(s["type"], 1)
            self.assertTrue(s["api"].startswith(("http://", "https://")))


if __name__ == "__main__":
    unittest.main()
