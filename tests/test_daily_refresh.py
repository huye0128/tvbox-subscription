#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""独立定时触发工作流的防回归测试：双 cron、幂等 guard、dispatch 权限。"""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, ".github", "workflows", "daily-refresh.yml")


class DailyRefreshWorkflowTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with open(WF, encoding="utf-8") as f:
            cls.text = f.read()

    def test_workflow_exists_with_two_off_peak_crons(self):
        self.assertTrue(os.path.isfile(WF))
        self.assertIn("cron: '17 0 * * *'", self.text)     # 北京 08:17
        self.assertIn("cron: '17 12 * * *'", self.text)    # 北京 20:17 冗余

    def test_has_idempotent_guard_and_dispatch(self):
        self.assertIn("Skip if refreshed today", self.text)
        # 幂等判据改为线上产物 build 日期（而非"最新提交信息"，避免代码提交误判）
        self.assertIn("output/build-report.json", self.text)
        self.assertIn("date -u +%Y%m%d", self.text)
        self.assertIn("gh workflow run update.yml", self.text)
        self.assertIn("workflow_dispatch", self.text)

    def test_permissions_allow_dispatch(self):
        self.assertIn("actions: write", self.text)
        self.assertIn("contents: read", self.text)

    def test_yaml_is_parseable_when_pyyaml_available(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("PyYAML 未安装，跳过语法解析校验")
        import yaml
        data = yaml.safe_load(self.text)
        self.assertIsInstance(data, dict)
        # PyYAML 1.1 会把裸键 on 解析成布尔 True
        triggers = data.get("on", data.get(True, {}))
        self.assertIn("schedule", triggers)


    def test_guard_skips_when_update_is_running(self):
        self.assertIn("--status in_progress", self.text)
        self.assertIn("已有 Daily Update 正在运行", self.text)

    def test_update_workflow_is_concurrency_safe(self):
        path = os.path.join(ROOT, ".github", "workflows", "update.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        # 产物是机器生成的，不允许 rebase 合并；并发时改为采用远端版本
        self.assertIn("git merge-base --is-ancestor", text)
        self.assertIn("git fetch origin", text)
        self.assertNotIn("git pull --rebase", text)

    def test_update_workflow_purges_cdn_cache(self):
        path = os.path.join(ROOT, ".github", "workflows", "update.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        # 固定订阅地址走 @main，推送后必须刷新 jsDelivr 缓存，否则用户拿到旧版本
        self.assertIn("purge.jsdelivr.net", text)
        self.assertIn("output/1.json", text)
        self.assertIn("output/tv8.json", text)
        self.assertIn("output/live.txt", text)


if __name__ == "__main__":
    unittest.main()
