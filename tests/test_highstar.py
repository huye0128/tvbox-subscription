#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""高星仓库共性机制测试：重试、Punycode、缓存回退、状态徽章。"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import aggregator as A  # noqa: E402
import build_page as B  # noqa: E402


class PunycodeTest(unittest.TestCase):

    def test_chinese_domain_encoded(self):
        out = A.punycode_url("https://饭太硬.com/api.php/provide/vod?wd=测试")
        self.assertIn("xn--", out)
        self.assertNotIn("饭太硬", out)

    def test_ascii_unchanged(self):
        url = "https://example.com/api.php/provide/vod"
        self.assertEqual(A.punycode_url(url), url)


class RetryTest(unittest.TestCase):

    def test_retry_on_timeout_then_success(self):
        responses = [(0, "", 0, "timeout"), (200, "ok", 10, "")]
        with mock.patch.object(A, "_http_get_once", side_effect=responses), \
             mock.patch.object(A.time, "sleep"):
            status, text, _, _ = A.http_get("https://x.com/a", timeout=2, retries=2)
        self.assertEqual(status, 200)
        self.assertEqual(text, "ok")

    def test_no_retry_on_404(self):
        with mock.patch.object(A, "_http_get_once", return_value=(404, "", 5, "http_404")) as m, \
             mock.patch.object(A.time, "sleep"):
            status, _, _, _ = A.http_get("https://x.com/a", timeout=2, retries=2)
        self.assertEqual(status, 404)
        self.assertEqual(m.call_count, 1)

    def test_no_retry_on_permanent_dns_error_after_one(self):
        # dns 是瞬态错误，会重试；这里验证重试次数上限
        with mock.patch.object(A, "_http_get_once", return_value=(0, "", 0, "dns")) as m, \
             mock.patch.object(A.time, "sleep"):
            A.http_get("https://x.com/a", timeout=2, retries=2)
        self.assertEqual(m.call_count, 3)


class CacheFallbackTest(unittest.TestCase):

    def test_load_snapshot_valid(self):
        body = '{"sites": [{"name":"a","api":"https://x.com/api.php/provide/vod"}]}'
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(A, "SNAPSHOT_DIR", td):
                with open(A.snapshot_path("我的源"), "w", encoding="utf-8") as f:
                    f.write(body)
                self.assertEqual(A.load_snapshot("我的源"), body)
                self.assertEqual(A.load_snapshot("不存在的源"), "")

    def test_cached_counts_as_available(self):
        cfg = {"sources": [{"name": "S", "url": "https://raw.test/x.json"}]}
        body = '{"sites": [{"name":"a","api":"https://x.com/api.php/provide/vod"}]}'
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(A, "SNAPSHOT_DIR", td), \
                 mock.patch.object(A, "http_get", return_value=(0, "", 0, "timeout")), \
                 mock.patch.object(A, "extract_cms_apis", return_value=[]):
                with open(A.snapshot_path("S"), "w", encoding="utf-8") as f:
                    f.write(body)
                status, _ = A.check_upstreams(cfg, workers=1, timeout=2)
        self.assertEqual(status["S"]["state"], "cached")
        self.assertIn(status["S"]["url"], ["https://raw.test/x.json"])


class ShieldTest(unittest.TestCase):

    def test_shield_generated(self):
        status_data = {"summary": {"upstream_ok": 9, "upstream_total": 10, "interfaces_ok": 100}}
        healthy_data = {"sites": []}
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "output"))
            for name, data in [("status.json", status_data), ("healthy.json", healthy_data)]:
                with open(os.path.join(td, "output", name), "w", encoding="utf-8") as f:
                    json.dump(data, f)
            with mock.patch.object(B, "ROOT", td), mock.patch.object(B, "OUT", os.path.join(td, "output")):
                B.main()
            shield = json.load(open(os.path.join(td, "output", "shield.json"), encoding="utf-8"))
        self.assertEqual(shield["schemaVersion"], 1)
        self.assertIn("9/10", shield["message"])
        self.assertEqual(shield["color"], "brightgreen")


if __name__ == "__main__":
    unittest.main()
