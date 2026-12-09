#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把自己登记为上游（origin=self）的行为测试。

核心约束：自建订阅只做可达性体检，不能把上一轮产物的 sites 回灌成种子，
也不能默认把自己塞进对外多仓，否则会形成自引用闭环 / 客户端套娃。
"""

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
import discover as D  # noqa: E402

BODY = '{"sites": [{"name":"a","api":"https://x.com/api.php/provide/vod"}]}'
SELF_NAME = "[自建]测试订阅"


def _status(self_ok=True):
    st = {
        "普通源": {"state": "ok", "url": "https://cdn.test/normal.json",
                   "raw": "https://raw.test/normal.json", "via": "cdn",
                   "mirror_count": 1, "upstream": ""},
    }
    if self_ok:
        st[SELF_NAME] = {"state": "ok", "url": "https://cdn.test/self.json",
                         "raw": "https://raw.test/self.json", "via": "cdn",
                         "mirror_count": 3, "upstream": ""}
    return st


def _sites(n=12):
    return [{"name": "在线源%d" % i,
             "api": "https://x%d.com/api.php/provide/vod" % i,
             "id": "abc%05d" % i, "origin": "seed", "group": "综合",
             "probe": {"state": "ok", "ms": 10, "vods": 5, "searchable": True}}
            for i in range(n)]


def _capture_outputs(sites, upstream_status, upstream_cfg):
    """跑一次 build_outputs，拦截所有写文件调用并返回 {文件名: 数据}。"""
    written = {}

    def fake_json(path, data):
        written[os.path.basename(path)] = data

    with mock.patch.object(A, "atomic_write_json", side_effect=fake_json), \
         mock.patch.object(A, "atomic_write_text", side_effect=lambda p, t: None), \
         mock.patch.object(A.hist, "write_history", return_value=None), \
         mock.patch.object(A.hist, "build_fail_streaks", return_value=None), \
         mock.patch.object(A, "build_upstream_card", return_value=None):
        A.build_outputs(sites, upstream_status, {"sources": []},
                         upstream_cfg=upstream_cfg)
    return written


class SelfUpstreamProbeTest(unittest.TestCase):

    def _check(self, cfg):
        with mock.patch.object(A, "http_get",
                               side_effect=lambda u, **kw: (200, BODY, 10, "")), \
             mock.patch.object(A, "extract_cms_apis",
                               return_value=[{"name": "fake",
                                              "api": "https://x.com/api.php/provide/vod"}]) as ext, \
             mock.patch.object(A, "load_snapshot", return_value=""):
            return A.check_upstreams(cfg, workers=1, timeout=2), ext

    def test_self_source_does_not_feed_apis_back(self):
        """自建源的接口不得回灌；普通源仍正常提取（回归保护）。"""
        cfg = {"sources": [
            {"name": SELF_NAME, "url": "https://raw.test/self.json",
             "mirrors": ["https://cdn.test/self.json"], "origin": "self"},
            {"name": "普通源", "url": "https://raw.test/normal.json",
             "mirrors": [], "origin": "manual"},
        ]}
        (status, pool), ext = self._check(cfg)
        self.assertEqual(status[SELF_NAME]["state"], "ok")
        self.assertEqual(ext.call_count, 1, "只有普通源应调用 extract_cms_apis")
        self.assertEqual(ext.call_args[0][1], "普通源")
        self.assertEqual(len(pool), 1)

    def test_collect_apis_false_skips_extraction(self):
        """单条源显式 collect_apis:false 也跳过提取。"""
        cfg = {"sources": [
            {"name": "手工关提取", "url": "https://raw.test/n.json",
             "mirrors": [], "collect_apis": False},
        ]}
        (_, pool), ext = self._check(cfg)
        self.assertEqual(ext.call_count, 0)
        self.assertEqual(pool, [])


class SelfUpstreamOutputTest(unittest.TestCase):

    def test_self_hidden_from_multi_by_default(self):
        cfg = {"sources": [
            {"name": SELF_NAME, "origin": "self", "enabled": True},
            {"name": "普通源", "origin": "manual", "enabled": True},
        ]}
        written = _capture_outputs(_sites(), _status(), cfg)
        urls = [u["url"] for u in written["multi.json"]["urls"]]
        self.assertIn("https://cdn.test/normal.json", urls)
        self.assertNotIn("https://cdn.test/self.json", urls,
                         "自建订阅默认不应出现在对外多仓里")
        manual = [u["url"] for u in written["multi-manual.json"]["urls"]]
        self.assertNotIn("https://cdn.test/self.json", manual)

    def test_include_in_multi_opt_in(self):
        cfg = {"sources": [
            {"name": SELF_NAME, "origin": "self", "enabled": True,
             "include_in_multi": True},
            {"name": "普通源", "origin": "manual", "enabled": True},
        ]}
        written = _capture_outputs(_sites(), _status(), cfg)
        urls = [u["url"] for u in written["multi.json"]["urls"]]
        self.assertIn("https://cdn.test/self.json", urls)
        manual = [u["url"] for u in written["multi-manual.json"]["urls"]]
        self.assertIn("https://cdn.test/self.json", manual)

    def test_self_still_counts_as_healthy_upstream(self):
        """不进多仓 ≠ 不体检：status.json 的 upstream_ok 仍应包含自建源。"""
        written = _capture_outputs(_sites(), _status(), {"sources": []})
        self.assertEqual(written["status.json"]["summary"]["upstream_ok"], 2)


class UpstreamCardTest(unittest.TestCase):

    def test_card_urls_and_stats(self):
        report = {"summary": {"upstream_ok": 20, "interfaces_ok": 75}}
        with mock.patch.object(A, "self_repo", return_value=("me/tvbox", "main")), \
             mock.patch.object(A, "OUTPUT_DIR", tempfile.gettempdir()):
            card = A.build_upstream_card(
                {"sites": [{}] * 75}, {"urls": [{}] * 20}, report, "2026-12-02 STAMP")
        self.assertEqual(card["schema"], "tvbox-upstream-card/1")
        self.assertEqual(card["repo"], "https://github.com/me/tvbox")
        self.assertEqual(card["stats"]["sites"], 75)
        self.assertEqual(card["stats"]["upstreams"], 20)
        self.assertEqual(
            card["feeds"]["single"]["url"],
            "https://cdn.jsdelivr.net/gh/me/tvbox@main/output/tvbox-current.json")
        self.assertEqual(
            card["feeds"]["live_m3u"]["url"],
            "https://cdn.jsdelivr.net/gh/me/tvbox@main/output/live.m3u")
        self.assertTrue(all(v.endswith("/output/") for v in card["mirrors"].values()))
        self.assertIn("不是 TVBox 配置", card["note"])

    def test_card_missing_repo_returns_none(self):
        with mock.patch.object(A, "self_repo", return_value=("", "main")):
            self.assertIsNone(A.build_upstream_card(
                {"sites": []}, {"urls": []}, {"summary": {}}, "stamp"))


class SelfRepoDiscoverTest(unittest.TestCase):

    def test_self_repos_from_config_and_env(self):
        cfg = {"sources": [
            {"origin": "self", "upstream": "https://github.com/me/tvbox"},
            {"origin": "auto", "upstream": "https://github.com/other/repo"},
        ]}
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "me/from-env"}):
            self.assertEqual(D.self_repos(cfg), {"me/tvbox", "me/from-env"})

    def test_self_repos_empty_when_repo_unknown(self):
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": ""}), \
             mock.patch.object(D.repo_info, "slug", return_value=""):
            self.assertEqual(D.self_repos({"sources": []}), set())

    def test_self_repos_ignores_unexpanded_placeholder(self):
        cfg = {"sources": [{"origin": "self", "upstream": "https://github.com/{slug}"}]}
        with mock.patch.object(D.repo_info, "slug", return_value="me/real-repo"):
            self.assertEqual(D.self_repos(cfg), {"me/real-repo"})


class ConfigSelfEntryTest(unittest.TestCase):

    def test_upstreams_config_has_one_safe_self_entry(self):
        path = os.path.join(ROOT, "config", "upstreams.json")
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        entries = [s for s in cfg["sources"] if s.get("origin") == "self"]
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertTrue(e.get("enabled"))
        self.assertFalse(e.get("include_in_multi"))
        self.assertFalse(e.get("collect_apis"))
        self.assertGreaterEqual(len(e.get("mirrors", [])), 2)
        self.assertIn("{slug}", e.get("upstream", ""),
                       "配置必须使用占位符，fork 后才会自动指向新仓库")


if __name__ == "__main__":
    unittest.main()
