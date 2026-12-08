#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""播放链路实拉、三档订阅、快搜收敛的回归测试。"""

import json
import os
import sys
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import aggregator as A  # noqa: E402
import gatekeeper as G  # noqa: E402

CMS_BODY = json.dumps({
    "code": 1,
    "list": [
        {"vod_name": "测试片一",
         "vod_play_url": "lzm3u8$https://cdn.example.com/1.m3u8$第01集$$$备用$https://cdn.example.com/2.m3u8$第01集"},
        {"vod_name": "测试片二",
         "vod_play_url": "lzm3u8$https://cdn.example.com/3.m3u8$第01集"},
    ],
}, ensure_ascii=False)


class PlayUrlParseTest(unittest.TestCase):

    def test_dollar_separated_mac_cms(self):
        urls = A.extract_play_urls(
            "lzm3u8$https://cdn.example.com/a.m3u8$第01集$$$bf$https://cdn.example.com/b.mp4$第02集", 4)
        self.assertEqual(urls, ["https://cdn.example.com/a.m3u8",
                                "https://cdn.example.com/b.mp4"])

    def test_json_and_xml_blobs(self):
        self.assertIn("https://cdn.example.com/1.m3u8", A.extract_play_urls(CMS_BODY, 4))
        xml = '<r><row><vod_name>片</vod_name><vod_play_url><![CDATA[' \
              'q$https://cdn.example.com/x.m3u8$1]]></vod_play_url></row></r>'
        self.assertIn("https://cdn.example.com/x.m3u8", A.extract_play_urls(xml, 4))

    def test_skip_images_and_dedupe(self):
        blob = "https://cdn.example.com/pic.jpg$https://cdn.example.com/v.m3u8$" \
               "https://cdn.example.com/v.m3u8"
        self.assertEqual(A.extract_play_urls(blob, 4), ["https://cdn.example.com/v.m3u8"])

    def test_limit_is_respected(self):
        blob = "$".join("https://cdn.example.com/%d.m3u8" % i for i in range(10))
        self.assertEqual(len(A.extract_play_urls(blob, 2)), 2)

    def test_php_json_escaped_slashes(self):
        # PHP json_encode 默认把 / 写成 \/，全文正则也必须能还原
        escaped = CMS_BODY.replace("/", r"\/")
        self.assertIn("https://cdn.example.com/1.m3u8", A.collect_play_urls(escaped, 4))
        self.assertIn("https://cdn.example.com/1.m3u8", A.extract_play_urls(escaped, 4))

    def test_html_landing_page_is_not_playable(self):
        with mock.patch.object(A, "http_get",
                               return_value=(200, "<!DOCTYPE html><html>", 5, "")):
            self.assertEqual(A.verify_play_url("https://x.com/a.mp4", 2), (False, 200))


class ClassifyPlaybackTest(unittest.TestCase):

    def test_any_success_is_ok(self):
        self.assertEqual(A.classify_playback([(False, 404), (True, 200)]), "ok")

    def test_all_hard_fail_is_bad(self):
        self.assertEqual(A.classify_playback([(False, 404), (False, 503)]), "bad")

    def test_forbidden_or_timeout_is_unknown(self):
        # 403 防盗链 / 超时都可能是探测机网络差异，不能误杀
        self.assertEqual(A.classify_playback([(False, 403), (False, 0)]), "unknown")

    def test_no_samples_is_unknown(self):
        self.assertEqual(A.classify_playback([]), "unknown")


class ProbePlaybackTest(unittest.TestCase):

    def _fake(self, play_status):
        def fake_get(url, **kw):
            if ".m3u8" in url:
                body = "#EXTM3U\n#EXT-X-VERSION:3\n" if play_status == 200 else ""
                return play_status, body, 5, ""
            return 200, CMS_BODY, 10, ""
        return fake_get

    def test_playback_ok_recorded(self):
        with mock.patch.object(A, "http_get", side_effect=self._fake(200)):
            r = A.probe_api("https://x.com/api.php/provide/vod", timeout=2,
                            check_playback=True)
        self.assertEqual(r["state"], "ok")
        self.assertEqual(r["play_state"], "ok")
        self.assertEqual(r["play_checked"], 2)

    def test_playback_bad_recorded(self):
        with mock.patch.object(A, "http_get", side_effect=self._fake(404)):
            r = A.probe_api("https://x.com/api.php/provide/vod", timeout=2,
                            check_playback=True)
        self.assertEqual(r["state"], "ok", "接口本身可用时不应因播放地址失败被剔除")
        self.assertEqual(r["play_state"], "bad")

    def test_disabled_by_default_keeps_unknown(self):
        with mock.patch.object(A, "http_get", side_effect=self._fake(200)):
            r = A.probe_api("https://x.com/api.php/provide/vod", timeout=2)
        self.assertEqual(r["play_state"], "unknown")
        self.assertEqual(r["play_checked"], 0)


def _sites(n=30):
    return [{"name": "在线源%02d" % i,
             "api": "https://x%02d.com/api.php/provide/vod" % i,
             "id": "id%05d" % i, "origin": "seed", "group": "综合",
             "probe": {"state": "ok", "ms": 100 + i, "vods": 20,
                       "searchable": True, "play_state": "unknown", "play_checked": 0}}
            for i in range(n)]


