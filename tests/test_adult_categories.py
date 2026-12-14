# -*- coding: utf-8 -*-
"""分类内容级成人源识别：识别「站点名正常但分类色情」的伪装源。"""
import unittest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from content_filter import is_adult_categories  # noqa: E402


class AdultCategoryTest(unittest.TestCase):
    def test_porn_categories_detected(self):
        for names in (
            ["变态另类", "强奸乱伦", "日韩无码", "日本AV", "经典三级"],
            ["无码专区", "麻豆传媒", "三级伦理", "制服诱惑"],
            ["偷拍自拍", "乱伦毁三观", "嫖妓全过程"],
            ["高清无码", "乱伦毁三观", "中文字幕"],
            ["jav", "uncensored"],
        ):
            self.assertTrue(is_adult_categories(names), names)

    def test_normal_categories_not_blocked(self):
        for names in (
            ["电影", "电视剧", "综艺", "动漫", "动作片", "爱情片", "科幻片"],
            ["纪录片", "伦理剧", "家庭", "喜剧片", "福利社"],
            # 「伦理片」是正规电影分类，误杀过速播/360/非凡等主流采集站
            ["电影", "伦理片", "动作片", "爱情片", "科幻片", "国产剧"],
            ["国产", "欧美", "日本", "动漫", "高清"],
        ):
            self.assertFalse(is_adult_categories(names), names)

    def test_empty_safe(self):
        self.assertFalse(is_adult_categories([]))
        self.assertFalse(is_adult_categories(None))


if __name__ == "__main__":
    unittest.main()
