# -*- coding: utf-8 -*-
"""探活抖动恢复：低并发复探取两轮较优结果。"""
import sys, os, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import aggregator as A  # noqa: E402


def site(name, ms, play="ok", state="ok"):
    return {"name": name, "api": "https://x/%s" % name,
            "probe": {"state": state, "ms": ms, "play_state": play,
                      "vods": 10, "searchable": True}}


class ReprobeTest(unittest.TestCase):
    def test_recovers_source_that_was_slow_first_round(self):
        # 首轮 9000ms（判死），复探 800ms（达标）-> 应被恢复
        s = [site("a", 9000)]
        def fake(api, timeout, playback):
            return {"state": "ok", "ms": 800, "play_state": "ok",
                    "vods": 10, "searchable": True}
        with mock.patch.object(A, "probe_api", side_effect=fake):
            n = A.reprobe_unstable(s, workers=2, timeout=8)
        self.assertEqual(n, 1)
        self.assertLessEqual(s[0]["probe"]["ms"], 3000)

    def test_keeps_better_first_round(self):
        # 首轮 600ms 达标，复探 5000ms 变差 -> 保留首轮
        s = [site("b", 6000), site("c", 5000)]
        # b 首轮其实也判死（>6000 的 b 恰好=6000 属 full 边界，这里用 c 验证）
        c = site("c", 5000)
        def fake(api, timeout, playback):
            return {"state": "ok", "ms": 5500, "play_state": "ok",
                    "vods": 10, "searchable": True}
        with mock.patch.object(A, "probe_api", side_effect=fake):
            A.reprobe_unstable([c], workers=2, timeout=8)
        self.assertEqual(c["probe"]["ms"], 5000)  # 保留首轮更优

    def test_unreachable_not_reprobed(self):
        s = [site("d", 0, state="unreachable")]
        with mock.patch.object(A, "probe_api", side_effect=AssertionError("不应复探")):
            n = A.reprobe_unstable(s, workers=2, timeout=8)
        self.assertEqual(n, 0)

    def test_no_targets_when_all_healthy(self):
        s = [site("e", 500)]
        with mock.patch.object(A, "probe_api", side_effect=AssertionError("不应复探")):
            n = A.reprobe_unstable(s, workers=2, timeout=8)
        self.assertEqual(n, 0)


if __name__ == "__main__":
    unittest.main()