def _capture(sites):
    written = {}

    def fake_json(path, data):
        written[os.path.basename(path)] = data

    with mock.patch.object(A, "atomic_write_json", side_effect=fake_json), \
         mock.patch.object(A, "atomic_write_text", side_effect=lambda p, t: None), \
         mock.patch.object(A.hist, "write_history", return_value=None), \
         mock.patch.object(A.hist, "build_fail_streaks", return_value=None), \
         mock.patch.object(A, "build_upstream_card", return_value=None):
        A.build_outputs(sites, {}, {"sources": []})
    return written


class ThreeTierTest(unittest.TestCase):

    def test_tiers_subset_and_quick_cap(self):
        w = _capture(_sites(30))
        core = w["tvbox.json"]["sites"]
        full = w["tvbox-full.json"]["sites"]
        fast = w["tvbox-fast.json"]["sites"]
        self.assertEqual(len(core), A.CORE_SITES)
        self.assertEqual(len(fast), A.FAST_SITES)
        self.assertEqual(len(full), 30)
        core_names = {s["name"] for s in core}
        self.assertTrue(core_names <= {s["name"] for s in full})
        self.assertTrue({s["name"] for s in fast} <= core_names)
        self.assertEqual(sum(1 for s in full if s["quickSearch"]), A.QUICK_SEARCH_SLOTS)
        self.assertTrue(all(s["searchable"] for s in full), "searchable 仍应全开保证聚搜覆盖")
        self.assertTrue(all(s["changeSource"] for s in full), "换源能力不应被关闭")

    def test_playback_summary_and_healthy_field(self):
        w = _capture(_sites(12))
        self.assertIn("playback", w["status.json"])
        self.assertEqual(w["status.json"]["playback"]["unknown"], 12)
        self.assertIn("play_state", w["healthy.json"]["sites"][0])

    def test_gatekeeper_new_rules(self):
        many_quick = [{"key": "k%d" % i, "name": "在线源%d" % i,
                       "api": "https://x.com/api.php/provide/vod",
                       "searchable": 1, "quickSearch": 1, "quality": "online"}
                      for i in range(13)]
        passed, rep = G.validate_all(
            G.make_tvbox(many_quick) if hasattr(G, "make_tvbox") else
            {"spider": "", "sites": many_quick, "lives": [], "parses": [],
             "flags": [], "version": "1.0"},
            {"urls": []}, {"sites": []}, {"summary": {}}, {"lives": []},
            sites=many_quick)
        self.assertIn("R16_QUICK_CAP", [f["rule"] for f in rep["failures"]])

    def test_tier_subset_rule_catches_broken_full(self):
        core = [{"key": "a%d" % i, "name": "源%02d" % i,
                 "api": "https://x.com/api.php/provide/vod",
                 "searchable": 1, "quickSearch": 1, "quality": "online"}
                for i in range(12)]
        tvbox = {"spider": "", "sites": core, "lives": [], "parses": [],
                 "flags": [], "version": "1.0"}
        broken_full = {"spider": "", "sites": core[:5], "lives": [], "parses": [],
                       "flags": [], "version": "1.0"}
        passed, rep = G.validate_all(
            tvbox, {"urls": []}, {"sites": []}, {"summary": {}}, {"lives": []},
            sites=core, tvbox_fast={"sites": core[:3]}, tvbox_full=broken_full,
            multi_manual={"urls": []})
        self.assertIn("R17_TIER_SUBSET", [f["rule"] for f in rep["failures"]])

    def test_split_quarantine_isolates_bad_only(self):
        sites = [
            {"name": "可播", "api": "https://a.com/api.php/provide/vod",
             "probe": {"state": "ok", "play_state": "ok"}},
            {"name": "未验证", "api": "https://b.com/api.php/provide/vod",
             "probe": {"state": "ok", "play_state": "unknown"}},
            {"name": "禁播", "api": "https://c.com/api.php/provide/vod",
             "probe": {"state": "ok", "play_state": "bad"}},
        ]
        active, quarantined = A.split_quarantine(sites)
        self.assertEqual([s["name"] for s in active], ["可播", "未验证"])
        self.assertEqual([s["name"] for s in quarantined], ["禁播"])

    def test_gatekeeper_rejects_quarantined_leak(self):
        core = [{"key": "a%d" % i, "name": "源%02d" % i,
                 "api": "https://x.com/api.php/provide/vod",
                 "searchable": 1, "quickSearch": 1, "quality": "online"}
                for i in range(12)]
        tvbox = {"spider": "", "sites": core, "lives": [], "parses": [],
                 "flags": [], "version": "1.0"}
        quarantine = {"sites": [{"name": "禁播", "api": "https://bad.com/api.php/provide/vod"}]}
        clean = G.validate_all(tvbox, {"urls": []}, {"sites": []},
                               {"summary": {}}, {"lives": []}, sites=core,
                               quarantine={"sites": []})
        self.assertTrue(all(r["pass"] for r in clean[1]["rules"]
                            if r["rule"] == "R23_BAD_ISOLATED"))
        leaked_tvbox = dict(tvbox, sites=[dict(core[0], api="https://bad.com/api.php/provide/vod")]
                            + core[1:])
        dirty = G.validate_all(leaked_tvbox, {"urls": []}, {"sites": []},
                               {"summary": {}}, {"lives": []}, sites=core,
                               quarantine=quarantine)
        self.assertIn("R23_BAD_ISOLATED", [f["rule"] for f in dirty[1]["failures"]])


if __name__ == "__main__":
    unittest.main()
