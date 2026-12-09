#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稳定 / 高速准入标准：重建工具、聚合器、Gatekeeper 共用的唯一真相来源。

分级依据：播放地址实拉结果 + 实测 HTTP 延迟（两轮取最大值，避免抖动误判）。
  fast  : play=ok  且 延迟 <= FAST_MAX_MS   -> 极速档 / 首屏优先
  core  : play=ok  且 延迟 <= CORE_MAX_MS   -> 精选档
  full  : play!=bad 且 延迟 <= FULL_MAX_MS  -> 全量档
  其余  : 拒绝（不稳定、太慢、播放失效）
"""
from __future__ import annotations

FAST_MAX_MS = 1500
CORE_MAX_MS = 3000
FULL_MAX_MS = 6000
STABILITY_ROUNDS = 2
MIN_SEEDS = 12

GRADE_ORDER = {"fast": 0, "core": 1, "full": 2}


def classify(ms_max, play_state):
    """返回 grade 字符串；不达标返回 None。"""
    if play_state == "bad" or ms_max > FULL_MAX_MS:
        return None
    if play_state == "ok" and ms_max <= FAST_MAX_MS:
        return "fast"
    if play_state == "ok" and ms_max <= CORE_MAX_MS:
        return "core"
    return "full"


def thresholds():
    return {"fast_ms": FAST_MAX_MS, "core_ms": CORE_MAX_MS,
            "full_ms": FULL_MAX_MS, "rounds": STABILITY_ROUNDS}
