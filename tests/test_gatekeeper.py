#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gatekeeper v2 完整测试：G01–G30 全规则覆盖，含「不再假绿」与慢源回流修复。"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import gatekeeper as G  # noqa: E402
import quality as Q  # noqa: E402

WALL = "https://cdn.jsdelivr.net/gh/x/y@main/assets/wallpaper.jpg"
LOGO = "https://cdn.jsdelivr.net/gh/x/y@main/assets/logo.png"


def site(i, ms=800, play="ok", quality="online", **kw):
    d = {"key": "s%d" % i, "name": "在线源%d" % i,
         "api": "https://s%d.example.com/api.php/provide/vod" % i,
         "type": 1, "searchable": 1, "quality": quality,
         "changeable": 1, "changeSource": 1,
         "style": {"type": "rect", "ratio": 0.75},
         "latency_ms": ms, "play_state": play}
    d.update(kw)
    return d


def cfg(sites, lives=None, build="2026-12-14 00:00:00 UTC", flags=None, spider=""):
    return {"spider": spider, "sites": sites, "lives": lives or [],
            "parses": [], "flags": flags if flags is not None else sorted(G.OFFICIAL_FLAGS),
            "version": "1.0", "wallpaper": WALL, "logo": LOGO, "build": build}


def artifacts(n=12, ms=800):
    core = [site(i, ms=ms) for i in range(n)]
    fast = core[:6]
    full = core + [site(i + 100, ms=4000) for i in range(4)]
    live = {"lives": [{"name": "CCTV1", "url": "http://a.example/1.m3u8"}]}
    return {
        "tvbox": cfg(core, live["lives"]),
        "tvbox-fast": cfg(fast, live["lives"]),
        "tvbox-full": cfg(full, live["lives"]),
        "multi": {"urls": [{"url": "https://cdn.jsdelivr.net/gh/x/y@main/multi.json"}]},
        "multi-manual": {"urls": [{"url": "https://cdn.jsdelivr.net/gh/x/y@main/multi.json"}]},
        "healthy": {"sites": [{"name": s["name"], "api": s["api"],
                               "latency_ms": s["latency_ms"],
                               "play_state": s["play_state"]} for s in core]},
        "status": {"summary": {"quarantined": 0},
                   "updated": "2026-12-14 00:00:00 UTC",
                   "live_status": {"src": {"state": "ok", "channels": 10}}},
        "live": live,
        "quarantine": {"sites": []},
    }


def run(a, strict=True):
    return G.validate_all(
        a["tvbox"], a["multi"], a["healthy"], a["status"], a["live"],
        sites=a["tvbox"]["sites"], tvbox_fast=a["tvbox-fast"],
        tvbox_full=a["tvbox-full"], multi_manual=a["multi-manual"],
        quarantine=a["quarantine"], strict=strict)


def failed(report):
    return {r["rule"] for r in report["failures"]}


