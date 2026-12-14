#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""网盘增强档：配置中心第2位、spider 指纹、独立门禁。"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import pan_tier as P  # noqa: E402
import aggregator as A  # noqa: E402


def load(name):
    with open(os.path.join(ROOT, "output", name), encoding="utf-8") as fh:
        return json.load(fh)


def fake_core():
    sites = []
    for i in range(12):
        sites.append({"key": "cms%d" % i, "name": "站点%d" % i, "type": 1,
                      "api": "https://x%d.com/api.php/provide/vod" % i,
                      "quality": "online", "latency_ms": 500 + i,
                      "play_state": "ok", "grade": "fast", "searchable": 1,
                      "style": {"type": "rect", "ratio": 0.75}})
    return {"spider": "", "sites": sites, "lives": [], "parses": [],
            "flags": [], "version": "1.0", "build": "2026-12-14 00:00:00 UTC"}


class PanTierTest(unittest.TestCase):
    def test_spider_selhosted_md5(self):
        import hashlib
        with open(P.SPIDER_FILE, "rb") as fh:
            b = fh.read()
        self.assertEqual(b[:2], b"PK")  # 真 jar/zip，不是 HTML 错误页
        self.assertEqual(hashlib.md5(b).hexdigest(), P.PAN_SPIDER_MD5)

    def test_build_inserts_config_center_at_slot2(self):
        cfg = P.build_pan_config(fake_core(), stamp="2026-12-14 00:00:00 UTC",
                                 slug="me/repo", branch="main")
        self.assertIn(";md5;" + P.PAN_SPIDER_MD5, cfg["spider"])
        self.assertTrue(cfg["spider"].startswith("https://cdn.jsdelivr.net/gh/me/repo@main/"))
        self.assertEqual(cfg["sites"][1]["api"], "csp_Config")
        self.assertEqual(cfg["sites"][1]["type"], 3)
        self.assertEqual(cfg["sites"][0]["type"], 1)  # 第1位保留 CMS 首屏
        self.assertGreaterEqual(len(cfg["sites"]), 12)
        # CSP 站点不带诊断字段
        for s in cfg["sites"]:
            for k in ("latency_ms", "play_state", "grade", "categories", "quality"):
                self.assertNotIn(k, s)

    def test_pan_entries_complete(self):
        cfg = P.build_pan_config(fake_core(), slug="me/repo")
        apis = {s["api"] for s in cfg["sites"]}
        for _, _, api in P.PAN_SITES:
            self.assertIn(api, apis)

    def test_gate_passes_good(self):
        cfg = P.build_pan_config(fake_core(), stamp="x", slug="me/repo")
        ok, rep = P.validate_pan(cfg)
        self.assertTrue(ok, [f["rule"] for f in rep["failures"]])
        self.assertEqual(rep["total"], 7)

    def test_gate_rejects_wrong_md5(self):
        cfg = P.build_pan_config(fake_core(), stamp="x", slug="me/repo")
        cfg["spider"] = "https://cdn/x/spider.jar;md5;" + "0" * 32
        ok, rep = P.validate_pan(cfg)
        self.assertFalse(ok)
        self.assertIn("P02_SPIDER_MD5", [f["rule"] for f in rep["failures"]])

    def test_gate_rejects_config_center_moved(self):
        cfg = P.build_pan_config(fake_core(), stamp="x", slug="me/repo")
        cfg["sites"][0], cfg["sites"][1] = cfg["sites"][1], cfg["sites"][0]
        ok, rep = P.validate_pan(cfg)
        self.assertFalse(ok)
        self.assertIn("P04_CONFIG_CENTER_SLOT2", [f["rule"] for f in rep["failures"]])

    def test_gate_rejects_missing_entry(self):
        cfg = P.build_pan_config(fake_core(), stamp="x", slug="me/repo")
        cfg["sites"] = [s for s in cfg["sites"] if s["api"] != "csp_PanQuark"]
        ok, rep = P.validate_pan(cfg)
        self.assertFalse(ok)
        self.assertIn("P05_PAN_ENTRIES", [f["rule"] for f in rep["failures"]])

    def test_gate_rejects_duplicate_keys(self):
        cfg = P.build_pan_config(fake_core(), stamp="x", slug="me/repo")
        cfg["sites"][2]["key"] = cfg["sites"][1]["key"]
        ok, rep = P.validate_pan(cfg)
        self.assertFalse(ok)
        self.assertIn("P06_PAN_SCHEMA", [f["rule"] for f in rep["failures"]])

    def test_netdisk_embedded_in_main_config(self):
        """牛虎架构：网盘入口与配置中心已内置主仓，不再单独出 pan 档。"""
        core = load("tvbox-current.json")
        self.assertEqual(core["sites"][1]["api"], "csp_Config")
        self.assertTrue(core["spider"].endswith(";md5;" + P.PAN_SPIDER_MD5))
        apis = {s.get("api") for s in core["sites"]}
        for key in ("csp_PanAli", "csp_PanQuark", "csp_PanUC", "csp_PanBaidu"):
            self.assertIn(key, apis)


if __name__ == "__main__":
    unittest.main()
