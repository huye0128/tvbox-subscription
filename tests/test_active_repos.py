#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""活跃同类仓库新机制的测试：连续失败/历史/广告降权/双轨订阅/黑名单。"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import history as H  # noqa: E402
import aggregator as A  # noqa: E402
import discover as D  # noqa: E402
import gatekeeper as G  # noqa: E402


def _site(name, api, state="ok", ms=100):
    return {"name": name, "api": api, "origin": "seed",
            "probe": {"state": state, "ms": ms, "vods": 3}}


class HistoryTest(unittest.TestCase):
    def test_fail_streak_increments_and_resets(self):
        sites = [
            _site("A", "https://a.com/api.php/provide/vod", "dead"),
            _site("B", "https://b.com/api.php/provide/vod", "ok"),
        ]
        last = {"fails": {H.site_key(sites[0]): 2, H.site_key(sites[1]): 3}}
        H.build_fail_streaks(sites, last)
        self.assertEqual(sites[0]["consecutive_failures"], 3)
        self.assertEqual(sites[1]["consecutive_failures"], 0)

    def test_write_history_keeps_last_k(self):
        import datetime as dt
        with tempfile.TemporaryDirectory() as td:
            for i in range(12):
                date = (dt.date(2026, 1, 1) + dt.timedelta(days=i)).isoformat()
                d = os.path.join(td, "history")
                os.makedirs(d, exist_ok=True)
                with open(os.path.join(d, date + ".json"), "w") as f:
                    json.dump({"date": date}, f)
            H.write_history(td, {"summary": {}, "status_counts": {},
                                 "updated": ""}, [_site("A", "https://a.com/x")])
            files = [f for f in os.listdir(os.path.join(td, "history"))
                     if f.endswith(".json")]
            self.assertLessEqual(len(files), H.KEEP)

    def test_failure_domain_suggestions(self):
        sites = [
            _site("A", "https://dead1.com/api.php/provide/vod", "dead"),
            _site("B", "https://dead1.com/api.php/provide/vod2", "dead"),
            _site("C", "https://ok.com/api.php/provide/vod", "ok"),
        ]
        self.assertEqual(H.failure_domain_suggestions(sites), [("dead1.com", 2)])


class AdGatedTest(unittest.TestCase):
    def test_ad_gated_detected(self):
        self.assertTrue(H.is_ad_gated("落地页", "https://a.com/go/api.php/provide/vod"))
        self.assertTrue(H.is_ad_gated("短链", "https://t.cn/abc"))

    def test_normal_cms_not_gated(self):
        self.assertFalse(H.is_ad_gated("360", "https://360zy.com/api.php/provide/vod"))

    def test_site_quality_downgrades_adgated(self):
        self.assertEqual(A.site_quality("落地页", "https://a.com/go/api.php/provide/vod"),
                         "adgated")
        self.assertEqual(A.site_quality("360", "https://360zy.com/api.php/provide/vod"),
                         "online")


class DualTrackTest(unittest.TestCase):
    def _run_build(self, sites, upstream_status, up_cfg):
        with mock.patch.object(A, "OUTPUT_DIR", tempfile.mkdtemp()):
            with mock.patch.object(A, "gatekeeper", create=True) as gk:
                gk.validate_all.return_value = (
                    True, {"rules": [], "failures": [], "passed": 0, "total": 0})
                gk.format_report.return_value = "ok"
                return A.build_outputs(sites, upstream_status, {"sources": []},
                                       dry_run=True, upstream_cfg=up_cfg)

    def test_manual_and_full_multi_tracks(self):
        sites = [_site("S%d" % i, "https://s%d.com/api.php/provide/vod" % i)
                 for i in range(12)]
        for s in sites:
            s["id"] = "id%d" % len(s["name"])
        status = {
            "手录源": {"state": "ok", "url": "https://raw.githubusercontent.com/a/b/main/a.json"},
            "自动源": {"state": "ok", "url": "https://raw.githubusercontent.com/c/d/main/b.json"},
        }
        up_cfg = {"sources": [
            {"name": "手录源", "origin": "seed", "enabled": True},
            {"name": "自动源", "origin": "auto", "enabled": True},
        ]}
        rep = self._run_build(sites, status, up_cfg)
        self.assertEqual(rep["summary"]["manual_upstreams"], 1)

    def test_fast_subset(self):
        sites = [_site("S%d" % i, "https://s%d.com/api.php/provide/vod" % i, ms=100 + i * 100)
                 for i in range(12)]
        for s in sites:
            s["id"] = "id%d" % len(s["name"])
        rep = self._run_build(sites, {}, {})
        self.assertGreater(rep["summary"]["fast_sites"], 0)


class BlacklistTest(unittest.TestCase):
    def test_load_and_add(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "blacklist.json")
            with mock.patch.object(D, "BLACKLIST_PATH", path):
                self.assertEqual(D.load_blacklist(), set())
                self.assertEqual(D.add_to_blacklist(["dead.com", "www.dead.com"]), 1)
                self.assertEqual(D.load_blacklist(), {"dead.com"})
                self.assertEqual(D.add_to_blacklist(["dead.com"]), 0)

    def test_prune_collects_hosts(self):
        with tempfile.TemporaryDirectory() as td:
            status_path = os.path.join(td, "status.json")
            with open(status_path, "w") as f:
                json.dump({"upstreams": {"A": {"state": "dead"}}}, f)
            cfg = {"sources": [{"name": "A", "origin": "auto", "misses": 2,
                                "url": "https://dead.com/x.json"}]}
            hosts = set()
            removed = D.prune_stale(cfg, status_path=status_path, max_misses=3,
                                    removed_hosts=hosts)
            self.assertEqual(removed, ["A"])
            self.assertEqual(hosts, {"dead.com"})


class GatekeeperExtraTest(unittest.TestCase):
    def test_r11_fast_must_be_subset(self):
        tvbox = {"sites": [{"name": "A", "api": "https://a.com/x"}]}
        fast = {"sites": [{"name": "B", "api": "https://b.com/x"}]}  # B 不在全集
        _, rep = G.validate_all(tvbox, {}, {}, {"summary": {}}, {},
                                tvbox_fast=fast, multi_manual={"urls": []})
        r11 = next(r for r in rep["rules"] if r["rule"] == "R11_FAST_SUBSET")
        self.assertFalse(r11["pass"])


if __name__ == "__main__":
    unittest.main()
