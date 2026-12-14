#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""老设备兼容档：牛虎 12 根字段精简版与产物一致性。"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import niubihu_builder as N  # noqa: E402


def load(name):
    with open(os.path.join(ROOT, "output", name), encoding="utf-8") as fh:
        return json.load(fh)


class CompatConfigTest(unittest.TestCase):

    def setUp(self):
        self.core = load("tvbox-current.json")

    def test_drops_diagnostic_root_fields(self):
        out = N.build_compat(self.core)
        for k in ("ijk", "danmaku", "rules", "ads"):
            self.assertNotIn(k, out, "根字段 %s 应被剔除" % k)

    def test_keeps_core_root_fields(self):
        out = N.build_compat(self.core)
        for k in ("spider", "sites", "lives", "parses", "flags"):
            self.assertIn(k, out)

    def test_sites_are_subset_of_core(self):
        out = N.build_compat(self.core)
        self.assertLessEqual(len(out["sites"]), len(self.core["sites"]))
        for s in out["sites"]:
            self.assertIn(s["api"], [x["api"] for x in self.core["sites"]])

    def test_front_contract_preserved(self):
        out = N.build_compat(self.core)
        self.assertEqual(out["sites"][0]["api"], "csp_Douban")
        self.assertEqual(out["sites"][1]["api"], "csp_Config")

    def test_spider_fingerprint_preserved(self):
        out = N.build_compat(self.core)
        self.assertTrue(out["spider"].endswith(";md5;" + N.SPIDER_MD5))

    def test_source_config_not_mutated(self):
        before = json.dumps(self.core, ensure_ascii=False, sort_keys=True)
        N.build_compat(self.core)
        self.assertEqual(json.dumps(self.core, ensure_ascii=False,
                                    sort_keys=True), before)

    def test_artifact_exists_and_matches(self):
        path = os.path.join(ROOT, "output", "tvbox-compat.json")
        self.assertTrue(os.path.isfile(path), "缺少 tvbox-compat.json 产物")
        artifact = load("tvbox-compat.json")
        expected = N.build_compat(self.core)
        self.assertEqual(artifact["sites"], expected["sites"])


if __name__ == "__main__":
    unittest.main()
