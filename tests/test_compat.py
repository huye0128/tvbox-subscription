#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""老设备兼容版订阅：字段净化与产物一致性。"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import aggregator as A  # noqa: E402


def load(name):
    with open(os.path.join(ROOT, "output", name), encoding="utf-8") as fh:
        return json.load(fh)


class CompatConfigTest(unittest.TestCase):

    def setUp(self):
        self.core = load("tvbox-current.json")

    def test_drops_diagnostic_root_fields(self):
        out = A.make_compat_config(self.core)
        for k in A.COMPAT_DROP_ROOT_KEYS:
            self.assertNotIn(k, out, "根字段 %s 应被剔除" % k)

    def test_drops_diagnostic_site_fields(self):
        out = A.make_compat_config(self.core)
        for s in out["sites"]:
            for k in A.COMPAT_DROP_SITE_KEYS:
                self.assertNotIn(k, s, "站点 %s 仍含诊断字段 %s" %
                                 (s.get("name"), k))

    def test_keeps_standard_root_fields(self):
        out = A.make_compat_config(self.core)
        for k in ("spider", "sites", "lives", "parses", "flags", "version"):
            self.assertIn(k, out)

    def test_sites_identical_to_core(self):
        out = A.make_compat_config(self.core)
        self.assertEqual([s["api"] for s in out["sites"]],
                         [s["api"] for s in self.core["sites"]])
        self.assertEqual(len(out["sites"]), len(self.core["sites"]))

    def test_api_is_absolute_and_ascii(self):
        out = A.make_compat_config(self.core)
        for s in out["sites"]:
            self.assertTrue(s["api"].startswith(("http://", "https://")))
            self.assertTrue(s["api"].isascii())

    def test_source_config_not_mutated(self):
        before = json.dumps(self.core, ensure_ascii=False, sort_keys=True)
        A.make_compat_config(self.core)
        self.assertEqual(json.dumps(self.core, ensure_ascii=False,
                                    sort_keys=True), before)

    def test_artifact_exists_and_matches(self):
        path = os.path.join(ROOT, "output", "tvbox-compat.json")
        self.assertTrue(os.path.isfile(path), "缺少 tvbox-compat.json 产物")
        artifact = load("tvbox-compat.json")
        expected = A.make_compat_config(self.core)
        self.assertEqual(artifact["sites"], expected["sites"])


if __name__ == "__main__":
    unittest.main()
