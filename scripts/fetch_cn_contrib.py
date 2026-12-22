# -*- coding: utf-8 -*-
"""【DEPRECATED 2026-11-27】取数已统一到 scripts/etl.py（元数据驱动，支持全量/增量/指定指标）。本脚本仅作历史参考，勿用于日常更新。
用 WindPy 取中国 GDP 三大需求「对当季同比的拉动」，直接写入 DuckDB

代码（Wind EDB，支出法，统计局口径）：
    M6001137  最终消费支出拉动
    M6001138  资本形成总额拉动
    M6001139  货物和服务净出口拉动

口径说明
--------
2016 年起三项拉动之和 = GDP 不变价当季同比（M0039354），误差 ≤0.01pct；
2015 年及以前 Wind 这三项无值（留空，不编造）。因此图 1 用堆叠柱表示三项
拉动、叠加 GDP 同比线，早期只显示 GDP 线。

数据流：Wind EDB → DuckDB gdp.cn_contrib_* → build_data.py → 前端
不再经过 quarters.json。日期轴取库中 gdp.cn_gdp_yoy 的季度末日期。

用法：python scripts/fetch_cn_contrib.py
前置：Wind 终端已打开；DBeaver 已断开 board.duckdb。全量取数幂等。
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db

sys.path.insert(0, r"D:\Wind\Wind.NET.Client\WindNET\x64")
from WindPy import w

CODES = {
    "cn_contrib_cons": ("M6001137", "最终消费支出拉动"),
    "cn_contrib_cap": ("M6001138", "资本形成总额拉动"),
    "cn_contrib_net": ("M6001139", "货物和服务净出口拉动"),
}


def fetch(code, begin, end):
    r = w.edb(code, begin, end)
    if r.ErrorCode != 0:
        sys.exit(f"{code} 取数失败 ErrorCode={r.ErrorCode} {r.Data}")
    return {t.strftime("%Y-%m-%d"): v for t, v in zip(r.Times, r.Data[0])}


def main():
    w.start()
    if not w.isconnected():
        sys.exit("WindPy 未连接，请先打开 Wind 终端")

    con = db.connect()
    try:
        dates = [d for d, _ in db.read_series(con, "gdp.cn_gdp_yoy")]
    finally:
        con.close()
    if not dates:
        sys.exit("DuckDB 中无 gdp.cn_gdp_yoy 日期轴，请先跑 scripts/init_db.py")

    records = []
    for key, (code, name) in CODES.items():
        m = fetch(code, dates[0], dates[-1])
        nn = 0
        for d in dates:
            v = m.get(d)
            if v is not None:
                nn += 1
                records.append(("gdp." + key, d, float(v)))
        print(f"[取数] {name} {code}: 取到 {len(m)} 点，对齐非空 {nn}/{len(dates)}")

    con = db.connect()
    try:
        n = db.upsert_many(con, records)
    finally:
        con.close()
    print(f"[写入] DuckDB gdp.cn_contrib_* 共 {n} 行")
    print("下一步：python scripts/build_data.py（从 DB 构建前端数据）")


if __name__ == "__main__":
    main()
