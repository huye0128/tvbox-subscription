#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aggregator 纯逻辑测试：内容校验、探活判定、去重、SSL 策略。"""

import json
import os
import ssl
import sys
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import aggregator as A  # noqa: E402


class JudgeBodyTest(unittest.TestCase):

    def test_valid_json_vod_list(self):
        body = json.dumps({"code": 1, "list": [
            {"vod_name": "电影A", "vod_play_url": "第1集$https://a.example.com/v/1.mp4"},
            {"vod_name": "电影B", "vod_play_url": "https://b.example.com/v/2.mp4"},
        ]}, ensure_ascii=False)
        self.assertEqual(A.judge_body(body), ("ok", 2, ""))

    def test_failed_api_code(self):
        body = json.dumps({"code": 0, "msg": "error", "list": [
            {"vod_name": "电影A", "vod_play_url": "https://a.example.com/v.mp4"}]})
        self.assertEqual(A.judge_body(body), ("limited", 0, "api_error"))

    def test_http_word_alone_is_not_playable(self):
        body = json.dumps({"list": [
            {"vod_name": "电影A", "vod_play_url": "http 这里只是文字描述"},
            {"vod_name": "电影B", "vod_play_url": "http"},
        ]})
        self.assertEqual(A.judge_body(body)[2], "no_playable")

    def test_majority_must_be_valid(self):
        body = json.dumps({"list": [
            {"vod_name": "电影A", "vod_play_url": "https://a.example.com/v.mp4"},
            {"vod_name": "电影B", "vod_play_url": ""},
            {"vod_name": "电影C", "vod_play_url": ""},
            {"vod_name": "电影D", "vod_play_url": ""},
        ]})
        self.assertEqual(A.judge_body(body), ("limited", 4, "low_quality"))

    def test_xml_pairs_name_and_play_url(self):
        body = ("<?xml version='1.0'?><rss><row><name>电影A</name>"
                "<play_url>https://a.example.com/v.mp4</play_url></row>"
                "<row><name>电影B</name><play_url>https://b.example.com/v.mp4</play_url></row>"
                "</rss>")
        self.assertEqual(A.judge_body(body), ("ok", 2, ""))

    def test_html_is_not_api(self):
        self.assertEqual(A.judge_body("<html><body>Not found</body></html>")[2], "not_api")


class ExtractAndDedupeTest(unittest.TestCase):

    def test_candidate_urls(self):
        urls = A.candidate_urls("https://x.com/api.php/provide/vod?wd=old&ac=detail")
        self.assertTrue(any("wd=" in u for u in urls))
        self.assertTrue(any("ac=detail&pg=1" in u for u in urls))
        self.assertFalse(any("wd=old" in u for u in urls))

    def test_dedupe_filters_adult_and_duplicates(self):
        sites = [
            {"name": "黄色仓库", "api": "https://bad.example.com/api.php/provide/vod", "origin": "seed"},
            {"name": "正常A", "api": "https://x.com/api.php/provide/vod?wd=a", "origin": "seed"},
            {"name": "正常B", "api": "https://x.com/api.php/provide/vod?wd=b", "origin": "seed"},
            {"name": "正常C", "api": "https://y.com/api.php/provide/vod", "origin": "seed"},
        ]
        out = A.dedupe_sites(sites)
        self.assertEqual(len(out), 2)
        self.assertEqual({s["name"] for s in out}, {"正常A", "正常C"})
        self.assertTrue(all("id" in s and "group" in s for s in out))

    def test_valid_config_body(self):
        self.assertFalse(A.valid_config_body("<html>404</html>"))
        self.assertFalse(A.valid_config_body(""))
        self.assertTrue(A.valid_config_body('{"sites": [{"name":"a","api":"http://x.com/api.php/provide/vod"}]}'))
        self.assertTrue(A.valid_config_body("A|http://x.com/api.php/provide/vod"))

    def test_comment_prefixed_config_extracts_apis(self):
        body = ('// 配置说明\n'
                '{"sites": [{"name":"甲","type":1,'
                '"api":"https://x.com/api.php/provide/vod"}]}')
        self.assertTrue(A.valid_config_body(body))
        apis = A.extract_cms_apis(body, "测试源")
        self.assertEqual(len(apis), 1)
        self.assertEqual(apis[0]["api"], "https://x.com/api.php/provide/vod")


class ProbeTest(unittest.TestCase):

    def test_probe_ok_and_searchable(self):
        body = json.dumps({"code": 1, "list": [
            {"vod_name": "庆余年", "vod_play_url": "https://a.example.com/v.mp4"}]})
        with mock.patch.object(A, "http_get", return_value=(200, body, 123, "")):
            r = A.probe_api("https://x.com/api.php/provide/vod?wd=庆余年", timeout=2)
        self.assertEqual(r["state"], "ok")
        self.assertTrue(r["searchable"])

    def test_probe_rejects_html(self):
        with mock.patch.object(A, "http_get", return_value=(200, "<html>404</html>", 80, "")):
            r = A.probe_api("https://x.com/api.php/provide/vod", timeout=2)
        self.assertEqual(r["state"], "limited")
        self.assertEqual(r["reason"], "not_api")


class SSLTest(unittest.TestCase):

    def test_default_context_verifies(self):
        ctx = A.ssl_context_for("https://example.com/api.php/provide/vod")
        self.assertIs(ctx, A._SSL_CTX)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_explicit_host_can_opt_out(self):
        old_hosts, old_ctx = A.INSECURE_HOSTS, A._INSECURE_SSL_CTX
        try:
            A.INSECURE_HOSTS = {"legacy.example.com"}
            A._INSECURE_SSL_CTX = ssl._create_unverified_context()
            self.assertIs(A.ssl_context_for("https://legacy.example.com/x"), A._INSECURE_SSL_CTX)
            self.assertIs(A.ssl_context_for("https://example.com/x"), A._SSL_CTX)
        finally:
            A.INSECURE_HOSTS, A._INSECURE_SSL_CTX = old_hosts, old_ctx


if __name__ == "__main__":
    unittest.main()
