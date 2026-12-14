#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面新鲜度自检的回归测试"""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import check_page as C  # noqa: E402


class CheckPageTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.out = os.path.join(self.root, "output")
        os.makedirs(self.out)
        self.good = ("<html>🐯 虎爺 1.json tv8.json live.txt live-good.m3u "
                     "tvbox-compat.json %E8%87%AA%E7%94%A8%E4%BB%93%E5%BA%93.txt</html>")

    def tearDown(self):
        self.tmp.cleanup()

    def _write_pages(self, root_text, out_text=None):
        with open(os.path.join(self.root, "index.html"), "w", encoding="utf-8") as f:
            f.write(root_text)
        with open(os.path.join(self.out, "index.html"), "w", encoding="utf-8") as f:
            f.write(out_text if out_text is not None else root_text)

    def _run(self):
        with mock.patch.object(C, "ROOT", self.root), \
             mock.patch.object(C.B, "render_page", return_value=self.good):
            return C.check()

    def test_good_page_passes(self):
        self._write_pages(self.good)
        self.assertEqual(self._run(), [])

    def test_missing_page_is_reported(self):
        errors = self._run()
        self.assertTrue(any("缺少页面文件" in e for e in errors))

    def test_root_out_mismatch_is_reported(self):
        self._write_pages(self.good, self.good + "<!--diff-->")
        errors = self._run()
        self.assertTrue(any("不一致" in e for e in errors))

    def test_stale_page_is_reported(self):
        self._write_pages(self.good + "<!--outdated-->")
        errors = self._run()
        self.assertTrue(any("落后" in e for e in errors))

    @mock.patch.object(C.B, "render_page")
    def test_stale_marker_is_reported(self, mock_render):
        stale = self.good.replace("live.txt", "tvbox-fast.json")
        mock_render.return_value = stale
        self._write_pages(stale)
        with mock.patch.object(C, "ROOT", self.root):
            errors = C.check()
        self.assertTrue(any("旧架构标识" in e for e in errors))

    @mock.patch.object(C.B, "render_page")
    def test_missing_asset_is_reported(self, mock_render):
        missing = self.good.replace("tv8.json", "")
        mock_render.return_value = missing
        self._write_pages(missing)
        with mock.patch.object(C, "ROOT", self.root):
            errors = C.check()
        self.assertTrue(any("缺少订阅地址" in e for e in errors))

    @mock.patch.object(C.B, "render_page")
    def test_missing_brand_is_reported(self, mock_render):
        no_brand = self.good.replace("虎爺", "")
        mock_render.return_value = no_brand
        self._write_pages(no_brand)
        with mock.patch.object(C, "ROOT", self.root):
            errors = C.check()
        self.assertTrue(any("品牌文案缺失" in e for e in errors))

    @mock.patch.object(C.B, "render_page", side_effect=RuntimeError("boom"))
    def test_render_failure_is_reported(self, _):
        self._write_pages(self.good)
        with mock.patch.object(C, "ROOT", self.root):
            errors = C.check()
        self.assertTrue(any("重渲染失败" in e for e in errors))

    @mock.patch.object(C.B, "render_page")
    def test_main_exits_zero_on_success(self, mock_render):
        mock_render.return_value = self.good
        self._write_pages(self.good)
        with mock.patch.object(C, "ROOT", self.root), \
             mock.patch.object(C, "check", return_value=[]), \
             contextlib.redirect_stdout(io.StringIO()):
            try:
                C.main()
            except SystemExit as e:
                self.assertEqual(e.code, 0)


if __name__ == "__main__":
    unittest.main()
