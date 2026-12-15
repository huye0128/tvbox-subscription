#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日更保活体检：确认产物是"今天"的，且线上已同步。

用途：
  1. CI 每次日更后自检 —— 产物没刷新到当天就以非零码失败，杜绝"假绿"。
  2. 日常一键体检 —— python scripts/check_freshness.py [--online]

检查项：
  - build-report.json 存在、可解析、build 日期在容忍窗口内（日更每天最多滞后 1 天）
  - generated_at 距今不超过阈值
  - 四件套订阅文件齐全且非空（1.json / tv8.json / live.txt / build-report.json）
  - --online 时：拉取 raw 上的 build-report.json，确认 build 不落后于本地
"""

import argparse
import datetime as dt
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output")
RAW_REPORT = ("https://raw.githubusercontent.com/huye0128/tvbox-subscription/"
              "main/output/build-report.json")

# 产物 build 是构建时刻的日期戳（CI 为 UTC，本地为北京时间），跨时区最多差 1 天；
# GitHub schedule 高峰延迟可能再拖 1 天，故容忍窗口默认 2 天。
DEFAULT_TOLERANCE_DAYS = 2
DEFAULT_MAX_AGE_HOURS = 60
REQUIRED_FILES = ["1.json", "tv8.json", "live.txt", "build-report.json"]


def _parse_build(value):
    """'20261215' -> date；失败返回 None。"""
    try:
        return dt.datetime.strptime(str(value), "%Y%m%d").date()
    except (ValueError, TypeError):
        return None


def check_local(now=None, tolerance_days=DEFAULT_TOLERANCE_DAYS,
                max_age_hours=DEFAULT_MAX_AGE_HOURS, base_dir=None):
    """本地产物新鲜度检查，返回 (errors, build_str, report)。

    now 可注入，便于测试；base_dir 可注入，便于在临时目录造样本。
    """
    now = now or dt.datetime.now()
    out = base_dir or OUT
    errors = []

    report_path = os.path.join(out, "build-report.json")
    if not os.path.exists(report_path):
        return ["缺少产物: output/build-report.json（日更从未成功运行？）"], None, None
    try:
        with open(report_path, encoding="utf-8") as f:
            report = json.load(f)
    except Exception as e:
        return ["build-report.json 解析失败: %s" % e], None, None

    build = report.get("build")
    bdate = _parse_build(build)
    if bdate is None:
        errors.append("build 字段缺失或格式错误: %r（应为 YYYYMMDD）" % build)
    else:
        delta = (now.date() - bdate).days
        if delta > tolerance_days:
            errors.append("产物已陈旧 %d 天（build=%s，今天=%s）：日更可能已中断"
                          % (delta, build, now.date().strftime("%Y%m%d")))
        elif delta < -1:
            errors.append("产物 build 日期在未来（build=%s，今天=%s）：检查系统时钟"
                          % (build, now.date().strftime("%Y%m%d")))

    gen = report.get("generated_at")
    if gen:
        try:
            g = dt.datetime.strptime(gen, "%Y-%m-%d %H:%M:%S")
            age_h = (now - g).total_seconds() / 3600
            if age_h > max_age_hours:
                errors.append("产物生成于 %.1f 小时前（%s），超过 %d 小时阈值"
                              % (age_h, gen, max_age_hours))
        except (ValueError, TypeError):
            errors.append("generated_at 格式错误: %r" % gen)

    for name in REQUIRED_FILES:
        p = os.path.join(out, name)
        if not os.path.exists(p) or os.path.getsize(p) == 0:
            errors.append("产物缺失或为空: output/%s" % name)

    return errors, build, report


def check_online(local_build, url=RAW_REPORT, timeout=20):
    """核对线上 raw 的 build 不落后于本地，返回 errors。"""
    errors = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "freshness-check/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        errors.append("线上产物拉取失败: %s" % e)
        return errors

    remote_build = data.get("build")
    rb, lb = _parse_build(remote_build), _parse_build(local_build)
    if rb is None:
        errors.append("线上 build 字段无效: %r" % remote_build)
    elif lb is not None and rb < lb:
        errors.append("线上产物落后于本地（线上=%s，本地=%s）：推送/CDN 尚未同步"
                      % (remote_build, local_build))
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description="日更保活体检")
    ap.add_argument("--online", action="store_true", help="同时核对线上 raw 是否已同步")
    ap.add_argument("--tolerance-days", type=int, default=DEFAULT_TOLERANCE_DAYS)
    ap.add_argument("--max-age-hours", type=int, default=DEFAULT_MAX_AGE_HOURS)
    args = ap.parse_args(argv)

    errors, build, _ = check_local(tolerance_days=args.tolerance_days,
                                   max_age_hours=args.max_age_hours)
    if args.online and not any("缺少产物" in e or "解析失败" in e for e in errors):
        errors += check_online(build)

    if errors:
        print("[freshness] FAIL:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print("[freshness] OK: 产物新鲜（build=%s），日更保活正常%s"
          % (build, "，线上已同步" if args.online else ""))


if __name__ == "__main__":
    main()
