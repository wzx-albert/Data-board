#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""一键更新 A股情绪数据（2026-11-27 起改为 DuckDB 单一源）。

运行：
    python scripts/update_daily.py

步骤（任一步失败即中止，后续不执行）：
  1. etl.py --metric wind.*,bond.*,margin.*,active.*,sw2.*
        更新情绪所需的原始序列到 DuckDB（Wind 取数：万得全A + 中债 + 两融 + 主动买入 + 申万二级行业）
  2. etl.py --channel derive
        由 124 个申万二级行业收盘价重算 ma60.pct/above/total（带完整性护栏）
  3. build_sentiment.py
        从 DuckDB 读原始 → 算 9 个情绪指标及分位 → 写回 sent.* → 生成 data/sentiment-data.js

数据全部落在 DuckDB：原始在 wind.*/bond.*/margin.*/active.*/ma60.*，
派生的 9 指标值/分位/温度在 sent.*。旧的 fetch_*.py / build_sentiment_source.py /
sentiment.json 已退出链路，仅作历史参考（--json 可临时兼容）。

取数结束日期自动取最近交易日，全量重拉覆盖写回，无需手动改日期、无需 Excel。
仍保持独立触发：只有用户明确说「更新情绪指数 / 更新A股情绪」才跑本脚本，
日常 etl.py 不带本链路（sent.* 的 fetch_channel=derive，etl.py 不会去 Wind 取它）。
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable

STEPS = [
    ("更新原始序列到 DuckDB（万得全A/中债/两融/主动买入/申万二级）",
     ["etl.py", "--metric", "wind.*,bond.*,margin.*,active.*,sw2.*"]),
    ("重算 MA60 行业宽度（derive）",
     ["etl.py", "--channel", "derive"]),
    ("从 DB 构建情绪指标并写回 + 生成前端 JS",
     ["build_sentiment.py"]),
]


def main():
    for i, (label, argv) in enumerate(STEPS, 1):
        path = os.path.join(HERE, argv[0])
        print('\n===== [%d/%d] %s  (%s) =====' % (i, len(STEPS), label, " ".join(argv)))
        r = subprocess.run([PY, path] + argv[1:], cwd=ROOT)
        if r.returncode != 0:
            print('\n[中止] %s 失败（退出码 %d），后续步骤未执行。' % (label, r.returncode))
            sys.exit(r.returncode)
    print('\n[完成] 全部步骤成功，A股情绪数据已更新并写入 DuckDB。')


if __name__ == '__main__':
    main()
