#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""成人内容过滤规则测试。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from content_filter import is_adult  # noqa: E402


class AdultFilterTest(unittest.TestCase):

    def test_adult_names_caught(self):
        for name in ["黄色仓库", "湿乐园", "91-精品", "成人专线", "某站AV", "18+频道",
                     "NSFW Source", "成人", "色情接口", "R18.json",
                     "TVBox-zyjk-18", "X色仓库", "色仓库", "花色仓库"]:
            with self.subTest(name=name):
                self.assertTrue(is_adult(name), name)

    def test_adult_domains_caught(self):
        cases = [
            ("普通名字", "https://xxavs.com/api.php/provide/vod"),
            ("普通名字", "https://jav9.com/api.php/provide/vod"),
            ("普通名字", "https://91porn.me/api.php/provide/vod"),
            ("普通名字", "https://example.com/av/api.php/provide/vod"),
            ("普通名字", "https://hsckzy888.com/api.php/provide/vod"),
            ("普通名字", "https://hsckzy.xyz/api.php/provide/vod"),
            ("普通名字", "https://91jpzyw.com/api.php/provide/vod"),
        ]
        for name, url in cases:
            with self.subTest(url=url):
                self.assertTrue(is_adult(name, url), url)

    def test_normal_sources_not_blocked(self):
        cases = [
            ("360", "https://360zy.com/api.php/provide/vod"),
            ("新极品", "https://jipinvip1.com/api.php/provide/vod"),
            ("鸭鸭", "https://cj.yayazy.net/api.php/provide/vod"),
            ("爱奇艺", "https://iqiyizyapi.com/api.php/provide/vod"),
            ("影视大全", "https://api.example.com/api.php/provide/vod"),
            ("歧人知道", "https://raw.githubusercontent.com/qirenzhidao/tvbox18/main/fongmi.json"),
            ("色彩工厂", "https://example.com/api.php/provide/vod"),
            ("角色大全", "https://example.com/api.php/provide/vod"),
            ("特色资源", "https://example.com/api.php/provide/vod"),
        ]
        for name, url in cases:
            with self.subTest(name=name):
                self.assertFalse(is_adult(name, url), name)


if __name__ == "__main__":
    unittest.main()