class GatekeeperV2Baseline(unittest.TestCase):

    def test_v2_tag_and_30_rules(self):
        passed, rep = run(artifacts())
        self.assertTrue(passed, failed(rep))
        self.assertEqual(rep.get("version"), 2)
        self.assertEqual(rep["total"], 30)

    def test_rule_ids_unique(self):
        _, rep = run(artifacts())
        ids = [r["rule"] for r in rep["rules"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_all_rules_prefixed_g(self):
        _, rep = run(artifacts())
        self.assertTrue(all(r["rule"].startswith("G") for r in rep["rules"]))


class GatekeeperV2StrictNoFakeGreen(unittest.TestCase):

    def test_missing_artifact_fails_g01(self):
        a = artifacts()
        a["quarantine"] = None
        passed, rep = run(a)
        self.assertFalse(passed)
        self.assertIn("G01_ARTIFACTS_COMPLETE", failed(rep))

    def test_missing_fast_tier_fails(self):
        a = artifacts()
        a["tvbox-fast"] = None
        passed, rep = run(a)
        self.assertFalse(passed)
        self.assertIn("G19_TIER_SUBSET", failed(rep))

    def test_missing_status_fails_g23(self):
        a = artifacts()
        a["status"] = {}
        passed, rep = run(a)
        self.assertFalse(passed)
        self.assertIn("G23_LIVE_EMBEDDED", failed(rep))

    def test_non_strict_skips_quality_rules(self):
        a = artifacts()
        passed, rep = run(a, strict=False)
        self.assertTrue(passed, failed(rep))
        self.assertNotIn("G24_TIER_SPEED", {r["rule"] for r in rep["rules"]})


class GatekeeperV2Structure(unittest.TestCase):

    def test_duplicate_key_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][1]["key"] = a["tvbox"]["sites"][0]["key"]
        self.assertIn("G07_UNIQUE_KEY", failed(run(a)[1]))

    def test_relative_api_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["api"] = "./local.json"
        self.assertIn("G09_API_ABSOLUTE", failed(run(a)[1]))

    def test_non_ascii_api_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["api"] = "https://例子.com/api"
        self.assertIn("G10_API_ASCII", failed(run(a)[1]))

    def test_conflict_marker_fails(self):
        a = artifacts()
        a["tvbox"]["name"] = "<<<<<<< HEAD"
        self.assertIn("G04_NO_CONFLICT", failed(run(a)[1]))

    def test_unofficial_flag_fails(self):
        a = artifacts()
        a["tvbox"]["flags"] = ["youku", "evil_flag"]
        self.assertIn("G05_FLAGS_OFFICIAL", failed(run(a)[1]))

    def test_spider_without_md5_fails(self):
        a = artifacts()
        a["tvbox"]["spider"] = "https://x.com/spider.jar"
        self.assertIn("G06_SPIDER_FINGERPRINT", failed(run(a)[1]))

    def test_spider_with_md5_passes(self):
        a = artifacts()
        a["tvbox"]["spider"] = "https://x.com/spider.jar;md5;" + "a" * 32
        passed, rep = run(a)
        self.assertTrue(passed, failed(rep))

    def test_bad_style_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["style"] = {"type": "circle", "ratio": 0.75}
        self.assertIn("G12_STYLE_RECT", failed(run(a)[1]))

    def test_changeable_mismatch_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["changeSource"] = 0
        self.assertIn("G13_CHANGEABLE", failed(run(a)[1]))

    def test_invalid_type_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["type"] = 99
        self.assertIn("G11_TYPE_VALID", failed(run(a)[1]))


class GatekeeperV2Content(unittest.TestCase):

    def test_too_few_sites_fails(self):
        self.assertIn("G14_MIN_SITES", failed(run(artifacts(n=5))[1]))

    def test_home_not_online_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["quality"] = "netdisk"
        self.assertIn("G17_TOP_ONLINE", failed(run(a)[1]))

    def test_adult_site_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["name"] = "X色仓库"
        self.assertIn("G18_NO_ADULT", failed(run(a)[1]))

    def test_quarantine_leak_fails(self):
        a = artifacts()
        bad = a["tvbox"]["sites"][0]
        a["quarantine"]["sites"] = [{"api": bad["api"], "name": bad["name"]}]
        self.assertIn("G22_BAD_ISOLATED", failed(run(a)[1]))

    def test_tier_subset_fails(self):
        a = artifacts()
        a["tvbox-full"]["sites"] = [
            s for s in a["tvbox-full"]["sites"]
            if s["name"] != a["tvbox"]["sites"][0]["name"]]
        self.assertIn("G19_TIER_SUBSET", failed(run(a)[1]))


class GatekeeperV2Quality(unittest.TestCase):

    def test_slow_core_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["latency_ms"] = Q.CORE_MAX_MS + 1
        self.assertIn("G24_TIER_SPEED", failed(run(a)[1]))

    def test_slow_fast_fails(self):
        a = artifacts()
        a["tvbox-fast"]["sites"][0]["latency_ms"] = Q.FAST_MAX_MS + 1
        self.assertIn("G24_TIER_SPEED", failed(run(a)[1]))

    def test_unverified_play_fails(self):
        a = artifacts()
        a["tvbox"]["sites"][0]["play_state"] = "unknown"
        self.assertIn("G25_TIER_PLAYABLE", failed(run(a)[1]))

    def test_slow_rebound_fails(self):
        """核心修复：healthy 里的慢源必须被拦住，不能回流。"""
        a = artifacts()
        a["healthy"]["sites"][0]["latency_ms"] = Q.FULL_MAX_MS + 1
        self.assertIn("G26_NO_SLOW_REBOUND", failed(run(a)[1]))

    def test_stale_healthy_fails(self):
        a = artifacts()
        a["healthy"]["sites"][0]["consecutive_failures"] = 3
        self.assertIn("G27_NO_STALE", failed(run(a)[1]))

    def test_quarantine_stat_mismatch_fails(self):
        a = artifacts()
        a["status"]["summary"]["quarantined"] = 5
        self.assertIn("G28_QUARANTINE_STATS", failed(run(a)[1]))

    def test_build_stamp_mismatch_fails(self):
        a = artifacts()
        a["tvbox"]["build"] = "wrong"
        self.assertIn("G29_BUILD_STAMP", failed(run(a)[1]))

    def test_adult_in_healthy_fails(self):
        a = artifacts()
        a["healthy"]["sites"][0]["name"] = "91jpzyw"
        a["healthy"]["sites"][0]["api"] = "https://91jpzyw.com/api.php/provide/vod"
        self.assertIn("G30_HEALTHY_CLEAN", failed(run(a)[1]))


if __name__ == "__main__":
    unittest.main()
