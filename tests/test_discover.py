#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover 测试：失效上游清理、成人仓库过滤、配置体校验。"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import discover as D  # noqa: E402


class PruneStaleTest(unittest.TestCase):

    def _run_prune(self, sources, statuses, max_misses=3):
        cfg = {"sources": sources}
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "status.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"upstreams": statuses}, f)
            removed = D.prune_stale(cfg, status_path=path, max_misses=max_misses)
        return cfg, removed

    def test_auto_removed_after_consecutive_dead(self):
        sources = [
            {"name": "A", "origin": "auto", "enabled": True, "misses": 2},
            {"name": "B", "origin": "auto", "enabled": True},
        ]
        cfg, removed = self._run_prune(sources, {"A": {"state": "dead"}, "B": {"state": "ok"}})
        self.assertEqual(removed, ["A"])
        self.assertEqual([s["name"] for s in cfg["sources"]], ["B"])
        self.assertNotIn("misses", cfg["sources"][0])

    def test_manual_and_disabled_never_touched(self):
        sources = [
            {"name": "M", "origin": "manual", "enabled": True, "misses": 99},
            {"name": "D", "origin": "auto", "enabled": False, "misses": 2},
        ]
        cfg, removed = self._run_prune(sources, {"M": {"state": "dead"}, "D": {"state": "dead"}})
        self.assertEqual(removed, [])
        self.assertEqual(len(cfg["sources"]), 2)

    def test_missing_status_does_not_count_as_failure(self):
        sources = [{"name": "A", "origin": "auto", "enabled": True}]
        cfg, removed = self._run_prune(sources, {})
        self.assertEqual(removed, [])
        self.assertEqual(cfg["sources"][0].get("misses", 0), 0)

    def test_no_status_file_is_safe(self):
        cfg = {"sources": [{"name": "A", "origin": "auto", "enabled": True}]}
        self.assertEqual(D.prune_stale(cfg, status_path="/nonexistent/status.json"), [])
        self.assertEqual(len(cfg["sources"]), 1)


class DiscoverFilterTest(unittest.TestCase):

    def test_adult_repo_skipped(self):
        with mock.patch.object(D, "api_get", return_value=({"items": [
            {"full_name": "someone/黄色仓库", "stargazers_count": 9999,
             "default_branch": "main", "html_url": "https://github.com/x/y"},
            {"full_name": "someone/tvbox", "stargazers_count": 8888,
             "default_branch": "main", "html_url": "https://github.com/a/b"},
        ]}, None)):
            found = D.search_repos("", 500, 20, set())
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["full_name"], "someone/tvbox")

    def test_valid_body(self):
        self.assertFalse(D.valid_body("<html>404</html>"))
        self.assertTrue(D.valid_body('{"sites": [{"name":"a","api":"http://x.com/api.php/provide/vod"}]}'))


if __name__ == "__main__":
    unittest.main()
