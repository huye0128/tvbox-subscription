#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gatekeeper 严格模式测试：验证「不再假绿」与稳定/高速硬规则。"""

import copy
import os
import sys
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import gatekeeper as G  # noqa: E402
import quality as Q  # noqa: E402

WALL = "https://cdn.jsdelivr.net/gh/x/y@main/assets/wallpaper.jpg"
LOGO = "https://cdn.jsdelivr.net/gh/x/y@main/assets/logo.png"


def site(i, ms=800, play="ok", quality="online", **kw):
    d = {"key": "s%d" % i, "name": "在线源%d" % i,
         "api": "https://s%d.example.com/api.php/provide/vod" % i,
         "searchable": 1, "quality": quality, "changeable": 1,
         "style": {"type": "rect", "ratio": 0.75},
         "latency_ms": ms, "play_state": play}
    d.update(kw)
    return d


def cfg(sites, lives):
    return {"spider": "", "sites": sites, "lives": lives, "parses": [],
            "flags": [], "version": "1.0", "wallpaper": WALL, "logo": LOGO}


def artifacts():
    core = [site(i, 800 + i * 10) for i in range(12)]
    fast = core[:6]
    full = core + [site(100 + i, 2000 + i * 10, quality="cms") for i in range(3)]
    live = {"lives": [{"name": "L1", "type": 0,
                       "url": "https://a.com/live.txt", "playerType": 1}]}
    tvbox = cfg(core, live["lives"])
    tvbox_fast = cfg(fast, live["lives"])
    tvbox_full = cfg(full, live["lives"])
    multi = {"urls": [
        {"url": "https://cdn.jsdelivr.net/gh/a/b@main/x.json", "name": "a"},
        {"url": "https://cdn.jsdelivr.net/gh/c/d@main/y.json", "name": "c"}]}
    healthy = {"sites": [{"name": s["name"], "api": s["api"],
                          "play_state": s["play_state"],
                          "latency_ms": s["latency_ms"],
                          "consecutive_failures": 0} for s in full]}
    status = {"summary": {"quarantined": 0},
              "live_status": {"src": {"state": "ok", "channels": 100}},
              "mirror_stats": {"with_mirrors": 2, "usable": 2, "cdn_ratio": 1.0}}
    quarantine = {"total": 0, "sites": []}
    return dict(tvbox=tvbox, multi=multi, healthy=healthy, status=status,
                live=live, tvbox_fast=tvbox_fast, tvbox_full=tvbox_full,
                multi_manual={"urls": [multi["urls"][0]]},
                quarantine=quarantine)


def run(a, strict=True, **overrides):
    kw = dict(a)
    kw.update(overrides)
    kw["strict"] = strict
    return G.validate_all(**kw)


if __name__ == "__main__":
    unittest.main()
