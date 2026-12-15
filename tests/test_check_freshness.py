#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_freshness.py 回归测试：用临时目录造样本，注入时间，不依赖真实产物。"""

import datetime as dt
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_freshness as C  # noqa: E402


NOW = dt.datetime(2026, 12, 15, 9, 0, 0)


class CheckFreshnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name
        for name in C.REQUIRED_FILES:
            with open(os.path.join(self.out, name), "w", encoding="utf-8") as f:
                f.write("{}")
        self._write_report(build="20261215", gen="2026-12-15 08:30:00")

    def tearDown(self):
        self.tmp.cleanup()

    def _write_report(self, build, gen):
        with open(os.path.join(self.out, "build-report.json"), "w", encoding="utf-8") as f:
            json.dump({"build": build, "generated_at": gen}, f)

    def test_fresh_today_passes(self):
        errs, build, _ = C.check_local(now=NOW, base_dir=self.out)
        self.assertEqual(errs, [])
        self.assertEqual(build, "20261215")

    def test_stale_yesterday_within_tolerance(self):
        self._write_report(build="20261214", gen="2026-12-14 08:30:00")
        errs, _, _ = C.check_local(now=NOW, tolerance_days=2, max_age_hours=60, base_dir=self.out)
        self.assertEqual(errs, [], "昨天产物在容忍窗口内应通过")

    def test_stale_beyond_tolerance_is_reported(self):
        self._write_report(build="20261210", gen="2026-12-10 08:30:00")
        errs, _, _ = C.check_local(now=NOW, tolerance_days=2, base_dir=self.out)
        self.assertTrue(any("陈旧" in e for e in errs))

    def test_future_build_is_reported(self):
        self._write_report(build="20261220", gen="2026-12-15 08:30:00")
        errs, _, _ = C.check_local(now=NOW, base_dir=self.out)
        self.assertTrue(any("未来" in e for e in errs))

    def test_old_generated_at_is_reported(self):
        self._write_report(build="20261215", gen="2026-12-12 08:30:00")
        errs, _, _ = C.check_local(now=NOW, base_dir=self.out)
        self.assertTrue(any("小时前" in e for e in errs))

    def test_missing_asset_is_reported(self):
        os.remove(os.path.join(self.out, "tv8.json"))
        errs, _, _ = C.check_local(now=NOW, base_dir=self.out)
        self.assertTrue(any("tv8.json" in e for e in errs))

    def test_missing_report_is_reported(self):
        os.remove(os.path.join(self.out, "build-report.json"))
        errs, build, report = C.check_local(now=NOW, base_dir=self.out)
        self.assertIsNone(build)
        self.assertTrue(any("build-report.json" in e for e in errs))

    def test_bad_build_format_is_reported(self):
        self._write_report(build="bad", gen="2026-12-15 08:30:00")
        errs, _, _ = C.check_local(now=NOW, base_dir=self.out)
        self.assertTrue(any("build 字段" in e for e in errs))

    def test_online_behind_local_is_reported(self):
        # 用假 URL 函数模拟线上落后
        import unittest.mock as mock
        payload = json.dumps({"build": "20261214"}).encode()
        cm = mock.MagicMock()
        cm.__enter__.return_value.read.return_value = payload
        with mock.patch("urllib.request.urlopen", return_value=cm):
            errs = C.check_online("20261215")
        self.assertTrue(any("落后" in e for e in errs))

    def test_online_equal_passes(self):
        import unittest.mock as mock
        payload = json.dumps({"build": "20261215"}).encode()
        cm = mock.MagicMock()
        cm.__enter__.return_value.read.return_value = payload
        with mock.patch("urllib.request.urlopen", return_value=cm):
            errs = C.check_online("20261215")
        self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
