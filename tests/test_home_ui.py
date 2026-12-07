#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""首屏体验回归测试：壁纸/Logo 资源、FongMi 站点字段、门禁防回归。"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import aggregator as A  # noqa: E402
import gatekeeper as G  # noqa: E402

WALL = os.path.join(ROOT, "assets", "wallpaper.jpg")
LOGO = os.path.join(ROOT, "assets", "logo.png")


def make_site(i, play_state="ok"):
    return {
        "name": "源%d" % i,
        "api": "https://example%d.com/api.php/provide/vod" % i,
        "id": "src%02d" % i,
        "origin": "seed",
        "group": "综合",
        "probe": {"state": "ok", "ms": 100 + i, "vods": 20,
                  "searchable": True, "play_state": play_state, "play_checked": 2},
    }


class AssetTest(unittest.TestCase):

    def test_assets_exist_and_lightweight(self):
        self.assertTrue(os.path.isfile(WALL), "缺少首屏壁纸")
        self.assertTrue(os.path.isfile(LOGO), "缺少配置 Logo")
        self.assertLess(os.path.getsize(WALL), 500 * 1024, "壁纸过大，影响首屏加载")
        self.assertLess(os.path.getsize(LOGO), 100 * 1024, "Logo 过大")

    def test_wallpaper_is_16_9_and_logo_square(self):
        # 直接读图片头，避免 CI 环境未安装 Pillow 导致测试失败
        def jpeg_size(path):
            data = open(path, "rb").read()
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                length = int.from_bytes(data[i + 2:i + 4], "big")
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6,
                              0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h = int.from_bytes(data[i + 5:i + 7], "big")
                    w = int.from_bytes(data[i + 7:i + 9], "big")
                    return w, h
                i += 2 + length
            return None

        def png_size(path):
            data = open(path, "rb").read(24)
            if data[:8] != b"\x89PNG\r\n\x1a\n":
                return None
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")

        self.assertEqual(jpeg_size(WALL), (1920, 1080))
        self.assertEqual(png_size(LOGO), (256, 256))


class BuildOutputsHomeTest(unittest.TestCase):

    def test_tiers_carry_home_ui_fields(self):
        sites = [make_site(i) for i in range(12)]
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(A, "OUTPUT_DIR", td), \
                    mock.patch.object(A.repo_info, "slug",
                                      return_value="huye0128/tvbox-subscription"), \
                    mock.patch.object(A.repo_info, "branch", return_value="main"):
                A.build_outputs(sites, {}, {}, dry_run=False,
                                upstream_cfg={"sources": []}, live_status={})
            for name in ("tvbox.json", "tvbox-full.json", "tvbox-fast.json"):
                d = json.load(open(os.path.join(td, name), encoding="utf-8"))
                self.assertEqual(d["wallpaper"],
                                 "https://cdn.jsdelivr.net/gh/huye0128/"
                                 "tvbox-subscription@main/assets/wallpaper.jpg")
                self.assertTrue(d["logo"].endswith("/assets/logo.png"))
                self.assertTrue(d["sites"], "%s 不应为空" % name)
                for s in d["sites"]:
                    self.assertIn(s["changeable"], (0, 1), "FongMi 换源字段缺失")
                    self.assertEqual(s["style"], {"type": "rect", "ratio": 0.75})
                    self.assertEqual(s["timeout"], 8)

    def test_fork_slug_changes_asset_url(self):
        """fork 到别的仓库后地址应自动跟随，不能写死原仓库。"""
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(A, "OUTPUT_DIR", td), \
                    mock.patch.object(A.repo_info, "slug", return_value="someone/other-repo"), \
                    mock.patch.object(A.repo_info, "branch", return_value="dev"):
                A.build_outputs([make_site(i) for i in range(12)], {}, {},
                                dry_run=False, upstream_cfg={"sources": []}, live_status={})
            d = json.load(open(os.path.join(td, "tvbox.json"), encoding="utf-8"))
            self.assertIn("someone/other-repo@dev/assets/wallpaper.jpg", d["wallpaper"])
            self.assertNotIn("huye0128", d["wallpaper"])


class HomeUiGateTest(unittest.TestCase):

    def _tiers(self, **mutate):
        sites = [{"key": "k%d" % i, "name": "源%d" % i,
                  "api": "https://example%d.com/api.php/provide/vod" % i,
                  "searchable": 1, "quality": "online",
                  "changeable": 1, "style": {"type": "rect", "ratio": 0.75}}
                 for i in range(12)]
        core = {"spider": "", "sites": sites, "lives": [], "parses": [],
                "flags": [], "version": "1.0",
                "wallpaper": "https://cdn.jsdelivr.net/gh/o/r@main/assets/wallpaper.jpg",
                "logo": "https://cdn.jsdelivr.net/gh/o/r@main/assets/logo.png"}
        full = json.loads(json.dumps(core))
        fast = json.loads(json.dumps(core))
        mutate_map = {"core": core, "full": full, "fast": fast}
        for key, fn in mutate.items():
            fn(mutate_map[key])
        return core, full, fast

    def _run(self, core, full, fast, sites=None):
        return G.validate_all(
            core, {"urls": [{"url": "https://x.com/multi.json"}]},
            {"sites": []}, {"summary": {}}, {"lives": []},
            sites=sites, tvbox_fast=fast, tvbox_full=full)

    def test_all_home_rules_pass(self):
        core, full, fast = self._tiers()
        passed, rep = self._run(core, full, fast)
        self.assertTrue(passed, [f["rule"] for f in rep["failures"]])
        for rule in ("R19_WALLPAPER", "R20_CHANGEABLE", "R21_STYLE"):
            self.assertIn(rule, [r["rule"] for r in rep["rules"]])

    def test_missing_wallpaper_fails(self):
        core, full, fast = self._tiers(core=lambda c: c.pop("wallpaper"))
        passed, rep = self._run(core, full, fast)
        self.assertFalse(passed)
        self.assertIn("R19_WALLPAPER", [f["rule"] for f in rep["failures"]])

    def test_missing_changeable_fails(self):
        def drop(c):
            for s in c["sites"]:
                s.pop("changeable", None)
        core, full, fast = self._tiers(core=drop)
        passed, rep = self._run(core, full, fast)
        self.assertFalse(passed)
        self.assertIn("R20_CHANGEABLE", [f["rule"] for f in rep["failures"]])

    def test_bad_style_fails(self):
        core, full, fast = self._tiers(
            core=lambda c: c["sites"][0].__setitem__("style", {"type": "oval", "ratio": 0.75}))
        passed, rep = self._run(core, full, fast)
        self.assertFalse(passed)
        self.assertIn("R21_STYLE", [f["rule"] for f in rep["failures"]])

    def test_bad_first_site_fails_home_playable(self):
        core, full, fast = self._tiers()
        mem = [make_site(i) for i in range(12)]
        mem[0]["probe"]["play_state"] = "bad"
        passed, rep = self._run(core, full, fast, sites=mem)
        self.assertFalse(passed)
        self.assertIn("R22_HOME_PLAYABLE", [f["rule"] for f in rep["failures"]])


if __name__ == "__main__":
    unittest.main()
